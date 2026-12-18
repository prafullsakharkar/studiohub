"""
Figures added up for a question (CR-104, D-74): ``GET analytics/query/``.

One measure, grouped one way, over the rows the caller could open one by one: the lists' own narrowing
(``scope_by_project_membership``), and only their own hours without ``timelog.view_all``. Status history has no
narrowing of its own, so retakes and completed tasks are counted through the caller's tasks. Projects on which the
caller is a vendor or client member are left out. Read-only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from django.contrib.auth import get_user_model
from django.db.models import (
    CharField,
    Count,
    F,
    Min,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce, Lower, NullIf, TruncWeek
from django.utils import timezone

from apps.production.constants.task import TaskStatus
from apps.production.models import Project, Sequence, StatusHistory, Task, Timelog, Version
from apps.production.selectors.base import ProductionBaseSelector
from apps.production.selectors.dashboard import ProjectDashboardSelector
from apps.production.selectors.rollups import TaskHoursSelector, hours_text

MEASURES = ("hours", "retakes", "completed_tasks", "submitted_versions")
GROUPS = ("none", "department", "person", "sequence", "project", "week")
#: the most groups an answer lists; the rest still count in ``total``
MOST_GROUPS = 100
#: weeks given when a question by week names no start, as the dashboard's velocity, and the most it may ask for
WEEKS = 12
MOST_WEEKS = 53

ZERO = Decimal("0.00")
#: a person's name on ``User`` itself: the profile's display name, else the e-mail (as ``attention._name``)
PERSON_NAME = Coalesce(
    NullIf(F("profile__display_name"), Value("")), F("email"), output_field=CharField()
)


@dataclass(frozen=True)
class AnalyticsQuery:
    """A checked question: ids are known to be in the caller's reach, dates are in order."""

    measure: str
    group_by: str = "none"
    project: Project | None = None
    department: str = ""
    person_id: Any = None
    sequence: Sequence | None = None
    start_date: date | None = None
    end_date: date | None = None


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _day_start(day: date) -> datetime:
    return timezone.make_aware(datetime.combine(day, time.min))


