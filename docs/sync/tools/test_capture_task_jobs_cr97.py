"""
CR-97 evidence: every Celery task run is a row on the Background Jobs page.

Real responses from the backend on the pytest test database, inside a rolled-back transaction. Two tasks run
as a worker runs them (``apply``: the same Celery signals fire): the real ``audit.purge`` and a task that
fails. A third is sent through the in-memory broker and nothing runs it, so it stays queued.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_task_jobs_cr97.py
"""

from __future__ import annotations

import json
import os
import socket
from pathlib import Path

import pytest

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])
JOBS = "/api/v1/audit/background-jobs/"


def call(client, method, path, data=None):
    send = getattr(client, method.lower())
    resp = send(path, data=data, format="json") if data is not None else send(path)
    try:
        body = resp.json()
    except Exception:
        body = {"_non_json": resp.get("Content-Type"), "_len": len(resp.content)}
    return {
        "request": {"method": method, "path": path, "body": data},
        "status": resp.status_code,
        "body": body,
    }


@pytest.mark.django_db
def test_capture_task_jobs_cr97():
    from django.db import connection
    from kombu import pools
    from rest_framework.test import APIClient

    from apps.audit.tasks.retention import audit_purge  # the real audit.purge
    from apps.identity.tests.factories import UserFactory
    from core.celery import app

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"

    @app.task(name="exports.render_package")
    def failing(code):
        raise OSError(f"No space left on device writing {code}")

    @app.task(name="production.process_review_media", ignore_result=True)
    def waiting(media_id):
        return media_id

    audit_purge.apply()
    failing.apply(args=("EXP-0001",), throw=False)

    previous, previous_pool = app.conf.broker_url, app._pool  # noqa: SLF001
    pools.reset()
    app.conf.update(broker_url="memory://")
    app._pool, app.amqp._producer_pool = None, None  # noqa: SLF001
    app.conf.update(task_always_eager=False)
    try:
        queued = waiting.apply_async(args=["0b0e5a8e-0000-4000-8000-000000000001"])
    finally:
        app.conf.update(task_always_eager=True)
        pools.reset()
        app.conf.update(broker_url=previous)
        app._pool, app.amqp._producer_pool = previous_pool, None  # noqa: SLF001

    admin = APIClient()
    admin.force_authenticate(
        UserFactory.create(email="superuser@example.test", is_superuser=True, is_staff=True)
    )

    from apps.audit.models import BackgroundJob

    row = BackgroundJob.objects.get(job_id=queued.id)
    flow = {
        "tasks_list": call(admin, "GET", f"{JOBS}?job_type=task"),
        "tasks_failed": call(admin, "GET", f"{JOBS}?job_type=task&status=failed"),
        "task_detail": call(admin, "GET", f"{JOBS}{row.pk}/"),
        "task_retry_refused": call(admin, "POST", f"{JOBS}{row.pk}/retry/", {}),
        "task_cancel_refused": call(admin, "POST", f"{JOBS}{row.pk}/cancel/", {}),
    }
    assert [r["status"] for r in flow["tasks_list"]["body"]["results"]] == [
        "queued",
        "failed",
        "completed",
    ]  # newest first
    assert flow["task_retry_refused"]["status"] == 409

    # A run in this process records the machine's host name as the worker: keep it out of the sample.
    text = json.dumps(flow, indent=1, sort_keys=True, default=str).replace(
        socket.gethostname(), "worker-1"
    )
    (OUT / "audit").mkdir(parents=True, exist_ok=True)
    (OUT / "audit" / "_task_jobs_cr97_flow.json").write_text(text)
