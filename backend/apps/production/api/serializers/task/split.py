"""CR-78 (D-54): a task's link to the task it was split from, and its parts, in responses."""

from __future__ import annotations

from typing import Any

from rest_framework import serializers

from apps.production.models import Task
from apps.production.selectors.base import ProductionBaseSelector


class TaskSplitMixin(serializers.Serializer[Any]):
    split_from_id = serializers.UUIDField(read_only=True, allow_null=True)
    split_from_code = serializers.SerializerMethodField()
    parts_count = serializers.SerializerMethodField()

    def get_split_from_code(self, obj) -> str | None:
        return obj.split_from.code if obj.split_from_id else None

    def get_parts_count(self, obj) -> int:
        """The task's live parts the caller can open (annotated on lists, counted otherwise)."""
        annotated = getattr(obj, "parts_count_annotated", None)
        if annotated is not None:
            return annotated
        if obj.pk is None:
            return 0
        parts = Task.objects.filter(split_from_id=obj.pk)
        return ProductionBaseSelector.scope_by_project_membership(
            parts, request=self.context.get("request")
        ).count()


class TaskSplitWriteMixin(TaskSplitMixin):
    # The task this one was split from: a task id, or null to clear it (resolved by the viewset).
    split_from = serializers.UUIDField(write_only=True, required=False, allow_null=True)
