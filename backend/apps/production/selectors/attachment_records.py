"""
What Production answers for ``apps.core.services.attachment_records`` (CR-52): versions, reviews, shots,
assets and tasks carry files, and whoever could ``GET`` the record sees them (its view code and the
narrowing of its own route, vendor and client members included).
"""

from __future__ import annotations

from typing import Any

from django.db.models import QuerySet

from apps.production.constants.permissions import (
    AssetPermissions,
    FilePermissions,
    ReviewPermissions,
    ShotPermissions,
    TaskPermissions,
    VersionPermissions,
)
from apps.production.models import Asset, Review, Shot, Task, Version
from apps.production.permissions.checks import user_has_permission_code
from apps.production.selectors.base import ProductionBaseSelector
from apps.production.selectors.notification_sources import as_request

RECORDS: dict[str, tuple[Any, str]] = {
    "Version": (Version, VersionPermissions.VIEW),
    "Review": (Review, ReviewPermissions.VIEW),
    "Shot": (Shot, ShotPermissions.VIEW),
    "Asset": (Asset, AssetPermissions.VIEW),
    "Task": (Task, TaskPermissions.VIEW),
}


class AttachmentRecords:
    entity_types = tuple(RECORDS)

    def readable_ids(self, user: Any, entity_type: str) -> QuerySet[Any]:
        """The ids of the live ``entity_type`` records ``user`` may open, as a subquery."""
        model, code = RECORDS[entity_type]
        rows = model.objects.all()
        if not user_has_permission_code(user, code):
            return rows.none().values("pk")
        return ProductionBaseSelector.scope_by_project_membership(
            rows, request=as_request(user)
        ).values("pk")

    def may_delete_any(self, user: Any) -> bool:
        return user_has_permission_code(user, FilePermissions.DELETE)

    def person_name(self, user: Any) -> str:
        from apps.production.api.serializers.membership import _user_display_name

        return _user_display_name(user)
