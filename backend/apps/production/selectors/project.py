from __future__ import annotations

from typing import Any

from django.db.models import QuerySet

from apps.production.models import Project
from apps.production.selectors.base import ProductionBaseSelector
from apps.production.selectors.delivery_figures import NO_DELIVERIES, delivery_figures


class ProjectSelector(ProductionBaseSelector):
    # Frontend-contract compat: studiohub-react mock dataset project ids
    # (`src/mocks/db/production/projects.ts`) are stable strings (`proj-001` …)
    # while the backend PK is a UUID. List hooks send the store's active
    # project id verbatim (`?project_id=proj-001`), so filters must resolve
    # mock ids to their canonical codes instead of 400ing. Mirrors
    # `OrganizationSelector.FRONTEND_MOCK_ID_TO_CODE`.
    FRONTEND_MOCK_ID_TO_CODE: dict[str, str] = {
        "proj-001": "NK99",
        "proj-002": "AETH2",
        "proj-003": "VEL01",
        "proj-004": "LUM01",
        "proj-101": "NEB01",
        "proj-102": "SOL03",
        "proj-201": "PAN02",
        "proj-301": "DMQ01",
    }

    @classmethod
    def get_queryset(cls, *, request=None, view=None) -> QuerySet[Project]:
        return Project.objects.select_related(
            "supervisor__profile", "cg_supervisor__profile", "coordinator__profile"
        ).all()

    @classmethod
    def resolve_visible(cls, request, value: Any) -> Project | None:
        """
        The project named by UUID, code or mock id, if the caller may use it.

        ``None`` for an unknown, deleted or out-of-reach project alike, so a caller answers the
        same "Unknown project." for each (no existence oracle). Platform admins reach every project.
        """
        project = cls.resolve_by_lookup(value)
        if project is None or not cls.user_has_project_access(request=request, project=project):
            return None
        return project

    @classmethod
    def resolve_by_lookup(cls, lookup: Any) -> Project | None:
        """
        Resolve a project from a list-filter value.

        Accepts UUID pk, ``code`` (case-insensitive), or frontend mock-dataset
        id (``proj-001`` …). Returns ``None`` when unresolvable; callers turn
        that into an empty result (matching mock exact-match semantics), never
        a 400. Soft-deleted projects never resolve.
        """
        if lookup is None:
            return None
        if isinstance(lookup, Project):
            return lookup if not lookup.is_deleted else None
        text = str(lookup).strip()
        if not text:
            return None
        base = cls.get_queryset().filter(is_deleted=False)
        hit: Any = None
        try:
            hit = base.filter(id=text).first()
        except (ValueError, TypeError, Exception):
            hit = None
        if hit is not None:
            return hit
        hit = base.filter(code__iexact=text).first()
        if hit is not None:
            return hit
        code = cls.FRONTEND_MOCK_ID_TO_CODE.get(text.lower())
        if code:
            hit = base.filter(code__iexact=code).first()
            if hit is not None:
                return hit
        return None

    @classmethod
    def summary_counts(cls, project, *, include_deliveries: bool) -> dict[str, int]:
        """
        Aggregate entity counts for a project (summary/statistics contract).

        ``include_deliveries`` is whether the caller may read the project's deliveries
        (``delivery_figures().view_permission``); without it ``deliveries`` is 0, as on the
        dashboard (docs/sync CR-54).
        """
        from apps.production.models import (
            Asset,
            EditorialCut,
            ProjectNote,
            Review,
            Sequence,
            Shot,
            Task,
            Version,
        )

        sequences = Sequence.objects.filter(project=project).count()
        shots_qs = Shot.objects.filter(project=project)
        shots = shots_qs.count()
        tasks_qs = Task.objects.filter(project=project)
        tasks = tasks_qs.count()
        assets = Asset.objects.filter(project=project).count()
        versions = Version.objects.filter(project=project).count()
        reviews = Review.objects.filter(project=project).count()
        deliveries = (delivery_figures() if include_deliveries else NO_DELIVERIES).count(project)
        notes = ProjectNote.objects.filter(project=project).count()
        return {
            "sequences": sequences,
            "shots": shots,
            "tasks": tasks,
            "assets": assets,
            "versions": versions,
            "reviews": reviews,
            "deliveries": deliveries,
            "notes": notes,
            "editorial": EditorialCut.objects.filter(
                project=project
            ).count(),
            "approved_shots": shots_qs.filter(status="Approved").count(),
            "in_progress_shots": shots_qs.filter(status="In Progress").count(),
            "completed_tasks": tasks_qs.filter(status__in=["Approved", "Completed"]).count(),
        }
