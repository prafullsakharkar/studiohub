"""
A lead passes checked work on for approval (CR-86, D-62).

Someone who may decide on a version but not approve it (a lead: CR-72 Q-72-1, CR-71) records that
they looked at it and hands its task to someone who may approve it. In one transaction:

* the version's ``checked_by`` and ``checked_at`` are set, once;
* the task's reviewer becomes ``reviewer_id``, or the project's supervisor (Q-86-1 = A): for an
  asset's task its CG supervisor when it has one (CR-94, Q-94-1). The person
  must hold ``task.approve`` and fit CR-75's rule for a reviewer of the task: active, internal, and a
  member who sees the task;
* the note, when there is one, is an open project note on the task, with its frame (Q-86-2 = A);
* the new reviewer is told by name (``version_checked``, which cannot be muted).

The check is information: a supervisor may still approve work nobody checked (Q-86-3 = A), and it
stays on the version whatever is decided later. A new version starts unchecked.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.events.bus import default_event_bus
from apps.production.constants.permissions import NotePermissions, TaskPermissions
from apps.production.constants.task import TaskStatus
from apps.production.events.versions import VersionChecked
from apps.production.exceptions import AlreadyChecked, NoApprover, OwnWork, StatusConflict
from apps.production.models import ProjectNote, Task, Version
from apps.production.models.project_note import ProjectNoteCategory
from apps.production.permissions.checks import user_has_permission_code
from apps.production.selectors.default_reviewer import ReviewerPicker
from apps.production.services.project_note import ProjectNoteService
from apps.production.validators.project_note import ResolvedLink

NOT_WAITING = "This version is {status}, not waiting for review."
NO_TASK = "Only a version of a task is passed on."
NOT_NEWEST = "Only the task's newest version is passed on."
TASK_OUT_OF_REACH = "You cannot open this version's task, so you cannot pass it on."
CHECKED_BY = "{name} already passed this version on."
NO_SUPERVISOR = (
    "The project has no supervisor who may approve this task: name who should receive it."
)
NO_CG_SUPERVISOR = (
    "The project has no CG supervisor or supervisor who may approve this asset's task: name who "
    "should receive it."
)
NOT_AN_APPROVER = "This person may not approve this task, or does not see it on this project."


def _sid(value: Any) -> str | None:
    return str(value) if value is not None else None


def _name(user: Any) -> str:
    profile = getattr(user, "profile", None)
    return (
        (getattr(profile, "display_name", "") or getattr(user, "email", "") or "Someone")
        if user
        else "Someone"
    )


class VersionCheckService:
    @classmethod
    @transaction.atomic
    def check(
        cls,
        *,
        actor: Any,
        version: Version,
        can: Callable[[str], bool],
        reachable: Any,
        note: str = "",
        frame_number: int | None = None,
        reviewer_id: Any = None,
    ) -> tuple[Version, Task, ProjectNote | None]:
        """Pass ``version`` on. The caller has checked ``version.update``; ``reachable`` holds the tasks they may open."""
        note = note.strip()
        if note and not can(NotePermissions.CREATE):
            raise PermissionDenied()
        locked = Version.objects.select_for_update().get(pk=version.pk)
        if locked.status != TaskStatus.PENDING_REVIEW:
            raise StatusConflict(NOT_WAITING.format(status=locked.status))
        if locked.checked_at is not None:
            raise AlreadyChecked(CHECKED_BY.format(name=_name(locked.checked_by)))
        task_id = locked.task_id  # pyright: ignore[reportAttributeAccessIssue]
        if not task_id:
            raise ValidationError({"version": [NO_TASK]})
        task = (
            Task.objects.select_for_update(of=("self",))
            .select_related("project", "project__supervisor", "project__cg_supervisor")
            .get(pk=task_id)
        )
        if not reachable.filter(pk=task.pk).exists():
            raise PermissionDenied(TASK_OUT_OF_REACH)
        if Version.objects.filter(task=task, version_index__gt=locked.version_index).exists():
            raise ValidationError({"version": [NOT_NEWEST]})
        me = getattr(actor, "pk", None)
        if me is not None and me in (locked.artist_id, task.assignee_id):  # pyright: ignore[reportAttributeAccessIssue]
            raise OwnWork()
        reviewer = cls._approver(task, reviewer_id)

        locked.checked_by = actor
        locked.checked_at = timezone.now()
        locked.save(update_fields=["checked_by", "checked_at", "updated_at"])
        task.reviewer = reviewer
        fields = ["reviewer", "updated_at"]
        if hasattr(task, "updated_by"):
            task.updated_by = actor
            fields.append("updated_by")
        task.save(update_fields=fields)
        written = None
        if note:
            written = ProjectNoteService.create_note(
                user=actor,
                project=locked.project,
                links=[ResolvedLink("Version", locked)],
                task=task,
                notify=False,
                subject=f"Checked: {locked.code}"[:255],
                body=note,
                category=ProjectNoteCategory.SUPERVISOR_NOTE,
                frame_number=frame_number,
            )
        default_event_bus.publish(
            VersionChecked(
                version_id=str(locked.pk),
                project_id=_sid(locked.project_id),  # pyright: ignore[reportAttributeAccessIssue]
                reviewer_id=_sid(reviewer.pk),
                actor_id=_sid(me),
            )
        )
        return locked, task, written

    @staticmethod
    def _approver(task: Task, reviewer_id: Any) -> Any:
        """
        Who receives the task: ``reviewer_id``, or the project's supervisor; for an asset's task its CG
        supervisor when the project has one (CR-94). Never its assignee.
        """
        project = task.project
        asset = task.asset_id is not None  # pyright: ignore[reportAttributeAccessIssue]
        missing = NO_CG_SUPERVISOR if asset else NO_SUPERVISOR
        if reviewer_id:
            user = get_user_model().objects.filter(pk=reviewer_id).first()
            if user is None:
                raise NoApprover({"reviewer_id": [NOT_AN_APPROVER]})
        else:
            user = (asset and getattr(project, "cg_supervisor", None)) or getattr(
                project, "supervisor", None
            )
            if user is None:
                raise NoApprover({"reviewer_id": [missing]})
        fits = (
            user.pk != task.assignee_id  # pyright: ignore[reportAttributeAccessIssue]
            and ReviewerPicker(project).fits(user, department=task.department)
            and user_has_permission_code(user, TaskPermissions.APPROVE)
        )
        if not fits:
            raise NoApprover({"reviewer_id": [NOT_AN_APPROVER if reviewer_id else missing]})
        return user
