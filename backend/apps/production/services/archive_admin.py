"""
Restore and permanent delete from the Archived items page (CR-68).

A permanent delete removes an archived record and everything under it, live or archived, in one
transaction: the tree of ``archive_cascade.tree`` first, deepest kind first, then every row any of
them still protects (delivery version refs and their files, published files, publish items, review
media, ...), found by Django's delete collector and removed before the row it protects. Nothing above
the record is touched: a delivery loses the versions it carried, never itself.

Database rows only: files on studio storage stay where they are. One audit entry per permanent
delete, with the counts.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from django.db import DEFAULT_DB_ALIAS, router, transaction
from django.db.models.deletion import Collector, ProtectedError, RestrictedError
from rest_framework.exceptions import ValidationError

from apps.production.selectors.archive_admin import ARCHIVE_TYPES
from apps.production.services.archive_cascade import CASCADE_MODELS, cascade_models, tree

#: how deep protected rows may nest before the delete gives up (a cycle, never a real tree)
_MAX_DEPTH = 25


def _service(kind: str) -> Any:
    from apps.production.services.asset import AssetService
    from apps.production.services.episode import EpisodeService
    from apps.production.services.project import ProjectService
    from apps.production.services.sequence import SequenceService
    from apps.production.services.shot import ShotService
    from apps.production.services.task import TaskService

    return {
        "project": ProjectService,
        "episode": EpisodeService,
        "sequence": SequenceService,
        "shot": ShotService,
        "asset": AssetService,
        "task": TaskService,
    }[kind]


def _delete_rows(model: Any, ids: list[Any], counts: Counter[str], depth: int = 0) -> None:
    """Delete ``model`` rows ``ids`` and what cascades from them, protected rows first."""
    if depth > _MAX_DEPTH:
        raise RuntimeError("Permanent delete: protected rows nest too deep (a cycle?).")
    using = router.db_for_write(model) or DEFAULT_DB_ALIAS
    while True:
        rows = list(model._base_manager.using(using).filter(pk__in=ids))
        if not rows:
            return
        collector = Collector(using=using, origin=None)
        try:
            collector.collect(rows)  # pyright: ignore[reportArgumentType]  # django-stubs' protocol
        except (ProtectedError, RestrictedError) as exc:
            blockers = (
                exc.protected_objects if isinstance(exc, ProtectedError) else exc.restricted_objects
            )
            grouped: dict[Any, list[Any]] = defaultdict(list)
            for blocker in blockers:
                grouped[type(blocker)].append(blocker.pk)
            for blocker_model, blocker_ids in grouped.items():
                _delete_rows(blocker_model, blocker_ids, counts, depth + 1)
            continue
        _, deleted = collector.delete()
        counts.update({label: n for label, n in deleted.items() if n})
        return


class ArchiveAdminService:
    @staticmethod
    def restore(kind: str, instance: Any, *, user: Any = None) -> Any:
        """The entity's own restore (exact batch, parent check), then its status out of Archived."""
        from apps.production.constants import workflow
        from apps.production.services.status import StatusService

        if not instance.is_deleted:
            raise ValidationError({"detail": ["This record is not archived."]})
        with transaction.atomic():
            restored = _service(kind).restore(instance, user=user)
            if workflow.ENTITY_FOR_MODEL.get(type(restored).__name__):
                StatusService.restore_status(actor=user, entity=restored)
        return restored

    @classmethod
    def purge(
        cls, kind: str, instance: Any, *, user: Any = None, dry_run: bool = False
    ) -> dict[str, Any]:
        """
        Delete ``instance`` (archived) and everything under it for good; ``dry_run`` deletes nothing
        and answers the same counts.
        """
        if not instance.is_deleted:
            raise ValidationError({"detail": ["Archive it first."]})
        counts: Counter[str] = Counter()
        with transaction.atomic():
            if kind != "project":
                models = cascade_models()
                under = tree(instance, live_only=False)
                for name in reversed(CASCADE_MODELS):
                    if under.get(name):
                        _delete_rows(models[name], list(under[name]), counts)
            _delete_rows(type(instance), [instance.pk], counts)
            if dry_run:
                transaction.set_rollback(True)
            else:
                cls._audit(kind, instance, counts, user=user)
        return {
            "dry_run": dry_run,
            "total": sum(counts.values()),
            "counts": dict(sorted(counts.items())),
        }

    @staticmethod
    def _audit(kind: str, instance: Any, counts: Counter[str], *, user: Any) -> None:
        from apps.audit.models import AuditLog

        project_id = instance.pk if kind == "project" else getattr(instance, "project_id", None)
        AuditLog.objects.create(
            action=AuditLog.ACTION_DELETE,
            target_type=getattr(AuditLog, f"TARGET_{kind.upper()}", AuditLog.TARGET_PROJECT),
            target_id=str(instance.pk),
            target_name=f"{instance.code}"[:255],
            project_id=project_id,
            description=(
                f"Permanently deleted {ARCHIVE_TYPES[kind].lower()} {instance.code} and "
                f"{sum(counts.values()) - 1} rows under it."
            ),
            actor_id=getattr(user, "pk", None),
            metadata={"operation": "purge", "type": kind, "counts": dict(sorted(counts.items()))},
        )
