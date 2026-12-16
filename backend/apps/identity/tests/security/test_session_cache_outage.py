"""
CR-99: the session check without its cache. The session row decides, so a cache outage neither stops
the people who are signed in nor lets in a session that has ended.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.identity.authentication.session_status import SessionStatusCache
from apps.identity.choices import SessionStatus
from apps.identity.models import UserSession
from apps.identity.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

PASSWORD = "Correct-horse-battery-9!"
OPEN = "/api/v1/identity/users/me/"


@pytest.fixture
def signed_in():
    cache.clear()
    user = UserFactory.create(is_email_verified=True)
    user.set_password(PASSWORD)
    user.save(update_fields=["password"])
    tokens = (
        APIClient()
        .post(
            reverse("api:v1:auth-compat:auth-login"),
            {"email": user.email, "password": PASSWORD},
            format="json",
        )
        .json()["tokens"]
    )
    client = APIClient(raise_request_exception=False)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    yield user, tokens, client
    cache.clear()


@pytest.fixture
def cache_down(signed_in, settings):
    settings.CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": "redis://127.0.0.1:1/0",
        }
    }


def test_a_signed_in_person_keeps_working(signed_in, cache_down):
    _, _, client = signed_in

    assert client.get(OPEN).status_code == 200


@pytest.mark.parametrize(
    "ended",
    [
        {"status": SessionStatus.REVOKED},
        {"status": SessionStatus.EXPIRED},
        {"expires_at": timezone.now() - timedelta(days=1)},
        {"access_token_jti": "another"},
    ],
    ids=["revoked", "expired", "past-its-end", "no-session"],
)
def test_a_session_that_ended_is_refused(signed_in, cache_down, ended):
    user, _, client = signed_in
    UserSession.objects.filter(user=user).update(**ended)

    assert client.get(OPEN).status_code == 401


def test_signing_out_ends_the_session(signed_in, cache_down):
    user, tokens, client = signed_in

    answer = client.post(
        reverse("api:v1:auth-compat:auth-logout"), {"refresh": tokens["refresh"]}, format="json"
    )

    assert answer.status_code < 300, answer.content
    assert UserSession.objects.get(user=user).status != SessionStatus.ACTIVE
    assert client.get(OPEN).status_code == 401


def test_the_cache_is_still_used_when_it_works(signed_in, django_assert_num_queries):
    jti = UserSession.objects.get(user=signed_in[0]).access_token_jti
    assert SessionStatusCache.is_active(jti)

    with django_assert_num_queries(0):
        assert SessionStatusCache.is_active(jti)
