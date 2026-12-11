"""
Project-scoped nested API for the frontend contract.

Mount: /api/organizations/projects/<project>/...

Matches ``projectScopedApi.ts`` (no /v1/, slashless sub-paths):

    members (GET list + POST create)
    summary | sequences | shots | tasks | assets | versions | reviews
    editorial | notes (GET list + POST create) | deliveries
    schedule | resources | pipeline | files | activity

``<project>`` accepts id/code (unknown or non-member values 404 with
``{detail}``).

Entity lists reuse the flat viewsets' selector + filterset + search +
ordering + pagination machinery so shapes and query params are identical to
the top-level endpoints, additionally constrained to the URL project.
Authorization: the permission code of the matching flat endpoint AND a
project membership (or platform admin). An unknown project and a project the
caller is not a member of both answer 404. The project boundary is always
enforced server-side.
"""

from __future__ import annotations

import contextlib
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any, ClassVar, cast

from django.http import Http404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.constants.permissions import AuditPermissions
from apps.audit.filters.activity import ActivityFilter
from apps.audit.serializers.activity import ActivitySerializer
from apps.core.api.pagination import StandardPagination
from apps.core.permissions.base import IsAuthenticatedPermission
from apps.identity.permissions import HasPermission
from apps.production.api.filtersets.priority import PriorityOrderingFilter
from apps.production.api.serializers.asset.list import AssetListSerializer
from apps.production.api.serializers.editorial import EditorialCutSerializer
from apps.production.api.serializers.media.list import MediaListSerializer
from apps.production.api.serializers.membership import (
    ProjectMembershipCreateSerializer,
    ProjectMembershipSerializer,
    ProjectMembershipUpdateSerializer,
)
from apps.production.api.serializers.project.detail import ProjectDetailSerializer
from apps.production.api.serializers.review.list import ReviewListSerializer
from apps.production.api.serializers.sequence.list import SequenceListSerializer
from apps.production.api.serializers.shot.list import ShotListSerializer
from apps.production.api.serializers.task.list import TaskListSerializer
from apps.production.api.serializers.version.list import VersionListSerializer
from apps.production.api.viewsets.asset import AssetViewSet
from apps.production.api.viewsets.media import MediaViewSet
from apps.production.api.viewsets.review import ReviewViewSet
from apps.production.api.viewsets.sequence import SequenceViewSet
from apps.production.api.viewsets.shot import ShotViewSet
from apps.production.api.viewsets.task import TaskViewSet
from apps.production.api.viewsets.version import VersionViewSet
from apps.production.constants.permissions import (
    AssetPermissions,
    EditorialTrackPermissions,
    MediaPermissions,
    ProjectPermissions,
    ReviewPermissions,
    SchedulingPermissions,
    SequencePermissions,
    ShotPermissions,
    TaskPermissions,
    VersionPermissions,
)
from apps.production.models import (
    Project,
    ProjectMembership,
    Task,
    Workflow,
)
from apps.production.permissions.checks import has_permission_code
from apps.production.selectors.asset import AssetSelector
from apps.production.selectors.dashboard import ProjectDashboardSelector
from apps.production.selectors.delivery_figures import DELIVERY_VIEW, delivery_figures
from apps.production.selectors.media import MediaSelector
from apps.production.selectors.project import ProjectSelector
from apps.production.selectors.project_scoped import (
    EditorialCutSelector,
    ProjectMembershipSelector,
)
from apps.production.selectors.review import ReviewSelector
from apps.production.selectors.rollups import TaskHoursSelector
from apps.production.selectors.schedule_milestones import project_milestones
from apps.production.selectors.sequence import SequenceSelector
from apps.production.selectors.shot import ShotSelector
from apps.production.selectors.task import TaskSelector
from apps.production.selectors.version import VersionReadSelector
from apps.production.services.project_scoped import (
    UNSET,
    ProjectMembershipService,
)

