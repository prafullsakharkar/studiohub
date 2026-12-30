"""
Reading the Muster farm into StudioHub (docs/sync CR-111): the sync beat runs every minute, and the connection test.

One sync, while the configuration is on:

1. sign in and read the templates and the queue (``JOB_FIELDS``, about 5 MB at the studio);
2. keep the render jobs of the followed projects (``muster_mapping.follows``);
3. for those StudioHub does not have yet, read the ``attributes`` (scene file, frames, output) of the queue from the
   first of them to its end (the queue is oldest first, so new jobs are at the end). One the answer leaves out (it
   changed in between) waits for the next sync;
4. ``RenderJobService.apply`` the rest; a job StudioHub has keeps its details.

A failure writes no job and leaves ``last_sync_error`` (a fixed sentence); a sync that worked clears it and sets
``last_synced_at``. A queue with no entries at all while StudioHub holds jobs is taken as a bad answer, not as every
job removed.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import asdict
from typing import Any, Protocol

from django.utils import timezone

from apps.rendering.constants.status import FarmKind
from apps.rendering.models import MusterConfiguration, RenderJob
from apps.rendering.services import muster_mapping
from apps.rendering.services.configuration import MusterConfigurationService
from apps.rendering.services.jobs import RenderJobService
from apps.rendering.services.muster_client import REASONS, MusterClient, MusterFault
from apps.rendering.services.secret import FarmSecretUnavailable

logger = logging.getLogger(__name__)


class FarmClient(Protocol):
    """What the sync asks of a farm client (``MusterClient``; a stand-in in the tests)."""

    def sign_in(self) -> None: ...

    def templates(self) -> dict[int, str]: ...

    def jobs(self, *, top: int | None = None) -> list[dict[str, Any]]: ...

    def attributes(self, *, skip: int, top: int) -> dict[str, dict[str, Any]]: ...


ClientFactory = Callable[[MusterConfiguration], FarmClient]

SECRET_UNAVAILABLE = (
    "The farm password cannot be read: RENDER_FARM_ENCRYPTION_KEY is missing or changed."
)


def _record(config: MusterConfiguration, **fields: Any) -> None:
    MusterConfiguration.objects.filter(pk=config.pk).update(**fields)


class MusterSyncService:
    @classmethod
    def run(cls, *, now=None, client_factory: ClientFactory | None = None) -> dict[str, Any] | None:
        """One sync; ``None`` when the sync is off, else what it did (``ApplyResult`` and ``kept``) or ``error``."""
        config = MusterConfigurationService.active()
        if config is None:
            return None
        now = now or timezone.now()
        projects = frozenset(code.upper() for code in config.projects or ())
        try:
            client = (client_factory or MusterClient.from_configuration)(config)
            client.sign_in()
            templates = client.templates()
            queue = client.jobs()
            if not queue and RenderJob.objects.filter(farm=FarmKind.MUSTER).exists():
                raise MusterFault("bad_answer")
            followed = [
                (position, job)
                for position, job in enumerate(queue)
                if muster_mapping.follows(job, projects) and "jobId" in job
            ]
            ids = [str(job["jobId"]) for _, job in followed]
            known = set(
                RenderJob.objects.filter(farm=FarmKind.MUSTER, external_id__in=ids).values_list(
                    "external_id", flat=True
                )
            )
            new_positions = [
                position for position, job in followed if str(job["jobId"]) not in known
            ]
            attributes: dict[str, dict[str, Any]] = {}
            if new_positions:
                first = new_positions[0]
                attributes = client.attributes(skip=first, top=len(queue) - first)
        except MusterFault as fault:
            logger.warning("rendering: the Muster sync failed [%s]", fault.reason)
            _record(config, last_sync_error=REASONS[fault.reason][:255])
            return {"error": fault.reason}
        except FarmSecretUnavailable:
            logger.warning("rendering: the Muster sync cannot read the farm password")
            _record(config, last_sync_error=SECRET_UNAVAILABLE[:255])
            return {"error": "secret_unavailable"}

        jobs = []
        for _, job in followed:
            external_id = str(job["jobId"])
            if external_id in known:
                jobs.append(muster_mapping.to_farm_job(job, None, templates))
            elif external_id in attributes:
                jobs.append(muster_mapping.to_farm_job(job, attributes[external_id], templates))
        result = RenderJobService.apply(jobs, seen_at=now, farm=FarmKind.MUSTER)
        _record(config, last_synced_at=now, last_sync_error="")
        outcome = {**asdict(result), "kept": len(jobs), "details_read": len(attributes)}
        logger.info("rendering: Muster sync %s", outcome)
        return outcome

    @classmethod
    def test_connection(cls, *, client_factory: ClientFactory | None = None) -> dict[str, Any]:
        """
        Sign in with the saved settings and read one queue entry. A pass is remembered (it allows turning the sync
        on) until a connection setting changes; a failure forgets the last pass.
        """
        config = MusterConfigurationService.get()
        if not config.base_url or not config.username or not config.password:
            return {"ok": False, "detail": "Save the address, the username and the password first."}
        try:
            client = (client_factory or MusterClient.from_configuration)(config)
            client.sign_in()
            client.jobs(top=1)
        except MusterFault as fault:
            _record(config, last_tested_at=None)
            logger.warning("rendering: the Muster connection test failed [%s]", fault.reason)
            return {"ok": False, "reason": fault.reason, "detail": REASONS[fault.reason]}
        except FarmSecretUnavailable:
            _record(config, last_tested_at=None)
            return {"ok": False, "reason": "secret_unavailable", "detail": SECRET_UNAVAILABLE}
        now = timezone.now()
        _record(config, last_tested_at=now)
        return {"ok": True, "detail": "Signed in and read the queue.", "tested_at": now.isoformat()}
