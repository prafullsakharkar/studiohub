from typing import ClassVar, override

from django.conf import settings
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, NotFound
from rest_framework.filters import SearchFilter
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.api.pagination import StandardPagination
from apps.production.api.filtersets.priority import PriorityOrderingFilter
from apps.production.api.filtersets.task import TaskFilterSet
from apps.production.api.serializers.actions import (
    BulkAssignSerializer,
    BulkStatusSerializer,
    TaskIdsSerializer,
    TaskReopenSerializer,
    TaskTypeStatusQuerySerializer,
    validated,
)
from apps.production.api.serializers.review_media import TaskSubmitSerializer
from apps.production.api.serializers.task.create import TaskCreateSerializer
from apps.production.api.serializers.task.detail import TaskDetailSerializer
from apps.production.api.serializers.task.list import TaskListSerializer
from apps.production.api.serializers.task.renders import TaskRendersSerializer
from apps.production.api.serializers.task.update import TaskUpdateSerializer
from apps.production.api.serializers.version.detail import VersionDetailSerializer
from apps.production.api.viewsets.base import ProductionEntityViewSet
from apps.production.api.viewsets.bulk import ProductionBulkMixin
from apps.production.api.viewsets.status_history import StatusHistoryMixin
from apps.production.constants.permissions import TaskPermissions, VersionPermissions
from apps.production.exceptions import NotYourTask, PlanningOnly, ReviewMediaDisabled, StatusOnly
from apps.production.models import Task, Version
from apps.production.selectors.task import TaskSelector, TaskTypeStatusSelector
from apps.production.selectors.version import VersionReadSelector
from apps.production.services.render_listing import list_renders
from apps.production.services.status import StatusService
from apps.production.services.submission import SubmissionService
from apps.production.services.task import TaskService
from apps.production.validators.references import require_project_member


