"""
CR-97: every Celery task run is a row on the Background Jobs page.

The tasks below run through the project's Celery app (``core.celery``): eagerly with ``apply`` (as a worker
runs them: the signals fire the same way), or sent through the in-memory broker to see the queued row.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import timedelta
from types import SimpleNamespace
from typing import cast

import pytest
from celery import Task, signals
from django.conf import settings
from django.db import connection, transaction
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from kombu import pools
from rest_framework import status

from apps.audit.models import BackgroundJob
from apps.audit.services import retention
from apps.audit.signals import celery_jobs
from apps.audit.tests.factories import BackgroundJobFactory
from core.celery import app

pytestmark = pytest.mark.django_db

PRIVATE = "Jane Doe, /mnt/private/plate.exr"


def _ok(name):
    return {"who": name}


def _boom(name):
    raise ValueError(f"disk full writing {name}")


def _retry_once(self):
    if self.request.retries == 0:
        raise self.retry(countdown=0, exc=RuntimeError("storage busy"))
    return "done"


# ``app.task`` is typed as returning the function; at run time it is a Task.
ok_task = cast(Task, app.task(name="tests.cr97.ok")(_ok))
boom_task = cast(Task, app.task(name="tests.cr97.boom")(_boom))
retry_once_task = cast(
    Task, app.task(bind=True, name="tests.cr97.retry_once", max_retries=2)(_retry_once)
)
queued_task = cast(Task, app.task(name="tests.cr97.queued", ignore_result=True)(_ok))


def _row(task_id) -> BackgroundJob:
    return BackgroundJob.objects.get(job_id=task_id)


def _send(task, *args) -> str:
    """Send ``task`` through the in-memory broker (nothing runs it) and return its id."""
    # kombu keeps its pools in module-wide registries keyed by the URL: start and end with none, so an
    # earlier test that closed the memory pool (RP-5's) cannot hand this one a closed pool.
    previous, previous_pool = app.conf.broker_url, app._pool  # noqa: SLF001
    pools.reset()
    app.conf.update(broker_url="memory://")
    app._pool, app.amqp._producer_pool = None, None  # noqa: SLF001
    app.conf.update(task_always_eager=False)
    try:
        return task.apply_async(args=args).id
    finally:
        app.conf.update(task_always_eager=True)
        pools.reset()
        app.conf.update(broker_url=previous)
        app._pool, app.amqp._producer_pool = previous_pool, None  # noqa: SLF001


class TestRecording:
    def test_a_task_that_runs_is_one_completed_row(self):
        result = ok_task.apply(args=(PRIVATE,))

        assert result.get() == {"who": PRIVATE}  # the task's own result is untouched
        row = _row(result.id)
        assert row.job_type == "task"
        assert row.description == "tests.cr97.ok"
        assert row.status == BackgroundJob.STATUS_COMPLETED
        assert row.progress == 100
        assert row.started_at is not None and row.completed_at is not None
        assert row.result_data == {"state": "SUCCESS"}
        assert BackgroundJob.objects.filter(job_type="task").count() == 1

    def test_a_failing_task_is_failed_with_its_message_and_no_traceback(self):
        result = boom_task.apply(args=("plate",), throw=False)

        row = _row(result.id)
        assert row.status == BackgroundJob.STATUS_FAILED
        assert row.error_message == "ValueError: disk full writing plate"
        assert "Traceback" not in row.error_message
        assert row.result_data == {"state": "FAILURE"}
        assert row.completed_at is not None

    def test_arguments_and_return_values_are_never_stored(self):
        ok = ok_task.apply(args=(PRIVATE,))
        failed = boom_task.apply(args=("x",), throw=False)

        for task_id in (ok.id, failed.id):
            row = _row(task_id)
            stored = " ".join(
                str(v) for v in (row.description, row.result_data, row.queue_name, row.worker_id)
            )
            assert "Jane" not in stored and "/mnt/private" not in stored

    def test_a_sent_task_is_queued_until_a_worker_starts_it_then_the_same_row_completes(self):
        task_id = _send(queued_task, PRIVATE)

        row = _row(task_id)
        assert row.status == BackgroundJob.STATUS_QUEUED
        assert row.description == "tests.cr97.queued"
        assert row.queue_name == "celery"
        assert row.started_at is None

        queued_task.apply(args=(PRIVATE,), task_id=task_id)

        row.refresh_from_db()
        assert row.status == BackgroundJob.STATUS_COMPLETED
        assert BackgroundJob.objects.filter(job_id=task_id).count() == 1

    def test_a_retry_records_its_reason_and_the_next_run_completes_the_same_row(self):
        seen = []

        def watch(sender=None, request=None, reason=None, **_):
            seen.append(
                BackgroundJob.objects.values_list("status", "error_message").get(
                    job_id=getattr(request, "id", None)
                )
            )

        signals.task_retry.connect(watch, weak=False)
        try:
            result = retry_once_task.apply(throw=False)
        finally:
            signals.task_retry.disconnect(watch)

        assert seen == [(BackgroundJob.STATUS_QUEUED, "Retrying after RuntimeError: storage busy")]
        row = _row(result.id)
        assert row.status == BackgroundJob.STATUS_COMPLETED
        assert row.error_message == ""
        assert BackgroundJob.objects.filter(job_id=result.id).count() == 1

    def test_a_revoked_task_is_cancelled(self):
        task_id = _send(queued_task, "x")

        signals.task_revoked.send(
            sender=queued_task,
            request=SimpleNamespace(id=task_id),
            terminated=False,
            signum=None,
            expired=True,
        )

        row = _row(task_id)
        assert row.status == BackgroundJob.STATUS_CANCELLED
        assert row.error_message == "Expired before it ran."

    def test_the_inline_export_jobs_are_unchanged(self):
        from apps.audit.services.background_job import BackgroundJobService

        job = BackgroundJobService.enqueue_and_run(
            job_type="export", description="Export", executor=lambda: None
        )

        assert job.job_type == "export"
        assert job.status == BackgroundJob.STATUS_COMPLETED


class TestNeverBreaksTheTask:
    def test_a_failed_write_leaves_the_task_and_its_result_alone(self, monkeypatch, caplog):
        def broken():
            raise RuntimeError("audit table unavailable")

        monkeypatch.setattr(celery_jobs, "_model", broken)

        result = ok_task.apply(args=("x",))

        assert result.get() == {"who": "x"}
        assert not BackgroundJob.objects.filter(job_type="task").exists()

    def test_a_database_error_leaves_the_senders_transaction_usable(self, monkeypatch):
        if connection.vendor != "postgresql":
            pytest.skip("needs a database that enforces the column's length")
        monkeypatch.setattr(
            celery_jobs, "JOB_TYPE", "x" * 80
        )  # longer than the column: the INSERT fails

        with transaction.atomic():
            result = ok_task.apply(args=("x",))
            BackgroundJobFactory.create(
                job_id="after-the-failed-write"
            )  # would raise if the transaction broke

        assert result.get() == {"who": "x"}
        assert BackgroundJob.objects.filter(job_id="after-the-failed-write").exists()
        assert not BackgroundJob.objects.filter(job_id=result.id).exists()


class TestRetention:
    def test_rows_older_than_the_window_go_and_zero_keeps_them(self, settings):
        settings.BACKGROUND_JOB_RETENTION_DAYS = 30
        BackgroundJobFactory.create()
        later = timezone.now() + timedelta(days=31)

        assert (
            retention.purge_expired(now=timezone.now() + timedelta(days=29))["background_jobs"] == 0
        )
        settings.BACKGROUND_JOB_RETENTION_DAYS = 0
        assert retention.purge_expired(now=later)["background_jobs"] == 0
        assert BackgroundJob.objects.count() == 1
        settings.BACKGROUND_JOB_RETENTION_DAYS = 30
        assert retention.purge_expired(now=later)["background_jobs"] == 1
        assert BackgroundJob.objects.count() == 0


class TestRetryAndCancel:
    @pytest.mark.parametrize("action", ["retry", "cancel"])
    @pytest.mark.parametrize(
        "job_status", [BackgroundJob.STATUS_FAILED, BackgroundJob.STATUS_QUEUED]
    )
    def test_answer_409_and_change_nothing(self, admin_client, action, job_status):
        job = BackgroundJobFactory.create(job_type="task", status=job_status, progress=40)

        response = admin_client.post(
            reverse(f"api:v1:audit:background-job-{action}", kwargs={"uuid": job.uuid})
        )

        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.json()["error"]["code"] == "not_supported"
        job.refresh_from_db()
        assert (job.status, job.progress) == (job_status, 40)

    def test_still_need_audit_update(self, api_client):
        from apps.identity.tests.factories import UserFactory

        job = BackgroundJobFactory.create(status=BackgroundJob.STATUS_FAILED)
        api_client.force_authenticate(user=UserFactory.create())

        response = api_client.post(
            reverse("api:v1:audit:background-job-retry", kwargs={"uuid": job.uuid})
        )

        assert response.status_code in (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND)


def _forget_backend():
    """Drop the app's cached result backend (kept per app or per thread), so the next use reads the config."""
    app._backend_cache = None  # noqa: SLF001
    app._local.__dict__.pop("backend", None)  # noqa: SLF001


