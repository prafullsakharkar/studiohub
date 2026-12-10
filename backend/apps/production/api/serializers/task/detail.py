from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.production.selectors.base import ProductionBaseSelector
from apps.production.validators.work_folder import task_work_path

from .base import TaskSerializer


class WorkPathSerializer(serializers.Serializer[Any]):
    linux = serializers.CharField()
    windows = serializers.CharField()
    mac = serializers.CharField()


class TaskDetailSerializer(TaskSerializer):
    # CR-82 (D-58): the folder its artist works in, from the project's work folder; only on ``GET tasks/{id}/`` (the
    # bulk routes answer with this serializer too, and stay cheap). ``null`` when the project has none, its root is
    # gone, a token has no value, or the caller is a vendor or client member (they work on their own storage).
    work_path = serializers.SerializerMethodField()

    class Meta(TaskSerializer.Meta):
        fields = (*TaskSerializer.Meta.fields, "work_path")

    @extend_schema_field(WorkPathSerializer(allow_null=True))
    def get_work_path(self, task: Any) -> dict[str, str] | None:
        request = self.context.get("request")
        if request is not None and ProductionBaseSelector.is_external_on(request, task.project_id):
            return None
        return task_work_path(task)

    def get_fields(self) -> dict[str, serializers.Field[Any, Any, Any, Any]]:
        fields = super().get_fields()
        view = self.context.get("view")
        if view is not None and getattr(view, "action", None) != "retrieve":
            fields.pop("work_path", None)
        return fields
