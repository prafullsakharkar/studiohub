from typing import Any

from rest_framework import serializers

from apps.core.api.serializers.base import BaseWriteSerializer
from apps.production.models import Project

from .base import BudgetGatedMixin
from .client import ProjectClientMixin
from .colour import ProjectColourMixin
from .vendors import VendorIdsField, VendorNamesField


class ProjectCreateSerializer(
    ProjectClientMixin, ProjectColourMixin, BudgetGatedMixin, BaseWriteSerializer[Any]
):
    id = serializers.UUIDField(read_only=True)
    uuid = serializers.UUIDField(read_only=True)
    vendor_ids = VendorIdsField()
    vendor_names = VendorNamesField()

    class Meta:
        model = Project
        fields = (
            "id",
            "uuid",
            "code",
            "name",
            "description",
            "type",
            "status",
            "workflow_type",
            "fps",
            "resolution",
            "aspect_ratio",
            "color_space",
            "approve_task_on_version_approval",
            "review_burn_ins",
            "review_view",
            "review_look",
            "review_grades",
            "review_downloads",
            "review_slates",
            "review_slate_note",
            "start_date",
            "delivery_date",
            "thumbnail_url",
            "budget_usd",
            "supervisor",
            "cg_supervisor",
            "coordinator",
            "client_id",
            "client_name",
            "client_contact_id",
            "client_contact_name",
            "vendor_ids",
            "vendor_names",
            "vendor_team_ids",
        )
        read_only_fields = ("id", "uuid")
