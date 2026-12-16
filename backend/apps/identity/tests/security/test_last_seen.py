"""
CR-98: a person's ``last_seen`` follows their use of StudioHub in the browser.

It is written with the session's own activity, at most once a minute, and by nothing else: a
personal access token does not count (Q-98-1 = A).
"""

from __future__ import annotations

import importlib
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.apps import apps as django_apps
from django.core.cache import cache
from django.db import DatabaseError
from django.db.models.query import QuerySet
from django.db.models.signals import post_save
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.identity.models import User, UserSession
from apps.identity.services.credential import API_KEY, PERSONAL_ACCESS_TOKEN, CredentialService
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions

PASSWORD = "Correct-horse-battery-9!"
LOGIN = "api:v1:auth-compat:auth-login"
OPEN = "/api/v1/identity/users/me/"


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def signed_in():
    user = UserFactory.create(is_email_verified=True)
    user.set_password(PASSWORD)
    user.save(update_fields=["password"])
    tokens = (
        APIClient()
        .post(reverse(LOGIN), {"email": user.email, "password": PASSWORD}, format="json")
        .json()["tokens"]
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    return user, client


def _last_seen(user):
    return User.objects.values_list("last_seen", flat=True).get(pk=user.pk)


@pytest.mark.django_db
class TestLastSeen:
    def test_a_request_records_it_for_that_person_only(self, signed_in):
        user, client = signed_in
        other = UserFactory.create()
        before = timezone.now()

        assert client.get(OPEN).status_code == 200

        assert before <= _last_seen(user) <= timezone.now()
        assert _last_seen(other) is None
        # the next answer, which Access → People reads, carries it
        assert client.get(OPEN).json()["last_seen"] is not None

    def test_it_is_written_at_most_once_a_minute(self, signed_in):
        user, client = signed_in
        client.get(OPEN)
        earlier = timezone.now() - timedelta(hours=1)
        User.objects.filter(pk=user.pk).update(last_seen=earlier)

        client.get(OPEN)
        assert _last_seen(user) == earlier

        cache.clear()  # the minute is over
        client.get(OPEN)
        assert _last_seen(user) > earlier

    def test_it_does_not_count_as_a_change_to_the_account(self, signed_in):
        user, client = signed_in
        updated_at = User.objects.get(pk=user.pk).updated_at
        saved = []

        def record(sender, **kwargs):
            saved.append(sender)

        post_save.connect(record, sender=User)
        try:
            client.get(OPEN)
        finally:
            post_save.disconnect(record, sender=User)

        assert _last_seen(user) is not None
        assert saved == []
        assert User.objects.get(pk=user.pk).updated_at == updated_at

    def test_a_failed_write_does_not_fail_the_request(self, signed_in):
        user, client = signed_in
        real = QuerySet.update

        def update(queryset, **kwargs):
            if "last_seen" in kwargs:
                raise DatabaseError("no write")
            return real(queryset, **kwargs)

        with patch.object(QuerySet, "update", update):
            assert client.get(OPEN).status_code == 200

        assert _last_seen(user) is None

    @pytest.mark.parametrize(
        ("kind", "scheme"),
        [(PERSONAL_ACCESS_TOKEN, "Token"), (API_KEY, "Api-Key")],
        ids=["token", "api-key"],
    )
    def test_a_token_or_key_does_not_count(self, kind, scheme):
        user = UserFactory.create()
        grant_permissions(user, "identity.security_event.view")
        _, secret = CredentialService.create(
            kind=kind, owner=user, name="panel", scopes=["identity.security_event.view"]
        )
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"{scheme} {secret}")

        assert client.get(OPEN).status_code == 200

        assert _last_seen(user) is None


@pytest.mark.django_db
class TestTheMigration:
    def test_it_fills_empty_values_from_the_newest_session(self, signed_in):
        user, _ = signed_in
        known, never = UserFactory.create(), UserFactory.create()
        now = timezone.now()
        session = UserSession.objects.get(user=user)
        UserSession.objects.filter(pk=session.pk).update(last_activity=now - timedelta(days=3))
        for owner, key, days in ((user, "newer", 1), (known, "known", 1)):
            extra = UserSession.objects.create(
                user=owner, session_key=key, expires_at=now + timedelta(days=1)
            )
            UserSession.objects.filter(pk=extra.pk).update(last_activity=now - timedelta(days=days))
        User.objects.filter(pk=known.pk).update(last_seen=now)

        migration = importlib.import_module("apps.identity.migrations.0007_cr98_fill_last_seen")
        migration.fill(django_apps, None)

        assert _last_seen(user) == now - timedelta(days=1)
        assert _last_seen(known) == now
        assert _last_seen(never) is None
