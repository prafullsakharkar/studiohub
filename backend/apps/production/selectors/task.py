from collections.abc import Iterable
from typing import Any
from uuid import UUID

from django.db.models import CharField, Count, F, IntegerField, OuterRef, QuerySet, Subquery, Value
from django.db.models.functions import Coalesce

from apps.production.constants.task import TaskStatus
from apps.production.models import Task
from apps.production.selectors.base import ProductionBaseSelector
from apps.production.selectors.rollups import TaskHoursSelector


class TaskSelector(ProductionBaseSelector):
    @classmethod
    def get_queryset(cls, *, request=None, view=None) -> QuerySet[Task]:
        return TaskHoursSelector.annotate(
            Task.objects.select_related(
                "project", "team", "assignee", "reviewer", "assignee__profile", "reviewer__profile", "task_type", "split_from"
            )
            .annotate(
                parts_count_annotated=cls.parts_count(request=request),
                assignee_name_annotated=Coalesce(F("assignee__profile__display_name"), F("assignee__email"), Value(""), output_field=CharField()),
                reviewer_name_annotated=Coalesce(F("reviewer__profile__display_name"), F("reviewer__email"), Value(""), output_field=CharField()),
                project_code_annotated=F("project__code"),
                team_name_annotated=F("team__name"),
            )
            .all()
        )

    @classmethod
    def parts_count(cls, *, request: Any) -> Coalesce:
        """CR-78: how many live parts of the outer task the caller can open, as one subquery."""
        parts = cls.scope_by_project_membership(Task.objects.filter(split_from=OuterRef("pk")), request=request)
        counted = parts.order_by().values("split_from").annotate(total=Count("pk")).values("total")
        return Coalesce(Subquery(counted, output_field=IntegerField()), Value(0))

    @classmethod
    def readable_ids(cls, *, request: Any, task_ids: Iterable[UUID | None]) -> set[UUID]:
        """
        RP-26 (C-RP-61, Q-RP-119): which of ``task_ids`` the caller could open, as the task list scopes
        them (project membership, the external members' narrowing). ``task.view`` is the caller's
        own check. One query, whatever the number of ids.
        """
        ids = {task_id for task_id in task_ids if task_id is not None}
        if not ids:
            return set()
        tasks = cls.scope_by_project_membership(Task.objects.filter(pk__in=ids), request=request)
        return set(tasks.values_list("pk", flat=True))  # pyright: ignore[reportUnknownArgumentType]


def combined_status(statuses: Iterable[str]) -> str:
    """
    One status for several tasks of the same type on a shot or asset (CR-71): the first rule that
    fits. Work sent back shows first; Approved only when every task is.
    """
    present = set(statuses)
    if TaskStatus.RETAKE in present:
        return TaskStatus.RETAKE.value
    if present == {TaskStatus.APPROVED}:
        return TaskStatus.APPROVED.value
    if present <= {TaskStatus.APPROVED, TaskStatus.PENDING_REVIEW}:
        return TaskStatus.PENDING_REVIEW.value
    if present == {TaskStatus.NOT_STARTED}:
        return TaskStatus.NOT_STARTED.value
    return TaskStatus.IN_PROGRESS.value


class TaskTypeStatusSelector:
    @staticmethod
    def for_entities(
        *, tasks: QuerySet[Task], entity_type: str, entity_ids: Iterable[UUID]
    ) -> list[dict[str, Any]]:
        """
        For each of ``entity_ids`` with a task in ``tasks`` (live, already narrowed to what the
        caller may open): its task types by name, each with the combined status. One query.
        """
        link = "shot_id" if entity_type == "Shot" else "asset_id"
        wanted = list(dict.fromkeys(entity_ids))
        rows = (
            tasks.filter(**{f"{link}__in": wanted})
            .order_by()
            .values_list(
                link,
                "task_type_id",
                "task_type__code",
                "task_type__name",
                "status",
                "pk",
                "title",
                "split_from_id",
                "split_from__title",
            )
        )
        # A typed task joins its type's group; a typeless one joins its main task's (CR-78, Q-78-1 = A).
        found: dict[UUID, dict[tuple[str, UUID], dict[str, Any]]] = {}
        for entity_id, type_id, code, name, status, pk, title, main_id, main_title in rows:
            if type_id is not None:
                key, fields = ("type", type_id), {"code": code, "name": name, "group": None, "group_name": None}
            else:
                group = main_id or pk
                key = ("task", group)
                fields = {"code": None, "name": None, "group": group, "group_name": main_title if main_id else title}
            entry = found.setdefault(entity_id, {}).setdefault(key, {**fields, "statuses": []})
            if type_id is None and main_id is None:
                entry["group_name"] = title  # the main task itself names its group
            entry["statuses"].append(status)
        return [
            {
                "entity_id": str(entity_id),
                "types": [
                    {
                        "task_type_id": str(key[1]) if key[0] == "type" else None,
                        "task_type_code": entry["code"],
                        "task_type_name": entry["name"],
                        "group_task_id": str(entry["group"]) if entry["group"] else None,
                        "group_name": entry["group_name"],
                        "status": combined_status(entry["statuses"]),
                        "total": len(entry["statuses"]),
                        "approved": entry["statuses"].count(TaskStatus.APPROVED),
                    }
                    # by name, the tasks without a type last (by their main task's title)
                    for key, entry in sorted(
                        found[entity_id].items(),
                        key=lambda item: (
                            item[0][0] == "task",
                            (item[1]["name"] or item[1]["group_name"] or "").lower(),
                            str(item[0][1]),
                        ),
                    )
                ],
            }
            for entity_id in wanted
            if entity_id in found
        ]
