"""
CR-114: restore brings back a deleted or archived login.

Before it, ``POST identity/users/{id}/restore/`` could not find a deleted login (the user directory answered live
logins only), restoring an archived login left it inactive, ``DELETE`` left a deleted login "active", and a new login
with a deleted login's e-mail was an unhandled 500. Q-114-1..3 answered A: restore undeletes and activates; deleted
logins are read and restored by those who see every user and listed with ``?deleted=true``; ``DELETE`` closes the
account first.
"""

from __future__ import annotations

import pytest
from django.core.cache import cache

from apps.identity.models import PersonalAccessToken, User
from apps.identity.tests.directory_helpers import as_user, give_role
from apps.identity.tests.factories import UserFactory

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("seeded_platform_module")]

USERS = "/api/v1/identity/users/"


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


@pytest.fixture
def admin():
    # Two platform administrators, so neither is the last one (DOM-RBAC-05).
    _person("platform-admin")
    return _person("platform-admin")


def _token(user):
    return PersonalAccessToken.objects.create(
        user=user,
        name="panel",
        prefix=f"p{user.pk.hex[:8]}",
        hashed_token=f"hash-{user.pk}",
        scopes=[],
        is_active=True,
    )


def _deleted(admin, **kwargs):
    user = _person("artist", **kwargs)
    assert as_user(admin).delete(f"{USERS}{user.pk}/").status_code == 204
    return User.all_objects.get(pk=user.pk)


def _emails(response):
    body = response.json()
    rows = body["results"] if isinstance(body, dict) and "results" in body else body
    return {row["email"] for row in rows}


class TestDeleteClosesTheAccount:
    def test_a_deleted_login_is_inactive_and_its_tokens_end(self, admin):
        user = _person("artist")
        token = _token(user)

        assert as_user(admin).delete(f"{USERS}{user.pk}/").status_code == 204

        gone = User.all_objects.get(pk=user.pk)
        assert (gone.is_deleted, gone.is_active) == (True, False)
        token.refresh_from_db()
        assert token.is_active is False


class TestFindingADeletedLogin:
    def test_an_administrator_reads_it_and_it_says_it_is_deleted(self, admin):
        gone = _deleted(admin)

        response = as_user(admin).get(f"{USERS}{gone.pk}/")

        assert response.status_code == 200
        assert response.json()["is_deleted"] is True
        assert response.json()["is_active"] is False

    def test_the_list_leaves_it_out_and_deleted_true_lists_only_deleted_logins(self, admin):
        gone = _deleted(admin)
        live = _person("artist")

        assert gone.email not in _emails(as_user(admin).get(USERS, {"page_size": 500}))
        listed = as_user(admin).get(USERS, {"deleted": "true", "page_size": 500})
        assert listed.status_code == 200
        assert gone.email in _emails(listed)
        assert live.email not in _emails(listed)

    def test_no_other_detail_action_reaches_it(self, admin):
        gone = _deleted(admin)
        client = as_user(admin)

        assert client.post(f"{USERS}{gone.pk}/activate/").status_code == 404
        assert (
            client.patch(f"{USERS}{gone.pk}/", {"first_name": "Back"}, format="json").status_code
            == 404
        )
        assert client.delete(f"{USERS}{gone.pk}/").status_code == 404

    def test_someone_who_sees_only_themselves_gets_nothing(self, admin):
        _deleted(admin)
        artist = _person("artist")

        listed = as_user(artist).get(USERS, {"deleted": "true"})

        assert listed.status_code == 200
        assert _emails(listed) == set()