# Contractual display constants mirrored from the frontend mock
# (pipeline tab scaffolding; project fields themselves are real data).
DCC_INTEGRATIONS = [
    {"name": "Foundry Nuke Studio", "version": "15.1v2", "plugin": "StudioHub NukeBridge 2.4"},
    {"name": "SideFX Houdini", "version": "20.5", "plugin": "StudioHub SolarisUSD 3.1"},
    {"name": "Autodesk Maya", "version": "2025", "plugin": "StudioHub MayaSync 2.0"},
    {"name": "Epic Unreal Engine", "version": "5.4.3", "plugin": "StudioHub LiveLink 1.8"},
]
USD_SCHEMA_VERSION = "23.11"
OCIO_CONFIG = "/studio/configs/aces_1.2/config.ocio"


class ProjectScopeMixin:
    """Resolve <project> from the URL and enforce membership gating."""

    project_url_kwarg = "project_id"

    #: Whether an external (vendor/client) member may use this view. Off by default: such a view
    #: summarizes or lists the project as a whole. The entity lists turn it on because they narrow
    #: every row with ``scope_by_project_membership``.
    external_allowed: ClassVar[bool] = False

    project: Any = None
    # Mixin contract: provided by the APIView this mixin is combined with.
    # Annotations only, no runtime effect.
    request: ClassVar[Any]

    def initial(self, request, *args, **kwargs):
        # reportAttributeAccessIssue: super() is the combined APIView.
        super().initial(request, *args, **kwargs)  # pyright: ignore[reportAttributeAccessIssue]
        lookup = kwargs.get(self.project_url_kwarg)
        self.project = self._resolve_project(lookup)
        if not self._has_access(request):
            # Same answer as an unknown project: a non-member learns nothing
            # about which projects exist (ADR-0032 / ADR-0033 posture).
            raise Http404(f"Project {lookup} not found.")

    @staticmethod
    def _resolve_project(lookup):
        from django.core.exceptions import ValidationError as DjangoValidationError

        if not lookup:
            raise Http404("Project not found.")
        project = None
        try:
            project = Project.objects.filter(id=lookup).first()
        except (ValueError, TypeError, DjangoValidationError):
            project = None
        if project is None:
            project = Project.objects.filter(code__iexact=lookup).first()
        if project is None:
            raise Http404(f"Project {lookup} not found.")
        return project

    def _has_access(self, request):
        from apps.production.selectors.base import ProductionBaseSelector

        user = getattr(request, "user", None)
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        check = (
            ProductionBaseSelector.user_has_project_access
            if self.external_allowed
            else ProductionBaseSelector.user_has_full_project_access
        )
        return check(request=request, project=self.project)

    def _require_member_management(self, request):
        """
        Adding project members is privileged: superusers, holders of a
        global ADMIN-priority identity role, or the person who created the
        project (D-14). Plain project members cannot grow project access.
        """
        from rest_framework.exceptions import PermissionDenied

        from apps.production.selectors.base import ProductionBaseSelector

        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_superuser", False):
            return
        if user is not None and ProductionBaseSelector._has_global_admin_role(user):
            return
        project = getattr(self, "project", None)
        if (
            user is not None
            and project is not None
            and getattr(project, "created_by_id", None) is not None
            and project.created_by_id == getattr(user, "pk", None)
        ):
            return
        raise PermissionDenied("Only platform admins or the project's creator may manage project members.")


