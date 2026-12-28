"""
CR-110: a platform administrator gives and removes roles, system roles included.

Every role ``init_platform`` seeds is a system role, and giving or removing one needed a superuser, so a
platform-admin who was not one could not change anybody's role. Now the system flag protects only the role's
definition; who may give or remove it is decided by ``identity.role.update``, DOM-RBAC-04 (you hold everything the
role grants, for removing too) and SEC-AUTHZ-06 (the person must not hold more than you; only a superuser changes a
superuser's roles). The actors hold the seeded roles and are neither staff nor superusers.
"""

from __future__ import annotations

import pytest
from django.core.cache import cache

from apps.identity.models import Permission, Role, RolePermission, SecurityEvent, UserRole
from apps.identity.tests.directory_helpers import as_user, give_role
from apps.identity.tests.factories import UserFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("seeded_platform_module")]

# In the catalog but in no seeded role (init_platform OPT_IN_PERMISSIONS), so a platform-admin lacks it.
OPT_IN = "production.status.override"


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


def _person(*roles, **kwargs):
    fields = {"is_active": True, "is_staff": False, "is_superuser": False, **kwargs}
    user = UserFactory.create(**fields)
    for code in roles:
        give_role(user, code)
    return user


def _role(code):
    return Role.objects.get(code=code)


def _users_url(role):
    return f"/api/v1/roles/{role.pk}/users/"


def _give(actor, role, user):
    return as_user(actor).post(_users_url(role), {"user_id": str(user.pk)}, format="json")


def _remove(actor, role, user):
    return as_user(actor).delete(_users_url(role), {"user_id": str(user.pk)}, format="json")


def _holds(user, code):
    return UserRole.objects.filter(user=user, role__code=code, is_deleted=False).exists()


def _opt_in_role():
    """A custom role granting a code no seeded role carries."""
    role = Role.objects.create(name="Status fixer", code="status-fixer", is_active=True)
    RolePermission.objects.create(
        role=role, permission=Permission.objects.get(code=OPT_IN), granted=True
    )
    return role


@pytest.fixture
def platform_admin():
    return _person("platform-admin")


class TestAPlatformAdminChangesRoles:
    def test_gives_a_system_role(self, platform_admin):
        artist = _person("artist")
        lead = _role("lead-artist")
        assert lead.is_system

        response = _give(platform_admin, lead, artist)

        assert response.status_code == 201, response.content
        assert _holds(artist, "lead-artist")
        event = SecurityEvent.objects.filter(
            metadata__action="assign", metadata__user_id=str(artist.pk)
        ).get()
        assert event.metadata["role_id"] == str(lead.pk)

    def test_removes_a_system_role(self, platform_admin):
        artist = _person("artist", "lead-artist")

        response = _remove(platform_admin, _role("lead-artist"), artist)

        assert response.status_code == 200, response.content
        assert not _holds(artist, "lead-artist")
        assert _holds(artist, "artist")

    def test_gives_and_removes_platform_admin_on_a_peer(self, platform_admin):
        other = _person("artist")
        role = _role("platform-admin")

        assert _give(platform_admin, role, other).status_code == 201
        assert _holds(other, "platform-admin")
        assert _remove(platform_admin, role, other).status_code == 200
        assert not _holds(other, "platform-admin")

    def test_not_their_own_roles(self, platform_admin):
        response = _give(platform_admin, _role("artist"), platform_admin)

        assert response.status_code == 400
        assert not _holds(platform_admin, "artist")
        assert _remove(platform_admin, _role("platform-admin"), platform_admin).status_code == 400
        assert _holds(platform_admin, "platform-admin")


class TestWhatStillRefuses:
    def test_an_org_admin_cannot_give_a_role(self):
        org_admin = _person("org-admin")
        artist = _person()

        assert _give(org_admin, _role("artist"), artist).status_code == 403
        assert not _holds(artist, "artist")

    def test_not_on_a_superuser(self, platform_admin):
        boss = _person("lead-artist", is_superuser=True)

        assert _give(platform_admin, _role("artist"), boss).status_code == 403
        assert _remove(platform_admin, _role("lead-artist"), boss).status_code == 403
        assert _holds(boss, "lead-artist")
        assert not _holds(boss, "artist")

    def test_not_on_someone_who_holds_more(self, platform_admin):
        fixer = _opt_in_role()
        senior = _person("lead-artist")
        UserRole.objects.create(user=senior, role=fixer)

        assert _give(platform_admin, _role("artist"), senior).status_code == 403
        assert _remove(platform_admin, _role("lead-artist"), senior).status_code == 403
        assert _holds(senior, "lead-artist")

    def test_removing_a_role_needs_everything_it_grants(self, platform_admin):
        fixer = _opt_in_role()
        artist = _person("artist")
        UserRole.objects.create(user=artist, role=fixer)

        response = _remove(platform_admin, fixer, artist)

        assert response.status_code == 403
        assert _holds(artist, "status-fixer")

    def test_removing_it_from_a_deactivated_person_too(self, platform_admin):
        # A deactivated person resolves to no permissions, so SEC-AUTHZ-06 lets this through: DOM-RBAC-04 refuses.
        fixer = _opt_in_role()
        former = _person("artist", is_active=False)
        UserRole.objects.create(user=former, role=fixer)

        assert _remove(platform_admin, fixer, former).status_code == 403
        assert _holds(former, "status-fixer")

    def test_giving_a_role_needs_everything_it_grants(self, platform_admin):
        artist = _person("artist")

        assert _give(platform_admin, _opt_in_role(), artist).status_code == 403
        assert not _holds(artist, "status-fixer")

    def test_a_system_role_itself_still_needs_a_superuser(self, platform_admin):
        lead = _role("lead-artist")
        client = as_user(platform_admin)
        permission = Permission.objects.get(code="identity.user.view")

        renamed = client.patch(f"/api/v1/roles/{lead.pk}/", {"name": "Lead"}, format="json")
        granted = client.post(
            f"/api/v1/roles/{lead.pk}/permissions/",
            {"permission_id": str(permission.pk)},
            format="json",
        )

        assert renamed.status_code == 403
        assert granted.status_code == 403
        lead.refresh_from_db()
        assert lead.name != "Lead"

    def test_a_superuser_still_changes_anyone(self):
        boss = _person(is_superuser=True)
        admin = _person("platform-admin")

        assert _give(boss, _role("lead-artist"), admin).status_code == 201
        assert _remove(boss, _role("lead-artist"), admin).status_code == 200
