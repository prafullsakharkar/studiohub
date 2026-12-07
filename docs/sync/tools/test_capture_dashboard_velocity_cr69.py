"""
CR-69 sample capture: the dashboard's ``velocity`` (tasks approved per week, from task status history).

A project gets tasks whose status history spans the 12-week window: a first change 8 weeks ago (so ``since`` falls
inside the window), two approvals 6 weeks ago, one 3 weeks ago, one this week through the API (``PATCH`` to
Approved), a restore putting Approved back 1 week ago (not counted) and an approval 2 weeks ago of a task archived
since (not counted). An empty project shows the empty state (``since`` null). Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_dashboard_velocity_cr69.py
"""

from __future__ import annotations

import io
import json
import os
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_capture_identity_admin import FLOW, call, redact, sign_in_with_mfa  # noqa: E402

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])


@pytest.mark.django_db
def test_capture_dashboard_velocity(django_user_model):
    from django.core.management import call_command
    from django.db import connection
    from django.utils import timezone

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.production.models import Project, StatusHistory
    from apps.production.tests.factories import TaskFactory

    FLOW.clear()
    admin = django_user_model.objects.create_superuser(email="root@example.test", password="Admin-Pass-CR69!1")
    enable_mfa(admin)
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-CR69!1", admin)

    empty = call(a, "setup_project_empty", "POST", "/api/v1/projects/", {"code": "VEM", "name": "No history", "workflow_type": "standard"}).json()["id"]
    call(a, "dashboard_empty", "GET", f"/api/v1/projects/{empty}/dashboard/")

    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "VEL", "name": "Velocity show", "workflow_type": "standard"}).json()["id"]
    project = Project.objects.get(pk=pid)
    today = timezone.localdate()
    monday = today - timedelta(days=today.weekday())

    def at(weeks_ago, day=1):
        return timezone.make_aware(datetime.combine(min(monday - timedelta(weeks=weeks_ago) + timedelta(days=day), today), time(12)))

    def history(task, weeks_ago, to_status="Approved", from_status="Pending Review"):
        StatusHistory.objects.create(
            project=project, entity_type="Task", entity_id=task.pk, entity_code=task.code,
            from_status=from_status, to_status=to_status, changed_at=at(weeks_ago),
        )

    t1, t2, t3, t4, t5, t6 = (TaskFactory.create(project=project, code=f"T{n:03d}", title=f"Task {n}", status="Approved") for n in range(1, 7))
    history(t1, 8, to_status="In Progress", from_status="Not Started")
    history(t1, 6)
    history(t2, 6)
    history(t3, 3)
    history(t5, 1, from_status="Archived")  # a restore: not counted
    history(t6, 2)
    call(a, "setup_archive_t6", "DELETE", f"/api/v1/tasks/{t6.pk}/")  # archived since: not counted
    t4.status = "Pending Review"
    t4.save(update_fields=["status"])
    call(a, "setup_approve_t4", "PATCH", f"/api/v1/tasks/{t4.pk}/", {"status": "Approved"})

    call(a, "dashboard", "GET", f"/api/v1/projects/{pid}/dashboard/")

    (OUT / "dashboards").mkdir(parents=True, exist_ok=True)
    (OUT / "dashboards" / "_velocity_cr69.json").write_text(json.dumps(redact(FLOW), indent=1, sort_keys=True))
    weeks = [w["completed"] for w in FLOW["dashboard"]["body"]["velocity"]["weeks"]]
    assert weeks == [0, 0, 0, 0, 0, 2, 0, 0, 1, 0, 0, 1], weeks
    assert FLOW["dashboard_empty"]["body"]["velocity"]["since"] is None
