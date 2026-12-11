"""
One decision on a submitted version (CR-72, D-48): the version, its task and the note, all or none.

* ``approve`` approves the version and its task; ``retake`` sends both back, with a note;
  ``keep_going`` puts both In Progress.
* Only a version in Pending Review is decided on. The version row is locked first, so of two
  decisions at once the second finds it decided (409).
* Only the newest version of a task moves the task back. An approved task is left alone, except
  by ``approve`` (nothing to do) or when it is named as a part to send back.
* ``parts``: other tasks of the same shot or asset and the same task type, sent to Retake with their
  own copy of the note (the parts of a split task, CR-71).
* ``playlist``: a decision made in a Dailies session (CR-90, D-66). Its notices to the artist and to the parts'
  assignees are held, and the decision is recorded for ``SessionNotesService`` to tell each person once.

The note is an open project note. Its text is also the reason in the task's status history, which an
artist who cannot read project notes (a member of one department, a vendor) can still open. It is
never a reason in the version's history: client members read that.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, NamedTuple

from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.production.constants import workflow
from apps.production.constants.permissions import NotePermissions, TaskPermissions
from apps.production.constants.task import TaskStatus
from apps.production.exceptions import StatusConflict, TransitionNotPermitted
from apps.production.models import ProjectNote, Task, Version
from apps.production.models.project_note import ProjectNoteCategory
from apps.production.services.project_note import ProjectNoteService
from apps.production.services.status import StatusService
from apps.production.validators.project_note import ResolvedLink

APPROVE, RETAKE, KEEP_GOING = "approve", "retake", "keep_going"
#: decision -> the status the version and its task move to
OUTCOME = {
    APPROVE: workflow.APPROVED,
    RETAKE: TaskStatus.RETAKE.value,
    KEEP_GOING: TaskStatus.IN_PROGRESS.value,
}
LABEL = {APPROVE: "Approved", RETAKE: "Retake", KEEP_GOING: "Keep going"}
#: a version status chosen from the menu -> the decision it is made as (CR-76, Q-76-3 = A)
MENU_DECISIONS = {status: decision for decision, status in OUTCOME.items()}

NOT_WAITING = "This version is {status}, not waiting for review."
TASK_OUT_OF_REACH = "You cannot open this version's task, so you cannot decide on it."
NOT_A_PART = "Name other tasks of the same shot or asset and the same task type."
PARTS_OF_OLD_VERSION = "Only the task's newest version sends work back."


class Moved(NamedTuple):
    task: Task
    moved: bool


class Decision(NamedTuple):
    version: Version
    tasks: list[Moved]
    notes: list[ProjectNote]


class VersionDecisionService:
    @classmethod
    @transaction.atomic
    def decide(
        cls,
        *,
        actor: Any,
        version: Version,
        decision: str,
        can: Callable[[str], bool],
        reachable: Any,
        note: str = "",
        frame_number: int | None = None,
        part_ids: Iterable[Any] = (),
        playlist: Any = None,
    ) -> Decision:
        """
        Decide on ``version``. The caller has checked ``version.update``.

        ``can`` answers for the request's permission codes and ``reachable`` holds the tasks the
        caller may open; a version whose task is not among them is refused.
        """
        note = note.strip()
        if note and not can(NotePermissions.CREATE):
            raise PermissionDenied()
        locked = Version.objects.select_for_update().get(pk=version.pk)
        if locked.status != TaskStatus.PENDING_REVIEW:
            raise StatusConflict(NOT_WAITING.format(status=locked.status))
        wanted = {str(pk) for pk in part_ids}
        own, parts = cls._lock_tasks(locked, wanted, reachable)
        newest = (
            own is not None
            and not Version.objects.filter(
                task=own, version_index__gt=locked.version_index
            ).exists()
        )
        if wanted and not newest:
            raise ValidationError({"parts": [PARTS_OF_OLD_VERSION]})

        held = playlist is not None
        StatusService.transition_status(
            actor=actor,
            entity=locked,
            to_status=OUTCOME[decision],
            has_permission=can,
            has_explicit=lambda code: False,
            notify=not held,
        )
        moved = []
        if own is not None:
            if decision == APPROVE:
                moved.append(cls._approve(actor, own, can))
            else:
                moved.append(cls._send_back(actor, own, decision, note, can, newest=newest))
        moved += [cls._reopen_part(actor, part, note, can, notify=not held) for part in parts]
        notes = []
        if note:
            for task in [own, *parts]:
                notes.append(cls._note(actor, locked, task, decision, note, frame_number))
        if held:
            from apps.production.services.session_notes import SessionNotesService

            SessionNotesService.hold(
                actor=actor,
                playlist=playlist,
                version=locked,
                decision=decision,
                note=note,
                frame_number=frame_number,
                part_ids=[str(part.pk) for part in parts],
            )
        return Decision(locked, moved, notes)

    @staticmethod
    def menu_decision(version: Version, to_status: Any) -> str | None:
        """
        The decision a status change of ``version`` to ``to_status`` is made as (CR-76): only for a
        version in Pending Review that is its task's newest, and only to Approved, Retake or
        In Progress. ``None``: an ordinary status change.
        """
        decision = MENU_DECISIONS.get(to_status)
        if decision is None or version.status != TaskStatus.PENDING_REVIEW:
            return None
        task_id = version.task_id  # pyright: ignore[reportAttributeAccessIssue]
        if not task_id:
            return None
        newer = Version.objects.filter(task_id=task_id, version_index__gt=version.version_index)
        return None if newer.exists() else decision

    # -- tasks ------------------------------------------------------------

    @classmethod
    def _lock_tasks(
        cls, version: Version, wanted: set[str], reachable: Any
    ) -> tuple[Task | None, list[Task]]:
        """The version's live task and the ``wanted`` parts, locked in one order for every caller."""
        own_id = version.task_id  # pyright: ignore[reportAttributeAccessIssue]
        ids = wanted | ({str(own_id)} if own_id else set())
        rows = {
            str(task.pk): task
            for task in Task.objects.select_for_update().filter(pk__in=ids).order_by("pk")
        }
        open_to_caller = {
            str(pk) for pk in reachable.filter(pk__in=ids).values_list("pk", flat=True)
        }
        own = rows.pop(str(own_id), None) if own_id else None
        if own is not None and str(own.pk) not in open_to_caller:
            raise PermissionDenied(TASK_OUT_OF_REACH)
        if not wanted:
            return own, []
        parts = [task for pk, task in rows.items() if pk in open_to_caller]
        if own is None or len(parts) != len(wanted) or not all(cls._is_part(own, p) for p in parts):
            raise ValidationError({"parts": [NOT_A_PART]})
        return own, parts

    @staticmethod
    def _is_part(own: Any, part: Any) -> bool:
        return bool(own.shot_id or own.asset_id) and (
            part.shot_id,
            part.asset_id,
            part.task_type_id,
        ) == (own.shot_id, own.asset_id, own.task_type_id)

    @classmethod
    def _approve(cls, actor: Any, task: Task, can: Callable[[str], bool]) -> Moved:
        """From any working state: the version that shows the work was just approved."""
        if not can(TaskPermissions.APPROVE):
            raise TransitionNotPermitted("Approving a version with a task requires task.approve.")
        if task.status == workflow.APPROVED:
            return Moved(task, False)
        StatusService.check_separation(
            entity=task, to_status=workflow.APPROVED, actor=actor, has_explicit=lambda code: False
        )
        return cls._move(actor, task, workflow.APPROVED, "", notify=False)

    @classmethod
    def _send_back(
        cls,
        actor: Any,
        task: Task,
        decision: str,
        note: str,
        can: Callable[[str], bool],
        *,
        newest: bool,
    ) -> Moved:
        if not can(TaskPermissions.UPDATE):
            raise TransitionNotPermitted("Sending a task back requires task.update.")
        if not newest or task.status in (workflow.APPROVED, workflow.ARCHIVED):
            return Moved(task, False)
        return cls._move(actor, task, OUTCOME[decision], note, notify=False)

    @classmethod
    def _reopen_part(
        cls, actor: Any, part: Task, note: str, can: Callable[[str], bool], *, notify: bool = True
    ) -> Moved:
        """Its assignee is told by the task's own notice, or by the session's notes (CR-90)."""
        if part.status == workflow.APPROVED and not can(TaskPermissions.APPROVE):
            raise TransitionNotPermitted(f"Reopening {part.code} requires task.approve.")
        return cls._move(actor, part, TaskStatus.RETAKE.value, note, notify=notify)

    @staticmethod
    def _move(actor: Any, task: Task, to_status: str, reason: str, *, notify: bool) -> Moved:
        before = task.status
        # The rules above decide; the status map does not list Approved -> Retake (as ``reopen``).
        StatusService.transition_status(
            actor=actor,
            entity=task,
            to_status=to_status,
            reason=reason,
            enforce=False,
            notify=notify,
        )
        return Moved(task, before != to_status)

    # -- note -------------------------------------------------------------

    @staticmethod
    def _note(
        actor: Any,
        version: Version,
        task: Task | None,
        decision: str,
        note: str,
        frame_number: int | None,
    ) -> ProjectNote:
        return ProjectNoteService.create_note(
            user=actor,
            project=version.project,
            links=[ResolvedLink("Version", version)],
            task=task,
            notify=False,
            subject=f"{LABEL[decision]}: {version.code}"[:255],
            body=note,
            category=ProjectNoteCategory.SUPERVISOR_NOTE,
            frame_number=frame_number,
        )
