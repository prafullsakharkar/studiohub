"""
Writing what the farm said into ``RenderJob`` rows (docs/sync CR-111).

``RenderJobService.apply`` takes one complete read of the farm's queue (every job it lists, as ``FarmJob``): each job
is created or brought up to date, and a row the read no longer lists is marked removed, not deleted. A job is linked
to its project and task while it has no task (``RenderJobLinker``), and to its owner's account while it has none
(Q-111-2: the artist the client read from the job's name, else the farm's login). Only fields that changed are
written; a job read without its details (``FarmJob.has_details``) keeps the ones it has.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, fields
from datetime import datetime
from typing import Any

from django.db import transaction

from apps.rendering.constants.status import FarmKind, LinkRule
from apps.rendering.domain.farm_job import DETAIL_FIELDS, FarmJob
from apps.rendering.models import RenderJob
from apps.rendering.services.linking import RenderJobLinker

#: the ``FarmJob`` fields copied as they are onto the row
_COPIED = tuple(
    field.name for field in fields(FarmJob) if field.name not in ("external_id", "has_details")
)


@dataclass
class ApplyResult:
    created: int = 0
    updated: int = 0
    removed: int = 0
    linked: int = 0


def owner_for(username: str) -> Any | None:
    """
    The active StudioHub account of a farm username (Q-111-2): the directory login with that username, case
    ignored; failing that, an account whose e-mail is the username. ``None`` when there is none.
    """
    from apps.identity.models import User
    from apps.identity.selectors.external_identity import ExternalIdentitySelector

    username = (username or "").strip()
    if not username:
        return None
    link = ExternalIdentitySelector.for_username(username)
    user = link.user if link is not None else None
    if user is None and "@" in username:
        user = User.objects.filter(email__iexact=username).first()
    if user is None or not user.is_active or getattr(user, "is_deleted", False):
        return None
    return user


class RenderJobService:
    @classmethod
    @transaction.atomic
    def apply(
        cls,
        jobs: Iterable[FarmJob],
        *,
        seen_at: datetime,
        farm: str = FarmKind.MUSTER,
        linker: RenderJobLinker | None = None,
    ) -> ApplyResult:
        result = ApplyResult()
        linker = linker or RenderJobLinker()
        existing = {
            row.external_id: row for row in RenderJob.objects.select_for_update().filter(farm=farm)
        }
        listed: set[str] = set()
        owners: dict[str, Any | None] = {}
        unchanged: list[Any] = []

        for job in jobs:
            external_id = str(job.external_id).strip()
            if not external_id or external_id in listed:
                continue
            listed.add(external_id)
            row = existing.get(external_id)
            created = row is None
            if row is None:
                row = RenderJob(farm=farm, external_id=external_id)
            changed: list[str] = []
            for name in _COPIED:
                if not job.has_details and name in DETAIL_FIELDS:
                    continue
                value = getattr(job, name)
                if name == "progress":
                    value = max(0, min(100, int(value or 0)))
                if getattr(row, name) != value:
                    setattr(row, name, value)
                    changed.append(name)
            if row.removed_at is not None:
                row.removed_at = None
                changed.append("removed_at")
            if row.owner_id is None or "owner_name" in changed:
                if row.owner_name not in owners:
                    owners[row.owner_name] = owner_for(row.owner_name)
                owner = owners[row.owner_name]
                if row.owner_id != getattr(owner, "pk", None):
                    row.owner = owner
                    changed.append("owner")
            if row.task_id is None:
                link = linker.link(
                    scene_file=row.scene_file,
                    output_folder=row.output_folder,
                    farm_project=row.farm_project,
                    farm_sequence=row.farm_sequence,
                    farm_shot=row.farm_shot,
                    farm_department=row.farm_department,
                )
                project_id = link.project_id if link else None
                task_id = link.task_id if link else None
                rule = link.rule if link else LinkRule.NONE
                if (row.project_id, row.task_id, row.link_rule) != (project_id, task_id, rule):
                    row.project_id, row.task_id, row.link_rule = project_id, task_id, rule
                    changed += ["project", "task", "link_rule"]
                    result.linked += task_id is not None
            if created:
                row.last_seen_at = seen_at
                row.save()
                result.created += 1
            elif changed:
                row.last_seen_at = seen_at
                row.save(update_fields=[*changed, "last_seen_at", "updated_at"])
                result.updated += 1
            else:
                unchanged.append(row.pk)

        if unchanged:
            # One write for the jobs the farm still lists as they were.
            RenderJob.objects.filter(pk__in=unchanged).update(last_seen_at=seen_at)
        gone = [
            row.pk
            for external_id, row in existing.items()
            if external_id not in listed and row.removed_at is None
        ]
        if gone:
            result.removed = RenderJob.objects.filter(pk__in=gone).update(removed_at=seen_at)
        return result
