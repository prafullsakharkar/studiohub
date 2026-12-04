"""
The public system status names which systems answer (CR-67).

``GET /api/v1/info/status/`` checks the database and the shared cache, answers ``operational`` or
``degraded`` with ``ok``/``down`` per check, never an error text, and reuses one answer for
``STATUS_CACHE_SECONDS`` so anonymous traffic does not become database load.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator

import pytest
from django.core.cache import caches
from django.db import OperationalError
from django.db.backends.base.base import BaseDatabaseWrapper
from django.test import override_settings
from rest_framework.test import APIClient

from apps.core.api.views import status as status_view

URL = "/api/v1/info/status/"
SECRET_TEXT = "password authentication failed for user studio at db.internal:5432"


def fetch() -> tuple[int, dict[str, object]]:
    res = APIClient().get(URL)
    return int(res.status_code), dict(res.json())  # pyright: ignore[reportAny]


@pytest.fixture(autouse=True)
def fresh() -> Iterator[None]:
    status_view.forget_status()
    yield
    status_view.forget_status()


@pytest.mark.django_db
class TestSystemStatus:
    def test_everything_up_is_operational_and_anyone_may_ask(self) -> None:
        code, body = fetch()

        assert code == 200
        assert body["status"] == "operational"
        assert body["checks"] == {"api": "ok", "database": "ok", "cache": "ok"}
        assert set(body) == {"status", "checks", "checked_at"}

    def test_a_database_that_does_not_answer_is_named_and_its_error_is_not(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(*_args: object, **_kwargs: object) -> object:
            raise OperationalError(SECRET_TEXT)

        # Each check runs in its own thread: patch the class, not this thread's connection.
        monkeypatch.setattr(BaseDatabaseWrapper, "cursor", refuse)

        code, body = fetch()

        assert code == 200
        assert body["status"] == "degraded"
        assert body["checks"] == {"api": "ok", "database": "down", "cache": "ok"}
        assert SECRET_TEXT not in str(body) and "db.internal" not in str(body)

    def test_a_cache_that_raises_is_down_not_a_500(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def refuse(*_args: object, **_kwargs: object) -> None:
            raise ConnectionError("Error 111 connecting to redis:6379. Connection refused.")

        monkeypatch.setattr(type(caches["default"]), "set", refuse)

        code, body = fetch()

        assert code == 200
        assert body["checks"] == {"api": "ok", "database": "ok", "cache": "down"}
        assert "redis" not in str(body)

    @override_settings(
        CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}}
    )
    def test_a_cache_that_keeps_nothing_is_down(self) -> None:
        _, body = fetch()

        assert body["status"] == "degraded"
        assert body["checks"] == {"api": "ok", "database": "ok", "cache": "down"}

    def test_one_answer_is_reused_for_a_while(self, monkeypatch: pytest.MonkeyPatch) -> None:
        runs: list[int] = []
        real = status_view._database  # pyright: ignore[reportPrivateUsage]

        def counted() -> bool:
            runs.append(1)
            return real()

        monkeypatch.setattr(status_view, "_database", counted)

        first, second = fetch()[1], fetch()[1]
        assert len(runs) == 1 and first == second

        monkeypatch.setattr(status_view, "STATUS_CACHE_SECONDS", 0)
        _ = fetch()
        assert len(runs) == 2

    def test_a_system_that_does_not_answer_in_time_is_down_and_the_answer_comes_quickly(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def hang() -> bool:
            time.sleep(3)
            return True

        monkeypatch.setattr(status_view, "_database", hang)
        monkeypatch.setattr(status_view, "CHECK_TIMEOUT_SECONDS", 0.2)

        started = time.monotonic()
        _, body = fetch()

        assert time.monotonic() - started < 1.5
        assert body["checks"] == {"api": "ok", "database": "down", "cache": "ok"}

    def test_the_checks_run_at_once_under_one_deadline(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def hang() -> bool:
            time.sleep(3)
            return True

        monkeypatch.setattr(status_view, "_database", hang)
        monkeypatch.setattr(status_view, "_cache", hang)
        monkeypatch.setattr(status_view, "CHECK_TIMEOUT_SECONDS", 0.5)

        started = time.monotonic()
        _, body = fetch()

        assert time.monotonic() - started < 0.9  # one deadline, not one per check
        assert body["checks"] == {"api": "ok", "database": "down", "cache": "down"}

    def test_a_check_still_hanging_is_not_started_again(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        release = threading.Event()
        runs: list[int] = []

        def hang() -> bool:
            runs.append(1)
            _ = release.wait(5)
            return True

        monkeypatch.setattr(status_view, "_database", hang)
        monkeypatch.setattr(status_view, "CHECK_TIMEOUT_SECONDS", 0.1)
        monkeypatch.setattr(status_view, "STATUS_CACHE_SECONDS", 0)
        try:
            first, second = fetch()[1], fetch()[1]
            assert len(runs) == 1
            assert (
                first["checks"]
                == second["checks"]
                == {"api": "ok", "database": "down", "cache": "ok"}
            )
        finally:
            release.set()

    def test_status_and_version_calls_are_not_api_telemetry(self) -> None:
        from apps.audit.models import APIRequest

        before = APIRequest.objects.count()
        _ = fetch()
        _ = APIClient().get("/api/v1/info/version/")

        assert APIRequest.objects.count() == before

    def test_answering_needs_no_rate_limit_counter_in_the_cache(self) -> None:
        # The throttle keeps its counts in Redis; with Redis down it held the answer until a timeout.
        assert status_view.SystemStatusView.throttle_classes == ()
