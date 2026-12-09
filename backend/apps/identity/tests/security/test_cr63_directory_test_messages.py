"""
CR-63: the directory's connection and user tests say which step failed, with one fixed sentence
and a code per cause, never the server's own text, its certificate or a password.

The TLS cases use a real local TLS server (``old_tls_directory``, TLS 1.2 with AES256-GCM-SHA384
only, certificate ``CN=ldap``); the bind and search-base cases ldap3's in-memory directory.
"""

from __future__ import annotations

import socket
from typing import Any

import pytest
from django.core.cache import cache
from ldap3.core.exceptions import LDAPSocketOpenError, LDAPStartTLSError

from apps.identity.models import DirectoryConfiguration
from apps.identity.services.directory import secret
from apps.identity.services.directory.client import (
    DirectoryFault,
    fault_from_exception,
    fault_from_text,
)
from apps.identity.services.directory.configuration import TEST_FAULT_DETAILS
from apps.identity.tests.directory_helpers import (
    SERVICE_PASSWORD,
    TEST_CONNECTION,
    TEST_USER,
    FakeDirectory,
    as_user,
    configure,
    give_role,
)
from apps.identity.tests.factories import UserFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("seeded_platform_module")]

OLD = (
    "The directory could not be reached, or the service account was refused."  # unknown, as before
)

# ldap3 2.9.1's texts, as provoked locally for CR-63 (the certificate dictionary shortened).
REFUSED = "socket connection error while opening: [Errno 111] Connection refused"
TIMED_OUT = "socket connection error while opening: timed out"
NO_HOST = "invalid server address"
UNTRUSTED = (
    "(\"('socket ssl wrapping error: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify "
    "failed: self-signed certificate (_ssl.c:1028)',)\",)"
)
WRONG_NAME = (
    "socket ssl wrapping error: certificate {'subject': ((('commonName', 'ldap'),),)} "
    "doesn't match any name in ['127.0.0.1']"
)
HANDSHAKE = (
    "socket ssl wrapping error: [SSL: SSLV3_ALERT_HANDSHAKE_FAILURE] sslv3 alert handshake failure"
)
# Python's own hostname check (not ldap3's) writes both markers; the name must win.
PY_HOSTNAME = (
    "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: Hostname mismatch, certificate "
    "is not valid for 'ldap.studio.test'. (_ssl.c:1028)"
)
STARTTLS_REFUSED = "startTLS failed - protocolError"
STARTTLS_UNTRUSTED = "wrap socket error: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed"


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def admin():
    user = UserFactory.create()
    give_role(user, "platform-admin")
    return as_user(user)


def _test(admin) -> dict[str, Any]:
    response = admin.post(TEST_CONNECTION)
    assert response.status_code == 200, response.content
    return response.json()


def _expect(body: dict[str, Any], fault: str) -> None:
    assert body == {"ok": False, "reason": fault, "detail": TEST_FAULT_DETAILS[fault]}


@pytest.fixture
def closed_port():
    """
    A local port where nothing listens, held for the whole test.

    It is bound but never listened on, so a connection is refused at once, and no other test
    (under pytest-xdist, another worker's TLS server) can take it meanwhile. A port that was only
    probed and released could be reused before the connection, which then met that server.
    """
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        yield held.getsockname()[1]


