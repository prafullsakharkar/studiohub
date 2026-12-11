"""Dailies session notes held for an hour after the session's last decision go out (CR-90, Q-90-2 = A)."""

from __future__ import annotations

from celery import shared_task

from apps.production.services.session_notes import SessionNotesService


@shared_task(name="production.send_session_notes", ignore_result=True)
def send_session_notes() -> int:
    return SessionNotesService.send_idle()
