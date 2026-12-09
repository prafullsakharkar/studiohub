"""
A project's default reviewers (CR-75, DECISIONS D-51).

One rule names who reviews a task type's work on a project; a rule without a task type covers
every task type that has none of its own. A new task without a reviewer gets the first that fits
(``selectors.default_reviewer``). A rule changes no task by itself.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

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
        help_text="Empty: every task type without a rule of its own.",
    )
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
                condition=models.Q(task_type__isnull=True),
                name="production_defaultreviewer_project_uniq",
            ),
        ]

    def __str__(self):
        return f"{self.project_id}: {self.task_type_id or 'any'} -> {self.reviewer_id}"  # pyright: ignore[reportAttributeAccessIssue]