@pytest.mark.django_db(transaction=True)
def test_a_real_worker_records_queued_then_started_then_completed():
    """A worker thread on the in-memory broker: the sender's row, then the worker's host and the end state."""
    from celery.contrib.testing.worker import start_worker

    # The app caches its pools and result backend: swap them for in-memory ones and put them back after.
    previous = (app.conf.broker_url, app.conf.result_backend, app._pool)  # noqa: SLF001
    pools.reset()
    app.conf.update(broker_url="memory://", result_backend="cache+memory://")
    app._pool, app.amqp._producer_pool = None, None  # noqa: SLF001
    _forget_backend()
    app.conf.update(task_always_eager=False)
    try:
        result = ok_task.delay(PRIVATE)  # sent before any worker runs
        waiting = _row(result.id)
        assert (waiting.status, waiting.queue_name, waiting.started_at) == (
            BackgroundJob.STATUS_QUEUED,
            "celery",
            None,
        )

        worker = start_worker(app, pool="solo", perform_ping_check=False, shutdown_timeout=10)
        with cast(AbstractContextManager[object], cast(object, worker)):  # typed as an iterable
            assert result.get(timeout=10) == {"who": PRIVATE}
            failed = boom_task.delay("plate")
            with pytest.raises(ValueError):
                failed.get(timeout=10)
    finally:
        app.conf.update(task_always_eager=True)
        pools.reset()
        app.conf.update(broker_url=previous[0], result_backend=previous[1])
        app._pool = previous[2]  # noqa: SLF001
        _forget_backend()
        app.amqp._producer_pool = None  # noqa: SLF001

    row = _row(result.id)
    assert (row.status, row.queue_name, row.result_data) == (
        BackgroundJob.STATUS_COMPLETED,
        "celery",
        {"state": "SUCCESS"},
    )
    assert row.worker_id  # the worker's host name
    assert row.started_at and row.completed_at and row.started_at <= row.completed_at
    assert BackgroundJob.objects.filter(job_id=result.id).count() == 1
    bad = _row(failed.id)
    assert (bad.status, bad.error_message) == (
        BackgroundJob.STATUS_FAILED,
        "ValueError: disk full writing plate",
    )