class AnalyticsQuerySelector:
    # -- the caller's reach -----------------------------------------------------------------------------------

    @classmethod
    def scoped(cls, model: Any, request: Any) -> QuerySet[Any]:
        """Live rows of ``model`` the caller may open, without the projects they reach as a vendor or client."""
        reach = ProductionBaseSelector.scope_by_project_membership(
            model.objects.all(), request=request
        )
        # By id: whatever the narrowing joins, a row is added up once.
        rows = model.objects.filter(pk__in=reach.order_by().values("pk"))
        user = request.user
        if ProductionBaseSelector.is_platform_admin(user):
            return rows
        outside = {grant.project_id for grant in ProductionBaseSelector.external_grants(user)}
        return rows.exclude(**{"pk__in" if model is Project else "project_id__in": outside})

    @classmethod
    def knows_department(cls, request: Any, name: str) -> bool:
        """Whether ``name`` is a department of the studio, or one written on a task in the caller's reach."""
        from apps.masterdata.models import Department

        return (
            Department.objects.filter(name__iexact=name).exists()
            or cls.scoped(Task, request).filter(department__iexact=name).exists()
        )

    # -- the answer -------------------------------------------------------------------------------------------

    @classmethod
    def build(
        cls, query: AnalyticsQuery, *, request: Any, own_only: bool = False
    ) -> dict[str, Any]:
        """``own_only``: the caller's own hours, for who has no ``timelog.view_all``."""
        rows, group, values, since = getattr(cls, f"_{query.measure}")(query, request, own_only)
        totals = rows.aggregate(**values)
        answer: dict[str, Any] = {
            "measure": query.measure,
            "group_by": query.group_by,
            "unit": "hours" if query.measure == "hours" else "count",
            "own_only": own_only,
            "filters": {
                "project": str(query.project.pk) if query.project else None,
                "department": query.department or None,
                "person": str(query.person_id) if query.person_id else None,
                "sequence": str(query.sequence.pk) if query.sequence else None,
                "start_date": query.start_date,
                "end_date": query.end_date,
            },
            "time_zone": timezone.get_current_timezone_name(),
            "as_of": timezone.now(),
            "since": since,
            "total": cls._shown(query, totals["value"]),
            "groups": [],
            "more": 0,
        }
        if query.measure == "hours":
            answer["pending"] = hours_text(totals["pending"])
        if query.group_by != "none":
            found = list(rows.annotate(_group=group).order_by().values("_group").annotate(**values))
            groups = (
                cls._weeks(query, found) if query.group_by == "week" else cls._ranked(query, found)
            )
            answer["groups"], answer["more"] = (
                groups[:MOST_GROUPS],
                max(0, len(groups) - MOST_GROUPS),
            )
        return answer

    @staticmethod
    def _shown(query: AnalyticsQuery, value: Any) -> Any:
        """Hours as text with two decimals, as everywhere in the API; a count as a number."""
        return hours_text(value) if query.measure == "hours" else value or 0

    @classmethod
    def _group(
        cls, query: AnalyticsQuery, key: Any, label: str, row: dict[str, Any]
    ) -> dict[str, Any]:
        group = {"id": key, "label": label, "value": cls._shown(query, row.get("value"))}
        if query.measure == "hours":
            group["pending"] = hours_text(row.get("pending"))
        return group

    @classmethod
    def _weeks(cls, query: AnalyticsQuery, found: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Every week of the period in order, the empty ones too: a gap would read as a week left out."""
        assert query.start_date and query.end_date  # set by the serializer for this grouping
        by_week = {}
        for row in found:
            week = row["_group"]
            by_week[timezone.localtime(week).date() if isinstance(week, datetime) else week] = row
        first, last = monday(query.start_date), monday(query.end_date)
        weeks = [first + timedelta(weeks=n) for n in range((last - first).days // 7 + 1)]
        return [
            cls._group(query, week.isoformat(), week.isoformat(), by_week.get(week, {}))
            for week in weeks
        ]

    @classmethod
    def _ranked(cls, query: AnalyticsQuery, found: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Highest first, then by name. Rows without a value for the grouping are one group with ``id`` null."""
        if query.group_by == "department":
            merged = cls._merge_spellings(found)
            groups = [cls._group(query, name or None, name, row) for name, row in merged]
        else:
            names = cls._names(query, [row["_group"] for row in found if row["_group"]])
            groups = [
                cls._group(
                    query,
                    str(row["_group"]) if row["_group"] else None,
                    names.get(row["_group"], ""),
                    row,
                )
                for row in found
            ]
        # The value decides; hours waiting for approval only break a tie.
        return sorted(
            groups,
            key=lambda g: (
                -Decimal(g["value"]),
                -Decimal(g.get("pending", 0)),
                g["label"].casefold(),
                g["id"] or "",
            ),
        )

    @staticmethod
    def _merge_spellings(found: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
        """A task's department is text: "Comp" and "comp" are one, as the filters take them."""
        merged: dict[str, dict[str, Any]] = {}
        spellings: dict[str, list[tuple[Any, str]]] = {}
        for row in found:
            name = (row["_group"] or "").strip()
            figures = {field: row[field] or 0 for field in ("value", "pending") if field in row}
            spellings.setdefault(name.casefold(), []).append((-figures["value"], name))
            total = merged.setdefault(name.casefold(), dict.fromkeys(figures, 0))
            for field, value in figures.items():
                total[field] += value
        # The larger figure's spelling; in a tie the one with the capital, which sorts first.
        return [(min(spellings[key])[1], total) for key, total in merged.items()]

    @classmethod
    def _names(cls, query: AnalyticsQuery, ids: list[Any]) -> dict[Any, str]:
        if query.group_by == "person":
            people = get_user_model()._base_manager.filter(pk__in=ids).order_by()
            return {pk: name or "" for pk, name in people.values_list("pk", PERSON_NAME)}
        if query.group_by == "project":
            return dict(
                Project._base_manager.filter(pk__in=ids).order_by().values_list("pk", "code")
            )
        rows = (
            Sequence._base_manager.filter(pk__in=ids)
            .order_by()
            .values_list("pk", "code", "project__code")
        )
        # SQ010 exists in many projects: without a project in the question the project's code goes before it.
        return {pk: code if query.project else f"{project} {code}" for pk, code, project in rows}

    # -- the measures: rows, what they are grouped by, what is added up, where the record starts ---------------

    @classmethod
    def _hours(cls, query: AnalyticsQuery, request: Any, own_only: bool):
        """Approved hours, as a task's "Hours logged"; submitted ones beside them as ``pending`` (Q-104-1)."""
        rows = cls.scoped(Timelog, request).filter(
            status__in=(TaskHoursSelector.LOGGED, TaskHoursSelector.PENDING)
        )
        if own_only:
            rows = rows.filter(person=request.user)
        if query.person_id:
            rows = rows.filter(person_id=query.person_id)
        rows = cls._about(rows, query, "task__")
        if query.start_date:
            rows = rows.filter(date__gte=query.start_date)
        if query.end_date:
            rows = rows.filter(date__lte=query.end_date)
        group = {
            "department": F("task__department"),
            "person": F("person_id"),
            "sequence": Coalesce("task__shot__sequence_id", "task__sequence_id"),
            "project": F("project_id"),
            "week": TruncWeek("date"),
        }.get(query.group_by)
        values = {
            "value": Coalesce(
                Sum("duration_hours", filter=Q(status=TaskHoursSelector.LOGGED)), ZERO
            ),
            "pending": Coalesce(
                Sum("duration_hours", filter=Q(status=TaskHoursSelector.PENDING)), ZERO
            ),
        }
        return rows, group, values, None

    @classmethod
    def _retakes(cls, query: AnalyticsQuery, request: Any, own_only: bool):
        """Moves of a task into Retake; a restore putting the status back is not one (as CR-89 counts)."""
        history, group, since = cls._history(query, request)
        rows = history.filter(to_status=TaskStatus.RETAKE).exclude(from_status=TaskStatus.ARCHIVED)
        return rows, group, {"value": Count("id")}, since

    @classmethod
    def _completed_tasks(cls, query: AnalyticsQuery, request: Any, own_only: bool):
        """
        Tasks moved to a finished status, as the dashboard's velocity counts them (CR-69): a task once in each
        week, and once in the total, so weeks add up to more when a task was reopened and finished again.
        """
        done = ProjectDashboardSelector.DONE_TASK_STATUSES
        history, group, since = cls._history(query, request)
        rows = (
            history.annotate(_to=Lower("to_status"), _from=Lower("from_status"))
            .filter(_to__in=done)
            .exclude(_from__in=(*done, "archived"))
        )
        return rows, group, {"value": Count("entity_id", distinct=True)}, since

    @classmethod
    def _submitted_versions(cls, query: AnalyticsQuery, request: Any, own_only: bool):
        rows = cls.scoped(Version, request)
        if query.person_id:
            rows = rows.filter(artist_id=query.person_id)
        rows = cls._between(cls._about(rows, query, "task__", "shot__"), query, "created_at")
        group = {
            "department": F("task__department"),
            "person": F("artist_id"),
            "sequence": Coalesce(
                "task__shot__sequence_id", "task__sequence_id", "shot__sequence_id"
            ),
            "project": F("project_id"),
            "week": TruncWeek("created_at"),
        }.get(query.group_by)
        return rows, group, {"value": Count("id")}, None

    # -- shared -----------------------------------------------------------------------------------------------

    @classmethod
    def _history(cls, query: AnalyticsQuery, request: Any):
        """
        Status changes of the caller's tasks, narrowed by the question. The person is the task's present assignee:
        the history does not say who had it (Q-104-2).
        """
        tasks = cls._about(cls.scoped(Task, request), query, "")
        if query.person_id:
            tasks = tasks.filter(assignee_id=query.person_id)
        rows = StatusHistory.objects.filter(
            entity_type="Task", entity_id__in=tasks.order_by().values("pk")
        )
        if query.project:
            rows = rows.filter(project=query.project)
        since = rows.order_by().aggregate(first=Min("changed_at"))["first"]

        def of_task(value: Any) -> Subquery:
            return Subquery(
                Task.objects.filter(pk=OuterRef("entity_id"))
                .order_by()
                .annotate(_v=value)
                .values("_v")[:1]
            )

        group: Any = None
        match query.group_by:
            case "department":
                group = of_task(F("department"))
            case "person":
                group = of_task(F("assignee_id"))
            case "sequence":
                group = of_task(Coalesce("shot__sequence_id", "sequence_id"))
            case "project":
                group = of_task(F("project_id"))
            case "week":
                group = TruncWeek("changed_at")
        return cls._between(rows, query, "changed_at"), group, since

    @staticmethod
    def _about(
        rows: QuerySet[Any], query: AnalyticsQuery, task: str, shot: str = ""
    ) -> QuerySet[Any]:
        """Narrow to the question's project, department and sequence, the last two read from the task."""
        if query.project:
            rows = rows.filter(project=query.project)
        if query.department:
            rows = rows.filter(**{f"{task}department__iexact": query.department})
        if query.sequence:
            on = Q(**{f"{task}shot__sequence": query.sequence}) | Q(
                **{f"{task}sequence": query.sequence}
            )
            if shot:  # a version made without a task is still about its shot
                on |= Q(task__isnull=True) & Q(**{f"{shot}sequence": query.sequence})
            rows = rows.filter(on)
        return rows

    @staticmethod
    def _between(rows: QuerySet[Any], query: AnalyticsQuery, field: str) -> QuerySet[Any]:
        """Both days included, in the server's time zone."""
        if query.start_date:
            rows = rows.filter(**{f"{field}__gte": _day_start(query.start_date)})
        if query.end_date:
            rows = rows.filter(**{f"{field}__lt": _day_start(query.end_date + timedelta(days=1))})
        return rows
