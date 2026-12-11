from django.db.models import QuerySet

from apps.production.models import EditorialCut, ProjectMembership
from apps.production.selectors.base import ProductionBaseSelector


class ProjectMembershipSelector(ProductionBaseSelector):
    @classmethod
    def get_queryset(cls, *, request=None, view=None) -> QuerySet[ProjectMembership]:
        return ProjectMembership.objects.select_related(
            "project", "user"
        ).all()

    @classmethod
    def narrowed_on(cls, user, project) -> list[ProjectMembership]:
        """The caller's active, internal memberships on ``project`` that are narrowed by department or show (CR-92)."""
        from apps.production.selectors import internal_scope

        if user is None or not getattr(user, "is_authenticated", False) or project is None:
            return []
        return [m for m in cls._internal_memberships(user).filter(project=project) if internal_scope.is_narrowed(m)]

    @classmethod
    def sharing_narrowing(
        cls, queryset: QuerySet[ProjectMembership], *, memberships: list[ProjectMembership]
    ) -> QuerySet[ProjectMembership]:
        """
        What a narrowed member may list of the project's members (CR-92, D-68): the active, internal members who
        share the narrowing of one of ``memberships``. Nothing when there is none. Deleted memberships are already
        left out by the default manager.
        """
        from django.db.models import Q

        from apps.production.selectors import internal_scope

        shared = Q(pk__in=[])
        for membership in memberships:
            shared |= internal_scope.members_sharing(internal_scope.narrowing_of(membership))
        return queryset.filter(shared).filter(status__iexact="active", vendor_id="", client_id="")


class EditorialCutSelector(ProductionBaseSelector):
    @classmethod
    def get_queryset(cls, *, request=None, view=None) -> QuerySet[EditorialCut]:
        return EditorialCut.objects.select_related("project").all()

