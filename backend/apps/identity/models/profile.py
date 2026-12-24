from __future__ import annotations

from django.db import models

from apps.core.models import EntityModel
from apps.identity.choices import (
    TIMEZONE_CHOICES,
    Language,
)
from apps.identity.managers import ProfileManager


class Profile(EntityModel):
    """
    User profile.
    """

    user = models.OneToOneField(
        "identity.User",
        on_delete=models.CASCADE,
        related_name="profile",
    )

    first_name = models.CharField(
        max_length=100,
        blank=True,
        default="",
    )

    last_name = models.CharField(
        max_length=100,
        blank=True,
    )

    display_name = models.CharField(
        max_length=255,
        blank=True,
        default="",
    )

    #: CR-109: an administrator set the first and last name in StudioHub, so the directory's sign-in refresh and
    #: sync leave the names alone until "Use the directory's name again" clears it.
    name_set_here = models.BooleanField(
        default=False,
    )

    avatar = models.ImageField(
        upload_to="avatars/",
        blank=True,
        null=True,
    )

    # Remote avatar URL (frontend mock `avatar_url`, e.g. Unsplash). Mirrors
    # the org Client/Vendor `logo_url` pattern; uploaded files still use
    # `avatar`. The API prefers `avatar_url` when set.
    avatar_url = models.URLField(
        max_length=500,
        blank=True,
        default="",
    )

    phone = models.CharField(
        max_length=30,
        blank=True,
    )

    bio = models.TextField(
        blank=True,
    )

    timezone = models.CharField(
        max_length=64,
        choices=TIMEZONE_CHOICES,
        default="UTC",
    )

    language = models.CharField(
        max_length=10,
        choices=Language.choices,
        default=Language.ENGLISH,
    )

    preferences = models.JSONField(
        default=dict,
        blank=True,
    )

    must_change_password = models.BooleanField(
        default=False,
        db_index=True,
    )

    objects: ProfileManager = ProfileManager()

    class Meta:
        db_table = "identity_profiles"

    @property
    def full_name(self):

        return (f"{self.first_name} {self.last_name}").strip()

    def __str__(self):
        return self.display_name
