"""
A project's default reviewers: replacing the rules, and filling empty reviewers (CR-75, D-51).

A rule changes no task by itself. A new task gets its default reviewer in ``TaskService.create``,
a submitted one in ``SubmissionService`` (Q-75-2), and the project's open tasks only when someone
runs ``apply`` (Q-75-3).
"""

from __future__ import annotations

import uuid
from collections import Counter
from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.production.constants import workflow
from apps.production.models import ProjectDefaultReviewer, Task
from apps.production.selectors.default_reviewer import ReviewerPicker

#: at most this many rules in one project (one per task type and one for the rest)
MAX_RULES = 200
#: tasks that take no new work keep their empty reviewer
CLOSED = (workflow.APPROVED, workflow.ARCHIVED)
NOT_A_REVIEWER = (
    "Not an active internal member of the project who sees these tasks: a default reviewer needs a "
    "membership covering the whole project, or, for a task type or a department, one in that department."
)
BOTH = "A rule names a task type or a department, not both."
SECOND_RULE = {
    "type": "A second rule for the same task type.",
    "department": "A second rule for the same department.",
    "other": "A second rule for every other task type.",
}


class DefaultReviewerService:
    @classmethod
    @transaction.atomic
    def replace(cls, *, actor: Any, project: Any, rules: list[dict[str, Any]]):
        """Make ``rules`` (``task_type_id`` or ``department`` or neither, ``reviewer_id``) the project's whole set."""
        from apps.production.services.task_template import TaskTemplateService

        if len(rules) > MAX_RULES:
            raise ValidationError({"rules": [f"At most {MAX_RULES} rules."]})
        picker = ReviewerPicker(project)
        users = get_user_model().objects.in_bulk(
            [rule["reviewer_id"] for rule in rules if rule.get("reviewer_id")]
        )
        errors: dict[str, list[str]] = {}
        seen: set[Any] = set()
        rows = []
        for index, rule in enumerate(rules):
            raw_type = rule.get("task_type_id")
            named = rule.get("department") or ""  # CR-94 (Q-94-2); the field strips it
            task_type = None
            if raw_type not in (None, ""):
                if named:
                    errors.setdefault(str(index), []).append(BOTH)
                    continue
                task_type = TaskTemplateService.resolve_task_type(raw_type)
                if task_type is None:
                    errors.setdefault(str(index), []).append("Unknown task type.")
                    continue
            if task_type is not None:
                key: tuple[str, Any] = ("type", task_type.pk)
            elif named:
                key = ("department", named.lower())
            else:
                key = ("other", None)
            if key in seen:
                errors.setdefault(str(index), []).append(SECOND_RULE[key[0]])
                continue
            seen.add(key)
            reviewer = users.get(rule.get("reviewer_id"))
            department = named or getattr(task_type, "department_name", "")
            if reviewer is None or not picker.fits(
                reviewer, department=department, whole_project=task_type is None and not named
            ):
                errors.setdefault(str(index), []).append(NOT_A_REVIEWER)
                continue
            rows.append(
                ProjectDefaultReviewer(
                    project=project,
                    task_type=task_type,
                    department=named,
                    reviewer=reviewer,
                    created_by=actor,
                    updated_by=actor,
                )
            )
        if errors:
            raise ValidationError({"rules": errors})
        ProjectDefaultReviewer.objects.filter(project=project).delete()
        ProjectDefaultReviewer.objects.bulk_create(rows)

    @staticmethod
    def fill(task: Any, *, actor: Any = None) -> Any:
        """Give ``task`` its default reviewer when it has none (saved); the reviewer it ends with."""
        if task.reviewer_id is not None:
            return task.reviewer
        reviewer = ReviewerPicker(task.project).pick(
            task_type=task.task_type,
            department=task.department,
            assignee=task.assignee_id,
            asset=task.asset_id is not None,
        )
        if reviewer is not None:
            task.reviewer = reviewer
            fields = ["reviewer", "updated_at"]
            if actor is not None and hasattr(task, "updated_by"):
                task.updated_by = actor
                fields.append("updated_by")
            task.save(update_fields=fields)
        return reviewer

    @classmethod
    def apply(cls, *, actor: Any, project: Any, dry_run: bool) -> dict[str, Any]:
        """
        Fill the empty reviewer of the project's live open tasks (Q-75-3).

        Approved and archived tasks are left alone. Answers how many tasks got which reviewer, and how
        many stay empty because nobody fits; with ``dry_run`` nothing is written.
        """
        picker = ReviewerPicker(project)
        tasks = (
            Task.objects.filter(project=project, is_deleted=False, reviewer__isnull=True)
            .exclude(status__in=CLOSED)
            .select_related("task_type")
            .order_by("pk")
        )
        plan: list[tuple[Task, Any]] = []
        empty = 0
        for task in tasks:
            reviewer = picker.pick(
                task_type=task.task_type,
                department=task.department,
                assignee=task.assignee_id,
                asset=task.asset_id is not None,
            )
            if reviewer is None:
                empty += 1
            else:
                plan.append((task, reviewer))
        if plan and not dry_run:
            with transaction.atomic():
                for task, reviewer in plan:
                    locked = Task.objects.select_for_update().get(pk=task.pk)
                    if locked.reviewer_id is not None:  # set meanwhile: theirs stays
                        continue
                    locked.reviewer = reviewer
                    locked.updated_by = actor
                    locked.save(update_fields=["reviewer", "updated_by", "updated_at"])
                cls._audit(actor=actor, project=project, written=len(plan), total=len(plan) + empty)
        counts = Counter(reviewer.pk for _task, reviewer in plan)
        people = {reviewer.pk: reviewer for _task, reviewer in plan}
        return {
            "dry_run": dry_run,
            "updated": len(plan),
            "left_empty": empty,
            "by_reviewer": [
                {"reviewer": people[pk], "tasks": count} for pk, count in counts.most_common()
            ],
        }

    @staticmethod
    def _audit(*, actor: Any, project: Any, written: int, total: int) -> None:
        from apps.production.services.audit import record_bulk_batch

        record_bulk_batch(
            actor=actor,
            model=Task,
            operation="update",
            operation_id=str(uuid.uuid4()),
            project_ids=[str(project.pk)],
            counts={"total": total, "successful": written},
            atomic=True,
        )
