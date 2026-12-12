"""
Submitting a task's work for review in one request (CR-72, D-48; CR-77, D-53).

The version, the task's move to Pending Review and the review media row are one transaction: a
refused or broken upload leaves no version behind and the task where it was. The file is stored
last, so nothing can fail after it but the commit itself.

The source is an uploaded file, a sequence whose frames follow on the opened row's routes (C-RP-31),
or a render in the project's review folder (C-RP-48), with the rules of the version's page.

A task that still has no reviewer after its default is filled is on nobody's queue: the project's
coordinator, CG supervisor and supervisor are told after commit (``review_unrouted``, CR-94, Q-94-3).
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from rest_framework.exceptions import PermissionDenied

from apps.core.events.bus import default_event_bus
from apps.production.constants import workflow
from apps.production.constants.task import TaskStatus
from apps.production.events.versions import ReviewUnrouted
from apps.production.exceptions import InvalidTransition
from apps.production.models import Task, Version
from apps.production.services.default_reviewer import DefaultReviewerService
from apps.production.services.review_media import ReviewMediaService
from apps.production.services.status import StatusService
from apps.production.services.version import VersionService

NOT_YOURS = "Only the task's assignee submits its work."


class SubmissionService:
    @classmethod
    def submit(
        cls,
        *,
        actor: Any,
        task: Task,
        upload: Any = None,
        sequence: dict[str, Any] | None = None,
        storage: dict[str, Any] | None = None,
        notes: str = "",
        color_space: str = "",
        version_fields: dict[str, Any] | None = None,
    ) -> Version:
        """The new version, in Pending Review with ``actor`` as its artist.

        Exactly one of ``upload``, ``sequence`` (``name``, ``extension``, ``first_frame``,
        ``last_frame``) and ``storage`` (``path`` and, for a frame pattern, the frames).
        """
        if [upload is not None, sequence is not None, storage is not None].count(True) != 1:
            raise ValueError("submit takes exactly one source")
        if upload is not None:
            ReviewMediaService.check_upload(upload, color_space)  # before anything is locked
        with transaction.atomic():
            locked = Task.objects.select_for_update().get(pk=task.pk)
            if locked.assignee_id != actor.pk:  # pyright: ignore[reportAttributeAccessIssue]
                raise PermissionDenied(NOT_YOURS)
            if locked.status in (workflow.APPROVED, workflow.ARCHIVED):
                raise InvalidTransition(
                    {"status": [f"This task is {locked.status}; it takes no new work."]}
                )
            # CR-75 (Q-75-2): a task still without a reviewer gets its default, so someone is told
            reviewer = DefaultReviewerService.fill(locked, actor=actor)
            version = VersionService.create(
                user=actor,
                project=locked.project,
                task=locked,
                artist=actor,
                status=TaskStatus.PENDING_REVIEW.value,
                notes=notes,
                **(version_fields or {}),
            )
            StatusService.transition_status(
                actor=actor, entity=locked, to_status=TaskStatus.PENDING_REVIEW.value
            )
            if sequence is not None:
                ReviewMediaService.open_sequence(
                    actor=actor, version=version, color_space=color_space, **sequence
                )
            elif storage is not None:
                ReviewMediaService.open_from_path(
                    actor=actor, version=version, color_space=color_space, **storage
                )
            else:
                ReviewMediaService.upload(
                    actor=actor, version=version, upload=upload, color_space=color_space
                )
            if reviewer is None:
                cls._unrouted(actor=actor, version=version, project=locked.project)
        return version

    @staticmethod
    def _unrouted(*, actor: Any, version: Version, project: Any) -> None:
        """Tell who can route it (CR-94): the bus delivers after commit; the fan-out drops the artist."""
        people = {
            str(user_id)
            for user_id in (
                project.coordinator_id,
                project.cg_supervisor_id,
                project.supervisor_id,
            )
            if user_id is not None
        }
        if not people:
            return
        default_event_bus.publish(
            ReviewUnrouted(
                version_id=str(version.pk),
                project_id=str(project.pk),
                actor_id=str(actor.pk),
                recipient_ids=sorted(people),
            )
        )
