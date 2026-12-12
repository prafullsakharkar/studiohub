"""
Version events (CR-86, D-62).

Published by ``VersionCheckService`` and ``SubmissionService`` (CR-94) and dispatched after commit by the core event bus. Payloads carry
ids only. The in-app notifications subscribe.
"""

from __future__ import annotations

from apps.core.events.base import DomainEvent


class VersionChecked(DomainEvent):
    """
    A lead passed a version on for approval: its task's reviewer is now ``reviewer_id``.

    Payload: ``version_id``, ``project_id``, ``reviewer_id``, ``actor_id``.
    """


class ReviewUnrouted(DomainEvent):
    """
    A version was submitted for review and its task has no reviewer (CR-94, Q-94-3): nobody's queue
    lists it. ``recipient_ids`` are the project's coordinator, CG supervisor and supervisor, as set.

    Payload: ``version_id``, ``project_id``, ``actor_id``, ``recipient_ids``.
    """
