
from typing import Literal

from rest_framework import serializers

from apps.identity.models import User

from ..base import IdentitySerializer


class ProfileNameField(serializers.CharField):
    """A login's ``first_name`` or ``last_name``, kept on its profile (CR-108); "" without a profile."""

    def get_attribute(self, instance):
        profile = getattr(instance, "profile", None) if instance is not None else None
        if profile is None:
            return ""
        return getattr(profile, self.field_name or "", "") or ""


class UserBaseSerializer(
    IdentitySerializer,
):
    # ADR-0039: "ldap" for an account made from the directory (its password lives there).
    auth_source = serializers.SerializerMethodField()

    # CR-108: read everywhere; only ``UserUpdateSerializer`` writes them.
    first_name = ProfileNameField(read_only=True)
    last_name = ProfileNameField(read_only=True)
    # CR-109: the name was set in StudioHub, so the directory no longer replaces it.
    name_set_here = serializers.SerializerMethodField()

    class Meta(
        IdentitySerializer.Meta,
    ):
        model = User

        fields = (
            "id",
            "uuid",
            "email",
            "is_active",
            "is_staff",
            "is_email_verified",
            "last_seen",
            "display_name",
            "full_name",
            "first_name",
            "last_name",
            "name_set_here",
            "mfa_required",
            "auth_source",
            "is_deleted",
            "created_at",
            "updated_at",
        )

        read_only_fields = (
            "id",
            "is_deleted",
            "uuid",
            "is_email_verified",
            "last_seen",
            "display_name",
            "full_name",
            "mfa_required",
            "created_at",
            "updated_at",
        )

    def get_auth_source(self, obj) -> Literal["local", "ldap"]:
        flagged = getattr(obj, "is_directory_account", None)
        if flagged is None:
            from apps.identity.selectors.external_identity import ExternalIdentitySelector

            flagged = ExternalIdentitySelector.is_directory_user(obj)
        return "ldap" if flagged else "local"

    def get_name_set_here(self, obj) -> bool:
        profile = getattr(obj, "profile", None)
        return bool(profile is not None and profile.name_set_here)


# Backwards-compatible alias (the public API exposes this name).
UserSerializer = UserBaseSerializer
