"""
Dailies session events (CR-90, D-66).

Published by ``SessionNotesService.send`` and dispatched after commit by the core event bus. The payload carries
what each person is told, read once in Production; the in-app notifications write it.
"""

from __future__ import annotations

from apps.core.events.base import DomainEvent


class SessionNotesReleased(DomainEvent):
    """
    The held decisions of a Dailies session were released.

    Payload: ``playlist_id``, ``playlist_name``, ``project_id``, ``actor_id`` (who made the newest decision), and
    ``notes``: ``[{"recipient_id", "target_type", "target_id", "items": [{"version_id", "version_code", "task_id",
    "task_code", "decision", "note", "frame_number"}]}]``, one per person.
    """
