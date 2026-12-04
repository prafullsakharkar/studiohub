"""
Sequence model.

A Sequence groups Shots within a Project. It is a Project-scoped
entity that supports soft-delete (archive) and restore via the
canonical ``EntityModel`` soft-delete machinery.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models.functions import Upper

from apps.core.models.bases import EntityModel
from apps.production.constants import ProductionStatus


class Sequence(EntityModel):
    """
    Sequence within a Project.
    """

    project = models.ForeignKey(
        "production.Project",
        on_delete=models.CASCADE,
        related_name="sequences",
        db_index=True,
    )
    # The show (cut) this record belongs to. A show-bound membership sees only records of its show
    # (TPN review TM-002, ADR-0033 D2); none means not yet assigned to a show, which hides the record
    # from show-bound members and leaves it visible to project-wide ones.
    show = models.ForeignKey(
        "production.Show",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sequences",
        db_index=True,
    )

    # Episodic projects file a sequence under an episode; its shots follow it (D-12).
    # Standard projects have none. Legacy rows may have none until someone sets one.
    episode = models.ForeignKey(
        "production.Episode",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="sequences",
    )

    code = models.CharField(max_length=50, db_index=True)
    name = models.CharField(max_length=255, blank=True, default="")

    status = models.CharField(
        max_length=30,
        choices=ProductionStatus.choices,
        default=ProductionStatus.NOT_STARTED,
        db_index=True,
    )

    description = models.TextField(blank=True, default="")
    frame_in = models.PositiveIntegerField(default=1001)
    frame_out = models.PositiveIntegerField(default=1100)

    department = models.CharField(max_length=100, blank=True, default="")

    # Frontend contract: sequence lead artist (searchable, denormalized name
    # alongside the FK like Task assignee).
    lead_artist = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="led_sequences",
    )
    lead_artist_name = models.CharField(max_length=255, blank=True, default="")

    tags = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    # CR-68: the archive that soft-deleted this row (its own, or a parent's cascade); a restore of
    # the root brings back exactly the rows that carry its id.
    archive_batch_id = models.UUIDField(null=True, blank=True, db_index=True, editable=False)

    class Meta:
        db_table = "production_sequence"
        ordering = ("code",)
        unique_together = [("project", "code")]
        constraints = [
            models.UniqueConstraint(
                Upper("code"), "project", name="production_sequence_project_ucode_uniq"
            ),
            models.CheckConstraint(
                condition=models.Q(frame_out__gte=models.F("frame_in")),
                name="production_sequence_frame_range_ck",
            ),
        ]
        indexes = [
            models.Index(fields=["project", "code"]),
            models.Index(fields=["project", "episode"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"
