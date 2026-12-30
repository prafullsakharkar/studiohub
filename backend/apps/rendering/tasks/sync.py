"""
The Muster sync, every minute from beat (docs/sync CR-111, Q-111-3).

Does nothing while the sync is off. A lock in the cache keeps a slow read from overlapping the next one: a run
that finds it taken returns at once.
"""

from __future__ import annotations

from typing import Any

from celery import shared_task
from django.core.cache import cache

from apps.rendering.services.sync import MusterSyncService

LOCK_KEY = "rendering:muster-sync"
#: longer than any sync should take; a worker that dies holding the lock frees it after this
LOCK_SECONDS = 10 * 60


@shared_task(name="rendering.sync_muster", ignore_result=True)
def sync_muster() -> dict[str, Any] | None:
    if not cache.add(LOCK_KEY, "1", timeout=LOCK_SECONDS):
        return None
    try:
        return MusterSyncService.run()
    finally:
        cache.delete(LOCK_KEY)
