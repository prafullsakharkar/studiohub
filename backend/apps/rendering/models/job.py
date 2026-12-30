"""
One render farm job as StudioHub last read it (docs/sync CR-111).

Written only by the sync (``RenderJobService.apply``), never through the API. The farm's own words are kept as read
(``name``, ``owner_name``, ``farm_status``, the paths); ``project``, ``task`` and ``owner`` are StudioHub's links,
made by code from the paths and the username (Q-111-1, Q-111-2) and never guessed. A job gone from the farm keeps
its row with ``removed_at``.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.db import models

from apps.core.models.bases.timestamp import TimeStampedModel
from apps.core.models.bases.uuid import UUIDModel
from apps.rendering.constants.status import FarmKind, LinkRule, RenderJobStatus


class RenderJob(UUIDModel, TimeStampedModel):
    farm = models.CharField(max_length=20, choices=FarmKind.choices, default=FarmKind.MUSTER)

    # The farm's id for the job (Muster's job id).
    external_id = models.CharField(max_length=64)

    name = models.CharField(max_length=255, blank=True, default="")

    # The farm's username of whoever submitted it, and the StudioHub account it is (Q-111-2).
    owner_name = models.CharField(max_length=150, blank=True, default="")

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="render_jobs",
    )

    template = models.CharField(max_length=150, blank=True, default="")

    status = models.CharField(
        max_length=20,
        choices=RenderJobStatus.choices,
        default=RenderJobStatus.QUEUED,
        db_index=True,
    )

    farm_status = models.CharField(max_length=64, blank=True, default="")

    # 0 to 100.
    progress = models.PositiveSmallIntegerField(default=0)

    first_frame = models.IntegerField(blank=True, null=True)

    last_frame = models.IntegerField(blank=True, null=True)

    scene_file = models.CharField(max_length=1024, blank=True, default="")

    output_folder = models.CharField(max_length=1024, blank=True, default="")

    # What the farm's job says about its project and department, as typed in the submitter.
    farm_project = models.CharField(max_length=255, blank=True, default="")

    farm_department = models.CharField(max_length=255, blank=True, default="")

    # The sequence and shot the farm names the job for (Muster's Shot field, or the job's name), its own spelling.
    farm_sequence = models.CharField(max_length=255, blank=True, default="")

    farm_shot = models.CharField(max_length=255, blank=True, default="")

    project = models.ForeignKey(
        "production.Project",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="render_jobs",
    )

    task = models.ForeignKey(
        "production.Task",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="render_jobs",
    )

    link_rule = models.CharField(
        max_length=20, choices=LinkRule.choices, blank=True, default=LinkRule.NONE
    )

    submitted_at = models.DateTimeField(blank=True, null=True)

    started_at = models.DateTimeField(blank=True, null=True)

    finished_at = models.DateTimeField(blank=True, null=True)

    # The sync that last found it on the farm, and the one that found it gone.
    last_seen_at = models.DateTimeField(blank=True, null=True)

    removed_at = models.DateTimeField(blank=True, null=True, db_index=True)

    # The columns Django adds for the relations above, for the type checker.
    owner_id: Any  # pyright: ignore[reportUninitializedInstanceVariable]
    project_id: Any  # pyright: ignore[reportUninitializedInstanceVariable]
    task_id: Any  # pyright: ignore[reportUninitializedInstanceVariable]

    class Meta:
        db_table = "rendering_render_jobs"
        ordering = ("-submitted_at", "-created_at")
        constraints = [
            models.UniqueConstraint(
                fields=["farm", "external_id"], name="rendering_job_farm_external_uniq"
            ),
            models.CheckConstraint(
                condition=models.Q(progress__lte=100), name="rendering_job_progress_lte_100"
            ),
        ]
        indexes = [
            models.Index(fields=["project", "status"], name="rendering_job_proj_status_idx"),
        ]

    def __str__(self) -> str:
        return f"{FarmKind(self.farm).label} job {self.external_id}"
