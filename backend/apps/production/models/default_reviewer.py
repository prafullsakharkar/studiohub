"""
A project's default reviewers (CR-75, DECISIONS D-51).

One rule names who reviews a task type's work on a project, or a department's (CR-94, D-70); a rule
with neither covers every task that has no rule of its own. A new task without a reviewer gets the
first that fits (``selectors.default_reviewer``). A rule changes no task by itself.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

from apps.core.models.bases.audit import AuditModel
from apps.core.models.bases.timestamp import TimeStampedModel
from apps.core.models.bases.uuid import UUIDModel


class ProjectDefaultReviewer(UUIDModel, TimeStampedModel, AuditModel):
    project = models.ForeignKey(
        "production.Project", on_delete=models.CASCADE, related_name="default_reviewers"
    )
    task_type = models.ForeignKey(
        "masterdata.MasterTaskType",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        help_text="Empty: every task without a rule of its own, unless a department is named.",
    )
    # CR-94 (Q-94-2): a rule for a department's tasks, matched with the task's department in any case
    department = models.CharField(max_length=100, blank=True, default="")
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )

    class Meta:
        db_table = "production_project_default_reviewer"
        ordering = ("project", "task_type__name")
        constraints = [
            # Two constraints because a NULL task type never collides with itself in SQL.
            models.UniqueConstraint(
                "project",
                "task_type",
                condition=models.Q(task_type__isnull=False),
                name="production_defaultreviewer_type_uniq",
            ),
            models.UniqueConstraint(
                "project",
                condition=models.Q(task_type__isnull=True, department=""),
                name="production_defaultreviewer_project_uniq",
            ),
            models.UniqueConstraint(
                "project",
                Lower("department"),
                condition=models.Q(task_type__isnull=True) & ~models.Q(department=""),
                name="production_defaultreviewer_department_uniq",
            ),
            # a rule names a task type or a department, never both
            models.CheckConstraint(
                condition=models.Q(task_type__isnull=True) | models.Q(department=""),
                name="production_defaultreviewer_type_or_department",
            ),
        ]

    def __str__(self):
        scope = self.task_type_id or self.department or "any"  # pyright: ignore[reportAttributeAccessIssue]
        return f"{self.project_id}: {scope} -> {self.reviewer_id}"  # pyright: ignore[reportAttributeAccessIssue]
