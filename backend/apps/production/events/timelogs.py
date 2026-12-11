"""
Time log events (CR-88, D-64).

Published by ``TimelogService.bulk_approve`` and dispatched after commit by the core event bus. Payloads carry ids
and figures only. The in-app notifications subscribe.
"""

from __future__ import annotations

from apps.core.events.base import DomainEvent


class TimeApproved(DomainEvent):
    """
    Some of one person's time on one project was approved in one action.

    Payload: ``person_id``, ``project_id``, ``task_id`` (the task of the newest approved log, where the notice
    points), ``count``, ``hours`` (a decimal string), ``actor_id``.
    """
