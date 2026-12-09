"""
Statuses stay in step, sample capture (CR-76): a supervisor approves a shot and reopens it; a task's Reopen
reopens its approved shot; the version menu on a task's newest version waiting for review moves the task,
and a lead's approval there is refused. Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_status_sync.py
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
def test_capture_status_sync(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.production.models import Shot, Task, Version

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Sync!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Sync!1", "vfx-supervisor"),
        "Lead": _user(U, "lead@example.test", "Lead-Pass-Sync!1", "lead-artist"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Sync!1", "artist"),
    }
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Sync!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "SYN", "name": "Sync", "workflow_type": "standard"}).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": role})
    call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "SYN_SQ010", "name": "Opening"})
    sequence = call(a, "setup_sequences", "GET", f"/api/v1/sequences/?project={pid}").json()["results"][0]["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "code": "SYN_SH010", "name": "Landing", "sequence_id": sequence}).json()["id"]
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Sync!1")
    lead, _ = sign_in_plain("lead@example.test", "Lead-Pass-Sync!1")
    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Sync!1")

    def task(code, status):
        body = {"project": pid, "code": code, "title": code, "assignee": str(people["Artist"].id), "status": "In Progress", "entity_type": "Shot", "entity_id": shot}
        tid = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body).json()["id"]
        Task.objects.filter(pk=tid).update(status=status)
        return tid

    def approve_shot():
        Shot.objects.filter(pk=shot).update(status="Pending Review")
        return call(sup, "setup_approve_shot", "POST", f"/api/v1/shots/{shot}/approve/", {})

    # 1. reopen a shot
    call(sup, "reopen_not_approved_400", "POST", f"/api/v1/shots/{shot}/reopen/", {"reason": "x"})
    approve_shot()
    call(artist, "reopen_by_artist_403", "POST", f"/api/v1/shots/{shot}/reopen/", {"reason": "x"})
    call(sup, "reopen_without_reason_400", "POST", f"/api/v1/shots/{shot}/reopen/", {"reason": ""})
    call(sup, "reopen", "POST", f"/api/v1/shots/{shot}/reopen/", {"reason": "Client wants a softer landing"})
    call(sup, "shot_history_after_reopen", "GET", f"/api/v1/shots/{shot}/status-history/")

    # 2. a task's Reopen reopens the approved shot
    comp = task("SYN_SH010_COMP", "Approved")
    approve_shot()
    call(sup, "task_reopen", "POST", f"/api/v1/tasks/{comp}/reopen/", {"reason": "Edge flicker"})
    call(sup, "shot_after_task_reopen", "GET", f"/api/v1/shots/{shot}/")
    call(sup, "shot_history_after_task_reopen", "GET", f"/api/v1/shots/{shot}/status-history/")

    # 3. the version menu on a task's newest version waiting for review
    anim = task("SYN_SH010_ANIM", "Pending Review")
    version = Version.objects.create(project_id=pid, shot_id=shot, task_id=anim, artist=people["Artist"], code="SYN_SH010_ANIM_V001", status="Pending Review", version_index=1)
    call(lead, "menu_lead_approves_403", "PATCH", f"/api/v1/versions/{version.pk}/", {"status": "Approved"})
    call(lead, "menu_retake", "PATCH", f"/api/v1/versions/{version.pk}/", {"status": "Retake"})
    call(sup, "task_after_menu_retake", "GET", f"/api/v1/tasks/{anim}/")
    Version.objects.filter(pk=version.pk).update(status="Pending Review")
    Task.objects.filter(pk=anim).update(status="Pending Review")
    call(sup, "menu_approve", "PATCH", f"/api/v1/versions/{version.pk}/", {"status": "Approved"})
    call(sup, "task_after_menu_approve", "GET", f"/api/v1/tasks/{anim}/")

    got = {k: v["status"] for k, v in FLOW.items()}
    print(got)
    (OUT / "production").mkdir(parents=True, exist_ok=True)
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    (OUT / "production" / "_status_sync_flow.json").write_text(json.dumps(redact(kept), indent=1, sort_keys=True))
    wrong = {k: s for k, s in got.items() if k.endswith(("_400", "_403")) and s != int(k[-3:])}
    assert not wrong, wrong
    assert all(s < 300 for k, s in got.items() if not k.endswith(("_400", "_403"))), got