class ProjectScopedAPIView(ProjectScopeMixin, APIView):
    """
    Authorization is two layers: the ``permission_map`` code for the HTTP
    method (checked first, independent of the project, so it reveals nothing
    about which projects exist) and then project membership (404 otherwise).
    A method without a ``permission_map`` entry is denied.
    """

    permission_classes = (IsAuthenticatedPermission, HasPermission)
    permission_map: ClassVar[dict[str, tuple[str, ...]]] = {}

    def get_permission_required(self):
        method = (self.request.method or "").lower()
        if method == "head":
            method = "get"
        return self.permission_map.get(method)

    # -- shared list machinery -------------------------------------------
    # Reuses the flat viewsets' filterset + search + ordering + pagination
    # so project-scoped lists behave identically to the top-level endpoints.

    def _entity_list(
        self,
        *,
        selector_cls,
        serializer_cls,
        filterset_cls=None,
        filterset_fields=None,
        search_fields=(),
        ordering_fields=(),
        ordering=None,
        page_context=None,
    ):
        """``page_context(rows)``, when given, adds to the serializer context of the rows served."""
        from django.db.models import QuerySet as DjangoQuerySet

        qs: DjangoQuerySet[Any] = selector_cls.get_queryset(
            request=self.request, view=self
        ).filter(project=self.project)
        from apps.production.selectors.base import ProductionBaseSelector

        qs = ProductionBaseSelector.scope_by_project_membership(qs, request=self.request)
        shim = cast(
            Any,
            SimpleNamespace(
                filterset_class=filterset_cls,
                filterset_fields=filterset_fields,
                search_fields=search_fields,
                ordering_fields=ordering_fields,
                ordering=ordering,
            ),
        )
        qs = DjangoFilterBackend().filter_queryset(self.request, qs, shim)
        qs = SearchFilter().filter_queryset(self.request, qs, shim)
        # CR-83 (D-59): an allowed ``priority`` term orders by urgency (the notes list)
        qs = PriorityOrderingFilter().filter_queryset(self.request, qs, shim)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, self.request, view=self)
        rows = page if page is not None else qs
        context: dict[str, Any] = {"request": self.request}
        if page_context is not None:
            rows = list(rows)
            context.update(page_context(rows))
        serializer = serializer_cls(rows, many=True, context=context)
        if page is not None:
            return paginator.get_paginated_response(serializer.data)
        return Response(serializer.data)


# ----------------------------------------------------------------------
# Members
# ----------------------------------------------------------------------


class ProjectMembersView(ProjectScopedAPIView):
    """
    GET {count, results[]} + POST create (201, 200 when already a member).

    The list is a whole-project view, with one exception (CR-92, D-68): an internal member whose membership is
    narrowed by department or show may list the active, internal members who share that narrowing, so a department
    lead sees who in the department is free. Adding a member still needs whole-project access.
    """

    permission_map = {"get": (ProjectPermissions.VIEW,), "post": (ProjectPermissions.UPDATE,)}

    #: The caller's narrowed memberships on the project, read once per request (CR-92).
    _narrowed_memberships: list[Any] | None = None

    def _has_access(self, request):
        if super()._has_access(request):
            return True
        return request.method in ("GET", "HEAD") and bool(self._narrowed(request))

    def _narrowed(self, request) -> list[Any]:
        if self._narrowed_memberships is None:
            self._narrowed_memberships = ProjectMembershipSelector.narrowed_on(
                getattr(request, "user", None), self.project
            )
        return self._narrowed_memberships

    def get(self, request, *args, **kwargs):
        from apps.production.selectors.base import ProductionBaseSelector

        qs = ProjectMembershipSelector.get_queryset(request=request, view=self).filter(project=self.project)
        if not ProductionBaseSelector.user_has_full_project_access(request=request, project=self.project):
            qs = ProjectMembershipSelector.sharing_narrowing(qs, memberships=self._narrowed(request))
        qs = qs.select_related("user", "user__profile", "project", "show").order_by("user__email")
        members = list(qs)
        # The members' names, for those whose profile has none, in one query (CR-57).
        from apps.masterdata.selectors.directory import PersonSelector

        person_names = PersonSelector.names_by_user([m.user.pk for m in members])
        data = ProjectMembershipSerializer(
            members, many=True, context={"request": request, "person_names": person_names}
        ).data
        return Response({"count": len(data), "results": data})

    def post(self, request, *args, **kwargs):
        from rest_framework import status as http_status

        self._require_member_management(request)
        serializer = ProjectMembershipCreateSerializer(
            data=request.data or {}, context={"request": request, "project": self.project}
        )
        serializer.is_valid(raise_exception=True)
        payload = cast(dict[str, Any], serializer.validated_data)
        user = ProjectMembershipService.resolve_user(
            user_ref=payload["userId"] or payload["user_id"] or "",
            email=payload["email"] or "",
        )
        if user is None:
            return Response(
                {"detail": "User not found."},
                status=http_status.HTTP_404_NOT_FOUND,
            )
        # CR-38: what the request does not name stays as it is for a person who is already a member (and takes the
        # service's defaults for a new one).
        role = payload.get("role") or None
        membership, created = ProjectMembershipService.add_member(
            project=self.project,
            user=user,
            role=role,
            roles=payload.get("roles") or ([role] if role else None),
            role_ref=payload.get("role_ref"),
            scope=payload.get("scope") or None,
            status=payload.get("status") or None,
            vendor_id=payload.get("vendor_id") or "",
            client_id=payload.get("client_id") or "",
            show=payload.get("show", UNSET),
        )
        data = ProjectMembershipSerializer(
            membership, context={"request": request}
        ).data
        return Response(
            data,
            status=http_status.HTTP_201_CREATED if created else http_status.HTTP_200_OK,
        )


