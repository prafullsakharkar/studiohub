from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.events.bus import default_event_bus
from apps.core.services.business import BusinessService
from apps.production.events.timelogs import TimeApproved
from apps.production.exceptions import InvalidTransition, SeparationOfDuties, StatusConflict
from apps.production.models import Timelog
from apps.production.services.archive_cascade import ArchiveCascadeMixin
from apps.production.services.status import StatusService

#: why a log of ``bulk_approve`` was left alone (CR-88)
NOT_FOUND, NOT_SUBMITTED, OWN_TIME = "not_found", "not_submitted", "own_time"


class TimelogService(ArchiveCascadeMixin, BusinessService):
    model = Timelog

    @classmethod
    @transaction.atomic
    def bulk_approve(
        cls, *, actor, ids: Iterable[Any], reachable, has_permission=None, has_explicit=None
    ) -> dict[str, list[Any]]:
        """
        Approve the logs ``ids`` among ``reachable`` (the caller's reach), each through ``approve`` with its rules
        (CR-88, D-64). A log that cannot be approved is skipped with a reason and never stops the others:
        ``{"approved": [id, ...], "skipped": [{"id", "reason"}, ...]}``, in the order asked. Then one
        ``TimeApproved`` per person and project.
        """
        wanted = [str(pk) for pk in ids]
        found = {
            str(log.pk): log
            for log in reachable.filter(pk__in=wanted)
            .select_for_update(of=("self",))
            .order_by("pk")
        }
        approved: list[Timelog] = []
        skipped: list[dict[str, str]] = []
        for pk in wanted:
            log = found.get(pk)
            if log is None:
                skipped.append({"id": pk, "reason": NOT_FOUND})
                continue
            if log.status != "Submitted":
                skipped.append({"id": pk, "reason": NOT_SUBMITTED})
                continue
            try:
                with transaction.atomic():
                    cls.approve(
                        actor=actor,
                        timelog=log,
                        has_permission=has_permission,
                        has_explicit=has_explicit,
                    )
            except SeparationOfDuties:
                skipped.append({"id": pk, "reason": OWN_TIME})
            except (StatusConflict, InvalidTransition):
                skipped.append({"id": pk, "reason": NOT_SUBMITTED})
            else:
                approved.append(log)
        cls._announce(actor, approved)
        return {"approved": [str(log.pk) for log in approved], "skipped": skipped}

    @staticmethod
    def _announce(actor, approved: list[Timelog]) -> None:
        groups: dict[tuple[str, str], list[Timelog]] = {}
        for log in approved:
            groups.setdefault((str(log.person_id), str(log.project_id)), []).append(log)  # pyright: ignore[reportAttributeAccessIssue]
        for (person_id, project_id), logs in groups.items():
            newest = max(logs, key=lambda log: (log.date, log.created_at))
            default_event_bus.publish(
                TimeApproved(
                    person_id=person_id,
                    project_id=project_id,
                    task_id=str(newest.task_id) if newest.task_id else None,  # pyright: ignore[reportAttributeAccessIssue]
                    count=len(logs),
                    hours=str(sum((log.duration_hours for log in logs), Decimal(0))),
                    actor_id=str(actor.pk),
                )
            )

    @classmethod
    @transaction.atomic
    def approve(
        cls, *, actor, timelog, has_permission=None, has_explicit=None, override_reason=None
    ):
        """Submitted -> Approved by someone who did not log it; the first of two racing approvals wins."""
        StatusService.transition_status(
            actor=actor,
            entity=timelog,
            to_status="Approved",
            has_permission=has_permission,
            has_explicit=has_explicit,
            override_reason=override_reason,
            strict=True,
        )
        timelog.approved_by = actor
        timelog.approved_at = timezone.now()
        timelog.save(update_fields=["approved_by", "approved_at", "updated_at"])
        return timelog

    @classmethod
    @transaction.atomic
    def reject(
        cls, *, actor, timelog, reason, has_permission=None, has_explicit=None, override_reason=None
    ):
        """Submitted -> Rejected; the reason is required and kept with the history row."""
        reason = (reason or "").strip()
        if not reason:
            raise ValidationError(
                {"rejection_reason": ["A reason is required to reject a timelog."]}
            )
        StatusService.transition_status(
            actor=actor,
            entity=timelog,
            to_status="Rejected",
            reason=reason,
            has_permission=has_permission,
            has_explicit=has_explicit,
            override_reason=override_reason,
            strict=True,
        )
        timelog.rejection_reason = reason
        timelog.save(update_fields=["rejection_reason", "updated_at"])
        return timelog
