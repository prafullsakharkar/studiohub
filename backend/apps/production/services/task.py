from django.db import transaction

from apps.core.events import default_event_bus
from apps.production.constants.task import TaskStatus
from apps.production.events.tasks import TaskAssigned
from apps.production.exceptions import InvalidTransition
from apps.production.models import Task
from apps.production.services.archive_cascade import ArchiveCascadeMixin
from apps.production.services.bulk import BulkOperationService
from apps.production.services.status import StatusService


def _publish_assigned(task, before_id, actor) -> None:
    """
    ``TaskAssigned`` when ``task`` now has an assignee other than ``before_id`` (RP-6, C-RP-24).

    Every route that sets an assignee goes through ``create``, ``update`` or ``assign_task`` below
    (single and bulk), so this is the one place the event is published.
    """
    after_id = task.assignee_id
    if after_id is None or after_id == before_id:
        return
    default_event_bus.publish(
        TaskAssigned(
            task_id=str(task.pk),
            project_id=str(task.project_id),
            from_assignee_id=str(before_id) if before_id else None,
            to_assignee_id=str(after_id),
            actor_id=str(actor.pk) if getattr(actor, "pk", None) else None,
        )
    )


class TaskService(ArchiveCascadeMixin, BulkOperationService):
    model = Task

    @classmethod
    @transaction.atomic
    def create(cls, *, user=None, **validated_data):
        if validated_data.get("reviewer") is None and validated_data.get("project") is not None:
            # CR-75: a task without a reviewer gets its project's default; a sent reviewer wins
            from apps.production.selectors.default_reviewer import ReviewerPicker

            reviewer = ReviewerPicker(validated_data["project"]).pick(
                task_type=validated_data.get("task_type"),
                department=validated_data.get("department", ""),
                assignee=validated_data.get("assignee"),
                asset=validated_data.get("asset") is not None,
            )
            if reviewer is not None:
                validated_data["reviewer"] = reviewer
        task = super().create(user=user, **validated_data)
        _publish_assigned(task, None, user)
        return task

    @classmethod
    @transaction.atomic
    def update(cls, instance, *, user=None, **validated_data):
        before_id = instance.assignee_id
        task = super().update(instance, user=user, **validated_data)
        _publish_assigned(task, before_id, user)
        return task

    @classmethod
    @transaction.atomic
    def assign_task(cls, *, actor, task, assignee=None, team=None):
        """
        Set the assignee and/or team of ``task``.

        The caller has already checked that ``assignee`` is an active member of
        the task's project (``validators.references.require_project_member``).
        """
        before_id = task.assignee_id
        fields = ["updated_at"]
        if assignee is not None:
            task.assignee = assignee
            fields.append("assignee")
        if team is not None:
            task.team = team
            fields.append("team")
        if getattr(actor, "is_authenticated", False):
            task.updated_by = actor
            fields.append("updated_by")
        task.save(update_fields=fields)
        _publish_assigned(task, before_id, actor)
        return task

    @classmethod
    @transaction.atomic
    def reopen(cls, *, actor, task, reason):
        """
        Send an approved task back to ``Retake``, with a reason (CR-71).

        The caller has already checked ``task.approve``. The status map does not list this move,
        so it is made here and nowhere else; the task's approved versions are not touched.
        """
        locked = Task.objects.select_for_update().get(pk=task.pk)
        if locked.status != TaskStatus.APPROVED:
            raise InvalidTransition({"status": ["Only an approved task can be reopened."]})
        return StatusService.transition_status(
            actor=actor,
            entity=task,
            to_status=TaskStatus.RETAKE.value,
            reason=reason,
            enforce=False,
        )
