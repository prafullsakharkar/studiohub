"""
CR-70 sample capture: editing an approved time log (it stays Approved; its person or an approver).

An artist logs 8 h and a lead approves it; the artist then edits it to 6.5 h and the lead to 7 h. The task's logged
hours follow. Taking it out of Approved and deleting it are refused. Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_timelog_edit_cr70.py
"""

from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_capture_identity_admin import FLOW, call, redact, sign_in_plain, sign_in_with_mfa  # noqa: E402
from test_capture_production_work import _user  # noqa: E402

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])


@pytest.mark.django_db
def test_capture_timelog_edit(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    from apps.identity.tests.mfa_helpers import enable_mfa

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-CR70!1")
    enable_mfa(admin)
    lead = _user(U, "lead@example.test", "Lead-Pass-CR70!1", "lead-artist")
    artist = _user(U, "artist@example.test", "Artist-Pass-CR70!1", "artist")
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-CR70!1", admin)

    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "TLE", "name": "Time", "workflow_type": "standard"}).json()["id"]
    for who, role in ((lead, "Lead"), (artist, "Artist")):
        call(a, f"setup_member_{role.lower()}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": role})
    task = call(a, "setup_task", "POST", "/api/v1/tasks/", {"project": pid, "code": "TLE_T010", "title": "Comp", "entity_type": "General", "assignee_id": str(artist.id)}).json()["id"]

    ld = sign_in_plain("lead@example.test", "Lead-Pass-CR70!1")
    ar = sign_in_plain("artist@example.test", "Artist-Pass-CR70!1")
    ld, ar = (c[0] if isinstance(c, tuple) else c for c in (ld, ar))

    log = call(ar, "create", "POST", "/api/v1/timelogs/", {"task_id": task, "duration_hours": "8", "date": "2030-01-15"}).json()["id"]
    url = f"/api/v1/timelogs/{log}/"
    call(ld, "approve", "POST", f"{url}approve/", {})
    call(ar, "owner_edit", "PATCH", url, {"duration_hours": "6.50", "notes": "Left early"})
    call(ar, "task_after_owner_edit", "GET", f"/api/v1/tasks/{task}/")
    call(ld, "approver_edit", "PATCH", url, {"duration_hours": "7.00"})
    call(ar, "status_to_submitted", "PATCH", url, {"status": "Submitted"})
    call(a, "delete", "DELETE", url)
    call(ar, "after", "GET", url)

    (OUT / "production").mkdir(parents=True, exist_ok=True)
    (OUT / "production" / "_timelog_edit_cr70.json").write_text(json.dumps(redact(FLOW), indent=1, sort_keys=True))
    got = {k: FLOW[k]["status"] for k in ("approve", "owner_edit", "approver_edit", "status_to_submitted", "delete", "after")}
    assert got == {"approve": 200, "owner_edit": 200, "approver_edit": 200, "status_to_submitted": 400, "delete": 409, "after": 200}, got