class TestReadingLdap3sText:
    @pytest.mark.parametrize(
        ("text", "fault"),
        [
            (REFUSED, DirectoryFault.UNREACHABLE),
            (TIMED_OUT, DirectoryFault.UNREACHABLE),
            (NO_HOST, DirectoryFault.UNREACHABLE),
            (UNTRUSTED, DirectoryFault.CERTIFICATE_UNTRUSTED),
            (WRONG_NAME, DirectoryFault.CERTIFICATE_NAME),
            (PY_HOSTNAME, DirectoryFault.CERTIFICATE_NAME),
            (HANDSHAKE, DirectoryFault.TLS_FAILED),
            (STARTTLS_UNTRUSTED, DirectoryFault.CERTIFICATE_UNTRUSTED),
            ("something new", DirectoryFault.UNKNOWN),
        ],
    )
    def test_each_text_names_its_fault(self, text, fault):
        assert fault_from_text(text) == fault

    def test_a_refused_starttls_is_not_read_as_a_tls_fault(self):
        assert fault_from_text(STARTTLS_REFUSED) == DirectoryFault.UNKNOWN
        assert (
            fault_from_exception(LDAPStartTLSError(STARTTLS_REFUSED))
            == DirectoryFault.STARTTLS_REFUSED
        )
        assert (
            fault_from_exception(LDAPStartTLSError(STARTTLS_UNTRUSTED))
            == DirectoryFault.CERTIFICATE_UNTRUSTED
        )

    def test_an_unrecognised_open_error_is_unreachable(self):
        assert fault_from_exception(LDAPSocketOpenError("unable to open socket", [])) == (
            DirectoryFault.UNREACHABLE
        )

    def test_the_per_address_history_is_read(self):
        history = [(LDAPSocketOpenError(UNTRUSTED), ("10.0.0.1", 636))]

        assert fault_from_exception(LDAPSocketOpenError("unable to open socket", history)) == (
            DirectoryFault.CERTIFICATE_UNTRUSTED
        )

    def test_every_fault_but_unknown_has_a_sentence(self):
        faults = {
            value
            for name, value in vars(DirectoryFault).items()
            if name.isupper() and value != DirectoryFault.UNKNOWN
        }

        assert set(TEST_FAULT_DETAILS) == faults


class TestTheConnectionTestOverTheNetwork:
    def test_nothing_listening_is_unreachable(self, admin, closed_port):
        configure(enabled=False, server_uri=f"ldaps://127.0.0.1:{closed_port}", timeout_seconds=3)

        _expect(_test(admin), DirectoryFault.UNREACHABLE)

    def test_an_unknown_host_is_unreachable(self, admin):
        configure(enabled=False, server_uri="ldaps://no-such-host.invalid", timeout_seconds=3)

        _expect(_test(admin), DirectoryFault.UNREACHABLE)

    def test_a_handshake_the_server_cannot_share_is_a_tls_fault(self, admin, old_tls_directory):
        configure(enabled=False, server_uri=old_tls_directory, timeout_seconds=5)

        _expect(_test(admin), DirectoryFault.TLS_FAILED)

    def test_a_self_signed_certificate_without_its_ca_is_untrusted(self, admin, old_tls_directory):
        configure(
            enabled=False,
            server_uri=old_tls_directory,
            tls_allow_legacy_ciphers=True,
            timeout_seconds=5,
        )

        _expect(_test(admin), DirectoryFault.CERTIFICATE_UNTRUSTED)

    def test_a_trusted_certificate_for_another_name_is_a_name_fault(
        self, admin, old_tls_directory, certificates
    ):
        configure(
            enabled=False,
            server_uri=old_tls_directory,
            tls_allow_legacy_ciphers=True,
            ca_certificate=certificates["ldap"][0].decode(),
            timeout_seconds=5,
        )

        _expect(_test(admin), DirectoryFault.CERTIFICATE_NAME)

    def test_a_failed_test_forgets_the_last_pass(self, admin, closed_port):
        configure(enabled=False, server_uri=f"ldaps://127.0.0.1:{closed_port}", timeout_seconds=3)

        _test(admin)

        assert DirectoryConfiguration.objects.get().last_tested_at is None

    def test_nothing_from_the_server_or_the_secret_is_shown(
        self, admin, old_tls_directory, certificates
    ):
        configure(
            enabled=False,
            server_uri=old_tls_directory,
            tls_allow_legacy_ciphers=True,
            ca_certificate=certificates["ldap"][0].decode(),
            timeout_seconds=5,
        )

        text = admin.post(TEST_CONNECTION).content.decode()

        for leak in (
            "commonName",
            "127.0.0.1",
            "ssl",
            "SSL",
            "BEGIN CERTIFICATE",
            SERVICE_PASSWORD,
        ):
            assert leak not in text


