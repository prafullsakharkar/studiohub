"""
Global person directory model.

Platform-global person record with an optional link to the auth identity
(``identity.User``) plus department/team/office membership. No organization FK.
``user`` keeps the reverse accessor ``directory_person_profiles``.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from apps.core.models.bases import LifecycleModel, NamedEntityModel, PlatformScopedModel


class Person(PlatformScopedModel, LifecycleModel, NamedEntityModel):
    """Person entity in the platform directory."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="directory_person_profiles",
        null=True,
        blank=True,
        db_index=True,
        help_text="Linked auth identity.",
    )

    #: The code HR gives the employee (CR-105); optional, unique ignoring case among live people.
    employee_code = models.CharField(
        _("Employee code"),
        max_length=30,
        blank=True,
        default="",
        db_index=True,
    )

    role = models.ForeignKey(
        "masterdata.Position",
        on_delete=models.SET_NULL,
        related_name="persons",
        null=True,
        blank=True,
        db_index=True,
    )

    department = models.ForeignKey(
        "masterdata.Department",
        on_delete=models.SET_NULL,
        related_name="persons",
        null=True,
        blank=True,
        db_index=True,
    )

    team = models.ForeignKey(
        "masterdata.Team",
        on_delete=models.SET_NULL,
        related_name="persons",
        null=True,
        blank=True,
        db_index=True,
    )

    office = models.ForeignKey(
        "masterdata.Office",
        on_delete=models.SET_NULL,
        related_name="persons",
        null=True,
        blank=True,
        db_index=True,
    )

    seniority = models.CharField(max_length=32, blank=True, default="")

    skills = models.JSONField(default=list, blank=True)

    timezone = models.CharField(max_length=100, blank=True, default="")

    security_clearance = models.CharField(max_length=64, blank=True, default="")

    availability_status = models.CharField(max_length=32, blank=True, default="")

    email = models.EmailField(
        _("Email"),
        blank=True,
        default="",
        db_index=True,
    )

    phone = models.CharField(
        _("Phone"),
        max_length=20,
        blank=True,
        default="",
        db_index=True,
    )

    date_of_birth = models.DateField(
        _("Date of Birth"),
        null=True,
        blank=True,
    )

    nationality = models.CharField(
        _("Nationality"),
        max_length=100,
        blank=True,
        default="",
    )

    #: Fields kept out of audit snapshots (``apps/audit/signals/change_tracking.py``).
    audit_exclude_fields = (
        "name",
        "email",
        "phone",
        "date_of_birth",
        "nationality",
        "security_clearance",
    )

    class Meta:
        verbose_name = _("Person")
        verbose_name_plural = _("People")
        db_table = "masterdata_person"
        ordering = ["name"]
        indexes = [
            models.Index(fields=["name"]),
        ]
        constraints = [
            # One live person per user. Soft-deleted people do not hold the link
            # (restoring one re-checks it).
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(is_deleted=False, user__isnull=False),
                name="uq_masterdata_person_user",
            ),
            models.UniqueConstraint(
                Lower("email"),
                condition=models.Q(is_deleted=False) & ~models.Q(email=""),
                name="masterdata_person_uq_email_ci",
            ),
            models.UniqueConstraint(
                Lower("employee_code"),
                condition=models.Q(is_deleted=False) & ~models.Q(employee_code=""),
                name="masterdata_person_uq_employee_code_ci",
            ),
        ]

    def __str__(self):
        # The name is personal data: it must not reach admin pages, logs or exception text.
        return f"Person {self.pk}"
