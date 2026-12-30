"""
The Muster connection's one row (docs/sync CR-111): read, changed and checked here.

Changes are recorded in the change log (``apps.audit`` tracks the model, the password and certificate left out). A
change to the connection clears the last test, and turning the sync on needs a test that passed
(``MusterSyncService.test_connection``) and at least one farm project to follow.

The address is HTTPS, or plain HTTP to a private IP address only: Muster's sign-in sends the password in the address,
so it may cross only the studio's own network unencrypted (the Dispatcher at the studio serves HTTP on 9890).
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import urlsplit

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.rendering.models import MusterConfiguration
from apps.rendering.services import secret

EDITABLE_FIELDS = (
    "enabled",
    "base_url",
    "ca_certificate",
    "username",
    "timeout_seconds",
    "projects",
)
#: a change to any of these makes the last connection test stale
CONNECTION_FIELDS = frozenset({"base_url", "ca_certificate", "username", "password"})
#: a farm project code: letters, digits, ``_`` and ``-``
PROJECT_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,49}$")
MAX_PROJECTS = 50


def plain_http_allowed(host: str) -> bool:
    """True when ``host`` is a private, loopback or link-local IP address (plain HTTP stays on the studio network)."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_private or address.is_loopback or address.is_link_local


def normalized_projects(value: Any) -> list[str]:
    """The project codes of ``value`` upper-cased, without blanks or repeats, in their order; a ``ValidationError``
    for anything else."""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValidationError(
            {"projects": ['A list of the farm\'s project codes, such as ["GRO"].']}
        )
    codes: list[str] = []
    for item in value:
        code = item.strip().upper()
        if not code or code in codes:
            continue
        if not PROJECT_CODE.match(code):
            raise ValidationError({"projects": [f"{item!r} is not a project code."]})
        codes.append(code)
    if len(codes) > MAX_PROJECTS:
        raise ValidationError({"projects": [f"At most {MAX_PROJECTS} projects."]})
    return codes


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
            if parts.scheme not in ("https", "http") or not parts.hostname:
                errors["base_url"] = "The Dispatcher's web address, such as https://muster:9891."
            elif parts.scheme == "http" and not plain_http_allowed(parts.hostname):
                errors["base_url"] = (
                    "Plain HTTP only to a private IP address, such as http://192.168.1.33:9890: Muster's sign-in "
                    "sends the password in the address. Use HTTPS for a name."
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
            if not config.projects:
                errors["projects"] = "Name at least one farm project to follow."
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
            if name == "projects":
                value = normalized_projects(value)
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
