"""
Dailies session notes (CR-90, D-66): decisions made in a session are held and each person is told once.

``hold`` records a decision sent with ``playlist_id`` (its per-decision notices were not written). ``send`` releases
a playlist's held decisions: Send notes to artists, or ``send_idle`` (beat, every 15 minutes) an hour after the
session's last decision, so no notice is lost (Q-90-2 = A).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.core.events.bus import default_event_bus
from apps.core.logging.logger import get_logger
from apps.production.events.sessions import SessionNotesReleased
from apps.production.models import Playlist, SessionDecision
from apps.production.selectors.session_notes import SessionNotesSelector

logger = get_logger("production")

#: how long after a session's last decision its notes go out by themselves
HOLD = timedelta(hours=1)


class SessionNotesService:
    @staticmethod
    def hold(
        *,
        actor: Any,
        playlist: Playlist,
        version: Any,
        decision: str,
        note: str,
        frame_number: int | None,
        part_ids: list[str],
    ) -> SessionDecision:
        """Record a decision of ``playlist``'s session; a held one on the same version is replaced."""
        row, _ = SessionDecision.objects.update_or_create(
            playlist=playlist,
            version=version,
            sent_at=None,
            defaults={
                "project_id": playlist.project_id,  # pyright: ignore[reportAttributeAccessIssue]
                "decision": decision,
                "note": note,
                "frame_number": frame_number if note else None,
                "part_ids": [str(pk) for pk in part_ids],
                "actor": actor,
                "decided_at": timezone.now(),
            },
        )
        return row

    @staticmethod
    def waiting(playlist: Any) -> int:
        """How many decisions of ``playlist`` are held."""
        return SessionDecision.objects.filter(playlist=playlist, sent_at__isnull=True).count()

    @classmethod
    @transaction.atomic
    def send(cls, playlist_id: Any) -> dict[str, int]:
        """Release the held decisions of a playlist: ``{"decisions", "people"}`` (0 and 0 when none)."""
        rows = list(
            SessionDecision.objects.select_for_update(of=("self",))
            .filter(playlist_id=playlist_id, sent_at__isnull=True)
            .select_related("version", "version__task", "playlist")
            .order_by("decided_at")
        )
        if not rows:
            return {"decisions": 0, "people": 0}
        SessionDecision.objects.filter(pk__in=[row.pk for row in rows]).update(
            sent_at=timezone.now()
        )
        notes = SessionNotesSelector.notes(rows)
        newest = rows[-1]
        default_event_bus.publish(
            SessionNotesReleased(
                playlist_id=str(newest.playlist_id),  # pyright: ignore[reportAttributeAccessIssue]
                playlist_name=newest.playlist.name,
                project_id=str(newest.project_id),  # pyright: ignore[reportAttributeAccessIssue]
                actor_id=str(newest.actor_id) if newest.actor_id else None,  # pyright: ignore[reportAttributeAccessIssue]
                notes=notes,
            )
        )
        return {"decisions": len(rows), "people": len(notes)}

    @classmethod
    def send_idle(cls, now: datetime | None = None) -> int:
        """Release every session idle for ``HOLD``; the number of sessions released."""
        cutoff = (now or timezone.now()) - HOLD
        idle = (
            SessionDecision.objects.filter(sent_at__isnull=True)
            .order_by()
            .values("playlist_id")
            .annotate(last=Max("decided_at"))
            .filter(last__lte=cutoff)
            .values_list("playlist_id", flat=True)
        )
        released = 0
        for playlist_id in list(idle):
            try:
                released += 1 if cls.send(playlist_id)["decisions"] else 0
            except Exception:  # noqa: BLE001 - one session must never stop the others
                logger.exception("session_notes_failed", playlist_id=str(playlist_id))
        return released
