from rest_framework import serializers

from apps.identity.services.user import (
    UserService,
)

from .base import ProfileNameField, UserBaseSerializer


class UserUpdateSerializer(
    UserBaseSerializer,
):
    # CR-108: an administrator corrects a login's name; written to its profile by ``UserService.update``.
    first_name = ProfileNameField(required=False, allow_blank=True, max_length=100)
    last_name = ProfileNameField(required=False, allow_blank=True, max_length=100)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if "first_name" in attrs or "last_name" in attrs:
            profile = getattr(self.instance, "profile", None)
            first = attrs.get("first_name", getattr(profile, "first_name", "") or "")
            last = attrs.get("last_name", getattr(profile, "last_name", "") or "")
            if not first and not last:  # both trimmed
                # A person needs a name (the linked person's name is built from these).
                raise serializers.ValidationError(
                    {"first_name": ["Give a first name or a last name."]}
                )
        return attrs

    def update(
        self,
        instance,
        validated_data,
    ):
        return UserService.update(
            instance,
            **validated_data,
        )
