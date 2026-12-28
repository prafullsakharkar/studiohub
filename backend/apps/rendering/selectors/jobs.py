"""
Which render jobs a caller sees (docs/sync CR-111, Q-111-5).

* Everyone signed in: their own jobs (``owner``) and the jobs of tasks assigned to them (My Work, their task).
* ``render.view`` (the Farm page): the jobs of every task they can open, and the jobs tied to a project but to no
  task in the projects they reach as a whole; never through a vendor or client membership.
* ``render.farm.manage``: every job, those tied to no project too.

Nobody sees the jobs of a deleted project (CR-73, CR-74). A job gone from the farm stays visible, with
``removed_at``.
"""

from __future__ import annotations

from typing import Any

from django.db.models import Q, QuerySet

from apps.core.selectors.base import BaseSelector
from apps.production.models import Task
from apps.production.permissions.checks import has_permission_code
from apps.production.selectors.base import ProductionBaseSelector
from apps.rendering.constants.permissions import RenderPermissions
from apps.rendering.models import RenderJob


class RenderJobSelector(BaseSelector):
    model = RenderJob

    @classmethod
    def get_queryset(cls, *, request=None, view=None) -> QuerySet[Any, Any]:
        queryset = cls.model.objects.select_related(
            "project", "task", "task__shot", "task__asset", "owner"
        )
        if request is None:
            return queryset
        return cls.visible(queryset, request=request)

    @classmethod
    def visible(cls, queryset: QuerySet[Any, Any], *, request) -> QuerySet[Any, Any]:
        user = getattr(request, "user", None)
        if user is None or not getattr(user, "is_authenticated", False):
            return queryset.none()
        queryset = ProductionBaseSelector.without_deleted_projects(queryset)
        if has_permission_code(request, RenderPermissions.FARM_MANAGE):
            return queryset
        allowed = Q(owner=user) | Q(task__assignee=user, task__is_deleted=False)
        if has_permission_code(request, RenderPermissions.VIEW):
            tasks = ProductionBaseSelector.scope_by_project_membership(
                Task.objects.filter(is_deleted=False), request=request
            )
            whole = ProductionBaseSelector.visible_project_ids(request)
            project_jobs = Q(task__isnull=True, project__isnull=False)
            if whole is not None:
                project_jobs &= Q(project_id__in=whole)
            farm = Q(task__in=tasks.values("id")) | project_jobs
            external = {grant.project_id for grant in ProductionBaseSelector.external_grants(user)}
            if external:
                farm &= ~Q(project_id__in=external)
            allowed |= farm
        return queryset.filter(allowed)
