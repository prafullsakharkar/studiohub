"""
CR-108: an administrator changes a login's first and last name.

``PATCH /api/v1/identity/users/{id}/`` takes ``first_name``/``last_name`` under its rules (``identity.user.update``,
SEC-AUTHZ-06); they go to the profile with ``display_name`` "First Last", so the linked person's name follows. A
directory login's name is refused (``name_managed_by_directory``); both empty is a 400. Every users response carries
them. The actors hold real role grants and are not staff (CR-107: an ADMIN-priority role opens the directory).
"""

from __future__ import annotations

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.identity.choices.rbac import RolePriority
from apps.identity.models import ExternalIdentity, Profile, Role, UserRole
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.masterdata.models import Person

CODES = ("identity.user.view", "identity.user.update", "identity.user.create")


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


def _admin(*codes):
    user = UserFactory.create(is_active=True, is_staff=False)
    grant_permissions(user, *(codes or CODES))
    role = Role.objects.create(
        name="Studio admin", code="studio-admin", priority=RolePriority.ADMIN
    )
    UserRole.objects.create(user=user, role=role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _login(django_capture_on_commit_callbacks, first="Old", last="Name"):
    with django_capture_on_commit_callbacks(execute=True):
        user = UserFactory.create(is_active=True)
        Profile.objects.update_or_create(
            user=user,
            defaults={"first_name": first, "last_name": last, "display_name": f"{first} {last}"},
        )
    return user


def _url(user):
    return f"/api/v1/identity/users/{user.pk}/"


def _patch(client, user, captured, **body):
    with captured(execute=True):
        return client.patch(_url(user), body, format="json")


@pytest.mark.django_db
class TestChangingTheName:
    def test_the_profile_and_the_person_take_it(self, django_capture_on_commit_callbacks):
        client = _admin()
        user = _login(django_capture_on_commit_callbacks)

        response = _patch(
            client, user, django_capture_on_commit_callbacks, first_name=" Asha ", last_name="Rao"
        )

        assert response.status_code == 200, response.content
        assert (response.json()["first_name"], response.json()["last_name"]) == ("Asha", "Rao")
        profile = Profile.objects.get(user=user)
        assert (profile.first_name, profile.last_name, profile.display_name) == (
            "Asha",
            "Rao",
            "Asha Rao",
        )
        assert Person.objects.get(user=user).name == "Asha Rao"

    def test_one_part_keeps_the_other(self, django_capture_on_commit_callbacks):
        client = _admin()
        user = _login(django_capture_on_commit_callbacks)

        assert (
            _patch(client, user, django_capture_on_commit_callbacks, last_name="Rao").status_code
            == 200
        )

        assert Profile.objects.get(user=user).display_name == "Old Rao"
        assert Person.objects.get(user=user).name == "Old Rao"

    def test_emptying_one_part_while_the_other_stays(self, django_capture_on_commit_callbacks):
        client = _admin()
        user = _login(django_capture_on_commit_callbacks, first="Asha", last="Rao")

        assert (
            _patch(client, user, django_capture_on_commit_callbacks, last_name="").status_code
            == 200
        )

        assert Person.objects.get(user=user).name == "Asha"

    def test_with_the_email_in_the_same_request(self, django_capture_on_commit_callbacks):
        client = _admin()
        user = _login(django_capture_on_commit_callbacks)

        response = _patch(
            client,
            user,
            django_capture_on_commit_callbacks,
            first_name="Asha",
            email="asha.rao@studio.test",
        )

        assert response.status_code == 200, response.content
        person = Person.objects.get(user=user)
        assert (person.name, person.email) == ("Asha Name", "asha.rao@studio.test")

    def test_a_login_without_a_profile_gets_one(self, django_capture_on_commit_callbacks):
        client = _admin()
        user = UserFactory.create(is_active=True)
        Profile.objects.filter(user=user).delete()

        response = _patch(
            client, user, django_capture_on_commit_callbacks, first_name="Asha", last_name="Rao"
        )

        assert response.status_code == 200, response.content
        assert (response.json()["first_name"], response.json()["last_name"]) == ("Asha", "Rao")
        assert Profile.objects.get(user=user).display_name == "Asha Rao"


@pytest.mark.django_db
class TestWhatIsRefused:
    def test_both_empty(self, django_capture_on_commit_callbacks):
        client = _admin()
        user = _login(django_capture_on_commit_callbacks)

        response = _patch(
            client, user, django_capture_on_commit_callbacks, first_name=" ", last_name=""
        )

        assert response.status_code == 400
        assert response.json()["first_name"] == ["Give a first name or a last name."]
        assert Profile.objects.get(user=user).display_name == "Old Name"

    def test_emptying_the_only_part_left(self, django_capture_on_commit_callbacks):
        client = _admin()
        user = _login(django_capture_on_commit_callbacks, first="Asha", last="")

        assert (
            _patch(client, user, django_capture_on_commit_callbacks, first_name="").status_code
            == 400
        )

    def test_a_name_too_long(self, django_capture_on_commit_callbacks):
        client = _admin()
        user = _login(django_capture_on_commit_callbacks)

        response = _patch(client, user, django_capture_on_commit_callbacks, first_name="x" * 101)

        assert response.status_code == 400
        assert "first_name" in response.json()

    def test_a_directory_login(self, django_capture_on_commit_callbacks):
        client = _admin()
        user = _login(django_capture_on_commit_callbacks)
        ExternalIdentity.objects.create(
            user=user, provider="ldap", subject="uuid-x", username="x", dn="uid=x"
        )

        response = _patch(
            client,
            user,
            django_capture_on_commit_callbacks,
            first_name="Asha",
            email="a@studio.test",
        )

        assert response.status_code == 400
        assert response.json()["error"]["code"] == "name_managed_by_directory"
        user.refresh_from_db()
        assert Profile.objects.get(user=user).display_name == "Old Name"
        assert user.email != "a@studio.test"

    def test_without_identity_user_update(self, django_capture_on_commit_callbacks):
        client = _admin("identity.user.view")
        user = _login(django_capture_on_commit_callbacks)

        assert (
            _patch(client, user, django_capture_on_commit_callbacks, first_name="Asha").status_code
            == 403
        )

    def test_a_superuser_target_sec_authz_06(self, django_capture_on_commit_callbacks):
        client = _admin()
        target = UserFactory.create(is_active=True, is_superuser=True, is_staff=True)

        assert (
            _patch(
                client, target, django_capture_on_commit_callbacks, first_name="Asha"
            ).status_code
            == 403
        )


@pytest.mark.django_db
class TestTheAnswers:
    def test_detail_and_list_carry_them(self, django_capture_on_commit_callbacks):
        client = _admin()
        user = _login(django_capture_on_commit_callbacks, first="Asha", last="Rao")

        detail = client.get(_url(user)).json()
        row = next(
            r for r in client.get("/api/v1/identity/users/").json() if r["id"] == str(user.pk)
        )

        assert (detail["first_name"], detail["last_name"]) == ("Asha", "Rao")
        assert (row["first_name"], row["last_name"]) == ("Asha", "Rao")

    def test_empty_without_a_profile(self, django_capture_on_commit_callbacks):
        client = _admin()
        user = UserFactory.create(is_active=True)
        Profile.objects.filter(user=user).delete()

        detail = client.get(_url(user)).json()

        assert (detail["first_name"], detail["last_name"]) == ("", "")

    def test_create_does_not_take_them(self):
        client = _admin()

        response = client.post(
            "/api/v1/identity/users/",
            {
                "email": "new.login@studio.test",
                "password": "Brand-New-Pass-42!",
                "first_name": "Asha",
            },
            format="json",
        )

        assert response.status_code == 201, response.content
        assert response.json()["first_name"] == ""
