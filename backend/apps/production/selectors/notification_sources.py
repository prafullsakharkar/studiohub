"""
What the in-app notifications read from production (docs/review-pipeline RP-6, C-RP-23, C-RP-24).

The notifications app never queries production's models: it asks here who is involved in a record,
whether a person may open it ("in reach"), and what to call it. Reach is what the record's own
``GET`` would answer:

- a note thread: ``project.view`` and whole-project access (C-RP-10);
- a task: ``task.view`` and the narrowing of ``GET tasks/{id}/``;
- a version: ``version.view`` and the narrowing of ``GET versions/{id}/``;
- a review: ``review.view`` and the narrowing of ``GET reviews/{id}/`` (RP-11, C-RP-28), which
  already limits an external member to the reviews they reach.

The person must be active. ``request`` is the caller's request when the inbox is read (so an API
key's or token's scopes count), or a stand-in holding only the recipient when a row is written.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import UUID

from django.db.models import QuerySet

from apps.production.constants import ProductionStatus
from apps.production.constants.permissions import (
    ProjectPermissions,
    ReviewPermissions,
    TaskPermissions,
    VersionPermissions,
)
from apps.production.constants.task import TaskStatus
from apps.production.models import (
    Project,
    ProjectNote,
    Review,
    ReviewComment,
    ReviewItem,
    ReviewParticipant,
    Task,
    Version,
)
from apps.production.permissions.checks import has_permission_code
from apps.production.selectors.base import ProductionBaseSelector

#: the most tasks a summary lists (CR-85)
SUMMARY_LIMIT = 20
#: the most late tasks of a lead's team a summary lists (CR-91)
TEAM_LIMIT = 10
#: a version waiting longer than this many days is counted apart in a summary (CR-91)
REVIEW_OVER_DAYS = 2
#: a task still in its assignee's hands
WORKING_TASK_STATUSES = (TaskStatus.NOT_STARTED, TaskStatus.IN_PROGRESS, TaskStatus.RETAKE)

NOTE = "note"
TASK = "task"
VERSION = "version"
REVIEW = "review"
TARGET_TYPES = (NOTE, TASK, VERSION, REVIEW)

#: the stored first link / denormalized entity that means "no record"
_NO_RECORD = {"", "project"}


def as_request(user: Any) -> Any:
    """A stand-in request for reach checks made on behalf of ``user`` (no credential scopes)."""
    return SimpleNamespace(user=user, auth=None)


def _on(rows: QuerySet[Any], project: UUID | None) -> QuerySet[Any]:
    """``rows`` of ``project`` only, or all of them without one (the summary on the toolbar's project, CR-95)."""
    return rows if project is None else rows.filter(project_id=project)


def _uuids(values: Iterable[Any]) -> list[UUID]:
    found = []
    for value in values:
        try:
            found.append(UUID(str(value)))
        except (TypeError, ValueError):
            continue
    return found


def _sid(value: Any) -> str | None:
    return str(value) if value else None


def _version_people(versions: Any) -> list[str]:
    """
    Whose work the live ``versions`` are: each one's artist and the assignee of its live task, each
    once (RP-11). A version made on the Versions screen names no artist, so the task's assignee is
    the artist in practice, as for ``version_status`` (RP-6).
    """
    live = versions.filter(is_deleted=False)
    artists = live.filter(artist__isnull=False).values_list("artist_id", flat=True)
    assignees = live.filter(task__is_deleted=False, task__assignee__isnull=False).values_list(
        "task__assignee_id", flat=True
    )
    return list(dict.fromkeys(str(pk) for pk in [*artists, *assignees]))


class NotificationSources:
    # ------------------------------------------------------------------ who is involved

    @staticmethod
    def thread(thread_id: Any) -> dict[str, Any] | None:
        """
        The live thread ``thread_id``: ``project_id``, ``author_id``, the ids of everyone who wrote
        a live reply (oldest first), and the assignee of its task; ``None`` if it is gone.
        """
        ids = _uuids([thread_id])
        if not ids:
            return None
        note = (
            ProjectNote.objects.filter(pk=ids[0], parent__isnull=True)
            .select_related("task")
            .first()
        )
        if note is None:
            return None
        repliers = (
            ProjectNote.objects.filter(parent=note)
            .order_by("created_at", "id")
            .values_list("author_id", flat=True)
        )
        task = note.task if note.task_id and not note.task.is_deleted else None  # pyright: ignore[reportAttributeAccessIssue, reportOptionalMemberAccess]
        return {
            "project_id": str(note.project_id),  # pyright: ignore[reportAttributeAccessIssue]
            "author_id": _sid(note.author_id),  # pyright: ignore[reportAttributeAccessIssue]
            "reply_author_ids": [str(pk) for pk in repliers if pk],
            "task_assignee_id": _sid(task.assignee_id) if task else None,  # pyright: ignore[reportAttributeAccessIssue]
        }

    @staticmethod
    def version_artists(version_ids: Iterable[Any]) -> list[str]:
        """The artists of the live versions ``version_ids`` (each once, in no set order)."""
        artists = (
            Version.objects.filter(pk__in=_uuids(version_ids), artist__isnull=False)
            .values_list("artist_id", flat=True)
            .distinct()
        )
        return [str(pk) for pk in artists]

    @staticmethod
    def task(task_id: Any) -> dict[str, Any] | None:
        """The live task ``task_id``: ``project_id`` and ``assignee_id``; ``None`` if it is gone."""
        ids = _uuids([task_id])
        row = (
            Task.objects.filter(pk=ids[0]).values("project_id", "assignee_id").first()
            if ids
            else None
        )
        if row is None:
            return None
        return {"project_id": str(row["project_id"]), "assignee_id": _sid(row["assignee_id"])}

    @staticmethod
    def version(version_id: Any) -> dict[str, Any] | None:
        """
        The live version ``version_id``: ``project_id``, ``artist_id``, its ``status``, and the
        assignee and (RP-19, C-RP-50) the reviewer of its live task; ``None`` if it is gone.
        """
        ids = _uuids([version_id])
        version = Version.objects.filter(pk=ids[0]).select_related("task").first() if ids else None
        if version is None:
            return None
        task = version.task if version.task_id and not version.task.is_deleted else None  # pyright: ignore[reportAttributeAccessIssue, reportOptionalMemberAccess]
        return {
            "project_id": str(version.project_id),  # pyright: ignore[reportAttributeAccessIssue]
            "artist_id": _sid(version.artist_id),  # pyright: ignore[reportAttributeAccessIssue]
            "task_assignee_id": _sid(task.assignee_id) if task else None,  # pyright: ignore[reportAttributeAccessIssue]
            "task_reviewer_id": _sid(task.reviewer_id) if task else None,  # pyright: ignore[reportAttributeAccessIssue]
            "status": version.status,
        }

    @staticmethod
    def review(review_id: Any) -> dict[str, Any] | None:
        """
        The live review ``review_id`` (RP-11, C-RP-28): ``project_id``, ``lead_reviewer_id``,
        ``created_by_id``, the users of its live participants, and the artists of its live versions
        with the assignees of their live tasks (``version_artist_ids``); ``None`` if it is gone.
        """
        ids = _uuids([review_id])
        row = (
            Review.objects.filter(pk=ids[0])
            .values("project_id", "lead_reviewer_id", "created_by_id")
            .first()
            if ids
            else None
        )
        if row is None or row["project_id"] is None:
            return None
        participants = ReviewParticipant.objects.filter(
            review_id=ids[0], user__isnull=False
        ).values_list("user_id", flat=True)
        artists = _version_people(
            Version.objects.filter(
                pk__in=ReviewItem.objects.filter(review_id=ids[0]).values("version_id")
            )
        )
        return {
            "project_id": str(row["project_id"]),
            "lead_reviewer_id": _sid(row["lead_reviewer_id"]),
            "created_by_id": _sid(row["created_by_id"]),
            "participant_ids": [str(pk) for pk in participants],
            "version_artist_ids": artists,
        }

    @staticmethod
    def review_thread(comment_id: Any) -> dict[str, Any] | None:
        """
        The thread of the review comment ``comment_id``: its first comment's author, the authors of
        its replies written before ``comment_id`` (oldest first), and the artist of its version and the
        assignee of that version's task; ``None`` if the comment is gone.
        """
        ids = _uuids([comment_id])
        comment = ReviewComment.objects.filter(pk=ids[0]).first() if ids else None
        if comment is None:
            return None
        thread_id = comment.parent_id or comment.pk  # pyright: ignore[reportAttributeAccessIssue]
        thread = ReviewComment.objects.filter(pk=thread_id).select_related("version").first()
        if thread is None:
            return None
        earlier = (
            ReviewComment.objects.filter(parent_id=thread_id, created_at__lte=comment.created_at)
            .exclude(pk=comment.pk)
            .order_by("created_at", "id")
            .values_list("author_id", flat=True)
        )
        artists = (
            _version_people(Version.objects.filter(pk=thread.version_id))  # pyright: ignore[reportAttributeAccessIssue]
            if thread.version_id  # pyright: ignore[reportAttributeAccessIssue]
            else []
        )
        return {
            "author_id": _sid(thread.author_id),  # pyright: ignore[reportAttributeAccessIssue]
            "reply_author_ids": [str(pk) for pk in earlier if pk],
            "version_artist_ids": artists,
        }

    @staticmethod
    def client_members(project_id: Any, user_ids: Iterable[Any]) -> set[str]:
        """
        The ids among ``user_ids`` of client members of ``project_id`` (C-RP-29): an active
        membership naming a client, and not a platform administrator.
        """
        from django.contrib.auth import get_user_model

        from apps.production.models import ProjectMembership

        wanted = _uuids(user_ids)
        project = _uuids([project_id])
        if not wanted or not project:
            return set()
        candidates = (
            ProjectMembership.objects.filter(
                project_id=project[0],
                user_id__in=wanted,
                is_deleted=False,
                status__iexact="active",
            )
            .exclude(client_id="")
            .values_list("user_id", flat=True)
        )
        users = get_user_model().objects.filter(pk__in=list(candidates))
        return {
            str(user.pk) for user in users if not ProductionBaseSelector.is_platform_admin(user)
        }

    # ------------------------------------------------------------------ reach

    @classmethod
    def readable_query(cls, request: Any, target_type: str) -> QuerySet[Any]:
        """
        The ids of every live ``target_type`` record the person of ``request`` may open, as a
        queryset (used as a subquery, so the inbox pages and counts after the check).
        """
        user = getattr(request, "user", None)
        model = {NOTE: ProjectNote, TASK: Task, VERSION: Version, REVIEW: Review}.get(target_type)
        if (
            model is None
            or user is None
            or not getattr(user, "is_authenticated", False)
            or not getattr(user, "is_active", False)
        ):
            return Task.objects.none().values_list("pk", flat=True)
        code = {
            NOTE: ProjectPermissions.VIEW,
            TASK: TaskPermissions.VIEW,
            VERSION: VersionPermissions.VIEW,
            REVIEW: ReviewPermissions.VIEW,
        }[target_type]
        if not has_permission_code(request, code):
            return model.objects.none().values_list("pk", flat=True)
        rows = model.objects.all()
        if target_type == NOTE:
            rows = rows.filter(parent__isnull=True)
            if not ProductionBaseSelector.is_platform_admin(user):
                # whole-project access, as every notes route asks (C-RP-10)
                rows = rows.filter(
                    project_id__in=ProductionBaseSelector._full_memberships(user).values(
                        "project_id"
                    )
                )
        return ProductionBaseSelector.scope_by_project_membership(
            rows, request=request
        ).values_list("pk", flat=True)

    @classmethod
    def readable(cls, request: Any, target_type: str, ids: Iterable[Any]) -> set[str]:
        """The ids among ``ids`` of live ``target_type`` records the person of ``request`` may open."""
        wanted = _uuids(ids)
        if not wanted:
            return set()
        return {str(pk) for pk in cls.readable_query(request, target_type).filter(pk__in=wanted)}

    # ------------------------------------------------------------------ the daily summary (CR-85)

    @classmethod
    def due_tasks(
        cls, user: Any, today: date, limit: int = SUMMARY_LIMIT, project: UUID | None = None
    ) -> list[dict[str, Any]]:
        """
        ``user``'s tasks due by ``today`` that are still theirs to work on (Not Started, In Progress, Retake), in their
        reach, overdue first: ``{"id", "code", "project_code", "due_date", "status"}``. ``project``: that one only
        (CR-95).
        """
        rows = (
            _on(
                Task.objects.filter(
                    pk__in=cls.readable_query(as_request(user), TASK),
                    assignee=user,
                    due_date__lte=today,
                    status__in=WORKING_TASK_STATUSES,
                ),
                project,
            )
            .order_by("due_date", "code")
            .values_list("pk", "code", "project__code", "due_date", "status")[:limit]
        )
        return [
            {
                "id": str(pk),
                "code": code,
                "project_code": project_code,
                "due_date": due.isoformat(),
                "status": status,
            }
            for pk, code, project_code, due, status in rows
        ]

    @classmethod
    def _to_review(cls, user: Any, project: UUID | None = None) -> QuerySet[Any]:
        """The versions waiting for ``user``'s review, as ``GET versions/?to_review=mine`` lists them, in their reach."""
        return _on(
            Version.objects.filter(
                pk__in=cls.readable_query(as_request(user), VERSION),
                status=ProductionStatus.PENDING_REVIEW,
                task__reviewer=user,
                task__is_deleted=False,
            ).exclude(task__status=TaskStatus.ARCHIVED),
            project,
        )

    @classmethod
    def to_review_count(cls, user: Any, project: UUID | None = None) -> int:
        return cls._to_review(user, project).count()

    @classmethod
    def review_waiting(
        cls, user: Any, now: datetime, project: UUID | None = None
    ) -> dict[str, Any]:
        """
        How long ``user``'s review queue has waited (CR-91): ``oldest_since``, when the oldest version reached Pending
        Review (as CR-89 reads it), and ``over_days``, how many have waited more than ``REVIEW_OVER_DAYS``.
        """
        from apps.production.selectors.attention import AttentionSelector

        queue = AttentionSelector.with_waiting_since(cls._to_review(user, project))
        oldest = queue.order_by("waiting_since").values_list("waiting_since", flat=True).first()
        over = queue.filter(waiting_since__lte=now - timedelta(days=REVIEW_OVER_DAYS)).count()
        return {"oldest_since": oldest, "over_days": over}

    @classmethod
    def team_overdue(
        cls, user: Any, today: date, limit: int = TEAM_LIMIT, project: UUID | None = None
    ) -> dict[str, Any]:
        """
        The late tasks of the people ``user`` leads (CR-91, Q-91-1 = A, as My Team): with ``task.create``, on each
        project of an internal membership, that membership's department, or the whole project without one (the
        single routes' narrowing gives exactly that). Past due, in a working status, assigned to someone else:
        ``{"total", "results": [{"id", "code", "project_code", "assignee_id", "assignee_name", "due_date",
        "status"}]}``, overdue first.
        """
        if not has_permission_code(as_request(user), TaskPermissions.CREATE):
            return {"total": 0, "results": []}
        from apps.production.selectors.attention import _name

        late = _on(
            Task.objects.filter(
                pk__in=cls.readable_query(as_request(user), TASK),
                project_id__in=ProductionBaseSelector._internal_memberships(user).values(
                    "project_id"
                ),
                due_date__lt=today,
                status__in=WORKING_TASK_STATUSES,
                assignee__isnull=False,
            ).exclude(assignee=user),
            project,
        )
        rows = (
            late.annotate(assignee_name=_name("assignee"))
            .order_by("due_date", "code")
            .values_list(
                "pk", "code", "project__code", "assignee_id", "assignee_name", "due_date", "status"
            )[:limit]
        )
        return {
            "total": late.count(),
            "results": [
                {
                    "id": str(pk),
                    "code": code,
                    "project_code": project_code,
                    "assignee_id": str(assignee_id),
                    "assignee_name": name or "",
                    "due_date": due.isoformat(),
                    "status": status,
                }
                for pk, code, project_code, assignee_id, name, due, status in rows
            ],
        }

    @classmethod
    def may_read_thread(cls, user: Any, project: Any) -> bool:
        """Whether ``user`` could read any thread of ``project`` (who may be mentioned, C-RP-25)."""
        request = as_request(user)
        if not getattr(user, "is_active", False):
            return False
        return has_permission_code(
            request, ProjectPermissions.VIEW
        ) and ProductionBaseSelector.user_has_full_project_access(request=request, project=project)

    # ------------------------------------------------------------------ labels

    @staticmethod
    def _record(entity_type: str, entity_id: str, entity_code: str) -> dict[str, Any] | None:
        if (entity_type or "").strip().lower() in _NO_RECORD or not entity_id:
            return None
        return {"type": entity_type, "id": entity_id, "code": entity_code}

    @classmethod
    def labels(cls, target_type: str, ids: Iterable[Any]) -> dict[str, dict[str, Any]]:
        """
        ``{id: {"code", "name", "record"}}`` for the live ``target_type`` records ``ids``, read now.
        ``record`` is what the target is about (C-RP-23), or ``None``.
        """
        wanted = _uuids(ids)
        if not wanted:
            return {}
        fields = ("pk", "entity_type", "entity_id", "entity_code")
        if target_type == NOTE:
            rows = ProjectNote.objects.filter(pk__in=wanted).values_list(*fields, "subject")
            return {
                str(pk): {"code": "", "name": subject, "record": cls._record(et, eid, ec)}
                for pk, et, eid, ec, subject in rows
            }
        if target_type == TASK:
            rows = Task.objects.filter(pk__in=wanted).values_list(*fields, "code", "title")
            return {
                str(pk): {"code": code, "name": title, "record": cls._record(et, eid, ec)}
                for pk, et, eid, ec, code, title in rows
            }
        if target_type == VERSION:
            rows = Version.objects.filter(pk__in=wanted).values_list(
                *fields, "code", "version_number"
            )
            return {
                str(pk): {"code": code, "name": number, "record": cls._record(et, eid, ec)}
                for pk, et, eid, ec, code, number in rows
            }
        if target_type == REVIEW:
            rows = Review.objects.filter(pk__in=wanted).values_list(*fields, "code", "title")
            return {
                str(pk): {"code": code, "name": title, "record": cls._record(et, eid, ec)}
                for pk, et, eid, ec, code, title in rows
            }
        return {}

    @staticmethod
    def projects(ids: Iterable[Any]) -> dict[str, dict[str, Any]]:
        """``{id: {"id", "code", "name"}}`` of the projects ``ids``."""
        rows = Project.all_objects.filter(pk__in=_uuids(ids)).values_list("pk", "code", "name")
        return {str(pk): {"id": str(pk), "code": code, "name": name} for pk, code, name in rows}
