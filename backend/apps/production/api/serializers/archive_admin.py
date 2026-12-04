"""Archived items page (CR-68): the row shape and the restore / permanent delete bodies."""

from __future__ import annotations

from rest_framework import serializers

from apps.production.selectors.archive_admin import ARCHIVE_TYPES


class ArchivedRootSerializer(serializers.Serializer):  # pyright: ignore[reportMissingTypeArgument]
    type = serializers.CharField()
    id = serializers.UUIDField()
    code = serializers.CharField()


class ArchivedRowSerializer(serializers.Serializer):  # pyright: ignore[reportMissingTypeArgument]
    type = serializers.CharField()
    id = serializers.UUIDField()
    code = serializers.CharField()
    name = serializers.CharField()
    project_id = serializers.UUIDField(allow_null=True)
    project_code = serializers.CharField()
    project_name = serializers.CharField()
    deleted_at = serializers.DateTimeField(allow_null=True)
    deleted_by_name = serializers.CharField()
    archived_with = ArchivedRootSerializer(allow_null=True)


class ArchiveListQuerySerializer(serializers.Serializer):  # pyright: ignore[reportMissingTypeArgument]
    type = serializers.ChoiceField(choices=sorted(ARCHIVE_TYPES), required=False)
    project_id = serializers.UUIDField(required=False)
    search = serializers.CharField(required=False, allow_blank=True)
    archived_with = serializers.ChoiceField(choices=("self", "any"), required=False, default="self")


class ArchiveTargetSerializer(serializers.Serializer):  # pyright: ignore[reportMissingTypeArgument]
    type = serializers.ChoiceField(choices=sorted(ARCHIVE_TYPES))
    id = serializers.UUIDField()


class ArchivePurgeSerializer(ArchiveTargetSerializer):
    dry_run = serializers.BooleanField(required=False, default=False)


class ArchivePurgeResultSerializer(serializers.Serializer):  # pyright: ignore[reportMissingTypeArgument]
    dry_run = serializers.BooleanField()
    total = serializers.IntegerField()
    counts = serializers.DictField(child=serializers.IntegerField())
