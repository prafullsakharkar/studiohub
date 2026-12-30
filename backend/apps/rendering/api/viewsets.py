"""
Rendering API (docs/sync CR-111), mounted at ``rendering/``. Read only: nothing here writes to the farm.

* ``GET jobs/``, ``GET jobs/{id}/``: open to everyone signed in; ``RenderJobSelector`` decides which rows
  (Q-111-5). The list pages (CR-113): ``{count, next, previous, results}``, 25 a page by default.
* ``GET``/``PATCH settings/``: the Muster connection, ``render.farm.manage``.
* ``POST settings/test/``: sign in with the saved settings and read one queue entry, ``render.farm.manage``; always
  200, with ``ok``, ``detail`` and, on a failure, ``reason`` (``muster_client.REASONS``).
"""

from __future__ import annotations

from typing import Any

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from apps.core.api.pagination import StandardPagination
from apps.core.api.viewsets.base import BaseViewSet
from apps.core.api.viewsets.platform_crud import PlatformReadViewSet
from apps.core.permissions.base import IsAuthenticatedPermission
from apps.identity.permissions import HasPermission
from apps.rendering.api.filtersets import RenderJobFilterSet
from apps.rendering.api.serializers import MusterConfigurationSerializer, RenderJobSerializer
from apps.rendering.constants.permissions import RenderPermissions
from apps.rendering.selectors import RenderJobSelector
from apps.rendering.services.configuration import MusterConfigurationService
from apps.rendering.services.sync import MusterSyncService


class RenderJobViewSet(PlatformReadViewSet):  # pyright: ignore[reportMissingTypeArgument]
    selector_class = RenderJobSelector
    permission_classes = (IsAuthenticatedPermission, HasPermission)
    serializer_map = {"list": RenderJobSerializer, "retrieve": RenderJobSerializer}
    # Open to everyone signed in: the selector narrows the rows.
    permission_map: dict[str, tuple[str, ...]] = {"list": (), "retrieve": ()}
    filterset_class = RenderJobFilterSet
    # CR-113: thousands of jobs per project, so the list pages like the other lists (Q-113-1: 25 by default).
    pagination_class = StandardPagination
    search_fields = ("name", "external_id", "owner_name", "task__code", "task__shot__code")
    ordering_fields = ("submitted_at", "started_at", "finished_at", "status", "progress", "name")
    ordering = ("-submitted_at",)


class MusterConfigurationViewSet(BaseViewSet):  # pyright: ignore[reportMissingTypeArgument]
    permission_classes = (IsAuthenticatedPermission, HasPermission)
    serializer_class = MusterConfigurationSerializer
    permission_map: dict[str, tuple[str, ...]] = {
        "retrieve": (RenderPermissions.FARM_MANAGE,),
        "partial_update": (RenderPermissions.FARM_MANAGE,),
        "test": (RenderPermissions.FARM_MANAGE,),
    }

    @extend_schema(responses=MusterConfigurationSerializer)
    def retrieve(self, request, *args: Any, **kwargs: Any):
        return Response(MusterConfigurationSerializer(MusterConfigurationService.get()).data)

    @extend_schema(request=MusterConfigurationSerializer, responses=MusterConfigurationSerializer)
    def partial_update(self, request, *args: Any, **kwargs: Any):
        serializer = MusterConfigurationSerializer(
            MusterConfigurationService.get(), data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        config = MusterConfigurationService.update(
            actor=request.user, data=dict(serializer.validated_data)
        )
        return Response(MusterConfigurationSerializer(config).data)

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    def test(self, request, *args: Any, **kwargs: Any):
        return Response(MusterSyncService.test_connection())