class ProjectMemberDetailView(ProjectScopedAPIView):
    """
    ``PATCH`` / ``DELETE`` a member that is already on the project (CR-37). Managing members is as privileged as
    adding them. Nobody may take their OWN membership off the project through here (a creator could lock themselves
    out); a member bound to a show or a department never reaches this route (full project access is required).
    """

    permission_map = {"patch": (ProjectPermissions.UPDATE,), "delete": (ProjectPermissions.UPDATE,)}

    def _membership(self, member_id):
        membership = (
            ProjectMembership.objects.filter(project=self.project, pk=member_id)
            .select_related("user", "project", "show")
            .first()
        )
        if membership is None:
            raise Http404("Member not found.")
        return membership

    @staticmethod
    def _refuse_own(request, membership):
        from rest_framework import status as http_status

        if membership.user_id == getattr(request.user, "pk", None):
            return Response(
                {"detail": "You cannot take your own membership off the project."},
                status=http_status.HTTP_400_BAD_REQUEST,
            )
        return None

    def patch(self, request, *args, member_id=None, **kwargs):
        self._require_member_management(request)
        membership = self._membership(member_id)
        serializer = ProjectMembershipUpdateSerializer(
            data=request.data or {},
            partial=True,
            context={"request": request, "project": self.project},
        )
        serializer.is_valid(raise_exception=True)
        fields = cast(dict[str, Any], serializer.validated_data)
        if fields.get("status", "active") != "active":
            refused = self._refuse_own(request, membership)
            if refused is not None:
                return refused
        membership = ProjectMembershipService.update_member(membership, **fields)
        return Response(ProjectMembershipSerializer(membership, context={"request": request}).data)

    def delete(self, request, *args, member_id=None, **kwargs):
        from rest_framework import status as http_status

        self._require_member_management(request)
        membership = self._membership(member_id)
        refused = self._refuse_own(request, membership)
        if refused is not None:
            return refused
        ProjectMembershipService.remove_member(membership, user=request.user)
        return Response(status=http_status.HTTP_204_NO_CONTENT)


# ----------------------------------------------------------------------
# Summary
# ----------------------------------------------------------------------


