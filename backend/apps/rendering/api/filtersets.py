"""
Filters of ``GET rendering/jobs/`` (docs/sync CR-111). An id that is not one is a 400 (django-filter); a word nobody
has answers an empty list.
"""

from __future__ import annotations

import django_filters

from apps.core.filters import BaseFilterSet
from apps.rendering.constants.status import RenderJobStatus
from apps.rendering.models import RenderJob


class RenderJobFilterSet(BaseFilterSet):
    project = django_filters.UUIDFilter(field_name="project_id")
    task = django_filters.UUIDFilter(field_name="task_id")
    shot = django_filters.UUIDFilter(field_name="task__shot_id")
    asset = django_filters.UUIDFilter(field_name="task__asset_id")
    status = django_filters.MultipleChoiceFilter(choices=RenderJobStatus.choices)
    #: ``me``: the caller's own jobs
    owner = django_filters.CharFilter(method="filter_owner")
    #: ``true``: tied to a task; ``false``: to none
    linked = django_filters.BooleanFilter(field_name="task", lookup_expr="isnull", exclude=True)
    #: ``true``: gone from the farm; ``false``: still on it
    removed = django_filters.BooleanFilter(
        field_name="removed_at", lookup_expr="isnull", exclude=True
    )

    class Meta:
        model = RenderJob
        fields = ("project", "task", "shot", "asset", "status", "owner", "linked", "removed")

    def filter_owner(self, queryset, name, value):
        if (value or "").strip().lower() != "me":
            return queryset.none()
        return queryset.filter(owner=getattr(self.request, "user", None))
