"""
A shot or asset follows its reopened task (CR-76, Q-76-2 = A, D-52).

When a live task leaves ``Approved`` for a working status (the task's Reopen, a part sent back by a
Dailies decision, an override), its approved shot and its approved asset move to ``Retake`` in the
same transaction, so neither can say Approved while work on it is open again. The task's own history
names the person and the reason; the parent's says which task reopened it. A shot's
``supervisor_approved`` is cleared. A parent that is not approved is left alone.

Called by ``StatusService.transition_status`` for every task move, so no caller can forget it.
"""

from __future__ import annotations

from typing import Any

from apps.production.constants import workflow
from apps.production.constants.shot import ShotStatus

#: task statuses that are not work in progress: leaving Approved for these reopens nothing
NOT_WORKING = frozenset({workflow.APPROVED, workflow.ARCHIVED})


def follow_reason(task: Any) -> str:
    return f"Task {task.code} reopened"


class StatusFollowService:
    @staticmethod
    def reopens(task: Any, *, from_status: str, to_status: str) -> bool:
        """Whether this move of ``task`` reopens approved work."""
        return from_status == workflow.APPROVED and to_status not in NOT_WORKING

    @classmethod
    def task_reopened(cls, *, actor: Any, task: Any) -> list[Any]:
        """Reopen the approved shot and asset of ``task``; return those that moved."""
        from apps.production.models import Asset, Shot
        from apps.production.services.status import StatusService

        moved = []
        for model, parent_id in ((Shot, task.shot_id), (Asset, task.asset_id)):
            if not parent_id:
                continue
            parent = model.objects.select_for_update().filter(pk=parent_id).first()
            if parent is None or parent.status != workflow.APPROVED:
                continue
            StatusService.transition_status(
                actor=actor,
                entity=parent,
                to_status=ShotStatus.RETAKE.value,
                reason=follow_reason(task),
                enforce=False,
            )
            if getattr(parent, "supervisor_approved", False):
                parent.supervisor_approved = False
                parent.save(update_fields=["supervisor_approved", "updated_at"])
            moved.append(parent)
        return moved
