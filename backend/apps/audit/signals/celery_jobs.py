"""
Every Celery task on the Background Jobs page (CR-97).

The audit app listens to Celery's own signals, so no task and nothing in core changes (ADR-0026). One
``BackgroundJob`` row per task id, ``job_type="task"``, ``description`` = the task's name:

- ``before_task_publish`` (in the process that sends it: web, beat or a worker) makes it ``queued`` (Q-97-1);
- ``task_prerun`` makes it ``started``, with the worker's host name; a task sent from outside Django has
  no row yet, so one is made here;
- ``task_failure`` and ``task_postrun`` make it ``failed`` (the exception's class and message, never the
  traceback) or ``completed``; a retry makes it ``queued`` again, with the reason;
- ``task_revoked`` makes it ``cancelled``.

Arguments and return values are never stored: they can name people or files. ``result_data`` holds the
Celery state only.

Recording never breaks a task or the code that sends it: each write runs in its own savepoint, and a
failure is logged and dropped.

A task named in ``BACKGROUND_JOB_QUIET_TASKS`` (CR-112) is recorded only when it fails: a run that worked,
waited, was retried or was revoked writes nothing, so a task that runs every minute does not bury the page.
"""

from __future__ import annotations

import logging
from typing import Any

from celery import signals
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

JOB_TYPE = "task"
ERROR_LIMIT = 2000


def _model():
    from apps.audit.models.background_job import BackgroundJob

    return BackgroundJob


def _error_text(exc: Any) -> str:
    if exc is None:
        return ""
    text = f"{type(exc).__name__}: {exc}" if isinstance(exc, BaseException) else str(exc)
    return text[:ERROR_LIMIT]


def _record(
    task_id: str | None, name: str, *, create: dict[str, Any] | None = None, **fields: Any
) -> None:
    """
    Update the row of ``task_id`` with ``fields``; with ``create``, make it when it does not exist yet.

    Runs in a savepoint, so a failed write leaves the caller's transaction usable; any error is logged.
    """
    if not task_id:
        return
    try:
        model = _model()
        if name in getattr(settings, "BACKGROUND_JOB_QUIET_TASKS", ()) and (
            fields.get("status") != model.STATUS_FAILED
        ):
            return  # CR-112: a quiet task's run is a row only when it fails
        with transaction.atomic():
            updated = model.objects.filter(job_id=task_id).update(
                **fields, updated_at=timezone.now()
            )
            if updated or create is None:
                return
        try:
            with transaction.atomic():
                model.objects.create(
                    job_id=task_id, job_type=JOB_TYPE, description=name[:500], **create, **fields
                )
        except IntegrityError:
            # Made by the other side meanwhile (the sender's transaction committed late): update it.
            with transaction.atomic():
                model.objects.filter(job_id=task_id).update(**fields, updated_at=timezone.now())
    except Exception:  # noqa: BLE001 - recording must never break a task
        logger.warning("Background job %s (%s) was not recorded", task_id, name, exc_info=True)


def _task_name(task: Any) -> str:
    return str(getattr(task, "name", "") or "")


def on_publish(
    sender: Any = None, headers: Any = None, body: Any = None, routing_key: Any = None, **_: Any
) -> None:
    """The task was sent: queued (also when a retry sends it again under the same id)."""
    task_id = (headers or {}).get("id") or (body.get("id") if isinstance(body, dict) else None)
    _record(
        task_id,
        str(sender or ""),
        create={"progress": 0},
        status=_model().STATUS_QUEUED,
        queue_name=str(routing_key or "")[:100],
    )


def on_prerun(sender: Any = None, task_id: str | None = None, task: Any = None, **_: Any) -> None:
    task = task or sender
    request = getattr(task, "request", None)
    delivery = getattr(request, "delivery_info", None) or {}
    fields: dict[str, Any] = {
        "status": _model().STATUS_STARTED,
        "started_at": timezone.now(),
        "completed_at": None,
        "error_message": "",  # a retry's reason, shown while it waited
        "worker_id": str(getattr(request, "hostname", "") or "")[:100],
    }
    queue = delivery.get("routing_key") if isinstance(delivery, dict) else None
    if queue:
        fields["queue_name"] = str(queue)[:100]
    _record(task_id, _task_name(task), create={"progress": 0}, **fields)


def on_failure(
    sender: Any = None, task_id: str | None = None, exception: Any = None, **_: Any
) -> None:
    _record(
        task_id,
        _task_name(sender),
        create={"progress": 0},
        status=_model().STATUS_FAILED,
        completed_at=timezone.now(),
        error_message=_error_text(exception),
    )


def on_retry(sender: Any = None, request: Any = None, reason: Any = None, **_: Any) -> None:
    cause = getattr(reason, "exc", None)  # a Retry carries the exception that caused it
    text = (
        f"Retrying after {_error_text(cause)}"
        if isinstance(cause, BaseException)
        else _error_text(reason)
    )
    _record(
        getattr(request, "id", None),
        _task_name(sender),
        status=_model().STATUS_QUEUED,
        error_message=text[:ERROR_LIMIT],
    )


def on_postrun(
    sender: Any = None,
    task_id: str | None = None,
    task: Any = None,
    state: str | None = None,
    **_: Any,
) -> None:
    model = _model()
    state = state or ""
    if state == "RETRY":
        return  # on_retry has recorded it; the new message is queued
    result = {"state": state}
    if state == "FAILURE":
        _record(
            task_id,
            _task_name(task or sender),
            create={"progress": 0},
            status=model.STATUS_FAILED,
            result_data=result,
        )
        return
    if state == "REVOKED":
        _record(
            task_id,
            _task_name(task or sender),
            status=model.STATUS_CANCELLED,
            completed_at=timezone.now(),
            result_data=result,
        )
        return
    _record(
        task_id,
        _task_name(task or sender),
        create={},
        status=model.STATUS_COMPLETED,
        progress=100,
        completed_at=timezone.now(),
        result_data=result,
    )


def on_revoked(
    sender: Any = None, request: Any = None, terminated: Any = None, expired: Any = None, **_: Any
) -> None:
    reason = (
        "Expired before it ran."
        if expired
        else ("Stopped while running." if terminated else "Revoked.")
    )
    _record(
        getattr(request, "id", None),
        _task_name(sender),
        status=_model().STATUS_CANCELLED,
        completed_at=timezone.now(),
        error_message=reason,
        result_data={"state": "REVOKED"},
    )


def register_task_jobs() -> None:
    """Connect the receivers (``AuditConfig.ready``); each ``dispatch_uid`` makes a second call a no-op."""
    signals.before_task_publish.connect(
        on_publish, weak=False, dispatch_uid="audit.task_jobs.publish"
    )
    signals.task_prerun.connect(on_prerun, weak=False, dispatch_uid="audit.task_jobs.prerun")
    signals.task_failure.connect(on_failure, weak=False, dispatch_uid="audit.task_jobs.failure")
    signals.task_retry.connect(on_retry, weak=False, dispatch_uid="audit.task_jobs.retry")
    signals.task_postrun.connect(on_postrun, weak=False, dispatch_uid="audit.task_jobs.postrun")
    signals.task_revoked.connect(on_revoked, weak=False, dispatch_uid="audit.task_jobs.revoked")
