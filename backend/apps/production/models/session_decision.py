"""
SessionDecision: a decision made in a Dailies session whose notices are held (CR-90, D-66).

A decision sent with ``playlist_id`` writes no per-decision notice to the artist. It is recorded here instead, and
``SessionNotesService.send`` (Send notes, or the hourly job an hour after the session's last decision) tells each
person once, with every decision on their work, its note and frame. ``sent_at`` marks the rows already sent. The
decision itself is in the status history as any other.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class SessionDecision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        "production.Project", on_delete=models.CASCADE, related_name="session_decisions"
    )
    playlist = models.ForeignKey(
        "production.Playlist", on_delete=models.CASCADE, related_name="session_decisions"
    )
    version = models.ForeignKey(
        "production.Version", on_delete=models.CASCADE, related_name="session_decisions"
    )
    decision = models.CharField(max_length=20)
    note = models.TextField(blank=True, default="")
    frame_number = models.IntegerField(null=True, blank=True)
    #: the parts of a split task sent back with it (CR-72), whose assignees are told too
    part_ids = models.JSONField(default=list, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(default=timezone.now)
    sent_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ("decided_at",)
        indexes = [models.Index(fields=["playlist", "sent_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=["playlist", "version"],
                condition=Q(sent_at__isnull=True),
                name="production_session_decision_one_held_per_version",
            )
        ]

    def __str__(self) -> str:
        return f"{self.decision} on {self.version_id} in {self.playlist_id}"  # pyright: ignore[reportAttributeAccessIssue]
