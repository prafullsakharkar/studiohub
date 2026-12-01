"""
CR-62: the last-administrator guard (DOM-RBAC-05) counts the people who can really administer:
active superusers and holders of an identity code other than a read. Most roles hold
``identity.user.view``, which used to make every artist count, so the guard never fired. It also
covers deactivating, archiving and an update that turns ``is_active`` or ``is_superuser`` off.
"""

from __future__ import annotations

import pytest
from django.core.cache import cache
from django.core.exceptions import ValidationError

from apps.identity.models import Group, GroupMember, GroupRole, Role, User, UserRole
from apps.identity.services.directory.accounts import DirectoryAccountService
from apps.identity.services.rbac import (
    GroupService,
    RbacGuardMixin,
    RoleService,
    is_administrative_code,
)
from apps.identity.services.user import UserService
from apps.identity.tests.directory_helpers import (
    FakeDirectory,
    as_user,
    configure,
    give_role,
    session,
)
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import ensure_permission, grant_permissions

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("seeded_platform_module")]

LAST = "last user"


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


def _person(*roles, **fields):
    user = UserFactory.create(**fields)
    for code in roles:
        give_role(user, code)
    return user


@pytest.fixture
def artist():
    """Holds ``identity.user.view`` (to pick people), as do most seeded roles."""
    user = _person("artist")
    assert "identity.user.view" in RbacGuardMixin._resolve_permissions(user)
    return user


@pytest.fixture
def operator():
    """
    An actor that passes the actor checks (a superuser) but is not counted (inactive), so the
    guard alone decides.
    """
    return UserFactory.create(is_superuser=True, is_active=False)


@pytest.fixture
def admin():
    return _person("platform-admin")


def _still_active(user) -> bool:
    user.refresh_from_db()
    return user.is_active and not user.is_deleted


class TestWhatIsAdministrative:
    @pytest.mark.parametrize(
        ("code", "expected"),
        [
            ("identity.user.view", False),
            ("identity.role.view", False),
            ("identity.group.view", False),
            ("identity.permission.view", False),
            ("identity.user.update", True),
            ("identity.user.deactivate", True),
            ("identity.role.update", True),
            ("identity.group.manage_members", True),
            ("identity.permission.assign", True),
            ("identity.directory.manage", False),
            ("production.project.update", False),
        ],
    )
    def test_a_code_is_administrative_unless_it_is_a_read(self, code, expected):
        assert is_administrative_code(code) is expected

    def test_read_only_holders_are_not_counted(self, artist, admin):
        holders = RbacGuardMixin._admin_holder_ids()

        assert admin.pk in holders
        assert artist.pk not in holders

    @pytest.mark.parametrize(
        "role", ["artist", "lead-artist", "org-member", "production-admin", "vfx-supervisor"]
    )
    def test_no_seeded_working_role_counts(self, role):
        user = _person(role)

        assert user.pk not in RbacGuardMixin._admin_holder_ids()

    @pytest.mark.parametrize("role", ["org-admin", "platform-admin"])
    def test_the_seeded_administrator_roles_count(self, role):
        user = _person(role)

        assert user.pk in RbacGuardMixin._admin_holder_ids()


class TestTheLastAdministratorWithArtistsAround:
    """Before CR-62 every one of these was allowed, because the artist counted."""

    def test_removing_the_last_platform_admin_role_is_refused(self, artist, admin, operator):
        role = Role.objects.get(code="platform-admin")

        with pytest.raises(ValidationError, match=LAST):
            RoleService.unassign_user(role=role, user=admin, actor=operator)

        assert UserRole.objects.filter(user=admin, role=role, is_deleted=False).exists()

    def test_deleting_the_last_administrator_is_refused(self, artist, admin):
        with pytest.raises(ValidationError, match=LAST):
            UserService.delete(instance=admin)

        assert _still_active(admin)

    def test_revoking_the_last_write_code_from_the_role_is_refused(self, artist, operator):
        holder = UserFactory.create()
        role = grant_permissions(holder, "identity.user.update", "identity.user.view")

        with pytest.raises(ValidationError, match=LAST):
            RoleService.revoke_permission(
                role=role, permission=ensure_permission("identity.user.update"), actor=operator
            )

    def test_revoking_the_read_leaves_the_administrator(self, artist, operator):
        holder = UserFactory.create()
        role = grant_permissions(holder, "identity.user.update", "identity.user.view")

        RoleService.revoke_permission(
            role=role, permission=ensure_permission("identity.user.view"), actor=operator
        )

        assert RbacGuardMixin._admin_holder_ids() == {holder.pk}

    def test_leaving_the_group_that_makes_them_administrator_is_refused(self, artist, operator):
        holder = UserFactory.create()
        group = Group.objects.create(name="Admins", code="admins-cr62")
        GroupRole.objects.create(group=group, role=Role.objects.get(code="platform-admin"))
        GroupMember.objects.create(group=group, user=holder)

        with pytest.raises(ValidationError, match=LAST):
            GroupService.remove_member(group=group, user=holder, actor=operator)

        assert GroupMember.objects.get(group=group, user=holder).left_at is None

    def test_a_second_administrator_can_still_be_removed(self, artist, admin, operator):
        second = _person("org-admin")

        RoleService.unassign_user(
            role=Role.objects.get(code="org-admin"), user=second, actor=operator
        )

        assert not UserRole.objects.filter(user=second, is_deleted=False).exists()