class TestStartTls:
    """
    ldap3 reports a failed StartTLS through ``last_error``, not an exception. No local server
    speaks LDAP here, so ``open`` and ``start_tls`` are replaced and set what ldap3 sets.
    """

    @pytest.fixture
    def starttls(self, monkeypatch):
        from ldap3 import Connection
        from ldap3.strategy.base import BaseStrategy

        def with_error(text):
            def start_tls(connection, read_server_info=True):
                connection.last_error = text
                return False

            # ``Connection.open`` is the strategy's, bound per connection.
            monkeypatch.setattr(BaseStrategy, "open", lambda strategy, *args, **kwargs: None)
            monkeypatch.setattr(Connection, "start_tls", start_tls)

        return with_error

    @pytest.mark.parametrize(
        ("text", "fault"),
        [
            (STARTTLS_REFUSED, DirectoryFault.STARTTLS_REFUSED),
            (STARTTLS_UNTRUSTED, DirectoryFault.CERTIFICATE_UNTRUSTED),
            ("", DirectoryFault.STARTTLS_REFUSED),
        ],
    )
    def test_the_reason_comes_from_ldap3s_last_error(self, admin, starttls, text, fault):
        configure(enabled=False, server_uri="ldap://ldap.studio.test", start_tls=True)
        starttls(text)

        _expect(_test(admin), fault)


class TestTheConnectionTestAgainstTheDirectory:
    @pytest.fixture
    def directory(self, monkeypatch):
        fake = FakeDirectory()
        fake.install(monkeypatch)
        return fake

    def test_a_wrong_service_password_is_a_refused_bind(self, admin, directory):
        configure(enabled=False, bind_password=secret.encrypt("not-the-password"))

        _expect(_test(admin), DirectoryFault.BIND_REFUSED)

    def test_a_missing_search_base_is_named(self, admin, directory):
        configure(enabled=False, user_search_base="ou=nobody,dc=studio,dc=test")

        _expect(_test(admin), DirectoryFault.SEARCH_BASE)

    def test_a_pass_is_unchanged(self, admin, directory):
        configure(enabled=False)

        body = _test(admin)

        assert body["ok"] is True
        assert body["detail"] == "Connected and read the search base."
        assert "reason" not in body

    def test_an_outage_with_no_text_keeps_the_old_sentence(self, admin, directory):
        configure(enabled=False)
        directory.down = True

        assert _test(admin) == {"ok": False, "reason": DirectoryFault.UNKNOWN, "detail": OLD}


class TestTheUserTest:
    @pytest.fixture
    def directory(self, monkeypatch):
        fake = FakeDirectory()
        fake.install(monkeypatch)
        return fake

    def test_a_refused_bind_is_named(self, admin, directory):
        configure(enabled=False, bind_password=secret.encrypt("not-the-password"))

        body = admin.post(TEST_USER, {"username": "jdoe"}, format="json").json()

        assert body == {
            "ok": False,
            "found": False,
            "reason": DirectoryFault.BIND_REFUSED,
            "detail": TEST_FAULT_DETAILS[DirectoryFault.BIND_REFUSED],
        }

    def test_nothing_listening_is_named(self, admin, closed_port):
        configure(enabled=False, server_uri=f"ldaps://127.0.0.1:{closed_port}", timeout_seconds=3)

        body = admin.post(TEST_USER, {"username": "jdoe"}, format="json").json()

        assert body["reason"] == DirectoryFault.UNREACHABLE
        assert body["detail"] == TEST_FAULT_DETAILS[DirectoryFault.UNREACHABLE]

    def test_an_outage_with_no_text_keeps_the_old_sentence(self, admin, directory):
        configure(enabled=False)
        directory.down = True

        body = admin.post(TEST_USER, {"username": "jdoe"}, format="json").json()

        assert body["detail"] == "The directory could not be reached."
        assert body["reason"] == DirectoryFault.UNKNOWN
