"""
Public system status for the sign-in page (CR-67).

``GET /api/v1/info/status/`` checks the systems a request needs and says which answer: the database
(``SELECT 1``) and the shared cache (Redis: a value written and read back). It names each system and
``ok`` or ``down``, never an error text, a host or a version. A result is kept for
``STATUS_CACHE_SECONDS`` in this process (not in Redis, which may be what is down), so anonymous
traffic cannot turn into database load. It has no rate limit, like the version route: the scoped
throttle keeps its counts in Redis and, with Redis down, held each answer until Redis timed out.

The checks run at once, each in its own thread, under one deadline of ``CHECK_TIMEOUT_SECONDS``: a
system that does not answer in time is down. Without it a stopped database or Redis held the answer (and every request queued behind
it) for 8 s on the compose stack, and an unreachable host can hold a connect for minutes.
"""

from __future__ import annotations

import logging
import secrets
import threading
import time
from collections.abc import Callable
from typing import TypedDict, cast, final

from django.core.cache import cache
from django.db import connection
from django.utils import timezone
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.api.views.base import BaseAPIView

logger = logging.getLogger(__name__)

#: how long one answer is reused by this process
STATUS_CACHE_SECONDS = 10

#: how long one check may take before its system counts as down
CHECK_TIMEOUT_SECONDS = 2.0


class StatusPayload(TypedDict):
    status: str
    checks: dict[str, str]
    checked_at: str


_lock = threading.Lock()
_last: tuple[float, StatusPayload] | None = None


def _database() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            return cast(tuple[int, ...] | None, cursor.fetchone()) == (1,)  # pyright: ignore[reportAny]
    except Exception as exc:  # noqa: BLE001 (any failure means "down")
        logger.warning(
            "system_status_check_failed",
            extra={"check": "database", "error_type": type(exc).__name__},
        )
        return False
    finally:
        # This thread's own connection: close it, or each check would leave one open (CR-64).
        connection.close()


def _cache() -> bool:
    key = "system-status-probe"
    value = secrets.token_hex(8)
    try:
        cache.set(key, value, timeout=30)
        return cast(object, cache.get(key)) == value
    except Exception as exc:  # noqa: BLE001 (any failure means "down")
        logger.warning(
            "system_status_check_failed", extra={"check": "cache", "error_type": type(exc).__name__}
        )
        return False


#: a check thread still running from an earlier answer, by system: never start a second one beside it
_running: dict[str, threading.Thread] = {}


def _run_checks(checks: dict[str, Callable[[], bool]]) -> dict[str, bool]:
    """
    Run every check at once, each in a thread of its own, under one deadline of CHECK_TIMEOUT_SECONDS:
    a check that has not answered by then is down. A system whose previous check still hangs is down
    without a new thread, so a dead host cannot pile threads up.
    """
    results: dict[str, bool] = {}
    started: dict[str, threading.Thread] = {}
    for name, check in checks.items():
        previous = _running.get(name)
        if previous is not None and previous.is_alive():
            results[name] = False
            continue

        def work(name: str = name, check: Callable[[], bool] = check) -> None:
            results[name] = check()

        worker = threading.Thread(target=work, name=f"system-status-{name}", daemon=True)
        worker.start()
        started[name] = worker
    answered: dict[str, bool] = {name: False for name in checks}
    deadline = time.monotonic() + CHECK_TIMEOUT_SECONDS
    for name, worker in started.items():
        worker.join(max(deadline - time.monotonic(), 0))
        if worker.is_alive():
            # Late: down. Its result, should it still arrive, is not read.
            _running[name] = worker
            logger.warning(
                "system_status_check_failed", extra={"check": name, "error_type": "Timeout"}
            )
        else:
            _ = _running.pop(name, None)
            answered[name] = results.get(name, False)
    return answered


def current_status() -> StatusPayload:
    """Run the checks, or reuse an answer younger than STATUS_CACHE_SECONDS."""
    global _last
    with _lock:
        now = time.monotonic()
        if _last is not None and now - _last[0] < STATUS_CACHE_SECONDS:
            return _last[1]
        answered = _run_checks({"database": _database, "cache": _cache})
        checks = {
            "api": "ok",  # this answer is the proof
            "database": "ok" if answered["database"] else "down",
            "cache": "ok" if answered["cache"] else "down",
        }
        payload: StatusPayload = {
            "status": "operational" if all(v == "ok" for v in checks.values()) else "degraded",
            "checks": checks,
            "checked_at": timezone.now().isoformat(),
        }
        _last = (now, payload)
        return payload


def forget_status() -> None:
    """Drop the kept answer (tests)."""
    global _last
    with _lock:
        _last = None
        _running.clear()


@final
class SystemStatusView(BaseAPIView):
    """GET /api/v1/info/status/ — which systems answer: ``operational`` or ``degraded``, per check ``ok``/``down``."""

    permission_classes = (AllowAny,)
    throttle_classes = ()  # no Redis in the path: the in-process answer is the protection

    def get(self, _request: Request, *_args: object, **_kwargs: object) -> Response:
        return Response(current_status(), status=200)
