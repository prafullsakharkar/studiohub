"""
Background Job ViewSet.
"""
from rest_framework import mixins
from rest_framework.decorators import action

from apps.audit.api.viewsets.base import AuditEntityViewSet
from apps.audit.constants.permissions import AuditPermissions
from apps.audit.filters.background_job import BackgroundJobFilter
from apps.audit.selectors.background_job import BackgroundJobSelector
from apps.audit.serializers.background_job import BackgroundJobSerializer
from apps.audit.services.background_job import BackgroundJobService
from apps.core.api.exceptions.api import ConflictException
from apps.core.api.pagination import StandardPagination


class JobActionNotSupported(ConflictException):
    """Retry and Cancel on a background job (409, CR-97): the page records what ran, it drives nothing."""

    default_detail = (
        "A background job cannot be retried or cancelled from here: this page only records what ran. "
        "Run the work again from where it started."
    )
    default_code = "not_supported"


class BackgroundJobViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    AuditEntityViewSet,  # pyright: ignore[reportMissingTypeArgument]
):
    """
    ViewSet for BackgroundJob.
    """
    
    serializer_class = BackgroundJobSerializer

    # Reads require the audit.view permission (seeded to production-tier
    # roles); retry/cancel keep their UPDATE gate and answer 409 (CR-97).
    permission_map = {
        "list": (AuditPermissions.VIEW,),
        "retrieve": (AuditPermissions.VIEW,),
        "retry": (AuditPermissions.UPDATE,),
        "cancel": (AuditPermissions.UPDATE,),
    }
    service_class = BackgroundJobService
    pagination_class = StandardPagination
    selector_class = BackgroundJobSelector
    filter_class = BackgroundJobFilter
    
    search_fields = (
        "job_id", "job_type", "description", "worker_id", "queue_name",
    )

    def get_queryset(self):
        queryset = self.selector_class.get_queryset(
            request=self.request,
            view=self,
        )
        return self.filter_class(queryset, data=self.request.query_params).qs

    # Retry and Cancel only ever changed the row: nothing stops or runs a task again from here, so both
    # answer 409 on every row (CR-97, Q-97-2 = A). The routes stay, so an old page gets a clear answer.
    @action(detail=True, methods=["post"])
    def retry(self, request, *args, **kwargs):
        self.get_object()
        raise JobActionNotSupported()

    @action(detail=True, methods=["post"])
    def cancel(self, request, *args, **kwargs):
        self.get_object()
        raise JobActionNotSupported()
