from typing import Any

from apps.core.api.serializers.base import BaseWriteSerializer
from apps.production.models import Project

from .base import BudgetGatedMixin
from .client import ProjectClientMixin
from .colour import ProjectColourMixin
from .review_folder import ProjectReviewFolderMixin, ReviewFolderGatedMixin
from .vendors import VendorIdsField, VendorNamesField
from .work_folder import ProjectWorkFolderMixin


class ProjectUpdateSerializer(
    ProjectClientMixin,
    ProjectReviewFolderMixin,
    ProjectWorkFolderMixin,
    ProjectColourMixin,
    BudgetGatedMixin,
    ReviewFolderGatedMixin,
    BaseWriteSerializer[Any],
):
    vendor_ids = VendorIdsField()
    vendor_names = VendorNamesField()

    class Meta:
        model = Project
        fields = (
            "code",
            "name",
            "description",
            "type",
            "status",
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
            "review_source_root",
            "review_source_folder",
            "render_folder",
            "work_root",
            "work_folder",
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
