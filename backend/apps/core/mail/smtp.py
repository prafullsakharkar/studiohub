"""
Django's SMTP backend, able to trust extra certificates for the mail server.

A studio relay often presents a certificate from its own CA (Zimbra issues one by default), which the
system CA list does not know, so Django refuses the STARTTLS handshake. ``EMAIL_CA_CERT`` names those
certificates; ``config/settings/components/email.py`` passes them here as ``ssl_cadata``. They are added to
the system CAs for this connection only: nothing else in the process trusts them.
"""

from __future__ import annotations

import ssl

from django.core.mail.backends.smtp import EmailBackend as DjangoEmailBackend
from django.utils.functional import cached_property


class EmailBackend(DjangoEmailBackend):
    ssl_cadata: str | None

    def __init__(self, *args: object, ssl_cadata: str | None = None, **kwargs: object) -> None:
        self.ssl_cadata = ssl_cadata or None
        super().__init__(*args, **kwargs)  # pyright: ignore[reportArgumentType]

    @cached_property
    def ssl_context(self) -> ssl.SSLContext:
        context = DjangoEmailBackend.ssl_context.func(self)
        if self.ssl_cadata:
            context.load_verify_locations(cadata=self.ssl_cadata)
        return context
