from __future__ import annotations

import contextlib
from typing import Any

from django.core.cache import cache
from django.utils import timezone

from apps.core.api.diagnostics import events
from apps.core.api.diagnostics.reasons import classify_cache_error
from apps.core.logging.logger import get_logger
from apps.identity.choices import SessionStatus

CACHE_PREFIX = "identity.session.status"
CACHE_TTL_SECONDS = 60


def _log_cache_error(operation: str, exc: Exception, fallback: str) -> None:
    get_logger("cache").warning(
        events.CACHE_ERROR,
        backend=type(cache).__name__,
        operation=operation,
        reason=classify_cache_error(exc),
        exception_type=type(exc).__name__,
        fallback=fallback,
    )


class SessionStatusCache:
    """
    Cache-backed access-token jti -> session validity snapshot.

    The snapshot (60 s TTL) is refreshed from the DB on miss. Revocation
    therefore propagates to in-flight access tokens within ~60 s instead of
    the full access-token lifetime.

    Without the cache (Redis down) every check reads the session row (CR-99): slower, and no less
    strict, since the row is what the snapshot copies. A database that fails too fails the request.
    """

    @classmethod
    def is_active(cls, jti: str) -> bool:
        key = f"{CACHE_PREFIX}:{jti}"

        try:
            status = cache.get(key)
        except Exception as exc:  # noqa: BLE001 - any cache fault: the session row decides
            _log_cache_error("session_status", exc, "session_row")
            return cls._load(jti) == "active"

        if status is None:
            status = cls._load(jti)
            with contextlib.suppress(Exception):
                cache.set(
                    key,
                    status,
                    CACHE_TTL_SECONDS,
                )

        return status == "active"

    @classmethod
    def invalidate(cls, jti: str | None) -> None:
        """
        Evict a snapshot so the next request re-reads the session row.

        A cache fault must not undo the sign-out or revocation that called this (CR-99): the row
        already says the session ended, and a snapshot that survives expires within its TTL.
        """
        if not jti:
            return
        try:
            cache.delete(f"{CACHE_PREFIX}:{jti}")
        except Exception as exc:  # noqa: BLE001 - any cache fault
            _log_cache_error("session_status_evict", exc, "snapshot_ttl")

    @classmethod
    def _load(cls, jti: str) -> str:
        from apps.identity.models import UserSession

        session = (
            UserSession.objects.filter(access_token_jti=jti).only("status", "expires_at").first()
        )

        if session is None:
            return "inactive"

        if session.status != SessionStatus.ACTIVE:
            return "inactive"

        if session.expires_at and session.expires_at <= timezone.now():
            return "inactive"

        return "active"


TOUCH_PREFIX = "identity.session.touch"
TOUCH_INTERVAL_SECONDS = 60


class SessionActivity:
    """
    Records that a session is in use: ``last_activity`` for the idle timeout, and the person's
    ``last_seen``, which Access → People shows (CR-98).

    Called on every request signed in with a session but writes at most once a minute per session
    (two ``UPDATE``s, no read). ``last_seen`` is set through the queryset: being seen is not a change
    to the account, so no signal fires and ``updated_at`` stays. A cache outage skips the write rather than failing the request; the cost is
    an idle clock that runs a little long, never a refused request.
    """

    @classmethod
    def touch(cls, jti: str | None, user_id: Any) -> None:
        if not jti:
            return

        try:
            if not cache.add(f"{TOUCH_PREFIX}:{jti}", 1, TOUCH_INTERVAL_SECONDS):
                return

            from apps.identity.models import User, UserSession

            now = timezone.now()
            UserSession.objects.filter(access_token_jti=jti).update(last_activity=now)
            User.objects.filter(pk=user_id).update(last_seen=now)
        except Exception:  # noqa: BLE001 - bookkeeping must never break a request
            return
