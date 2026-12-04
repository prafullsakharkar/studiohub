"""
The Archived items page (CR-68): every project's archived records, restore, permanent delete.

``production.purge`` on every route (platform-admin; superusers pass). No project membership is
consulted: the page is the platform's, not a project's.
"""

from __future__ import annotations

from typing import ClassVar

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.pagination import StandardPagination
from apps.core.permissions.base import IsAuthenticatedPermission
from apps.identity.permissions import HasPermission
from apps.production.api.serializers.actions import validated
from apps.production.api.serializers.archive_admin import (
    ArchivedRowSerializer,
    ArchiveListQuerySerializer,
    ArchivePurgeResultSerializer,
    ArchivePurgeSerializer,
    ArchiveTargetSerializer,
)
from apps.production.constants.permissions import ArchiveAdminPermissions
from apps.production.selectors.archive_admin import ArchiveAdminSelector
from apps.production.services.archive_admin import ArchiveAdminService


class _ArchiveAdminView(APIView):
    permission_classes = (IsAuthenticatedPermission, HasPermission)
    permission_map: ClassVar[dict[str, tuple[str, ...]]] = {}

    def get_permission_required(self):
        method = (self.request.method or "").lower()
        return self.permission_map.get("get" if method == "head" else method)

    @staticmethod
    def _target(body):
        instance = ArchiveAdminSelector.get_row(body["type"], body["id"])
        if instance is None:
            raise NotFound("Record not found.")
        return instance


class ArchiveListView(_ArchiveAdminView):
    """``GET /api/v1/production/archive/``: archived rows of every project, newest first."""

    permission_map: ClassVar[dict[str, tuple[str, ...]]] = {"get": (ArchiveAdminPermissions.PURGE,)}
    pagination_class = StandardPagination

    @extend_schema(
        parameters=[ArchiveListQuerySerializer], responses=ArchivedRowSerializer(many=True)
    )
    def get(self, request):
        query = validated(ArchiveListQuerySerializer, request.query_params)
        rows = ArchiveAdminSelector.rows(
            kind=query.get("type"),
            project_id=query.get("project_id"),
            search=(query.get("search") or "").strip() or None,
            archived_with=query.get("archived_with") or "self",
        )
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(rows, request, view=self)  # pyright: ignore[reportArgumentType]
        return paginator.get_paginated_response(ArchivedRowSerializer(page, many=True).data)


class ArchiveRestoreView(_ArchiveAdminView):
    """``POST /api/v1/production/archive/restore/`` ``{type, id}``."""

    permission_map: ClassVar[dict[str, tuple[str, ...]]] = {
        "post": (ArchiveAdminPermissions.PURGE,)
    }

    @extend_schema(request=ArchiveTargetSerializer, responses=ArchiveTargetSerializer)
    def post(self, request):
        body = validated(ArchiveTargetSerializer, request.data)
        restored = ArchiveAdminService.restore(body["type"], self._target(body), user=request.user)
        return Response({"type": body["type"], "id": str(restored.pk), "code": restored.code})


class ArchivePurgeView(_ArchiveAdminView):
    """``POST /api/v1/production/archive/purge/`` ``{type, id, dry_run}``: permanent delete."""

    permission_map: ClassVar[dict[str, tuple[str, ...]]] = {
        "post": (ArchiveAdminPermissions.PURGE,)
    }

    @extend_schema(request=ArchivePurgeSerializer, responses=ArchivePurgeResultSerializer)
    def post(self, request):
        body = validated(ArchivePurgeSerializer, request.data)
        result = ArchiveAdminService.purge(
            body["type"], self._target(body), user=request.user, dry_run=body["dry_run"]
        )
        return Response(result)
