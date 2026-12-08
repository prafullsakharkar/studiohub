from collections.abc import Iterable
from typing import Any
from uuid import UUID

from django.db.models import CharField, F, QuerySet, Value
from django.db.models.functions import Coalesce

from apps.production.constants.task import TaskStatus
from apps.production.models import Task
from apps.production.selectors.base import ProductionBaseSelector
from apps.production.selectors.rollups import TaskHoursSelector


class TaskSelector(ProductionBaseSelector):
    @classmethod
    def get_queryset(cls, *, request=None, view=None) -> QuerySet[Task]:
        return TaskHoursSelector.annotate(
            Task.objects.select_related("project", "team", "assignee", "reviewer", "assignee__profile", "reviewer__profile", "task_type")
            .annotate(
                assignee_name_annotated=Coalesce(F("assignee__profile__display_name"), F("assignee__email"), Value(""), output_field=CharField()),
                reviewer_name_annotated=Coalesce(F("reviewer__profile__display_name"), F("reviewer__email"), Value(""), output_field=CharField()),
                project_code_annotated=F("project__code"),
                team_name_annotated=F("team__name"),
            )
            .all()
        )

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
            .values_list(link, "task_type_id", "task_type__code", "task_type__name", "status")
        )
        found: dict[UUID, dict[UUID | None, dict[str, Any]]] = {}
        for entity_id, type_id, code, name, status in rows:
            entry = found.setdefault(entity_id, {}).setdefault(
                type_id, {"code": code, "name": name, "statuses": []}
            )
            entry["statuses"].append(status)
        return [
            {
                "entity_id": str(entity_id),
                "types": [
                    {
                        "task_type_id": str(type_id) if type_id else None,
                        "task_type_code": entry["code"],
                        "task_type_name": entry["name"],
                        "status": combined_status(entry["statuses"]),
                        "total": len(entry["statuses"]),
                        "approved": entry["statuses"].count(TaskStatus.APPROVED),
                    }
                    # by name, the tasks without a type last
                    for type_id, entry in sorted(
                        found[entity_id].items(),
                        key=lambda item: (item[0] is None, (item[1]["name"] or "").lower()),
                    )
                ],
            }
            for entity_id in wanted
            if entity_id in found
        ]
