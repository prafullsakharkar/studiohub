"""CR-96: add directory people before their first sign-in, with the role they need (ADR-0039 decision 6)."""

from __future__ import annotations

import pytest
from django.core.cache import cache

from apps.identity.models import ExternalIdentity, Role, SecurityEvent, User, UserRole
from apps.identity.tests.directory_helpers import (
    LOCAL_PASSWORD,
    FakeDirectory,
    as_user,
    configure,
    give_role,
    session,
)
from apps.identity.tests.factories import UserFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("seeded_platform_module")]

ADD = "/api/v1/identity/directory/add/"


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def directory(monkeypatch):
    fake = FakeDirectory()
    fake.install(monkeypatch)
    return fake


def _person(role=None, **kwargs):
    user = UserFactory.create(is_email_verified=True, **kwargs)
    user.set_password(LOCAL_PASSWORD)
    user.save(update_fields=["password"])
    if role:
        give_role(user, role)
    return user


@pytest.fixture
def superuser():
    return _person(is_superuser=True, is_staff=True)


@pytest.fixture
def admin(superuser):
    return as_user(superuser)


@pytest.fixture
def platform_admin():
    return as_user(_person("platform-admin"))


@pytest.fixture
def team_role():
    """A role that is not a system role and grants nothing: a platform administrator may give it."""
    return Role.objects.create(name="Comp lead", code="comp-lead", is_system=False, is_active=True)


def _add(client, usernames, **extra):
    return client.post(ADD, {"usernames": usernames, **extra}, format="json")


def _roles(email):
    return sorted(
        UserRole.objects.filter(user__email=email, is_deleted=False).values_list(
            "role__code", flat=True
        )
    )


def _statuses(response):
    return {row["username"]: row["status"] for row in response.json()["rows"]}


class TestWhoMayAdd:
    @pytest.mark.parametrize("role", [None, "artist", "org-admin", "production-admin"])
    def test_everyone_but_the_platform_administrator_is_refused(self, role, directory):
        configure()
        directory.add("jdoe")

        assert _add(as_user(_person(role)), ["jdoe"]).status_code == 403
        assert not ExternalIdentity.objects.exists()

    def test_a_platform_admin_gives_a_system_role(self, platform_admin, directory):
        # CR-110: a system role no longer needs a superuser; DOM-RBAC-04 and SEC-AUTHZ-06 still apply.
        configure()
        directory.add("jdoe")
        lead = Role.objects.get(code="lead-artist")

        response = _add(platform_admin, ["jdoe"], role_id=str(lead.pk))

        assert response.status_code == 200, response.content
        assert _statuses(response) == {"jdoe": "added"}
        assert _roles("jdoe@studio.test") == ["lead-artist"]

    def test_a_role_the_caller_does_not_fully_hold_is_refused(self, directory, team_role):
        from apps.identity.models import Permission, RolePermission

        configure()
        directory.add("jdoe")
        RolePermission.objects.create(
            role=team_role, permission=Permission.objects.get(code="production.purge"), granted=True
        )
        # Holds identity.directory.manage and identity.role.update, not production.purge.
        caller = _person("org-admin")
        manage = Role.objects.create(name="Directory", code="directory-only", is_active=True)
        for code in ("identity.directory.manage", "identity.role.update"):
            RolePermission.objects.create(
                role=manage, permission=Permission.objects.get(code=code), granted=True
            )
        UserRole.objects.create(user=caller, role=manage)

        client = as_user(caller)

        # Checked before anything is looked up, so a check says so too.
        assert _add(client, ["jdoe"], role_id=str(team_role.pk), dry_run=True).status_code == 403
        assert _add(client, ["jdoe"], role_id=str(team_role.pk)).status_code == 403
        assert not User.objects.filter(email="jdoe@studio.test").exists()

    def test_giving_a_role_needs_role_update_too(self, directory, team_role):
        from apps.identity.models import Permission, RolePermission

        configure()
        directory.add("jdoe")
        caller = _person()
        manage = Role.objects.create(name="Directory", code="directory-only", is_active=True)
        RolePermission.objects.create(
            role=manage,
            permission=Permission.objects.get(code="identity.directory.manage"),
            granted=True,
        )
        UserRole.objects.create(user=caller, role=manage)
        client = as_user(caller)

        assert _add(client, ["jdoe"], role_id=str(team_role.pk)).status_code == 403
        assert not User.objects.filter(email="jdoe@studio.test").exists()
        # Without a role it is the default role, which sign-in would give anyway.
        assert _add(client, ["jdoe"]).status_code == 200


