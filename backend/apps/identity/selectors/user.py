
from django.db.models import Exists, OuterRef

from apps.identity.models import (
    ExternalIdentity,
    User,
)
from apps.identity.querysets.user import UserQuerySet
from apps.identity.selectors.base import (
    IdentityBaseSelector,
)


class UserSelector(
    IdentityBaseSelector,
):
    """
    Read operations for User.
    """

    model = User

    @classmethod
    def get_queryset(
        cls,
        *,
        request=None,
        view=None,
    ) -> UserQuerySet:
        """
        User directory scoping (org-removal B7): the organization dimension
        is gone, so the directory is platform-global for staff, with the
        self-service carve-out preserved: a caller may always retrieve
        their own user record (equivalent to ``me``).

        Superusers, staff and holders of an ADMIN-priority role (CR-107:
        a platform-admin need not be staff) see everyone; other callers see
        only themselves. Permission gates (``identity.user.view`` etc.) run
        before this queryset is consulted, and SEC-AUTHZ-06 decides on whom
        an action may be taken.
        """
        qs = User.objects.get_queryset().select_related("profile").annotate(
            # Read by the serializers' auth_source without one query per row (ADR-0039).
            is_directory_account=Exists(ExternalIdentity.objects.filter(user=OuterRef("pk"))),
        )
        if request is None:
            return qs
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return qs.none()
        if user.is_superuser or user.is_staff:
            return qs
        from apps.identity.selectors.rbac import RoleSelector

        if RoleSelector.holds_admin_role(user):
            return qs
        return qs.filter(pk=user.pk)

    @classmethod
    def get_by_email(
        cls,
        email,
    ):
        return cls.filter(
            email=email,
        ).first()

    @classmethod
    def active(
        cls,
    ):
        return cls.filter(
            is_active=True,
        )

    @classmethod
    def verified(
        cls,
    ):
        return cls.filter(
            is_email_verified=True,
        )

    @classmethod
    def staff(
        cls,
    ):
        return cls.filter(
            is_staff=True,
        )

    @classmethod
    def for_email_search(
        cls,
        value,
    ):
        return cls.filter(
            email__icontains=value,
        )
