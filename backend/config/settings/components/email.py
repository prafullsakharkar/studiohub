"""
Outgoing mail.

``config/env.py`` reads these from the environment; until this module existed they were read and then
dropped, so Django fell back to its defaults (a local relay on port 25 without TLS) and the
password-reset link had no base address. ``local.py`` and ``testing.py`` replace the mailer.
"""

from typing import TypedDict

from config.env import settings

DJANGO_SMTP_BACKEND = "django.core.mail.backends.smtp.EmailBackend"

# Django's SMTP backend that also trusts EMAIL_CA_CERT (its path still ends in ``smtp.EmailBackend``, so the
# deploy check on TLS applies to it).
CA_SMTP_BACKEND = "apps.core.mail.smtp.EmailBackend"


def pem_from_env(value: str) -> str:
    """EMAIL_CA_CERT as PEM text: ``\\n`` in the one-line form becomes a line break."""

    return value.replace("\\n", "\n").strip()


class MailerConfig(TypedDict):
    BACKEND: str
    OPTIONS: dict[str, object]


# Django 6.1 replaced the EMAIL_* settings with MAILERS (they are removed in Django 2028) and refuses both together.
# The environment variables keep their names; ``local.py`` and ``testing.py`` replace the whole mailer.
def build_mailers(env) -> dict[str, MailerConfig]:
    """The default mailer from the loaded environment (a function so a test can feed it other values)."""

    options: dict[str, object] = {
        "host": env.email_host,
        "port": env.email_port,
        "use_tls": env.email_use_tls,
        "use_ssl": env.email_use_ssl,
        # A mail server that stalls must not hold a request worker for Django's unlimited default.
        "timeout": 10,
    }

    if env.email_host_user:
        options["username"] = env.email_host_user

    password = env.email_host_password.get_secret_value()

    if password:
        options["password"] = password

    backend = str(env.email_backend)  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
    ca_cert = pem_from_env(str(env.email_ca_cert or ""))  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]

    if ca_cert and backend in (DJANGO_SMTP_BACKEND, CA_SMTP_BACKEND):
        backend = CA_SMTP_BACKEND
        options["ssl_cadata"] = ca_cert

    return {"default": {"BACKEND": backend, "OPTIONS": options}}


MAILERS = build_mailers(settings)

DEFAULT_FROM_EMAIL = settings.default_from_email

SERVER_EMAIL = settings.default_from_email

FRONTEND_BASE_URL = settings.frontend_base_url.rstrip("/")
