"""
CR-109: an administrator changes a directory login's name, and the directory no longer replaces it.

A name set through ``PATCH /api/v1/identity/users/{id}/`` (CR-108) marks the profile ``name_set_here``; the directory's
refresh (``DirectorySignIn.refresh``, run at sign-in and by the sync) then leaves the names alone but still copies
the e-mail. ``name_from_directory: true`` clears the mark, only for a directory login and never with a name. Every
users answer carries ``name_set_here``. The actors hold real role grants and are not staff.
"""

from __future__ import annotations

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.identity.choices.rbac import RolePriority
from apps.identity.models import ExternalIdentity, Profile, Role, UserRole
from apps.identity.services.directory.client import DirectoryEntry
from apps.identity.services.directory.sign_in import DirectorySignIn
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.masterdata.models import Person

CODES = ("identity.user.view", "identity.user.update")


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


def _directory_login(captured, *, email="jdoe@studio.test"):
    with captured(execute=True):
        user = UserFactory.create(is_active=True, email=email)
        Profile.objects.update_or_create(
            user=user,
            defaults={"first_name": "John", "last_name": "Doe", "display_name": "John Doe"},
        )
    identity = ExternalIdentity.objects.create(
        user=user, provider="ldap", subject=f"uuid-{user.pk}", username="jdoe", dn="uid=jdoe"
    )
    return user, identity


def _entry(identity, *, first="John", last="Doe", email="jdoe@studio.test"):
    return DirectoryEntry(
        dn=identity.dn,
        subject=identity.subject,
        username=identity.username,
        email=email,
        first_name=first,
        last_name=last,
        display_name=f"{first} {last}",
    )


def _patch(client, user, captured, **body):
    with captured(execute=True):
        return client.patch(f"/api/v1/identity/users/{user.pk}/", body, format="json")


def _refresh(identity, entry, captured):
    with captured(execute=True):
        DirectorySignIn.refresh(identity=identity, entry=entry)


def _names(user):
    profile = Profile.objects.get(user=user)
    return profile.first_name, profile.last_name, profile.display_name, profile.name_set_here


@pytest.mark.django_db
class TestSettingADirectoryLoginsName:
    def test_it_is_kept_and_marked(self, django_capture_on_commit_callbacks):
        client = _admin()
        user, _ = _directory_login(django_capture_on_commit_callbacks)

        response = _patch(
            client, user, django_capture_on_commit_callbacks, first_name="Jon", last_name="Doe-Rao"
        )

        assert response.status_code == 200, response.content
        assert response.json()["name_set_here"] is True
        assert _names(user) == ("Jon", "Doe-Rao", "Jon Doe-Rao", True)
        assert Person.objects.get(user=user).name == "Jon Doe-Rao"

    def test_sign_in_no_longer_replaces_it_but_still_copies_the_email(
        self, django_capture_on_commit_callbacks
    ):
        client = _admin()
        user, identity = _directory_login(django_capture_on_commit_callbacks)
        _patch(client, user, django_capture_on_commit_callbacks, first_name="Jon")

        _refresh(
            identity,
            _entry(identity, first="Johnny", email="john.doe@studio.test"),
            django_capture_on_commit_callbacks,
        )

        user.refresh_from_db()
        assert _names(user) == ("Jon", "Doe", "Jon Doe", True)
        assert user.email == "john.doe@studio.test"
        person = Person.objects.get(user=user)
        assert (person.name, person.email) == ("Jon Doe", "john.doe@studio.test")

    def test_a_name_never_set_here_still_follows_the_directory(
        self, django_capture_on_commit_callbacks
    ):
        user, identity = _directory_login(django_capture_on_commit_callbacks)

        _refresh(identity, _entry(identity, first="Johnny"), django_capture_on_commit_callbacks)

        assert _names(user) == ("Johnny", "Doe", "Johnny Doe", False)
        assert Person.objects.get(user=user).name == "Johnny Doe"

    def test_a_local_login_is_marked_too(self, django_capture_on_commit_callbacks):
        client = _admin()
        with django_capture_on_commit_callbacks(execute=True):
            user = UserFactory.create(is_active=True)

        response = _patch(client, user, django_capture_on_commit_callbacks, last_name="Rao")

        assert response.status_code == 200
        assert response.json()["name_set_here"] is True


