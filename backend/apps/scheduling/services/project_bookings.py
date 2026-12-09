"""
A deleted project frees the people booked on it (CR-80, Q-80-1 = A, Q-80-2 = A, D-56).

Production calls these through the ``scheduling.project_bookings`` provider, inside the transaction
that deletes, restores or purges the project:

* ``release``: every live booking whose task or event belongs to the project and that ends after the
  delete is soft-deleted, whole, and tagged with the project. Bookings that ended before stay, so
  past weeks keep their figures.
* ``restore``: each booking tagged with the project comes back, unless a live booking now occupies
  its time (or its resource is gone); such a booking stays released, keeps its tag, and is logged.
* ``purge``: the bookings it released are deleted for good with the project.

Each booking is saved on its own, so the change log records it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import structlog
from django.db.models import Q

from apps.core.services.soft_delete import SoftDeleteService
from apps.scheduling.models import Resource, ResourceSchedule
from apps.scheduling.services.booking import BLOCKING_STATUSES, find_overlap

logger = structlog.get_logger(__name__)


def _of_project(project_id: Any) -> Q:
    return Q(task__project_id=project_id) | Q(event__project_id=project_id)


class ProjectBookingService:
    @staticmethod
    def release(project_id: Any, *, at: datetime, user: Any = None) -> list[Any]:
        """Release the project's bookings that end after ``at``; return their ids."""
        actor = user if getattr(user, "is_authenticated", False) else None
        released = []
        rows = ResourceSchedule.objects.filter(_of_project(project_id), end_time__gt=at)
        for booking in rows.order_by("start_time", "id"):
            booking.released_with_project = project_id
            booking.save(update_fields=["released_with_project"])
            SoftDeleteService.delete(booking, user=actor)
            released.append(booking.pk)
        return released

    @staticmethod
    def restore(project_id: Any) -> tuple[list[Any], list[Any]]:
        """Bring back the bookings the project released; return (restored ids, ids left out)."""
        rows = list(
            ResourceSchedule.all_objects.filter(
                released_with_project=project_id, is_deleted=True
            ).order_by("start_time", "id")
        )
        resource_ids = sorted({row.resource_id for row in rows}, key=str)
        # One order for every caller, as BookingService locks a resource before an overlap check.
        live = set(
            Resource.objects.select_for_update()
            .filter(pk__in=resource_ids)
            .order_by("pk")
            .values_list("pk", flat=True)
        )
        restored, left = [], []
        for booking in rows:
            blocking = booking.status in BLOCKING_STATUSES
            if booking.resource_id not in live or (
                blocking
                and find_overlap(booking.resource_id, booking.start_time, booking.end_time)
                is not None
            ):
                left.append(booking.pk)
                continue
            SoftDeleteService.restore(booking)
            booking.released_with_project = None
            booking.save(update_fields=["released_with_project"])
            restored.append(booking.pk)
        if left:
            logger.warning(
                "project_bookings_not_restored",
                project_id=str(project_id),
                booking_ids=[str(pk) for pk in left],
            )
        return restored, left

    @staticmethod
    def purge(project_id: Any) -> int:
        """Delete for good the bookings the project released; return how many."""
        rows = ResourceSchedule.all_objects.filter(released_with_project=project_id)
        count = rows.count()
        for booking in rows:
            SoftDeleteService.hard_delete(booking)
        return count
