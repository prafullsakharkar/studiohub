from typing import Any

from rest_framework import serializers


class UserChangePasswordSerializer(
    serializers.Serializer[Any],
):
    old_password = serializers.CharField(
        write_only=True,
        required=True,
    )

    new_password = serializers.CharField(
        write_only=True,
        required=True,
    )

    confirm_password = serializers.CharField(
        write_only=True,
        required=True,
    )

    def validate(
        self,
        attrs,
    ):
        if attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError(
                {
                    "confirm_password": "Passwords do not match.",
                }
            )

        return attrs


class UserSetPasswordSerializer(
    serializers.Serializer[Any],
):
    """An administrator sets a local account's password (CR-106); the policy runs in ``PasswordService``."""

    new_password = serializers.CharField(
        write_only=True,
        required=True,
        trim_whitespace=False,
    )

    confirm_password = serializers.CharField(
        write_only=True,
        required=True,
        trim_whitespace=False,
    )

    #: The person chooses their own password at the next sign-in (Q-106-1 = A: on unless unticked).
    must_change = serializers.BooleanField(
        required=False,
        default=True,
    )

    def validate(
        self,
        attrs,
    ):
        if attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError(
                {
                    "confirm_password": "Passwords do not match.",
                }
            )

        return attrs