# NOTE: ``bulk_assign``/``bulk_status``/``bulk_delete`` below are task-specific
# contract shapes ({success, updated_count}) and intentionally shadow nothing
# from the mixin. The task-specific ``bulk_archive`` was removed in favor of
# the mixin's union response (a superset containing success/updated_count).
class TaskViewSet(StatusHistoryMixin, ProductionEntityViewSet, ProductionBulkMixin):  # pyright: ignore[reportMissingTypeArgument]
    selector_class = TaskSelector
    service_class = TaskService
    pagination_class = StandardPagination
    filterset_class = TaskFilterSet
    detail_serializer_class = TaskDetailSerializer

    # CR-48: what bulk-update may change; never project, code, show, ownership or approval fields.
    requires_project_code_prefix = True
    bulk_update_fields = (
        "title",
        "description",
        "status",
        "assignee",
        "reviewer",
        "due_date",
        "priority",
        "estimated_hours",
        "department",
        "department_id",
        "task_type_id",
        "team",
        "software",
        "tags",
    )

    serializer_map = {
        "list": TaskListSerializer,
        "retrieve": TaskDetailSerializer,
        "create": TaskCreateSerializer,
        "update": TaskUpdateSerializer,
        "partial_update": TaskUpdateSerializer,
    }

    permission_map = {
        "list": (TaskPermissions.VIEW,),
        "retrieve": (TaskPermissions.VIEW,),
        "status_history": (TaskPermissions.VIEW,),
        "create": (TaskPermissions.CREATE,),
        "update": (TaskPermissions.UPDATE,),
        "partial_update": (TaskPermissions.UPDATE,),
        "destroy": (TaskPermissions.DELETE,),
        "bulk_assign": (TaskPermissions.UPDATE,),
        "bulk_status": (TaskPermissions.UPDATE,),
        "bulk_archive": (TaskPermissions.UPDATE,),
        "bulk_restore": (TaskPermissions.UPDATE,),
        "bulk_create": (TaskPermissions.CREATE,),
        "bulk_update": (TaskPermissions.UPDATE,),
        "bulk_delete": (TaskPermissions.DELETE,),
        "check_existence": (TaskPermissions.CREATE,),
        "existence_check": (TaskPermissions.CREATE,),
        "archive": (TaskPermissions.UPDATE,),
        "restore": (TaskPermissions.UPDATE,),
        "reopen": (TaskPermissions.APPROVE,),
        "submit": (TaskPermissions.UPDATE, VersionPermissions.CREATE),
        # CR-84: the assignee looks for their renders with the rights to submit them
        "renders": (TaskPermissions.UPDATE, VersionPermissions.CREATE),
        "type_status": (TaskPermissions.VIEW,),
        "archived": (TaskPermissions.VIEW,),
    }

    #: CR-81: what only a planner (``task.create``) may do; ``task.update`` alone covers one's own tasks' status.
    planner_actions: ClassVar[frozenset[str]] = frozenset(
        {"archive", "restore", "bulk_archive", "bulk_restore", "bulk_assign"}
    )

    search_fields = ("title", "code", "description")
    ordering_fields = ("title", "code", "created_at", "status", "priority", "due_date")
    # CR-83 (D-59): ``ordering=priority`` is most urgent first, not alphabetical
    filter_backends = (DjangoFilterBackend, PriorityOrderingFilter, SearchFilter)

    # -- CR-81 (D-57): an artist changes only their own tasks, and only their status --------------

    def own_tasks_only(self) -> bool:
        """Whether the caller holds ``task.update`` without ``task.create``: then only their own tasks."""
        return not self.can(TaskPermissions.CREATE)

    def is_own(self, task: Task) -> bool:
        user_id: object = getattr(self.request.user, "pk", None)
        assignee_id: object = getattr(task, "assignee_id", None)
        return assignee_id is not None and assignee_id == user_id

    @override
    def check_permissions(self, request: Request) -> None:
        super().check_permissions(request)
        if self.action in self.planner_actions and self.own_tasks_only():
            raise PlanningOnly()

    @override
    def check_update(self, instance: Task, data: dict[str, object]) -> None:
        """A single update and every bulk-update item: one's own task, its status only (CR-81)."""
        if self.own_tasks_only():
            if not self.is_own(instance):
                raise NotYourTask()
            others = sorted(set(data) - {"status"})
            if others:
                raise StatusOnly(f"You may change only the status of your task, not: {', '.join(others)}.")
        super().check_update(instance, data)

    def validate_references(self, project, data, instance=None):
        """Assignee and reviewer must be active members of the task's project."""
        self._resolve_task_type(data)
        self._resolve_entity(project, data, instance)
        self._resolve_vendor(project, data, instance)
        self._resolve_split_from(project, data, instance)
        if project is None:
            return
        for field in ("assignee", "reviewer"):
            require_project_member(project, data.get(field), field=field, label="user")

    def _resolve_split_from(self, project, data, instance):
        """
        CR-78 (D-54): ``split_from`` (a task id, or null to clear it) becomes the task this one was split
        from, or a 400 on ``split_from``. A task the caller cannot open reads as unknown. A part whose
        shot, asset, sequence or type changes is checked again against its main task, and a task with
        parts keeps its own.
        """
        from rest_framework.exceptions import ValidationError

        from apps.production.validators import split
        from apps.production.validators.references import unknown

        def link_id(name):
            if name in data:
                return getattr(data[name], "pk", data[name])
            return getattr(instance, f"{name}_id", None) if instance is not None else None

        place = (link_id("shot"), link_id("asset"), link_id("sequence"))
        task_type_id = link_id("task_type")
        retyped = instance is not None and task_type_id != instance.task_type_id
        moved = retyped or (instance is not None and place != split.place_of(instance))
        has_parts = instance is not None and instance.parts.exists()
        if moved and has_parts:
            raise ValidationError({"task_type_id" if retyped else "entity_id": [split.PARTS_KEEP_PLACE]})
        current = instance.split_from if instance is not None and instance.split_from_id is not None else None

        if "split_from" in data:
            ref = data["split_from"]
            if ref is None:
                return
            if instance is not None and ref == instance.split_from_id and not moved:
                data.pop("split_from")
                return
            main = self.bulk_scope(Task.all_objects.filter(pk=ref)).first()
            if main is None:
                raise unknown("split_from", "task")
        elif moved and current is not None and not current.is_deleted:
            main = current
        else:
            return
        split.require_split_main(
            main=main,
            task_id=instance.pk if instance is not None else None,
            project_id=getattr(project, "pk", None),
            place=place,
            task_type_id=task_type_id,
            has_parts=has_parts,
        )
        if "split_from" in data:
            data["split_from"] = main

    @staticmethod
    def _resolve_vendor(project, data, instance):
        """
        CR-60: a task's vendor is one of its project's vendors, and its name and code are the vendor's.

        What a write sends for ``vendor_name`` and ``vendor_code`` is ignored. A ``vendor_id`` that is left out,
        or sent back unchanged, is not checked again (a task whose vendor has left the project can still be
        edited); a blank one clears all three.
        """
        from apps.production.validators.partners import require_project_vendor

        data.pop("vendor_name", None)
        data.pop("vendor_code", None)
        if "vendor_id" not in data:
            return
        raw = str(data["vendor_id"] or "").strip()
        if instance is not None and raw.lower() == str(instance.vendor_id or "").strip().lower():
            data.pop("vendor_id")
            return
        if not raw:
            data.update(vendor_id="", vendor_name="", vendor_code="")
            return
        if project is None:
            from rest_framework.exceptions import ValidationError

            from apps.production.validators.partners import NOT_PROJECT_VENDOR

            raise ValidationError({"vendor_id": [NOT_PROJECT_VENDOR]})
        vendor = require_project_vendor(project, raw)
        data.update(vendor_id=str(vendor.pk), vendor_name=vendor.name, vendor_code=vendor.code)

    @staticmethod
    def _resolve_entity(project, data, instance):
        """
        What the task is about: ``entity_type`` and ``entity_id`` (an id or code) become the link and
        the derived text, or a 400 (D-28). Left alone when a write does not touch them, or sends back
        what the task already has (so a full PUT of an older, unlinked task still goes through).
        """
        from rest_framework.exceptions import ValidationError

        from apps.production.services.task_entity import resolve_entity_fields

        touched = "entity_type" in data or "entity_id" in data
        sent = {key: data[key] for key in ("entity_code", "entity_name") if key in data}
        if instance is not None:
            raw_type = data.get("entity_type", instance.entity_type)
            raw_id = data.get("entity_id", instance.entity_id)
            same = str(raw_type or "").strip().lower() == str(instance.entity_type or "").strip().lower() and str(
                raw_id or ""
            ).strip() == str(instance.entity_id or "").strip()
            if not touched or same:
                for key, value in sent.items():
                    stored = str(getattr(instance, key) or "")
                    if str(value or "").strip() and str(value).strip().lower() != stored.lower():
                        raise ValidationError({key: ["Derived from the linked record."]})
                for key in ("entity_type", "entity_id"):
                    data.pop(key, None)  # unchanged: nothing to store
                return
        else:
            raw_type, raw_id = data.get("entity_type", ""), data.get("entity_id", "")
        data.update(resolve_entity_fields(project, raw_type, raw_id, sent))

    @staticmethod
    def _resolve_task_type(data):
        """``task_type_id`` arrives as an id or code: make it the catalog entry, or 'Unknown task type.'."""
        from rest_framework.exceptions import ValidationError

        from apps.production.services.task_template import TaskTemplateService

        if "task_type" not in data:
            return
        raw = data["task_type"]
        if raw in (None, "") or not str(raw).strip():
            data["task_type"] = None
            return
        entry = TaskTemplateService.resolve_task_type(raw)
        if entry is None:
            raise ValidationError({"task_type_id": ["Unknown task type."]})
        data["task_type"] = entry
        if not str(data.get("department") or "").strip() and entry.department_name:
            data["department"] = entry.department_name

    @extend_schema(request=BulkAssignSerializer)
    @action(detail=False, methods=["post"], url_path="bulk-assign")
    def bulk_assign(self, request, *args, **kwargs):
        from django.contrib.auth import get_user_model
        from rest_framework.exceptions import ValidationError

        from apps.masterdata.models import Team
        from apps.production.models import Project

        body = validated(BulkAssignSerializer, request.data)
        task_ids = body["task_ids"]
        assignee_id = body.get("assignee_id")
        team_id = body.get("team_id")
        tasks = list(self.get_queryset().filter(id__in=task_ids))
        assignee = None
        if assignee_id:
            assignee = get_user_model().objects.filter(id=assignee_id).first()
            if assignee is None:
                raise ValidationError({"assignee_id": "Unknown assignee."})
            # Membership is checked against each task's own project, so the
            # assignee cannot be pushed into a project they do not belong to.
            for project in Project.objects.filter(id__in={task.project_id for task in tasks}):
                require_project_member(project, assignee, field="assignee_id", label="assignee")
        team = None
        if team_id:
            team = Team.objects.filter(id=team_id, is_deleted=False).first()
            if team is None:
                raise ValidationError({"team_id": "Unknown team."})
        results = []
        for task in tasks:
            TaskService.assign_task(actor=request.user, task=task, assignee=assignee, team=team)
            results.append({"id": str(task.id), "status": "updated"})
        return Response({"success": True, "updated_count": len(tasks), "results": results})

    @extend_schema(request=BulkStatusSerializer)
    @action(detail=False, methods=["post"], url_path="bulk-status")
    def bulk_status(self, request, *args, **kwargs):
        """
        Move many tasks to one status, each under the normal workflow map.

        Contract: 1 to 100 distinct ids (anything else is a 400 for the whole
        request). Items are independent: each is its own transaction, so some may
        succeed while others fail (partial, not all-or-nothing). 200 when every item
        succeeded, 207 when at least one did not. ``results[]`` has ``id``, ``ok``
        and ``error`` (``null`` or ``not_found`` / ``invalid_transition`` / ``not_permitted``:
        approving without ``task.approve`` or one's own work, CR-71; Retake without
        ``version.update``, or another person's task without ``task.create``, CR-81). A task
        the caller may not see, may not touch or that does not exist all report
        ``not_found``. No override: a move the map forbids is ``invalid_transition``.
        ``success``, ``updated_count`` and ``failed_count`` stay for older clients.
        """
        from rest_framework.exceptions import ValidationError

        from apps.production.constants import workflow
        from apps.production.exceptions import (
            InvalidTransition,
            SeparationOfDuties,
            TransitionNotPermitted,
        )

        body = validated(BulkStatusSerializer, request.data)
        status_val = body["status"]
        valid_statuses = sorted(workflow.valid_statuses(workflow.TASK))
        if status_val not in valid_statuses:
            raise ValidationError({"status": f"Invalid status. Valid values: {valid_statuses}."})
        wanted = list(dict.fromkeys(str(task_id) for task_id in body["task_ids"]))
        found = {str(task.id): task for task in self.get_queryset().filter(id__in=wanted)}
        own_only = self.own_tasks_only()
        results = []
        for task_id in wanted:
            task = found.get(task_id)
            if task is None:
                results.append({"id": task_id, "ok": False, "error": "not_found"})
                continue
            if own_only and not self.is_own(task):
                # The caller can open the task, so this is not ``not_found`` (CR-81).
                results.append({"id": task_id, "ok": False, "error": "not_permitted"})
                continue
            try:
                StatusService.transition_status(
                    actor=request.user,
                    entity=task,
                    to_status=status_val,
                    has_permission=self.can,
                    has_explicit=lambda code: False,
                )
            except InvalidTransition:
                results.append({"id": task_id, "ok": False, "error": "invalid_transition"})
            except (TransitionNotPermitted, SeparationOfDuties):
                # The caller can see this task, so saying why gives nothing away (CR-71).
                results.append({"id": task_id, "ok": False, "error": "not_permitted"})
            except APIException:
                # Forbidden reads like missing: nothing says the task exists.
                results.append({"id": task_id, "ok": False, "error": "not_found"})
            else:
                results.append({"id": task_id, "ok": True, "error": None})
        updated = sum(1 for row in results if row["ok"])
        failed = len(results) - updated
        return Response(
            {
                "success": failed == 0,
                "updated_count": updated,
                "failed_count": failed,
                "results": results,
            },
            status=200 if failed == 0 else 207,
        )

    @action(detail=False, methods=["post"], url_path="bulk-archive")
    def bulk_archive(self, request, *args, **kwargs):
        # Task archive sets the status and soft-deletes (``is_archived`` is derived from that).
        results = []
        for index, item_id in enumerate(self._ids_list()):
            instance = self.get_queryset().filter(id=item_id).first()
            if instance is None:
                results.append(
                    {"index": index, "id": item_id, "status": self.service_class.NOT_FOUND}
                )
                continue
            self._set_status(instance, "Archived")
            self.service_class.delete(instance, user=request.user)
            results.append(
                {"index": index, "id": item_id, "status": self.service_class.ARCHIVED}
            )
        return self._bulk_archive_union(results, count_key="archivedCount")

    @action(detail=True, methods=["post"], url_path="archive")
    def archive(self, request, *args, **kwargs):
        instance = self.get_queryset().filter(id=self._lookup_id(kwargs)).first()
        if instance is None:
            raise NotFound("Task not found.")
        self._set_status(instance, "Archived")
        self.service_class.delete(instance, user=request.user)
        return Response(self._detail_data(instance))

    @action(detail=True, methods=["post"], url_path="restore")
    def restore(self, request, *args, **kwargs):
        from apps.production.selectors.base import ProductionBaseSelector

        instance = ProductionBaseSelector.scope_by_project_membership(
            self.service_class.model.all_objects.filter(id=self._lookup_id(kwargs)),
            request=request,
        ).first()
        if instance is None or not instance.is_deleted:
            raise NotFound("Task not found.")
        restored = self.service_class.restore(instance)
        # Back to the status it had, so archiving and restoring does not reopen an approved task (CR-71).
        StatusService.restore_status(actor=request.user, entity=restored)
        return Response(self._detail_data(restored))

    @extend_schema(request=TaskReopenSerializer, responses=TaskDetailSerializer)
    @action(detail=True, methods=["post"], url_path="reopen")
    def reopen(self, request, *args, **kwargs):
        """Send an approved task back to Retake, with a reason (``task.approve``, CR-71)."""
        body = validated(TaskReopenSerializer, request.data)
        task = TaskService.reopen(actor=request.user, task=self.get_object(), reason=body["reason"])
        return Response(self._detail_data(task))

    @extend_schema(responses=TaskRendersSerializer)
    @action(detail=True, methods=["get"], url_path="renders")
    def renders(self, request, *args, **kwargs):
        """The renders waiting in the task's folder on studio storage, the newest first (CR-84, D-60).

        Only the assignee, who submits them; paths are relative to the review folder, and no directory is named.
        """
        task = self.get_object()
        if task.assignee_id != request.user.pk:
            raise NotYourTask("Only the task's assignee looks for its renders.")
        return Response(list_renders(task))

    @extend_schema(
        request={"multipart/form-data": TaskSubmitSerializer}, responses={202: VersionDetailSerializer}
    )
    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, *args, **kwargs):
        """The assignee's work as a new version, with the task, to review (CR-72, CR-77, 202).

        The source is a movie or still, a sequence whose frames follow on the row in
        ``review_media_job``, or a render in the project's review folder.
        """
        task = self.get_object()
        if not settings.REVIEW_MEDIA_ENABLED:
            raise ReviewMediaDisabled()  # before the body is read
        body = validated(TaskSubmitSerializer, request.data)
        require_project_member(task.project, request.user, field="artist", label="artist")
        version = SubmissionService.submit(
            actor=request.user,
            task=task,
            upload=body.get("file"),
            sequence=(
                {f: body[f] for f in ("name", "extension", "first_frame", "last_frame")}
                if "name" in body
                else None
            ),
            storage=(
                {
                    "path": body["path"],
                    "first_frame": body.get("first_frame"),
                    "last_frame": body.get("last_frame"),
                }
                if "path" in body
                else None
            ),
            notes=body["notes"],
            color_space=body.get("color_space", ""),
            version_fields=self._with_default_show(Version, task.project, {}),
        )
        data = VersionDetailSerializer(
            VersionReadSelector.get_queryset(request=request, view=self).get(pk=version.pk),
            context=self.get_serializer_context(),
        ).data
        return Response(data, status=202)

    @extend_schema(
        parameters=[
            OpenApiParameter("entity_type", OpenApiTypes.STR, required=True, enum=["Shot", "Asset"]),
            OpenApiParameter(
                "entity_ids",
                OpenApiTypes.STR,
                required=True,
                description="1 to 100 shot or asset ids, separated by commas.",
            ),
        ],
        responses=OpenApiTypes.OBJECT,
    )
    @action(detail=False, methods=["get"], url_path="type-status", pagination_class=None, filterset_class=None)
    def type_status(self, request, *args, **kwargs):
        """One status per task type for each shot or asset asked for (CR-71)."""
        raw = request.query_params.get("entity_ids", "")
        query = validated(
            TaskTypeStatusQuerySerializer,
            {
                "entity_type": request.query_params.get("entity_type", ""),
                "entity_ids": [part.strip() for part in raw.split(",") if part.strip()],
            },
        )
        return Response(
            {
                "results": TaskTypeStatusSelector.for_entities(
                    tasks=self.bulk_scope(Task.objects.all()),
                    entity_type=query["entity_type"],
                    entity_ids=query["entity_ids"],
                )
            }
        )

    @extend_schema(request=TaskIdsSerializer)
    @action(detail=False, methods=["post"], url_path="bulk-delete")
    def bulk_delete(self, request, *args, **kwargs):
        # Soft-delete per instance through the service layer (queryset
        # .delete() would hard-delete rows and skip services/events).
        task_ids = validated(TaskIdsSerializer, request.data)["task_ids"]
        deleted = 0
        for task in self.get_queryset().filter(id__in=task_ids):
            self.service_class.delete(task, user=request.user)
            deleted += 1
        return Response({"success": True, "deleted_count": deleted})
