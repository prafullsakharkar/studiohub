from django.db import transaction

from apps.production.constants import workflow
from apps.production.constants.shot import ShotStatus
from apps.production.exceptions import InvalidTransition
from apps.production.models import Shot
from apps.production.services.archive_cascade import ArchiveCascadeMixin
from apps.production.services.bulk import BulkOperationService
from apps.production.services.status import StatusService


class ShotService(ArchiveCascadeMixin, BulkOperationService):
    model = Shot

    @classmethod
    @transaction.atomic
    def approve_shot(cls, *, actor, shot, has_permission=None, has_explicit=None):
        """
        Supervisor approval: status Approved, flag set, every pipeline step Approved. The status move
        refuses while a live task of the shot is not Approved (``StatusService``, CR-87, D-63).
        """
        StatusService.transition_status(
            actor=actor,
            entity=shot,
            to_status="Approved",
            has_permission=has_permission,
            has_explicit=has_explicit,
            strict=True,
        )
        shot.supervisor_approved = True
        if shot.pipeline:
            shot.pipeline = dict.fromkeys(shot.pipeline, "Approved")
        shot.save(update_fields=["supervisor_approved", "pipeline", "updated_at"])
        return shot

    @classmethod
    @transaction.atomic
    def reopen(cls, *, actor, shot, reason):
        """
        Send an approved shot back to ``Retake``, with a reason (CR-76, D-52).

        The caller has already checked ``shot.approve``. The status map does not list this move, so
        it is made here (and by ``StatusFollowService``) and nowhere else; the shot's tasks and
        versions are not touched.
        """
        locked = Shot.objects.select_for_update().get(pk=shot.pk)
        if locked.status != workflow.APPROVED:
            raise InvalidTransition({"status": ["Only an approved shot can be reopened."]})
        StatusService.transition_status(
            actor=actor,
            entity=locked,
            to_status=ShotStatus.RETAKE.value,
            reason=reason,
            enforce=False,
        )
        locked.supervisor_approved = False
        locked.save(update_fields=["supervisor_approved", "updated_at"])
        return locked
