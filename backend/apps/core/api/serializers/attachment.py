"""
Attachment API serializers.
"""

import mimetypes
import uuid
from typing import Any, cast

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.core.models.attachment import Attachment
from apps.core.services import attachment_links, attachment_records
from apps.core.validators.attachment import AttachmentValidator


class AttachmentSerializer(serializers.ModelSerializer[Attachment]):
    """
    Base serializer for Attachment.
    """

    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Attachment
        fields = (
            "id",
            "uuid",
            "created_at",
            "updated_at",
            "file",
            "name",
            "description",
            "file_type",
            "mime_type",
            "file_size",
            "storage_key",
            "is_public",
            "expires_at",
            "entity_type",
            "entity_id",
            "created_by",
            "created_by_name",
            "updated_by",
            "deleted_by",
        )
        read_only_fields = (
            "id",
            "uuid",
            "created_at",
            "updated_at",
            "file_size",
            "storage_key",
            "created_by",
            "updated_by",
            "deleted_by",
        )

    def get_created_by_name(self, obj) -> str:
        """Who uploaded the file; each person is looked up once per response."""
        if obj.created_by_id is None:
            return ""
        # on the outermost serializer, which lives for one response
        root = cast(Any, self.root)
        names = root.__dict__.setdefault("_uploader_names", {})
        if obj.created_by_id not in names:
            names[obj.created_by_id] = attachment_records.person_name(obj.created_by)
        return names[obj.created_by_id]

    def validate(self, attrs):
        """``entity_type`` and ``entity_id`` go together and name a record the caller may open."""
        attrs = super().validate(attrs)
        if not {"entity_type", "entity_id"} & set(attrs):
            return attrs

        kind = attrs.get("entity_type", getattr(self.instance, "entity_type", ""))
        record_id = attrs.get("entity_id", getattr(self.instance, "entity_id", None))
        if not kind and record_id is None:
            return attrs
        if not kind:
            raise serializers.ValidationError({"entity_type": ["Say what kind of record this is."]})
        if kind not in attachment_records.entity_types():
            raise serializers.ValidationError({"entity_type": [f'"{kind}" cannot have files.']})

        user = getattr(self.context.get("request"), "user", None)
        if record_id is None or not attachment_records.may_open(user, kind, record_id):
            # the same answer for a record that does not exist and one the caller may not open
            raise serializers.ValidationError({"entity_id": [f"Unknown {kind.lower()}."]})
        return attrs

    def to_representation(self, instance):
        """
        Never expose the stored path: ``file`` becomes a short-lived download link for the caller.

        Without an authenticated caller in the context there is no link, and ``file`` is dropped.
        """
        data = super().to_representation(instance)

        request = self.context.get("request")
        user = getattr(request, "user", None)
        has_file = bool(instance.file)

        link = None
        if has_file and getattr(user, "is_authenticated", False):
            link = attachment_links.download_path(instance, user)

        data["file"] = link
        data["download_url"] = link
        return data


class AttachmentListSerializer(AttachmentSerializer):
    """
    Serializer for Attachment list.
    """

    class Meta(AttachmentSerializer.Meta):
        pass


class AttachmentDetailSerializer(AttachmentSerializer):
    """
    Serializer for Attachment detail.
    """

    class Meta(AttachmentSerializer.Meta):
        pass


class AttachmentCreateSerializer(AttachmentSerializer):
    """
    Serializer for Attachment creation.
    """

    file = serializers.FileField(
        required=False,
        allow_null=True,
    )

    def validate_file(self, value):
        if value is None:
            return value
        request = self.context.get("request")
        user = getattr(request, "user", None)

        try:
            AttachmentValidator.validate_upload(value)
            AttachmentValidator.validate_quota(
                user if getattr(user, "is_authenticated", False) else None, value.size
            )
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error
        return value

    class Meta(AttachmentSerializer.Meta):
        fields = tuple(
            f
            for f in AttachmentSerializer.Meta.fields
            if f
            not in (
                "id",
                "uuid",
                "created_at",
                "updated_at",
                "file_size",
                "storage_key",
                "created_by",
                "created_by_name",
                "updated_by",
                "deleted_by",
            )
        )

    def create(self, validated_data):
        """
        Generate a storage key when one is not provided.

        ``storage_key`` is a required, unique DB column but is excluded from
        the write serializer, so it must be defaulted here.
        """
        validated_data.setdefault(
            "storage_key",
            str(uuid.uuid4()),
        )

        # Size and type come from the uploaded file, never from the client.
        upload = validated_data.get("file")
        if upload:
            validated_data["file_size"] = int(upload.size)
            validated_data["mime_type"] = (
                mimetypes.guess_type(upload.name)[0] or "application/octet-stream"
            )

        return super().create(validated_data)


class AttachmentUpdateSerializer(AttachmentSerializer):
    """
    Serializer for Attachment update.
    """

    class Meta(AttachmentSerializer.Meta):
        fields = (
            "name",
            "description",
            "file_type",
            "is_public",
            "expires_at",
            "entity_type",
            "entity_id",
        )
