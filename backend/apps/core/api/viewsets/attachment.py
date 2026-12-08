"""
Attachment API viewsets.
"""

from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from apps.core.api.mixins.response import ResponseEnvelopeMixin
from apps.core.api.serializers.attachment import (
    AttachmentCreateSerializer,
    AttachmentDetailSerializer,
    AttachmentListSerializer,
    AttachmentSerializer,
    AttachmentUpdateSerializer,
)
from apps.core.events.attachment_events import (
    AttachmentChanged,
    AttachmentRemoved,
    AttachmentUploaded,
    attachment_payload,
)
from apps.core.logging.logger import get_logger
from apps.core.models.attachment import Attachment
from apps.core.selectors.attachment import AttachmentSelector
from apps.core.services import attachment_records
from apps.core.utils.client_ip import client_ip_from_meta

logger = get_logger("attachments")


class AttachmentViewSet(ResponseEnvelopeMixin, viewsets.ModelViewSet):  # pyright: ignore[reportMissingTypeArgument]
    """
    ViewSet for Attachment management.

    A caller reaches the files they uploaded and, since CR-52, the files on any record they may open
    (superusers see all): the queryset comes from ``AttachmentSelector``, and anything else is a 404.
    ``?entity_type=&entity_id=`` lists a record's files; without it the list is the caller's uploads.
    Only the uploader edits a file; the uploader and holders of ``file.delete`` delete it (403).
    The file itself leaves only through the signed download link in ``file`` / ``download_url``.
    """

    permission_classes = (IsAuthenticated,)

    @property
    def throttle_scope(self):
        """Uploads are rate limited per user (``upload`` in DRF's throttle rates); reads are not."""
        return "upload" if getattr(self, "action", None) == "create" else None

    queryset = Attachment.objects.all()
    serializer_class = AttachmentSerializer
    lookup_field = "id"
    lookup_url_kwarg = "uuid"

    search_fields = (
        "name",
        "description",
        "mime_type",
    )

    filterset_fields = (
        "file_type",
        "is_public",
        "entity_type",
        "entity_id",
    )

    resource_name = "Attachment"

    def get_queryset(self):
        return AttachmentSelector.get_queryset(request=self.request, view=self).select_related(
            "created_by", "created_by__profile"
        )

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        user = request.user
        if self.action not in ("update", "partial_update", "destroy"):
            return
        if getattr(user, "is_superuser", False) or obj.created_by_id == user.pk:
            return
        if self.action == "destroy" and attachment_records.may_delete_any(user):
            return
        raise PermissionDenied()

    def _log(self, event, attachment, **extra):
        logger.info(
            event,
            attachment_id=str(attachment.pk),
            user_id=str(self.request.user.pk),
            ip=client_ip_from_meta(self.request.META),
            **extra,
        )

    def _publish(self, event, attachment, **extra):
        event.dispatch(
            **attachment_payload(
                attachment,
                actor_id=self.request.user.pk,
                ip=client_ip_from_meta(self.request.META),
                **extra,
            )
        )

    def perform_create(self, serializer):
        attachment = serializer.save(created_by=self.request.user, updated_by=self.request.user)
        self._publish(AttachmentUploaded, attachment)
        self._log(
            "attachment_uploaded",
            attachment,
            file_size=attachment.file_size,
            mime_type=attachment.mime_type,
        )

    def perform_update(self, serializer):
        attachment = serializer.save(updated_by=self.request.user)
        fields = sorted(serializer.validated_data)
        self._log("attachment_updated", attachment, fields=fields)
        self._publish(AttachmentChanged, attachment, fields=fields)

    def perform_destroy(self, instance):
        self._log("attachment_deleted", instance, file_size=instance.file_size)
        self._publish(AttachmentRemoved, instance)
        instance.delete(user=self.request.user)

    def get_serializer_class(self):
        if self.action == "list":
            return AttachmentListSerializer
        elif self.action == "retrieve":
            return AttachmentDetailSerializer
        elif self.action in ["create"]:
            return AttachmentCreateSerializer
        elif self.action in ["update", "partial_update"]:
            return AttachmentUpdateSerializer
        return super().get_serializer_class()


class CompatAttachmentViewSet(AttachmentViewSet):  # pyright: ignore[reportMissingTypeArgument]
    """Frontend contract alias: /api/v1/attachments/ returns a bare array.

    The canonical /api/v1/core/attachments/ stays paginated; the compat
    prefix serves the AttachmentService shape (AttachmentItem[]).
    """

    pagination_class = None
