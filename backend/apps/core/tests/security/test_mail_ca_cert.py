"""
EMAIL_CA_CERT: trusting a mail server whose certificate comes from an internal CA.

The production relay (Zimbra) presents a certificate from Zimbra's own CA, so Django's SMTP backend, which
trusts only the system CAs, refused STARTTLS and no mail left. The setting adds certificates for mail only.
The handshakes below run against a local TLS server, as the relay would answer.
"""

from __future__ import annotations

import socket
import ssl
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from django.core import mail
from django.core.mail.backends.smtp import EmailBackend as DjangoSmtpBackend
from django.test import override_settings
from pydantic import SecretStr

from apps.core import checks
from apps.core.mail.smtp import EmailBackend as CaSmtpBackend
from config.settings.components.email import CA_SMTP_BACKEND, DJANGO_SMTP_BACKEND, build_mailers

HOST = "mail.studio.test"


def _name(common_name: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _pem(cert: x509.Certificate) -> str:
    return cert.public_bytes(serialization.Encoding.PEM).decode()


@dataclass(frozen=True)
class Relay:
    ca_pem: str
    leaf_pem: str
    key_pem: str


@pytest.fixture(scope="module")
def relay() -> Relay:
    """An internal CA and the relay's certificate it issued for HOST, like Zimbra's."""

    now = datetime.now(UTC)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = (
        x509.CertificateBuilder()
        .subject_name(_name("Studio mail CA"))
        .issuer_name(_name("Studio mail CA"))
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = (
        x509.CertificateBuilder()
        .subject_name(_name(HOST))
        .issuer_name(ca.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(HOST)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return Relay(ca_pem=_pem(ca), leaf_pem=_pem(leaf), key_pem=key_pem)


def _handshake(
    client: ssl.SSLContext, relay: Relay, tmp_path: Path, server_hostname: str = HOST
) -> str:
    """TLS from ``client`` to a server presenting the relay's certificate; the negotiated version."""

    chain = tmp_path / "relay.pem"
    _ = chain.write_text(relay.leaf_pem + relay.key_pem)
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(chain)

    server_end, client_end = socket.socketpair()
    server_end.settimeout(5)
    client_end.settimeout(5)

    def serve() -> None:
        try:
            with server.wrap_socket(server_end, server_side=True) as tls:
                _ = tls.recv(1)
        except (OSError, ssl.SSLError):
            pass  # the client refused the certificate

    thread = threading.Thread(target=serve)
    thread.start()
    try:
        with client.wrap_socket(client_end, server_hostname=server_hostname) as tls:
            _ = tls.sendall(b"x")
            return tls.version() or ""
    finally:
        client_end.close()
        thread.join(5)
        server_end.close()


def _env(**values: object) -> SimpleNamespace:
    base: dict[str, object] = {
        "email_host": HOST,
        "email_port": 25,
        "email_use_tls": True,
        "email_use_ssl": False,
        "email_host_user": "",
        "email_host_password": SecretStr(""),
        "email_backend": DJANGO_SMTP_BACKEND,
        "email_ca_cert": "",
    }
    base.update(values)
    return SimpleNamespace(**base)


def _mailer(env: SimpleNamespace) -> DjangoSmtpBackend:
    with override_settings(MAILERS=build_mailers(env)):
        connection = mail.mailers["default"]
    assert isinstance(connection, DjangoSmtpBackend)
    return connection


class TestTheSettingReachesTheMailer:
    def test_without_it_the_mailer_is_djangos_own(self):
        config = build_mailers(_env())["default"]

        assert config["BACKEND"] == DJANGO_SMTP_BACKEND
        assert "ssl_cadata" not in config["OPTIONS"]

    def test_with_it_the_smtp_mailer_carries_the_certificate(self, relay: Relay):
        config = build_mailers(_env(email_ca_cert=relay.ca_pem))["default"]

        assert config["BACKEND"] == CA_SMTP_BACKEND
        assert config["OPTIONS"]["ssl_cadata"] == relay.ca_pem.strip()

    def test_the_one_line_form_becomes_pem(self, relay: Relay):
        one_line = relay.ca_pem.strip().replace("\n", "\\n")

        options = build_mailers(_env(email_ca_cert=one_line))["default"]["OPTIONS"]

        assert options["ssl_cadata"] == relay.ca_pem.strip()

    def test_another_backend_is_left_alone(self, relay: Relay):
        console = "django.core.mail.backends.console.EmailBackend"

        config = build_mailers(_env(email_backend=console, email_ca_cert=relay.ca_pem))["default"]

        assert config["BACKEND"] == console
        assert "ssl_cadata" not in config["OPTIONS"]

    def test_django_builds_the_mailer_from_it(self, relay: Relay):
        connection = _mailer(_env(email_ca_cert=relay.ca_pem))

        assert isinstance(connection, CaSmtpBackend)
        assert (connection.host, connection.port, connection.use_tls) == (HOST, 25, True)
        assert connection.ssl_cadata == relay.ca_pem.strip()


class TestTheConnectionTrustsTheRelay:
    def test_without_the_setting_the_relay_is_refused(self, relay: Relay, tmp_path: Path):
        """What production did: the handshake fails on the unknown issuer."""

        with pytest.raises(ssl.SSLCertVerificationError):
            _ = _handshake(_mailer(_env()).ssl_context, relay, tmp_path)

    def test_trusting_the_ca_lets_it_through(self, relay: Relay, tmp_path: Path):
        context = _mailer(_env(email_ca_cert=relay.ca_pem)).ssl_context

        assert _handshake(context, relay, tmp_path).startswith("TLS")

    def test_trusting_the_relays_own_certificate_is_enough(self, relay: Relay, tmp_path: Path):
        """Zimbra does not send its CA: the relay's certificate itself is what an operator can copy."""

        context = _mailer(_env(email_ca_cert=relay.leaf_pem)).ssl_context

        assert _handshake(context, relay, tmp_path).startswith("TLS")

    def test_the_host_name_is_still_checked(self, relay: Relay, tmp_path: Path):
        context = _mailer(_env(email_ca_cert=relay.ca_pem)).ssl_context

        with pytest.raises(ssl.SSLCertVerificationError):
            _ = _handshake(context, relay, tmp_path, server_hostname="other.studio.test")

    def test_the_system_cas_are_still_trusted(self, relay: Relay):
        plain = _mailer(_env()).ssl_context
        extended = _mailer(_env(email_ca_cert=relay.ca_pem)).ssl_context

        assert len(extended.get_ca_certs()) == len(plain.get_ca_certs()) + 1


class TestTheDeployCheck:
    def _findings(self, cadata: str) -> list[str]:
        options = {"host": HOST, "use_tls": True, "use_ssl": False, "ssl_cadata": cadata}
        with override_settings(
            MAILERS={"default": {"BACKEND": CA_SMTP_BACKEND, "OPTIONS": options}},
            FRONTEND_BASE_URL="https://studio.example.com",
            DEFAULT_FROM_EMAIL="noreply@studio.example.com",
        ):
            return sorted(str(f.id) for f in checks.mail_is_sent_over_tls(None))

    def test_a_readable_certificate_is_clean(self, relay: Relay):
        assert self._findings(relay.ca_pem) == []

    @pytest.mark.parametrize(
        "cadata",
        ["not a certificate", "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----"],
        ids=["text", "damaged"],
    )
    def test_an_unreadable_value_is_an_error(self, cadata: str):
        assert self._findings(cadata) == ["core.E008"]

    def test_the_tls_check_still_applies_to_this_backend(self, relay: Relay):
        options = {"host": HOST, "use_tls": False, "use_ssl": False, "ssl_cadata": relay.ca_pem}
        with override_settings(
            MAILERS={"default": {"BACKEND": CA_SMTP_BACKEND, "OPTIONS": options}},
            FRONTEND_BASE_URL="https://studio.example.com",
            DEFAULT_FROM_EMAIL="noreply@studio.example.com",
        ):
            assert [f.id for f in checks.mail_is_sent_over_tls(None)] == ["core.E003"]
