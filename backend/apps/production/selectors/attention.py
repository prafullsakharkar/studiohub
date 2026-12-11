"""
Work that needs attention (CR-89, D-65): ``GET projects/{id}/attention/``.

Three lists of a project's work at risk, each only what the caller may open (the single routes' narrowing, so a
lead narrowed to a department sees that department's): versions waiting for review too long, tasks sent back too
often, and overdue tasks; beside them, the project's next open milestone. Read-only.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from django.db.models import (
    CharField,
    Count,
    DateTimeField,
    F,
    Max,
    OuterRef,
    QuerySet,
    Subquery,
    Value,
)
from django.db.models.functions import Coalesce, NullIf
from django.utils import timezone

from apps.production.constants.task import TaskStatus
from apps.production.models import StatusHistory, Task, Version
from apps.production.selectors.base import ProductionBaseSelector
from apps.production.selectors.schedule_milestones import project_milestones

#: the most rows each list returns; ``total`` counts them all
LIMIT = 50
WAITING_DAYS = 3
RETAKES = 3
#: a task in these statuses is in its assignee's hands
WORKING = (TaskStatus.NOT_STARTED, TaskStatus.IN_PROGRESS, TaskStatus.RETAKE)


def _name(prefix: str):
    """A person's name, as the rest of the API gives it: the profile's display name, else the e-mail."""
    return Coalesce(
        NullIf(F(f"{prefix}__profile__display_name"), Value("")),
        F(f"{prefix}__email"),
        output_field=CharField(),
    )


def _id(value: Any) -> str | None:
    return str(value) if value else None


class AttentionSelector:
    @staticmethod
    def with_waiting_since(versions: QuerySet[Version]) -> QuerySet[Version]:
        """
        ``waiting_since``: when each version last reached Pending Review, from the status history, or its
        ``created_at`` when it was made in Pending Review (a submit writes no version history row).
        """
        entered = (
            StatusHistory.objects.filter(
                entity_type="Version", entity_id=OuterRef("pk"), to_status=TaskStatus.PENDING_REVIEW
            )
            .order_by("-changed_at")
            .values("changed_at")[:1]
        )
        return versions.annotate(
            waiting_since=Coalesce(Subquery(entered), F("created_at"), output_field=DateTimeField())
        )

    @classmethod
    def build(
        cls,
        *,
        request: Any,
        project: Any,
        waiting_days: int = WAITING_DAYS,
        retakes: int = RETAKES,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        now = now or timezone.now()
        today = timezone.localdate(now)
        tasks = ProductionBaseSelector.scope_by_project_membership(
            Task.objects.filter(project=project, is_deleted=False), request=request
        ).exclude(status=TaskStatus.ARCHIVED)
        return {
            "waiting_days": waiting_days,
            "retakes_at_least": retakes,
            "waiting": cls._waiting(
                request, project, tasks, now - timedelta(days=waiting_days), now
            ),
            "retakes": cls._retakes(project, tasks, retakes),
            "overdue": cls._overdue(tasks, today),
            "next_milestone": cls._next_milestone(project, today),
        }

    @classmethod
    def _waiting(cls, request, project, tasks, before: datetime, now: datetime) -> dict[str, Any]:
        versions = cls.with_waiting_since(
            ProductionBaseSelector.scope_by_project_membership(
                Version.objects.filter(
                    project=project,
                    is_deleted=False,
                    status=TaskStatus.PENDING_REVIEW,
                    task__in=tasks.values("pk"),
                ),
                request=request,
            )
        ).filter(waiting_since__lte=before)
        rows = (
            versions.annotate(
                task_code=F("task__code"),
                reviewer_name=_name("task__reviewer"),
                artist_name=_name("artist"),
            )
            .order_by("waiting_since", "code")
            .values(
                "pk",
                "code",
                "task_id",
                "task_code",
                "task__reviewer_id",
                "reviewer_name",
                "artist_id",
                "artist_name",
                "waiting_since",
            )
        )
        return {
            "total": versions.count(),
            "results": [
                {
                    "id": str(row["pk"]),
                    "code": row["code"],
                    "task_id": _id(row["task_id"]),
                    "task_code": row["task_code"] or "",
                    "reviewer_id": _id(row["task__reviewer_id"]),
                    "reviewer_name": row["reviewer_name"] or "",
                    "artist_id": _id(row["artist_id"]),
                    "artist_name": row["artist_name"] or "",
                    "waiting_since": row["waiting_since"],
                    "days": (now - row["waiting_since"]).days,
                }
                for row in rows[:LIMIT]
            ],
        }

    @staticmethod
    def _retakes(project, tasks, at_least: int) -> dict[str, Any]:
        # A move from Archived is a restore putting the status back, not a new retake (as CR-69 counts).
        counted = (
            StatusHistory.objects.filter(
                project=project, entity_type="Task", to_status=TaskStatus.RETAKE
            )
            .exclude(from_status=TaskStatus.ARCHIVED)
            .order_by()
            .values("entity_id")
            .annotate(count=Count("id"), last=Max("changed_at"))
            .filter(count__gte=at_least)
        )
        by_task = {str(row["entity_id"]): row for row in counted}
        rows = list(
            tasks.filter(pk__in=list(by_task))
            .exclude(status=TaskStatus.APPROVED)
            .annotate(
                link_code=Coalesce("shot__code", "asset__code", "sequence__code"),
                assignee_name=_name("assignee"),
            )
            .values("pk", "code", "status", "link_code", "assignee_id", "assignee_name")
        )
        rows.sort(
            key=lambda row: (
                -by_task[str(row["pk"])]["count"],
                -by_task[str(row["pk"])]["last"].timestamp(),
                row["code"],
            )
        )
        return {
            "total": len(rows),
            "results": [
                {
                    "id": str(row["pk"]),
                    "code": row["code"],
                    "status": row["status"],
                    "link_code": row["link_code"] or "",
                    "assignee_id": _id(row["assignee_id"]),
                    "assignee_name": row["assignee_name"] or "",
                    "count": by_task[str(row["pk"])]["count"],
                    "last_retake": by_task[str(row["pk"])]["last"],
                }
                for row in rows[:LIMIT]
            ],
        }

    @staticmethod
    def _overdue(tasks, today: date) -> dict[str, Any]:
        late = tasks.filter(due_date__lt=today, status__in=WORKING)
        rows = (
            late.annotate(
                link_code=Coalesce("shot__code", "asset__code", "sequence__code"),
                assignee_name=_name("assignee"),
            )
            .order_by("due_date", "code")
            .values("pk", "code", "status", "link_code", "assignee_id", "assignee_name", "due_date")
        )
        return {
            "total": late.count(),
            "results": [
                {
                    "id": str(row["pk"]),
                    "code": row["code"],
                    "status": row["status"],
                    "link_code": row["link_code"] or "",
                    "assignee_id": _id(row["assignee_id"]),
                    "assignee_name": row["assignee_name"] or "",
                    "due_date": row["due_date"].isoformat(),
                    "days_late": (today - row["due_date"]).days,
                }
                for row in rows[:LIMIT]
            ],
        }

    @staticmethod
    def _next_milestone(project, today: date) -> dict[str, Any] | None:
        upcoming = [
            row
            for row in project_milestones(project)
            if row.get("status") != "Completed"
            and row.get("date")
            and row["date"] >= today.isoformat()
        ]
        if not upcoming:
            return None
        first = min(upcoming, key=lambda row: (row["date"], row["name"]))
        return {"id": first["id"], "name": first["name"], "due_date": first["date"]}