class ProjectSummaryView(ProjectScopedAPIView):
    permission_map = {"get": (ProjectPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        project_data = ProjectDetailSerializer(
            self.project, context={"request": request}
        ).data
        return Response(
            {
                "project": project_data,
                "counts": ProjectSelector.summary_counts(
                    self.project,
                    include_deliveries=has_permission_code(
                        request, delivery_figures().view_permission
                    ),
                ),
                "project_id": str(self.project.id),
            }
        )


class ProjectDashboardView(ProjectScopedAPIView):
    """Frontend-contract fallback: GET .../projects/{project}/dashboard.

    Same payload as ``GET /api/v1/projects/{id}/dashboard/`` (the frontend
    calls the primary first and falls back here). ``<project>`` accepts UUID
    or code; unknown values and non-members both 404 via the scope mixin.
    """

    permission_map = {"get": (ProjectPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        return Response(
            ProjectDashboardSelector.build(
                self.project,
                include_deliveries=has_permission_code(request, delivery_figures().view_permission),
                include_budget=has_permission_code(request, ProjectPermissions.VIEW_BUDGET),
            )
        )


# ----------------------------------------------------------------------
# Entity lists
# ----------------------------------------------------------------------


class _SequenceListView(ProjectScopedAPIView):
    external_allowed = True
    permission_map = {"get": (SequencePermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        return self._entity_list(
            selector_cls=SequenceSelector,
            serializer_cls=SequenceListSerializer,
            filterset_cls=getattr(SequenceViewSet, "filterset_class", None),
            search_fields=getattr(SequenceViewSet, "search_fields", ()),
            ordering_fields=getattr(SequenceViewSet, "ordering_fields", ()),
        )


class _ShotListView(ProjectScopedAPIView):
    external_allowed = True
    permission_map = {"get": (ShotPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        return self._entity_list(
            selector_cls=ShotSelector,
            serializer_cls=ShotListSerializer,
            filterset_cls=getattr(ShotViewSet, "filterset_class", None),
            search_fields=getattr(ShotViewSet, "search_fields", ()),
            ordering_fields=getattr(ShotViewSet, "ordering_fields", ()),
        )


class _TaskListView(ProjectScopedAPIView):
    external_allowed = True
    permission_map = {"get": (TaskPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        return self._entity_list(
            selector_cls=TaskSelector,
            serializer_cls=TaskListSerializer,
            filterset_cls=getattr(TaskViewSet, "filterset_class", None),
            search_fields=getattr(TaskViewSet, "search_fields", ()),
            ordering_fields=getattr(TaskViewSet, "ordering_fields", ()),
        )


class _AssetListView(ProjectScopedAPIView):
    external_allowed = True
    permission_map = {"get": (AssetPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        return self._entity_list(
            selector_cls=AssetSelector,
            serializer_cls=AssetListSerializer,
            filterset_cls=getattr(AssetViewSet, "filterset_class", None),
            search_fields=getattr(AssetViewSet, "search_fields", ()),
            ordering_fields=getattr(AssetViewSet, "ordering_fields", ()),
        )


class _VersionListView(ProjectScopedAPIView):
    external_allowed = True
    permission_map = {"get": (VersionPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        return self._entity_list(
            selector_cls=VersionReadSelector,
            serializer_cls=VersionListSerializer,
            filterset_cls=getattr(VersionViewSet, "filterset_class", None),
            search_fields=getattr(VersionViewSet, "search_fields", ()),
            ordering_fields=getattr(VersionViewSet, "ordering_fields", ()),
        )


class _ReviewListView(ProjectScopedAPIView):
    external_allowed = True
    permission_map = {"get": (ReviewPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        return self._entity_list(
            selector_cls=ReviewSelector,
            serializer_cls=ReviewListSerializer,
            filterset_cls=getattr(ReviewViewSet, "filterset_class", None),
            search_fields=getattr(ReviewViewSet, "search_fields", ()),
            ordering_fields=getattr(ReviewViewSet, "ordering_fields", ()),
        )


ProjectSequencesView = _SequenceListView
ProjectShotsView = _ShotListView
ProjectTasksView = _TaskListView
ProjectAssetsView = _AssetListView
ProjectVersionsView = _VersionListView
ProjectReviewsView = _ReviewListView


class ProjectEditorialView(ProjectScopedAPIView):
    permission_map = {"get": (EditorialTrackPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        return self._entity_list(
            selector_cls=EditorialCutSelector,
            serializer_cls=EditorialCutSerializer,
            search_fields=("name", "code", "sequence_code"),
            ordering_fields=("code", "created_at"),
        )


class ProjectDeliveriesView(ProjectScopedAPIView):
    permission_map = {"get": (DELIVERY_VIEW,)}

    def get(self, request, *args, **kwargs):
        figures = delivery_figures()
        if figures.selector_class is None:  # the deliveries app is not installed
            return Response([])
        return self._entity_list(
            selector_cls=figures.selector_class,
            serializer_cls=figures.list_serializer_class,
            filterset_cls=figures.filterset_class,
            search_fields=("name", "code"),
            ordering_fields=("name", "created_at", "status"),
        )


class ProjectFilesView(ProjectScopedAPIView):
    permission_map = {"get": (MediaPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        return self._entity_list(
            selector_cls=MediaSelector,
            serializer_cls=MediaListSerializer,
            filterset_fields=getattr(MediaViewSet, "filterset_fields", None),
            search_fields=(
                "title",
                "code",
                "file_name",
                "name",
                "file_format",
                "category",
            ),
            ordering_fields=("created_at",),
        )


class ProjectActivityView(ProjectScopedAPIView):
    permission_map = {"get": (AuditPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        project_key = str(self.project.id)

        def _scoped(qs):
            return qs.filter(metadata__project_id=project_key)

        from apps.audit.selectors.activity import ActivitySelector

        qs = _scoped(
            ActivitySelector.get_queryset(request=self.request, view=self)
        )
        activity_filter = ActivityFilter(qs, data=self.request.query_params)
        qs = activity_filter.qs
        shim = cast(
            Any,
            SimpleNamespace(
                search_fields=(
                    "description",
                    "metadata__action",
                    "metadata__actionLabel",
                ),
                ordering_fields=("created_at",),
                ordering=("-created_at",),
            ),
        )
        qs = SearchFilter().filter_queryset(self.request, qs, shim)
        qs = OrderingFilter().filter_queryset(self.request, qs, shim)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, self.request, view=self)
        serializer = ActivitySerializer(
            page if page is not None else qs,
            many=True,
            context={"request": self.request},
        )
        if page is not None:
            return paginator.get_paginated_response(serializer.data)
        return Response(serializer.data)


# ----------------------------------------------------------------------
# Derived objects: schedule / resources / pipeline
# ----------------------------------------------------------------------


class ProjectScheduleView(ProjectScopedAPIView):
    permission_map = {"get": (SchedulingPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        project = self.project
        start = project.start_date or date.today()
        end = project.delivery_date or (start + timedelta(days=180))
        if end <= start:
            end = start + timedelta(days=180)
        milestones = project_milestones(project)
        return Response(
            {
                "project_id": str(project.id),
                "start_date": start.isoformat(),
                "delivery_date": end.isoformat(),
                "milestones": milestones,
            }
        )


class ProjectResourcesView(ProjectScopedAPIView):
    permission_map = {"get": (TaskPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        tasks = TaskHoursSelector.annotate(
            Task.objects.filter(project=self.project).select_related("assignee")
        )
        artists: dict[str, dict[str, Any]] = {}
        departments: set[str] = set()
        for task in tasks:
            if task.department:
                departments.add(task.department)
            if not task.assignee_id:
                continue
            key = str(task.assignee_id)
            existing = artists.get(key)
            if existing is None:
                profile = getattr(task.assignee, "profile", None)
                name = (
                    getattr(profile, "display_name", "") if profile else ""
                ) or getattr(task.assignee, "email", "")
                avatar = None
                if profile and getattr(profile, "avatar", None):
                    with contextlib.suppress(Exception):
                        avatar = profile.avatar.url
                existing = {
                    "id": key,
                    "name": name,
                    "avatar": avatar,
                    "role": task.department or "VFX Artist",
                    "task_count": 0,
                    "hours_logged": 0.0,
                }
                artists[key] = existing
            existing["task_count"] = int(existing.get("task_count") or 0) + 1
            logged = float(existing.get("hours_logged") or 0.0)
            with contextlib.suppress(TypeError, ValueError):
                logged += float(TaskHoursSelector.of(task)[0])
            existing["hours_logged"] = logged
        return Response(
            {
                "project_id": str(self.project.id),
                "total_artists": len(artists),
                "artists": list(artists.values()),
                "departments": sorted(departments),
            }
        )


class ProjectPipelineView(ProjectScopedAPIView):
    permission_map = {"get": (ProjectPermissions.VIEW,)}

    def get(self, request, *args, **kwargs):
        project = self.project
        workflow = (
            Workflow.objects.filter(project=project)
            .order_by("created_at")
            .first()
        )
        nodes = []
        if workflow is not None:
            nodes = workflow.nodes or []
        return Response(
            {
                "project_id": str(project.id),
                "color_space": project.color_space or "",
                "resolution": project.resolution or "",
                "fps": project.fps,
                "aspect_ratio": project.aspect_ratio or "",
                "pipeline_steps": nodes,
                "dcc_integrations": DCC_INTEGRATIONS,
                "usd_schema_version": USD_SCHEMA_VERSION,
                "ocio_config": OCIO_CONFIG,
            }
        )
