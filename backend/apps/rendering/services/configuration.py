"""
The Muster connection's one row (docs/sync CR-111): read, changed and checked here.

Changes are recorded in the change log (``apps.audit`` tracks the model, the password and certificate left out). A
change to the connection clears the last test, and turning the sync on needs a test that passed. The test itself
needs the Dispatcher's real answer and comes with the Muster client.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.rendering.models import MusterConfiguration
from apps.rendering.services import secret

EDITABLE_FIELDS = ("enabled", "base_url", "ca_certificate", "username", "timeout_seconds")
#: a change to any of these makes the last connection test stale
CONNECTION_FIELDS = frozenset({"base_url", "ca_certificate", "username", "password"})


class MusterConfigurationService:
    @classmethod
    def get(cls) -> MusterConfiguration:
        config, _ = MusterConfiguration.objects.get_or_create(pk=MusterConfiguration.SINGLETON_PK)
        return config

    @classmethod
    def active(cls) -> MusterConfiguration | None:
        """The configuration when the sync is on, else ``None``."""
        return MusterConfiguration.objects.filter(
            pk=MusterConfiguration.SINGLETON_PK, enabled=True
        ).first()

    @staticmethod
    def _validate(config: MusterConfiguration) -> None:
        errors: dict[str, str] = {}
        url = config.base_url
        if url:
            parts = urlsplit(url)
            if parts.scheme != "https" or not parts.hostname:
                errors["base_url"] = (
                    "Use the Dispatcher's HTTPS address, such as https://muster:9891: Muster's sign-in sends the "
                    "password in the address."
                )
            elif parts.path not in ("", "/") or parts.query or parts.fragment or parts.username:
                errors["base_url"] = "Only the scheme, host and port, such as https://muster:9891."
        if not 1 <= int(config.timeout_seconds) <= 60:
            errors["timeout_seconds"] = "Between 1 and 60 seconds."
        if config.ca_certificate and "-----BEGIN CERTIFICATE-----" not in config.ca_certificate:
            errors["ca_certificate"] = (
                "Paste the certificate in PEM form (-----BEGIN CERTIFICATE-----)."
            )
        if config.enabled:
            for name in ("base_url", "username", "password"):
                if not getattr(config, name):
                    errors[name] = "Required to turn the farm sync on."
            if not errors and config.last_tested_at is None:
                errors["enabled"] = (
                    "Run a successful connection test first. To change the connection while the sync is on, turn "
                    "it off, save, test, then turn it on."
                )
        if errors:
            raise ValidationError({name: [message] for name, message in errors.items()})

    @classmethod
    @transaction.atomic
    def update(cls, *, actor, data: dict[str, Any]) -> MusterConfiguration:
        """
        Apply ``data`` (any of ``EDITABLE_FIELDS``, plus ``password``: a value sets it, an empty string clears it,
        absent keeps it).
        """
        config = MusterConfiguration.objects.select_for_update().get(pk=cls.get().pk)
        changed: list[str] = []
        for name in EDITABLE_FIELDS:
            if name not in data:
                continue
            value = data[name]
            if isinstance(value, str):
                value = value.strip()
                if name == "base_url":
                    value = value.rstrip("/")
            if getattr(config, name) != value:
                setattr(config, name, value)
                changed.append(name)
        if "password" in data:
            raw = data["password"] or ""
            if raw:
                config.password = secret.encrypt(raw)
                changed.append("password")
            elif config.password:
                config.password = ""
                changed.append("password")
        if CONNECTION_FIELDS & set(changed):
            config.last_tested_at = None
        cls._validate(config)
        if not changed:
            return config
        config.updated_by = actor
        config.save()
        return config
