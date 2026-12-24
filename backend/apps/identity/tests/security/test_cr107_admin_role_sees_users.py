"""
CR-107: a holder of an ADMIN-priority role sees every user, staff or not.

``UserSelector`` showed every user only to superusers and staff, so a platform-admin who was not staff could hold
``identity.user.reset_password`` and still get 404 for anyone else (the Account tab empty, CR-106's Set password
refused). Now an active, live ADMIN-priority role held directly also opens the directory; permission codes still
decide what may be done, and SEC-AUTHZ-06 on whom. Roles below ADMIN, and roles given through a group, change nothing.
The actors hold real role grants and are never staff.
"""

from __future__ import annotations

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.identity.choices.rbac import RolePriority
from apps.identity.models import Group, GroupMember, GroupRole, Role, UserRole
from apps.identity.selectors.rbac import RoleSelector
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.selectors.base import ProductionBaseSelector

CODES = ("identity.user.view", "identity.user.update", "identity.user.reset_password")
NEW = "Brand-New-Pass-42!"


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


def _role(priority=RolePriority.ADMIN, code="studio-admin"):
    return Role.objects.create(name=code, code=code, priority=priority)


def _actor(priority=RolePriority.ADMIN):
    """Not staff, holding the user-administration codes and one role of ``priority``."""
    user = UserFactory.create(is_active=True, is_staff=False, is_superuser=False)
    grant_permissions(user, *CODES)
    role = _role(priority)
    assignment = UserRole.objects.create(user=user, role=role)
    return user, role, assignment


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _other():
    return UserFactory.create(is_active=True)


def _listed(client):
    response = client.get("/api/v1/identity/users/")
    assert response.status_code == 200, response.content
    return {row["id"] for row in response.json()}  # a bare array


@pytest.mark.django_db
class TestAnAdminRoleOpensTheDirectory:
    def test_a_platform_admin_who_is_not_staff_lists_and_reads_another_user(self):
        actor, _, _ = _actor()
        other = _other()
        client = _client(actor)

        assert client.get(f"/api/v1/identity/users/{other.pk}/").status_code == 200
        assert {str(actor.pk), str(other.pk)} <= _listed(client)

    def test_and_sets_their_password_cr106(self):
        actor, _, _ = _actor()
        other = _other()

        response = _client(actor).post(
            f"/api/v1/identity/users/{other.pk}/set-password/",
            {"new_password": NEW, "confirm_password": NEW},
            format="json",
        )

        assert response.status_code == 200, response.content
        other.refresh_from_db()
        assert other.check_password(NEW)

    def test_the_target_rule_still_applies_sec_authz_06(self):
        actor, _, _ = _actor()
        superuser = UserFactory.create(is_active=True, is_superuser=True, is_staff=True)
        client = _client(actor)

        assert client.get(f"/api/v1/identity/users/{superuser.pk}/").status_code == 200
        assert (
            client.post(f"/api/v1/identity/users/{superuser.pk}/reset-password/").status_code == 403
        )

    def test_reading_still_needs_identity_user_view(self):
        user = UserFactory.create(is_active=True, is_staff=False)
        grant_permissions(user, "identity.user.update")
        UserRole.objects.create(user=user, role=_role())
        other = _other()

        assert _client(user).get(f"/api/v1/identity/users/{other.pk}/").status_code == 403


@pytest.mark.django_db
class TestWhatDoesNotOpenIt:
    @pytest.mark.parametrize(
        "priority",
        [RolePriority.MANAGER, RolePriority.LEAD, RolePriority.MEMBER],
        ids=lambda p: p.label,
    )
    def test_a_role_below_admin(self, priority):
        actor, _, _ = _actor(priority)
        other = _other()
        client = _client(actor)

        assert client.get(f"/api/v1/identity/users/{other.pk}/").status_code == 404
        assert _listed(client) == {str(actor.pk)}

    def test_an_inactive_admin_role(self):
        actor, role, _ = _actor()
        Role.objects.filter(pk=role.pk).update(is_active=False)

        assert _client(actor).get(f"/api/v1/identity/users/{_other().pk}/").status_code == 404

    def test_a_deleted_admin_role(self):
        actor, role, _ = _actor()
        Role.objects.filter(pk=role.pk).update(is_deleted=True)

        assert _client(actor).get(f"/api/v1/identity/users/{_other().pk}/").status_code == 404

    def test_a_deleted_assignment(self):
        actor, _, assignment = _actor()
        UserRole.objects.filter(pk=assignment.pk).update(is_deleted=True)

        assert _client(actor).get(f"/api/v1/identity/users/{_other().pk}/").status_code == 404

    def test_an_admin_role_given_through_a_group(self):
        user = UserFactory.create(is_active=True, is_staff=False)
        grant_permissions(user, *CODES)
        group = Group.objects.create(name="Admins", code="admins")
        GroupRole.objects.create(group=group, role=_role())
        GroupMember.objects.create(group=group, user=user)

        assert RoleSelector.holds_admin_role(user) is False
        assert _client(user).get(f"/api/v1/identity/users/{_other().pk}/").status_code == 404


@pytest.mark.django_db
class TestOneRuleForUsersAndProjects:
    def test_production_asks_identity(self):
        actor, role, _ = _actor()
        assert RoleSelector.holds_admin_role(actor) is True
        assert ProductionBaseSelector.is_platform_admin(actor) is True

        Role.objects.filter(pk=role.pk).update(is_active=False)

        assert RoleSelector.holds_admin_role(actor) is False
        assert ProductionBaseSelector.is_platform_admin(actor) is False

    def test_nobody_and_an_unsaved_user(self):
        from apps.identity.models import User

        assert RoleSelector.holds_admin_role(None) is False
        assert RoleSelector.holds_admin_role(User(email="x@example.test")) is False
