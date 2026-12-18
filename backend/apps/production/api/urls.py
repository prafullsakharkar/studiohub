"""
Production API URLs — mounted at /api/v1/ (top-level) to match frontend contract:

/api/v1/projects/
/api/v1/shots/
/api/v1/assets/
"""

from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.production.api.views.archive_admin import (
    ArchiveListView,
    ArchivePurgeView,
    ArchiveRestoreView,
)
from apps.production.api.views.review_media_stream import ReviewMediaStreamView
from apps.production.api.viewsets.analytics import (
    AnalyticsDepartmentsView,
    AnalyticsKpisView,
    AnalyticsQueryView,
)
from apps.production.api.viewsets.asset import AssetViewSet
from apps.production.api.viewsets.editorial_track import EditorialTrackViewSet
from apps.production.api.viewsets.episode import EpisodeViewSet
from apps.production.api.viewsets.media import MediaViewSet
from apps.production.api.viewsets.playlist import PlaylistViewSet
from apps.production.api.viewsets.project import ProjectViewSet
from apps.production.api.viewsets.review import ReviewViewSet
from apps.production.api.viewsets.review_media import ReviewMediaViewSet
from apps.production.api.viewsets.scheduling import (
    AutomationAuditLogsView,
    AutomationRuleDetailView,
    AutomationRulesView,
)
from apps.production.api.viewsets.sequence import SequenceViewSet
from apps.production.api.viewsets.shot import ShotViewSet
from apps.production.api.viewsets.show import ShowViewSet
from apps.production.api.viewsets.task import TaskViewSet
from apps.production.api.viewsets.task_template import TaskTemplateViewSet
from apps.production.api.viewsets.timelog import TimelogViewSet
from apps.production.api.viewsets.version import VersionViewSet
from apps.production.api.viewsets.workflow import WorkflowViewSet

router = DefaultRouter()

router.register(r"projects", ProjectViewSet, basename="project")
router.register(r"shots", ShotViewSet, basename="shot")
router.register(r"assets", AssetViewSet, basename="asset")
router.register(r"tasks", TaskViewSet, basename="task")
router.register(r"timelogs", TimelogViewSet, basename="timelog")
router.register(r"versions", VersionViewSet, basename="version")
router.register(r"reviews", ReviewViewSet, basename="review")
router.register(r"sequences", SequenceViewSet, basename="sequence")
router.register(r"episodes", EpisodeViewSet, basename="episode")
router.register(r"media", MediaViewSet, basename="media")
router.register(r"review-media", ReviewMediaViewSet, basename="review-media")
router.register(r"playlists", PlaylistViewSet, basename="playlist")
router.register(r"workflows", WorkflowViewSet, basename="workflow")
router.register(r"task-templates", TaskTemplateViewSet, basename="task-template")
router.register(r"editorial/tracks", EditorialTrackViewSet, basename="editorial-track")
router.register(r"shows", ShowViewSet, basename="show")

app_name = "production"

urlpatterns = router.urls + [
    # Review media playback (C-RP-21): a signed link, no Authorization header.
    path(
        "review-media/<uuid:pk>/<str:output>/",
        ReviewMediaStreamView.as_view(),
        name="review-media-stream",
    ),
    # Automation (bare array, outside workflows)
    path("automations/rules/", AutomationRulesView.as_view(), name="automation-rules-list"),
    path("automations/rules/<str:pk>/", AutomationRuleDetailView.as_view(), name="automation-rules-detail"),
    path("automations/audit-logs/", AutomationAuditLogsView.as_view(), name="automation-audit-logs"),
    # Analytics
    path("analytics/kpis/", AnalyticsKpisView.as_view(), name="analytics-kpis"),
    path("analytics/departments/", AnalyticsDepartmentsView.as_view(), name="analytics-departments"),
    path("analytics/query/", AnalyticsQueryView.as_view(), name="analytics-query"),
    # Archived items page (CR-68): platform admins restore or permanently delete.
    path("production/archive/", ArchiveListView.as_view(), name="archive-list"),
    path("production/archive/restore/", ArchiveRestoreView.as_view(), name="archive-restore"),
    path("production/archive/purge/", ArchivePurgeView.as_view(), name="archive-purge"),
]