QUIET = ("tests.cr97.ok", "tests.cr97.boom", "tests.cr97.queued", "tests.cr97.retry_once")


class TestQuietTasks:
    """CR-112: a task named in ``BACKGROUND_JOB_QUIET_TASKS`` is a row only when a run of it fails."""

    def test_the_farm_sync_is_quiet_by_default(self):
        assert settings.BACKGROUND_JOB_QUIET_TASKS == ("rendering.sync_muster",)

    @override_settings(BACKGROUND_JOB_QUIET_TASKS=QUIET)
    def test_a_quiet_run_that_works_leaves_no_row(self):
        result = ok_task.apply(args=(PRIVATE,))

        assert result.get() == {"who": PRIVATE}
        assert not BackgroundJob.objects.filter(job_id=result.id).exists()

    @override_settings(BACKGROUND_JOB_QUIET_TASKS=QUIET)
    def test_a_quiet_run_that_fails_is_a_failed_row_with_its_error(self):
        result = boom_task.apply(args=("plate",), throw=False)

        row = _row(result.id)
        assert (row.status, row.error_message, row.description) == (
            BackgroundJob.STATUS_FAILED,
            "ValueError: disk full writing plate",
            "tests.cr97.boom",
        )
        assert row.completed_at is not None

    @override_settings(BACKGROUND_JOB_QUIET_TASKS=QUIET)
    def test_a_quiet_task_sent_or_retried_writes_nothing(self):
        task_id = _send(queued_task, PRIVATE)
        retried = retry_once_task.apply(throw=False)

        assert not BackgroundJob.objects.filter(job_id__in=[task_id, retried.id]).exists()

    @override_settings(BACKGROUND_JOB_QUIET_TASKS=("tests.cr97.boom",))
    def test_other_tasks_are_recorded_as_before(self):
        result = ok_task.apply(args=(PRIVATE,))

        assert _row(result.id).status == BackgroundJob.STATUS_COMPLETED
