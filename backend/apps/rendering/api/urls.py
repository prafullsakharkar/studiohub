"""Rendering API URLs (docs/sync CR-111), mounted at ``rendering/``."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.rendering.api.viewsets import MusterConfigurationViewSet, RenderJobViewSet

app_name = "rendering"

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("jobs", RenderJobViewSet, basename="render-job")

urlpatterns = [
    path(
        "settings/",
        MusterConfigurationViewSet.as_view({"get": "retrieve", "patch": "partial_update"}),
        name="render-farm-settings",
    ),
    path(
        "settings/test/",
        MusterConfigurationViewSet.as_view({"post": "test"}),
        name="render-farm-settings-test",
    ),
    path("", include(router.urls)),
]
