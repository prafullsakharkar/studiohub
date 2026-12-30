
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

        CR-114: for those who see everyone, ``retrieve`` and ``restore`` also find a deleted login, and
        ``?deleted=true`` lists deleted logins only; anyone else gets nothing for ``?deleted=true``.
        """
        if request is None:
            return cls._annotated(User.objects.get_queryset())
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return User.objects.get_queryset().none()
        action = getattr(view, "action", None)
        wants_deleted = action == "list" and request.query_params.get("deleted") == "true"
        if not cls.sees_everyone(user):
            # Only themselves, and never as a deleted login (one cannot sign in).
            return User.objects.get_queryset().none() if wants_deleted else cls._annotated(User.objects.filter(pk=user.pk))
        # CR-114: who sees everyone also finds a deleted login, to read it and restore it, and lists them on asking.
        if wants_deleted:
            return cls._annotated(User.objects.deleted())
        if action in cls.DELETED_REACHED_BY:
            return cls._annotated(User.objects.with_deleted())
        return cls._annotated(User.objects.get_queryset())

    #: The detail actions that also find a deleted login (CR-114): reading it and restoring it, nothing else.
    DELETED_REACHED_BY = frozenset({"retrieve", "restore"})

    @classmethod
    def sees_everyone(cls, user) -> bool:
        """Superusers, staff and holders of an ADMIN-priority role (CR-107)."""
        if user.is_superuser or user.is_staff:
            return True
        from apps.identity.selectors.rbac import RoleSelector

        return RoleSelector.holds_admin_role(user)

    @classmethod
    def _annotated(cls, qs) -> UserQuerySet:
        # Read by the serializers' auth_source without one query per row (ADR-0039).
        return qs.select_related("profile").annotate(
            is_directory_account=Exists(ExternalIdentity.objects.filter(user=OuterRef("pk"))),
        )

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
