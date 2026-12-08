"""
Attachment selectors.
"""

from __future__ import annotations

from django.db.models import Q, QuerySet
from django.utils import timezone

from apps.core.models.attachment import Attachment
from apps.core.selectors.base import BaseSelector
from apps.core.services import attachment_records


class AttachmentSelector(BaseSelector):
    """
    Selector for Attachment model.

    A file on a record is seen by whoever may open that record now, its uploader included: losing the
    record (or its being archived) hides the file (CR-52). A file on no record is its uploader's own.
    Expired files are hidden. Superusers (break-glass) see every file. A read without a request is an
    internal read and is not narrowed.
    """

    model = Attachment

    @classmethod
    def for_user(cls, user, *, entity_type: str | None = None) -> QuerySet[Attachment]:
        """
        Attachments ``user`` may see; none for anonymous or inactive callers. ``entity_type`` limits
        the record check to one kind, for a caller that filters on it anyway.
        """
        queryset = cls.model.objects.all()

        if user is None or not getattr(user, "is_authenticated", False):
            return queryset.none()

        if not getattr(user, "is_active", True):
            return queryset.none()

        if getattr(user, "is_superuser", False):
            return queryset

        return queryset.filter(
            Q(entity_type="", created_by=user) | attachment_records.readable_q(user, entity_type)
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))

    @classmethod
    def get_queryset(
        cls,
        *,
        request=None,
        view=None,
    ) -> QuerySet[Attachment]:
        """
        Attachments the request's user may see (all of them when there is no request).

        A list that names no record (``entity_id``) is the caller's own uploads, not every file of
        every record they can open.
        """
        if request is None:
            return cls.model.objects.all()

        user = getattr(request, "user", None)
        if getattr(view, "action", None) != "list":
            return cls.for_user(user)

        params = getattr(request, "query_params", {})
        queryset = cls.for_user(user, entity_type=params.get("entity_type") or None)
        if params.get("entity_id") or getattr(user, "is_superuser", False):
            return queryset
        return queryset.filter(created_by=user)
