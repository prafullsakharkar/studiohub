"""
Projects. CR-80 (D-56): deleting a project releases the bookings of its people from that moment
on, and restoring it brings them back; both go through ``ProjectLifecycle``, in the same
transaction, whatever route deletes or restores the project.
"""

from __future__ import annotations

from typing import Any

from django.utils import timezone

from apps.core import providers
from apps.core.services.business import BusinessService
from apps.production.models import Project

#: Scheduling's provider (``apps.scheduling.providers``); Production does not import Scheduling.
PROJECT_BOOKINGS = "scheduling.project_bookings"


def _bookings() -> Any:
    provider = providers.get(PROJECT_BOOKINGS)
    if provider is None:
        raise RuntimeError(f"The {PROJECT_BOOKINGS} provider is not registered.")
    return provider


class ProjectLifecycle:
    """What follows a project's delete, restore and permanent delete outside Production."""

    @staticmethod
    def deleted(project: Project, *, user: Any = None) -> list[Any]:
        return _bookings().release(project.pk, at=project.deleted_at or timezone.now(), user=user)

    @staticmethod
    def restored(project: Project) -> tuple[list[Any], list[Any]]:
        return _bookings().restore(project.pk)

    @staticmethod
    def purged(project: Project) -> int:
        return _bookings().purge(project.pk)


class ProjectService(BusinessService):
    model = Project

    @classmethod
    def after_delete(cls, instance, **kwargs):
        ProjectLifecycle.deleted(instance, user=kwargs.get("user"))
        return instance

    @classmethod
    def after_restore(cls, instance, **kwargs):
        ProjectLifecycle.restored(instance)
        return instance
