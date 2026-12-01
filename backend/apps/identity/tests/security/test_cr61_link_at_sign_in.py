"""
CR-61: a successful directory sign-in links the account that already has the entry's e-mail,
when the studio turns it on, unless that account is administrative, inactive, deleted or linked.

Every call goes through the real login endpoint against ldap3's in-memory directory.
"""

from __future__ import annotations

import pytest
from django.core.cache import cache

from apps.identity.models import (
    ExternalIdentity,
    LoginAttempt,
    Profile,
    SecurityEvent,
    User,
    UserRole,
)
from apps.identity.tests.directory_helpers import (
    LOCAL_PASSWORD,
    ME,
    FakeDirectory,
    as_user,
    configure,
    give_role,
    login,
    session,
)
from apps.identity.tests.factories import UserFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("seeded_platform_module")]

SETTINGS = "/api/v1/identity/directory/"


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


def _imported(email="jdoe@studio.test", **fields):
    """An account made before the directory, e.g. by an import, with a local password."""
    user = UserFactory.create(email=email, is_email_verified=True, **fields)
    user.set_password(LOCAL_PASSWORD)
    user.save(update_fields=["password"])
    return user


def _reason(identifier):
    attempt = LoginAttempt.objects.filter(username=identifier).order_by("-attempted_at").first()
    return attempt.reason if attempt else None


def _refused_and_untouched(user, identifier="jdoe"):
    assert login(identifier).status_code == 401
    assert _reason(identifier) == "ldap_email_conflict"
    assert not ExternalIdentity.objects.filter(user=user).exists()
    user.refresh_from_db()
    assert user.check_password(LOCAL_PASSWORD)


class TestTheSwitchOff:
    def test_the_account_is_not_taken_over_as_before(self, directory):
        user = _imported()
        configure()  # link_existing_by_email defaults to off
        directory.add("jdoe")

        _refused_and_untouched(user)


class TestTheSwitchOn:
    def test_an_imported_account_is_linked_and_signs_in_through_the_directory(self, directory):
        user = _imported()
        configure(link_existing_by_email=True)
        directory.add("jdoe", given="Jane", sn="Doe")

        client, _ = session("jdoe")

        assert client.get(ME).json()["email"] == "jdoe@studio.test"
        identity = ExternalIdentity.objects.get(user=user)
        assert (identity.subject, identity.username) == ("uuid-jdoe", "jdoe")
        assert User.objects.filter(email__iexact="jdoe@studio.test").count() == 1  # no new account
        user.refresh_from_db()
        assert not user.has_usable_password()
        assert (
            login("jdoe@studio.test", LOCAL_PASSWORD).status_code == 401
        )  # the local password is gone
        profile = Profile.objects.get(user=user)
        assert (profile.first_name, profile.last_name) == ("Jane", "Doe")
        event = SecurityEvent.objects.get(
            user=user, description="Account linked to the directory at sign-in."
        )
        assert event.metadata == {"area": "directory_link", "how": "sign_in", "username": "jdoe"}

    def test_the_account_keeps_its_roles_and_gets_no_default_role(self, directory):
        user = _imported()
        give_role(user, "vfx-supervisor")
        configure(link_existing_by_email=True)
        directory.add("jdoe")

        session("jdoe")

        assert list(UserRole.objects.filter(user=user).values_list("role__code", flat=True)) == [
            "vfx-supervisor"
        ]

    def test_an_account_with_no_role_gets_the_default_role(self, directory):
        user = _imported()
        configure(link_existing_by_email=True, default_role_code="artist")
        directory.add("jdoe")

        session("jdoe")

        assert list(UserRole.objects.filter(user=user).values_list("role__code", flat=True)) == [
            "artist"
        ]

    def test_the_email_case_does_not_matter(self, directory):
        user = _imported("JDoe@Studio.test")
        configure(link_existing_by_email=True)
        directory.add("jdoe")

        session("jdoe")

        assert ExternalIdentity.objects.filter(user=user).exists()

    def test_later_sign_ins_use_the_link(self, directory):
        user = _imported()
        configure(link_existing_by_email=True)
        directory.add("jdoe")
        session("jdoe")

        session("jdoe")

        assert ExternalIdentity.objects.filter(user=user).count() == 1
        assert SecurityEvent.objects.filter(user=user, metadata__how="sign_in").count() == 1

    def test_a_wrong_directory_password_links_nothing(self, directory):
        user = _imported()
        configure(link_existing_by_email=True)
        directory.add("jdoe")

        assert login("jdoe", "not-the-password").status_code == 401
        assert not ExternalIdentity.objects.exists()
        user.refresh_from_db()
        assert user.check_password(LOCAL_PASSWORD)


class TestStillRefused:
    def test_a_superuser(self, directory):
        user = _imported(is_superuser=True, is_staff=True)
        configure(link_existing_by_email=True)
        directory.add("jdoe")

        _refused_and_untouched(user)

    def test_a_holder_of_an_administrative_permission(self, directory):
        user = _imported()
        give_role(user, "org-admin")
        configure(link_existing_by_email=True)
        directory.add("jdoe")

        _refused_and_untouched(user)

    def test_an_inactive_account(self, directory):
        user = _imported(is_active=False)
        configure(link_existing_by_email=True)
        directory.add("jdoe")

        _refused_and_untouched(user)

    def test_a_deleted_account(self, directory):
        user = _imported()
        User.all_objects.filter(pk=user.pk).update(is_deleted=True)
        configure(link_existing_by_email=True)
        directory.add("jdoe")

        assert login("jdoe").status_code == 401
        assert _reason("jdoe") == "ldap_email_conflict"
        assert not ExternalIdentity.objects.exists()

    def test_an_account_already_linked_to_another_entry(self, directory):
        user = _imported()
        configure(link_existing_by_email=True)
        directory.add("jdoe")
        directory.add("other", mail="other@studio.test")
        ExternalIdentity.objects.create(
            user=user, provider="ldap", subject="uuid-other", username="other", dn="uid=other"
        )

        assert login("jdoe").status_code == 401
        assert _reason("jdoe") == "ldap_email_conflict"
        assert list(
            ExternalIdentity.objects.filter(user=user).values_list("subject", flat=True)
        ) == ["uuid-other"]


class TestTheSetting:
    def test_it_is_shown_saved_and_recorded(self, directory):
        configure()
        admin = UserFactory.create(is_superuser=True, is_staff=True)
        client = as_user(admin)

        assert client.get(SETTINGS).json()["link_existing_by_email"] is False
        response = client.patch(SETTINGS, {"link_existing_by_email": True}, format="json")

        assert response.status_code == 200, response.content
        assert response.json()["link_existing_by_email"] is True
        event = SecurityEvent.objects.filter(description="Directory settings changed.").latest(
            "created_at"
        )
        assert event.metadata["fields"] == ["link_existing_by_email"]
