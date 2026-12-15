"""The directory (LDAP) settings screen (ADR-0039 decision 3)."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from rest_framework import serializers

from apps.identity.models import DirectoryConfiguration


class DirectoryConfigurationSerializer(serializers.ModelSerializer[DirectoryConfiguration]):
    """
    The configuration as the screen shows it. The service password is write-only: a read says
    only whether one is set.
    """

    bind_password = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        trim_whitespace=False,
        style={"input_type": "password"},
        help_text="A new value sets it; an empty string clears it; leave it out to keep it.",
    )

    bind_password_set = serializers.SerializerMethodField()

    forced_off = serializers.SerializerMethodField()

    encryption_key_set = serializers.SerializerMethodField()

    class Meta:
        model = DirectoryConfiguration
        fields = (
            "enabled",
            "server_uri",
            "start_tls",
            "ca_certificate",
            "tls_allow_legacy_ciphers",
            "tls_server_name",
            "bind_dn",
            "bind_password",
            "bind_password_set",
            "user_search_base",
            "user_filter",
            "attr_subject",
            "attr_username",
            "attr_email",
            "attr_first_name",
            "attr_last_name",
            "attr_display_name",
            "timeout_seconds",
            "default_role_code",
            "require_mfa",
            "link_existing_by_email",
            "last_tested_at",
            "forced_off",
            "encryption_key_set",
            "updated_at",
        )
        read_only_fields = ("last_tested_at", "updated_at")
        extra_kwargs: dict[str, Any] = {
            "server_uri": {"required": False, "allow_blank": True},
            "bind_dn": {"required": False, "allow_blank": True},
            "user_search_base": {"required": False, "allow_blank": True},
            "ca_certificate": {"required": False, "allow_blank": True, "trim_whitespace": False},
            "tls_server_name": {"required": False, "allow_blank": True},
        }

    def get_bind_password_set(self, obj: DirectoryConfiguration) -> bool:
        return bool(obj.bind_password)

    def get_forced_off(self, obj: DirectoryConfiguration) -> bool:
        return bool(getattr(settings, "DIRECTORY_LOGIN_FORCE_OFF", False))

    def get_encryption_key_set(self, obj: DirectoryConfiguration) -> bool:
        return bool(getattr(settings, "DIRECTORY_ENCRYPTION_KEYS", ()))


class DirectoryTestUserSerializer(serializers.Serializer[Any]):
    username = serializers.CharField(max_length=255)


class DirectoryLinkSerializer(serializers.Serializer[Any]):
    """``POST …/directory/link/`` (CR-58): the local account's e-mail and the directory username."""

    email = serializers.EmailField(max_length=254)
    username = serializers.CharField(max_length=255)
    dry_run = serializers.BooleanField(default=False)


class DirectorySyncSerializer(serializers.Serializer[Any]):
    """``POST …/directory/sync/`` (CR-58)."""

    dry_run = serializers.BooleanField(default=False)


class DirectoryAddSerializer(serializers.Serializer[Any]):
    """
    ``POST …/directory/add/`` (CR-96): directory usernames to make accounts for before they sign in,
    and the role to give them (else the configured default role).
    """

    usernames = serializers.ListField(
        child=serializers.CharField(max_length=255, allow_blank=True, trim_whitespace=True),
        min_length=1,
        max_length=200,
    )
    role_id = serializers.UUIDField(required=False, allow_null=True)
    dry_run = serializers.BooleanField(default=False)

    def validate_usernames(self, value: list[str]) -> list[str]:
        if not any(name.strip() for name in value):
            raise serializers.ValidationError("Name at least one username.")
        return value