@pytest.mark.django_db
class TestUsingTheDirectorysNameAgain:
    def test_it_clears_the_mark_and_the_next_sign_in_copies_the_name(
        self, django_capture_on_commit_callbacks
    ):
        client = _admin()
        user, identity = _directory_login(django_capture_on_commit_callbacks)
        _patch(client, user, django_capture_on_commit_callbacks, first_name="Jon")

        response = _patch(
            client, user, django_capture_on_commit_callbacks, name_from_directory=True
        )

        assert response.status_code == 200, response.content
        assert response.json()["name_set_here"] is False
        assert _names(user) == (
            "Jon",
            "Doe",
            "Jon Doe",
            False,
        )  # unchanged until the directory is read
        _refresh(identity, _entry(identity, first="Johnny"), django_capture_on_commit_callbacks)
        assert _names(user) == ("Johnny", "Doe", "Johnny Doe", False)
        assert Person.objects.get(user=user).name == "Johnny Doe"

    def test_false_changes_nothing(self, django_capture_on_commit_callbacks):
        client = _admin()
        user, _ = _directory_login(django_capture_on_commit_callbacks)
        _patch(client, user, django_capture_on_commit_callbacks, first_name="Jon")

        response = _patch(
            client, user, django_capture_on_commit_callbacks, name_from_directory=False
        )

        assert response.status_code == 200
        assert _names(user)[3] is True

    def test_not_with_a_name(self, django_capture_on_commit_callbacks):
        client = _admin()
        user, _ = _directory_login(django_capture_on_commit_callbacks)

        response = _patch(
            client,
            user,
            django_capture_on_commit_callbacks,
            name_from_directory=True,
            first_name="Jon",
        )

        assert response.status_code == 400
        assert "name_from_directory" in response.json()
        assert _names(user) == ("John", "Doe", "John Doe", False)

    def test_not_for_a_local_login(self, django_capture_on_commit_callbacks):
        client = _admin()
        with django_capture_on_commit_callbacks(execute=True):
            user = UserFactory.create(is_active=True)
            Profile.objects.update_or_create(
                user=user, defaults={"first_name": "Asha", "name_set_here": True}
            )

        response = _patch(
            client, user, django_capture_on_commit_callbacks, name_from_directory=True
        )

        assert response.status_code == 400
        assert "name_from_directory" in response.json()
        assert Profile.objects.get(user=user).name_set_here is True

    def test_without_identity_user_update(self, django_capture_on_commit_callbacks):
        client = _admin("identity.user.view")
        user, _ = _directory_login(django_capture_on_commit_callbacks)
        Profile.objects.filter(user=user).update(name_set_here=True)

        response = _patch(
            client, user, django_capture_on_commit_callbacks, name_from_directory=True
        )

        assert response.status_code == 403
        assert Profile.objects.get(user=user).name_set_here is True


@pytest.mark.django_db
class TestTheAnswers:
    def test_detail_and_list_carry_the_mark(self, django_capture_on_commit_callbacks):
        client = _admin()
        user, _ = _directory_login(django_capture_on_commit_callbacks)
        Profile.objects.filter(user=user).update(name_set_here=True)

        detail = client.get(f"/api/v1/identity/users/{user.pk}/").json()
        rows = {row["id"]: row for row in client.get("/api/v1/identity/users/").json()}

        assert detail["name_set_here"] is True
        assert rows[str(user.pk)]["name_set_here"] is True

    def test_false_without_a_profile(self, django_capture_on_commit_callbacks):
        client = _admin()
        with django_capture_on_commit_callbacks(execute=True):
            user = UserFactory.create(is_active=True)
        Profile.objects.filter(user=user).delete()

        assert client.get(f"/api/v1/identity/users/{user.pk}/").json()["name_set_here"] is False
