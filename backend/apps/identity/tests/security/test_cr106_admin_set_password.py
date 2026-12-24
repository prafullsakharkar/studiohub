"""
CR-106: an administrator sets the password of a local account.

``POST /api/v1/identity/users/{id}/set-password/`` with ``identity.user.reset_password``, under the target rule
of SEC-AUTHZ-06; never one's own account (``own_account``) or a directory account
(``password_managed_by_directory``); the password policy and history apply; every session ends; with
``must_change`` (default true) the person chooses their own at the next sign-in. The actors hold real role grants.
"""

from __future__ import annotations

import pytest
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient

from apps.identity.choices import SecurityEventType
from apps.identity.models import ExternalIdentity, Profile, SecurityEvent
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions

OLD = "Correct-horse-battery-9!"
NEW = "Brand-New-Pass-42!"
LOGIN = "api:v1:auth-compat:auth-login"
ADMIN_CODES = ("identity.user.view", "identity.user.update", "identity.user.reset_password")


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


def _user(**kwargs):
    user = UserFactory.create(is_active=True, is_email_verified=True, **kwargs)
    user.set_password(OLD)
    user.save(update_fields=["password"])
    return user


def _admin(*codes):
    # is_staff: the user directory shows other users only to staff and superusers (UserSelector)
    user = _user(is_staff=True)
    grant_permissions(user, *(codes or ADMIN_CODES))
    client = APIClient()
    client.force_authenticate(user=user)
    return client, user


def _login(user, password):
    return APIClient().post(
        reverse(LOGIN), {"email": user.email, "password": password}, format="json"
    )


def _set(client, target, **body):
    payload = {"new_password": NEW, "confirm_password": NEW, **body}
    return client.post(f"/api/v1/identity/users/{target.pk}/set-password/", payload, format="json")


def _must_change(user):
    profile = Profile.objects.filter(user=user).first()
    return bool(profile and profile.must_change_password)


@pytest.mark.django_db
class TestSettingALocalPassword:
    def test_the_person_signs_in_with_the_new_password_and_must_choose_their_own(self):
        client, _ = _admin()
        target = _user()

        response = _set(client, target)

        assert response.status_code == 200, response.content
        assert response.json()["must_change"] is True
        assert _login(target, OLD).status_code == 401
        signed_in = _login(target, NEW)
        assert signed_in.status_code == 200, signed_in.content
        assert _must_change(target) is True

    def test_unticked_the_person_keeps_it(self):
        client, _ = _admin()
        target = _user()

        response = _set(client, target, must_change=False)

        assert response.status_code == 200
        assert response.json()["must_change"] is False
        assert _must_change(target) is False
        assert _login(target, NEW).status_code == 200

    def test_a_pending_change_is_cleared_when_unticked(self):
        client, _ = _admin()
        target = _user()
        Profile.objects.update_or_create(user=target, defaults={"must_change_password": True})

        assert _set(client, target, must_change=False).status_code == 200
        assert _must_change(target) is False

    def test_every_session_of_the_person_ends(self):
        client, _ = _admin()
        target = _user()
        tokens = _login(target, OLD).json()["tokens"]
        session = APIClient()
        session.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
        assert session.get("/api/v1/identity/users/me/").status_code == 200

        assert _set(client, target).status_code == 200

        assert session.get("/api/v1/identity/users/me/").status_code == 401

    def test_the_security_log_names_the_administrator_never_the_password(self):
        client, actor = _admin()
        target = _user()

        _set(client, target)

        event = SecurityEvent.objects.filter(
            user=target, event_type=SecurityEventType.PASSWORD_CHANGED
        ).latest("created_at")
        assert event.metadata["origin"] == "admin"
        assert event.metadata["actor_id"] == str(actor.pk)
        assert NEW not in str(event.metadata) and NEW not in (event.description or "")


@pytest.mark.django_db
class TestWhatIsRefused:
    def test_a_directory_account(self):
        client, _ = _admin()
        target = _user()
        ExternalIdentity.objects.create(
            user=target, provider="ldap", subject="uuid-jdoe", username="jdoe", dn="uid=jdoe"
        )

        response = _set(client, target)

        assert response.status_code == 400
        assert "password_managed_by_directory" in response.content.decode()
        assert _must_change(target) is False
        assert _login(target, OLD).status_code == 200

    def test_ones_own_account(self):
        client, actor = _admin()

        response = _set(client, actor)

        assert response.status_code == 400
        assert response.json()["error"]["code"] == "own_account"
        assert _login(actor, NEW).status_code == 401

    def test_passwords_that_do_not_match(self):
        client, _ = _admin()
        target = _user()

        response = _set(client, target, confirm_password="Something-Else-42!")

        assert response.status_code == 400
        assert "confirm_password" in response.content.decode()
        assert _login(target, OLD).status_code == 200

    def test_a_password_the_policy_refuses(self):
        client, _ = _admin()
        target = _user()

        response = _set(client, target, new_password="short", confirm_password="short")

        assert response.status_code == 400
        assert response.json()["new_password"] == ["Password must be at least 12 characters long."]
        assert _login(target, OLD).status_code == 200

    def test_the_current_password_again(self):
        client, _ = _admin()
        target = _user()

        response = _set(client, target, new_password=OLD, confirm_password=OLD)

        assert response.status_code == 400
        assert "new_password" in response.json()
        assert _must_change(target) is False

    def test_without_the_reset_grant(self):
        client, _ = _admin("identity.user.view", "identity.user.update")
        target = _user()

        assert _set(client, target).status_code == 403
        assert _login(target, OLD).status_code == 200

    def test_a_superuser_target_unless_a_superuser(self):
        client, _ = _admin()
        target = _user(is_superuser=True, is_staff=True)

        assert _set(client, target).status_code == 403
        assert _login(target, OLD).status_code == 200

    def test_a_target_holding_permissions_the_actor_lacks(self):
        client, _ = _admin()
        target = _user()
        grant_permissions(target, *ADMIN_CODES, "identity.role.create")

        assert _set(client, target).status_code == 403

    def test_it_uses_the_sensitive_throttle(self):
        from apps.core.api.throttling import FailClosedScopedRateThrottle
        from apps.identity.api.viewsets.user import UserViewSet

        view = UserViewSet()
        view.action = "set_password"
        view.throttle_scope = UserViewSet.set_password.kwargs["throttle_scope"]
        view.throttle_classes = UserViewSet.set_password.kwargs["throttle_classes"]

        assert view.throttle_scope == "sensitive"
        assert [type(t) for t in view.get_throttles()] == [FailClosedScopedRateThrottle]
        # the other actions keep no scope, so the default scoped throttle leaves them alone
        assert UserViewSet.throttle_scope is None

    def test_a_superuser_may_set_anyones(self):
        su = _user(is_superuser=True, is_staff=True)
        client = APIClient()
        client.force_authenticate(user=su)
        target = _user(is_superuser=True, is_staff=True)

        assert _set(client, target).status_code == 200
        assert _login(target, NEW).status_code == 200
