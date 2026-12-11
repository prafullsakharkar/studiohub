"""
Version events (CR-86, D-62).

Published by ``VersionCheckService`` and dispatched after commit by the core event bus. Payloads carry
ids only. The in-app notifications subscribe.
"""

from __future__ import annotations

from apps.core.events.base import DomainEvent


class VersionChecked(DomainEvent):
    """
    A lead passed a version on for approval: its task's reviewer is now ``reviewer_id``.

    Payload: ``version_id``, ``project_id``, ``reviewer_id``, ``actor_id``.
    """
