"""Rendering API serializers (docs/sync CR-111). Jobs are read only; the connection's password is write-only."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from rest_framework import serializers

from apps.rendering.models import MusterConfiguration, RenderJob


class RenderJobSerializer(serializers.ModelSerializer):  # pyright: ignore[reportMissingTypeArgument]
    project_id = serializers.UUIDField(read_only=True, allow_null=True)
    project_code = serializers.CharField(source="project.code", read_only=True, default=None)
    task_id = serializers.UUIDField(read_only=True, allow_null=True)
    task_code = serializers.CharField(source="task.code", read_only=True, default=None)
    shot_id = serializers.UUIDField(source="task.shot_id", read_only=True, default=None)
    shot_code = serializers.CharField(source="task.shot.code", read_only=True, default=None)
    asset_id = serializers.UUIDField(source="task.asset_id", read_only=True, default=None)
    asset_code = serializers.CharField(source="task.asset.code", read_only=True, default=None)
    owner_id = serializers.UUIDField(read_only=True, allow_null=True)
    owner_display_name = serializers.SerializerMethodField()

    class Meta:
        model = RenderJob
        fields = (
            "id",
            "farm",
            "external_id",
            "name",
            "owner_name",
            "owner_id",
            "owner_display_name",
            "template",
            "status",
            "farm_status",
            "progress",
            "first_frame",
            "last_frame",
            "scene_file",
            "output_folder",
            "farm_project",
            "farm_department",
            "farm_sequence",
            "farm_shot",
            "project_id",
            "project_code",
            "task_id",
            "task_code",
            "shot_id",
            "shot_code",
            "asset_id",
            "asset_code",
            "link_rule",
            "submitted_at",
            "started_at",
            "finished_at",
            "last_seen_at",
            "removed_at",
        )
        read_only_fields = fields

    def get_owner_display_name(self, job: RenderJob) -> str | None:
        owner = job.owner
        return getattr(owner, "display_name", None) if owner is not None else None


class MusterConfigurationSerializer(serializers.ModelSerializer):  # pyright: ignore[reportMissingTypeArgument]
    # Write-only: a value sets it, "" clears it, absent keeps it. Reads say only whether one is saved.
    password = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=512, trim_whitespace=False
    )
    has_password = serializers.SerializerMethodField()
    encryption_key_set = serializers.SerializerMethodField()
    # The farm's project codes to follow; checked and upper-cased by MusterConfigurationService.
    projects = serializers.ListField(
        child=serializers.CharField(max_length=50, allow_blank=True), required=False, max_length=200
    )

    class Meta:
        model = MusterConfiguration
        fields = (
            "enabled",
            "base_url",
            "ca_certificate",
            "username",
            "password",
            "has_password",
            "encryption_key_set",
            "timeout_seconds",
            "projects",
            "last_tested_at",
            "last_synced_at",
            "last_sync_error",
            "updated_at",
        )
        read_only_fields = ("last_tested_at", "last_synced_at", "last_sync_error", "updated_at")
        extra_kwargs: dict[str, Any] = {
            "base_url": {"required": False, "allow_blank": True},
            "ca_certificate": {"required": False, "allow_blank": True},
            "username": {"required": False, "allow_blank": True},
        }

    def get_has_password(self, config: MusterConfiguration) -> bool:
        return bool(config.password)

    def get_encryption_key_set(self, config: MusterConfiguration) -> bool:
        return bool(getattr(settings, "RENDER_FARM_ENCRYPTION_KEYS", ()))
