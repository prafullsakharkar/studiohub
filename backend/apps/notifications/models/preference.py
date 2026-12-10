"""
What a person does not want to be told (docs/review-pipeline RP-11, C-RP-30, Q-RP-48 and Q-RP-49 = A).

One row per person, written on their first save. A muted kind is not written for them at all
(``FanoutService``); unmuting brings back nothing. ``note_mention`` and ``review_invited`` cannot be
muted (``UNMUTABLE_KINDS``). A person without a row mutes nothing and gets no daily summary (CR-85).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone


class NotificationPreference(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="notification_preference",
    )
    #: kind values, in the kinds' order, each once
    muted_kinds = models.JSONField(default=list, blank=True)
    #: CR-85 (D-61): a morning e-mail on working days with what came back, what is due and what waits; off by default
    daily_summary = models.BooleanField(default=False)
    #: when the last summary was made for this person, sent or empty; at most one per studio day
    summary_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "notifications_preference"

    def __str__(self) -> str:
        return f"preferences of {self.user_id}"  # pyright: ignore[reportAttributeAccessIssue]