class TestAdd:
    def test_a_check_names_every_row_and_writes_nothing(self, admin, directory):
        configure()
        dn = directory.add("jdoe", given="Jane", sn="Doe", display="Jane D.")

        response = _add(admin, ["jdoe", "ghost"], dry_run=True)

        assert response.status_code == 200, response.content
        assert response.json() == {
            "dry_run": True,
            "role": None,
            "rows": [
                {
                    "username": "jdoe",
                    "status": "would_add",
                    "email": "jdoe@studio.test",
                    "display_name": "Jane D.",
                    "dn": dn,
                },
                {
                    "username": "ghost",
                    "status": "not_found",
                    "email": "",
                    "display_name": "",
                    "dn": "",
                },
            ],
        }
        assert not User.objects.filter(email="jdoe@studio.test").exists()

    def test_an_added_account_is_what_a_first_sign_in_makes_with_the_chosen_role(
        self, admin, superuser, directory, django_capture_on_commit_callbacks
    ):
        from apps.masterdata.models import Person

        configure()
        directory.add("jdoe", given="Jane", sn="Doe")
        lead = Role.objects.get(code="lead-artist")

        with django_capture_on_commit_callbacks(execute=True):
            response = _add(admin, ["jdoe"], role_id=str(lead.pk))

        assert response.status_code == 200, response.content
        assert _statuses(response) == {"jdoe": "added"}
        assert response.json()["role"] == {
            "id": str(lead.pk),
            "code": "lead-artist",
            "name": lead.name,
        }
        user = User.objects.get(email="jdoe@studio.test")
        assert not user.has_usable_password()
        assert ExternalIdentity.objects.get(user=user).subject == "uuid-jdoe"
        # Q-96-2 = A: the chosen role instead of the default one.
        assert _roles("jdoe@studio.test") == ["lead-artist"]
        assert Person.objects.filter(user=user).count() == 1
        event = SecurityEvent.objects.get(user=user, event_type="user_created")
        assert event.description == "Account added from the directory by an administrator."
        assert event.metadata["actor"] == str(superuser.pk)

        # Their first sign-in signs in to it: no second account, the role kept.
        session("jdoe")
        assert User.objects.filter(email="jdoe@studio.test").count() == 1
        assert _roles("jdoe@studio.test") == ["lead-artist"]

    def test_without_a_role_it_is_the_default_role(self, admin, directory):
        configure()
        directory.add("jdoe")

        assert _statuses(_add(admin, ["jdoe"])) == {"jdoe": "added"}
        assert _roles("jdoe@studio.test") == ["artist"]

    def test_an_account_that_exists_gets_the_role_too(self, admin, directory):
        configure()
        directory.add("jdoe")
        session("jdoe")
        lead = Role.objects.get(code="lead-artist")

        response = _add(admin, ["jdoe"], role_id=str(lead.pk))

        # Q-96-1 = A.
        assert _statuses(response) == {"jdoe": "exists"}
        assert _roles("jdoe@studio.test") == ["artist", "lead-artist"]
        assert User.objects.filter(email="jdoe@studio.test").count() == 1

    def test_the_callers_own_account_is_left_alone(self, directory, team_role):
        configure()
        directory.add("boss")
        _client, _ = session("boss")
        boss = User.objects.get(email="boss@studio.test")
        boss.is_superuser = True
        boss.save(update_fields=["is_superuser"])

        response = _add(as_user(boss), ["boss"], role_id=str(team_role.pk))

        assert _statuses(response) == {"boss": "own_account"}
        assert "comp-lead" not in _roles("boss@studio.test")

    def test_what_cannot_be_added_is_named_and_the_rest_is_added(self, admin, directory):
        configure()
        directory.add("jdoe")
        directory.add("nomail", no_mail=True)
        directory.add("taken", mail="taken@studio.test")
        directory.add("twin1", mail="twin@studio.test")
        directory.add("twin2", mail="twin@studio.test")
        _person(email="taken@studio.test")

        response = _add(admin, ["jdoe", "nomail", "taken", "twin1", "twin2", " JDOE ", ""])

        assert response.status_code == 200, response.content
        assert _statuses(response) == {
            "jdoe": "added",
            "nomail": "no_email",
            "taken": "email_taken",
            "twin1": "added",
            "twin2": "email_taken",
        }
        # Never taken over: the unlinked account keeps its local sign-in.
        assert not ExternalIdentity.objects.filter(user__email="taken@studio.test").exists()

    def test_a_username_more_than_one_entry_matches_is_ambiguous(self, admin, directory):
        configure()
        directory.add("twin", dn="uid=twin,ou=a,ou=people,dc=studio,dc=test", subject="a")
        directory.add("twin", dn="uid=twin,ou=b,ou=people,dc=studio,dc=test", subject="b")
        directory.add("jdoe")

        response = _add(admin, ["twin", "jdoe"])

        assert _statuses(response) == {"twin": "ambiguous", "jdoe": "added"}
        assert not User.objects.filter(email="twin@studio.test").exists()

    def test_an_outage_is_a_503_and_makes_nothing(self, admin, directory):
        configure()
        directory.add("jdoe")
        directory.down = True

        assert _add(admin, ["jdoe"]).status_code == 503
        assert not User.objects.filter(email="jdoe@studio.test").exists()

    def test_it_is_a_409_while_sign_in_is_off(self, admin, directory):
        configure(enabled=False)
        directory.add("jdoe")

        response = _add(admin, ["jdoe"])

        assert response.status_code == 409
        assert not User.objects.filter(email="jdoe@studio.test").exists()

    @pytest.mark.parametrize(
        ("body", "field"),
        [
            ({"usernames": []}, "usernames"),
            ({"usernames": ["", "  "]}, "usernames"),
            ({"usernames": [f"u{i}" for i in range(201)]}, "usernames"),
            ({"usernames": ["jdoe"], "role_id": "not-a-uuid"}, "role_id"),
            ({"usernames": ["jdoe"], "role_id": "00000000-0000-4000-8000-000000000000"}, "role_id"),
        ],
        ids=["empty", "blank", "over-200", "bad-uuid", "unknown-role"],
    )
    def test_a_bad_body_is_a_400_on_its_field(self, admin, directory, body, field):
        configure()
        directory.add("jdoe")

        response = admin.post(ADD, body, format="json")

        assert response.status_code == 400
        assert field in str(response.json())
        assert not User.objects.filter(email="jdoe@studio.test").exists()