class TestRestore:
    def test_a_deleted_login_comes_back_able_to_sign_in_with_its_tokens(self, admin):
        user = _person("artist")
        token = _token(user)
        assert as_user(admin).delete(f"{USERS}{user.pk}/").status_code == 204

        response = as_user(admin).post(f"{USERS}{user.pk}/restore/")

        assert response.status_code == 200
        back = User.objects.get(pk=user.pk)
        assert (back.is_deleted, back.is_active) == (False, True)
        token.refresh_from_db()
        assert token.is_active is True
        assert user.email in _emails(as_user(admin).get(USERS, {"page_size": 500}))

    def test_a_deliberately_revoked_token_stays_revoked(self, admin):
        from django.utils import timezone

        user = _person("artist")
        revoked = _token(user)
        PersonalAccessToken.objects.filter(pk=revoked.pk).update(
            is_active=False, revoked_at=timezone.now()
        )
        assert as_user(admin).delete(f"{USERS}{user.pk}/").status_code == 204

        assert as_user(admin).post(f"{USERS}{user.pk}/restore/").status_code == 200

        revoked.refresh_from_db()
        assert revoked.is_active is False

    def test_an_archived_login_comes_back_active(self, admin):
        user = _person("artist")
        assert as_user(admin).post(f"{USERS}{user.pk}/archive/").status_code == 200
        assert User.objects.get(pk=user.pk).is_active is False

        assert as_user(admin).post(f"{USERS}{user.pk}/restore/").status_code == 200

        assert User.objects.get(pk=user.pk).is_active is True

    def test_a_live_active_login_is_left_as_it_is_and_nothing_says_it_was_restored(
        self, admin, monkeypatch
    ):
        from apps.core.events.bus import default_event_bus
        from apps.identity.events.user import UserRestored

        user = _person("artist")
        before = User.objects.get(pk=user.pk).updated_at
        published = []
        real = default_event_bus.publish
        monkeypatch.setattr(
            default_event_bus, "publish", lambda event: (published.append(event), real(event))[1]
        )

        assert as_user(admin).post(f"{USERS}{user.pk}/restore/").status_code == 200

        assert User.objects.get(pk=user.pk).updated_at == before
        assert not [e for e in published if isinstance(e, UserRestored)]

    def test_restoring_a_deleted_login_says_so(self, admin, monkeypatch):
        from apps.core.events.bus import default_event_bus
        from apps.identity.events.user import UserRestored

        gone = _deleted(admin)
        published = []
        real = default_event_bus.publish
        monkeypatch.setattr(
            default_event_bus, "publish", lambda event: (published.append(event), real(event))[1]
        )

        assert as_user(admin).post(f"{USERS}{gone.pk}/restore/").status_code == 200

        # Announced (twice today: core's SoftDeleteMixin.restore and BusinessService.restore each publish it; a
        # matter for core, outside CR-114).
        assert [e for e in published if isinstance(e, UserRestored)]

    def test_a_login_that_outranks_the_caller_is_refused(self, admin):
        # SEC-AUTHZ-06: only a superuser acts on a superuser, deleted or not.
        top = _deleted(_person(is_superuser=True), is_superuser=True)

        response = as_user(admin).post(f"{USERS}{top.pk}/restore/")

        assert response.status_code == 403
        assert User.all_objects.get(pk=top.pk).is_deleted is True

    def test_restoring_needs_the_restore_permission(self, admin):
        gone = _deleted(admin)
        lead = _person("lead-artist")

        assert as_user(lead).post(f"{USERS}{gone.pk}/restore/").status_code == 403
        assert User.all_objects.get(pk=gone.pk).is_deleted is True


class TestNoServerError:
    @pytest.mark.parametrize("typed", ["same", "upper"])
    def test_a_new_login_with_a_deleted_logins_email_is_a_400_naming_why(self, admin, typed):
        gone = _deleted(admin)
        email = gone.email if typed == "same" else gone.email.upper()

        response = as_user(admin).post(
            USERS, {"email": email, "password": "Very-long-pass-123!"}, format="json"
        )

        assert response.status_code == 400
        assert response.json()["error"]["code"] == "email_taken_deleted"
        assert "Restore that login" in response.json()["email"][0]

    def test_a_live_logins_email_is_still_the_plain_400(self, admin):
        live = _person("artist")

        response = as_user(admin).post(
            USERS, {"email": live.email, "password": "Very-long-pass-123!"}, format="json"
        )

        assert response.status_code == 400
        assert response.json()["error"]["code"] == "validation_error"