class TestClosingTheLastAdministratorsAccount:
    def test_deactivating_is_refused(self, artist, admin):
        with pytest.raises(ValidationError, match=LAST):
            UserService.deactivate(admin)

        assert _still_active(admin)

    def test_archiving_is_refused(self, artist, admin):
        with pytest.raises(ValidationError, match=LAST):
            UserService.archive(admin)

        assert _still_active(admin)

    @pytest.mark.parametrize("field", ["is_active", "is_superuser"])
    def test_an_update_turning_the_flag_off_is_refused(self, artist, field):
        last = UserFactory.create(is_superuser=True)

        with pytest.raises(ValidationError, match=LAST):
            UserService.update(last, **{field: False})

        last.refresh_from_db()
        assert last.is_active and last.is_superuser

    def test_an_update_of_anything_else_is_not_guarded(self, admin):
        UserService.update(admin, is_staff=True)

        admin.refresh_from_db()
        assert admin.is_staff

    @pytest.mark.parametrize("close", ["deactivate", "archive"])
    def test_a_second_administrator_can_be_closed(self, admin, close):
        second = _person("org-admin")

        getattr(UserService, close)(second)

        assert not _still_active(second)

    def test_an_artist_can_be_deactivated(self, artist, admin):
        UserService.deactivate(artist)

        assert not _still_active(artist)

    def test_the_route_refuses_the_last_administrator_closing_their_own_account(
        self, artist, admin
    ):
        response = as_user(admin).post(f"/api/v1/identity/users/{admin.pk}/deactivate/")

        assert response.status_code == 400, response.content
        assert LAST in response.content.decode()
        assert _still_active(admin)


class TestSuperusersCount:
    def test_an_active_superuser_without_a_role_counts(self, artist):
        superuser = UserFactory.create(is_superuser=True)

        assert RbacGuardMixin._admin_holder_ids() == {superuser.pk}

    @pytest.mark.parametrize(
        "fields", [{"is_active": False}, {"is_deleted": True}], ids=["inactive", "deleted"]
    )
    def test_an_unusable_superuser_does_not(self, fields):
        UserFactory.create(is_superuser=True, **fields)

        assert RbacGuardMixin._admin_holder_ids() == set()

    def test_the_last_org_admin_role_can_go_while_a_superuser_remains(self, artist):
        superuser = UserFactory.create(is_superuser=True)
        org_admin = _person("org-admin")

        RoleService.unassign_user(
            role=Role.objects.get(code="org-admin"), user=org_admin, actor=superuser
        )

        assert RbacGuardMixin._admin_holder_ids() == {superuser.pk}

    @pytest.mark.parametrize("close", ["delete", "deactivate", "archive"])
    def test_the_superuser_is_the_last_administrator_when_no_one_else_is(self, artist, close):
        superuser = UserFactory.create(is_superuser=True)

        with pytest.raises(ValidationError, match=LAST):
            if close == "delete":
                UserService.delete(instance=superuser)
            else:
                getattr(UserService, close)(superuser)

        assert _still_active(superuser)


class TestTheDirectorySync:
    @pytest.fixture
    def directory(self, monkeypatch):
        fake = FakeDirectory()
        fake.install(monkeypatch)
        return fake

    def test_the_last_administrator_is_skipped_and_other_leavers_still_go(self, directory):
        configure()
        boss_dn = directory.add("boss")
        leaver_dn = directory.add("leaver")
        session("boss")
        session("leaver")
        boss = User.objects.get(email="boss@studio.test")
        give_role(boss, "platform-admin")
        directory.remove(boss_dn)
        directory.remove(leaver_dn)

        result = DirectoryAccountService.sync(actor=None, dry_run=False)

        assert result.deactivated == ["leaver"]
        assert result.skipped == ["boss"]
        assert _still_active(boss)
        assert not _still_active(User.objects.get(email="leaver@studio.test"))
