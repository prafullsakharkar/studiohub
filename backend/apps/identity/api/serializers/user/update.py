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
    # CR-109: a directory login takes its name from the directory again at the next sign-in or sync.
    name_from_directory = serializers.BooleanField(required=False, write_only=True)

    class Meta(UserBaseSerializer.Meta):
        fields = (*UserBaseSerializer.Meta.fields, "name_from_directory")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs.get("name_from_directory"):
            from apps.identity.selectors.external_identity import ExternalIdentitySelector

            if "first_name" in attrs or "last_name" in attrs:
                raise serializers.ValidationError(
                    {"name_from_directory": ["Either set a name or use the directory's, not both."]}
                )
            if not ExternalIdentitySelector.is_directory_user(self.instance):
                raise serializers.ValidationError(
                    {
                        "name_from_directory": [
                            "Only a directory login takes its name from the directory."
                        ]
                    }
                )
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
