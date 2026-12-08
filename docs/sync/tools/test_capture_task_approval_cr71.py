"""
CR-71 sample capture: approving and reopening a task, one status per task type, and a split through bulk-create.

A lead is refused the approval, a supervisor approves, reopens with a reason and finds the task in Retake. Then the
supervisor splits it (a batch, and the same batch again: refused whole), and reads the shot's status per task type. Pytest
test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_task_approval_cr71.py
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
def test_capture_task_approval(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.masterdata.models import MasterTaskType

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-CR71!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-CR71!1", "vfx-supervisor"),
        "Lead": _user(U, "lead@example.test", "Lead-Pass-CR71!1", "lead-artist"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-CR71!1", "artist"),
    }
    animation, _ = MasterTaskType.objects.get_or_create(code="cr71-animation", defaults={"name": "Animation", "status": "active"})
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-CR71!1", admin)

    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "SPL", "name": "Split", "workflow_type": "standard"}).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role.lower()}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": role})
    call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "SPL_SQ010", "name": "Opening"})
    sequence = call(a, "setup_sequence_list", "GET", f"/api/v1/sequences/?project={pid}").json()["results"][0]["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "code": "SPL_SH010", "name": "Landing", "sequence_id": sequence}).json()["id"]
    link = {"entity_type": "Shot", "entity_id": shot, "task_type_id": str(animation.pk)}
    task = call(a, "setup_task", "POST", "/api/v1/tasks/", {"project": pid, "code": "SPL_SH010_ANIM", "title": "Animation", **link, "assignee": str(people["Artist"].id), "estimated_hours": "40", "status": "Pending Review"}).json()["id"]

    signed = {role: sign_in_plain(who.email, f"{role}-Pass-CR71!1") for role, who in people.items()}
    sup, lead = (c[0] if isinstance(c, tuple) else c for c in (signed["Supervisor"], signed["Lead"]))

    url = f"/api/v1/tasks/{task}/"
    call(lead, "approve_by_lead_403", "PATCH", url, {"status": "Approved"})
    call(lead, "bulk_status_by_lead_207", "POST", "/api/v1/tasks/bulk-status/", {"task_ids": [task], "status": "Approved"})
    call(sup, "approve", "PATCH", url, {"status": "Approved"})
    call(sup, "task_approved", "GET", url)
    call(sup, "reopen_no_reason_400", "POST", f"{url}reopen/", {"reason": ""})
    call(lead, "reopen_by_lead_403", "POST", f"{url}reopen/", {"reason": "Client notes"})
    call(sup, "reopen", "POST", f"{url}reopen/", {"reason": "Client: the landing is too soft"})
    call(sup, "task_reopened", "GET", url)

    part = {"title": "Animation · Dragon", **link, "department": "", "department_id": "", "team": None, "assignee": str(people["Lead"].id), "reviewer": None, "vendor_id": "", "priority": "Medium", "due_date": None, "software": "", "estimated_hours": 20}
    batch = {"project_id": pid, "items": [{"code": "SPL_SH010_ANIM_DRAGON", "data": part}], "atomic": True}
    for name in ("split", "split_again"):
        call(sup, name, "POST", "/api/v1/tasks/bulk-create/", {**batch, "dry_run": False})
    call(sup, "part", "GET", f"/api/v1/tasks/?shot_id={shot}&ordering=code")
    call(sup, "type_status", "GET", f"/api/v1/tasks/type-status/?entity_type=Shot&entity_ids={shot}")

    (OUT / "production").mkdir(parents=True, exist_ok=True)
    (OUT / "production" / "_task_approval_cr71.json").write_text(json.dumps(redact(FLOW), indent=1, sort_keys=True))
    got = {k: v["status"] for k, v in FLOW.items() if not k.startswith("setup_")}
    print(got)
    assert got["approve"] == got["reopen"] == got["type_status"] == 200, got
