"""
CR-81: what a seeded artist may do to tasks with ``task.update`` alone.

On their own task: send it to Retake, approve it, change another field, archive it, move it from Retake to In Progress.
On another artist's task of the same project: move its status, edit its due date, take it over, archive it, move it in
bulk. A lead does the same for comparison. The first run (before CR-81, commit 4410e439) answered 200 to all but the
approval; after CR-81 only the artist's own status moves succeed. Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_artist_task_limits.py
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
def test_capture_artist_task_limits(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.tests.mfa_helpers import enable_mfa

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Lim!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Lim!1", "vfx-supervisor"),
        "Lead": _user(U, "lead@example.test", "Lead-Pass-Lim!1", "lead-artist"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Lim!1", "artist"),
        "Other": _user(U, "other@example.test", "Other-Pass-Lim!1", "artist"),
    }
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Lim!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "LIM", "name": "Limits", "workflow_type": "standard"}).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": "Artist" if role == "Other" else role})
    ids = {role: str(who.id) for role, who in people.items()}

    def task(code, assignee, status="In Progress"):
        body = {"project": pid, "code": code, "title": "Animation", "assignee": assignee, "reviewer": ids["Supervisor"], "status": status, "entity_type": "General"}
        made = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        return made.json()["id"]

    mine = task("LIM_ANIM", ids["Artist"])
    mine_waiting = task("LIM_LAYOUT", ids["Artist"], "Pending Review")
    theirs = task("LIM_COMP", ids["Other"])
    theirs_too = task("LIM_FX", ids["Other"])
    theirs_waiting = task("LIM_LIGHT", ids["Other"], "Pending Review")

    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Lim!1")
    lead, _ = sign_in_plain("lead@example.test", "Lead-Pass-Lim!1")
    t = "/api/v1/tasks"

    # own tasks
    call(artist, "artist_own_to_retake", "PATCH", f"{t}/{mine}/", {"status": "Retake"})
    call(artist, "artist_own_waiting_to_approved", "PATCH", f"{t}/{mine_waiting}/", {"status": "Approved"})
    call(artist, "artist_own_to_in_progress", "PATCH", f"{t}/{mine}/", {"status": "In Progress"})
    # another artist's tasks
    call(artist, "artist_other_to_not_started", "PATCH", f"{t}/{theirs}/", {"status": "Not Started"})
    call(artist, "artist_other_waiting_to_retake", "PATCH", f"{t}/{theirs_waiting}/", {"status": "Retake"})
    call(artist, "artist_other_due_date", "PATCH", f"{t}/{theirs}/", {"due_date": "2027-01-15"})
    call(artist, "artist_other_take_over", "PATCH", f"{t}/{theirs}/", {"assignee": ids["Artist"]})
    call(artist, "artist_other_bulk_status", "POST", f"{t}/bulk-status/", {"task_ids": [theirs_too], "status": "Retake"})
    call(artist, "artist_other_bulk_assign", "POST", f"{t}/bulk-assign/", {"task_ids": [theirs_too], "assignee_id": ids["Artist"]})
    call(artist, "artist_other_archive", "POST", f"{t}/{theirs_too}/archive/", {})
    # own task, after CR-81: the status only
    call(artist, "artist_own_due_date_403", "PATCH", f"{t}/{mine}/", {"due_date": "2027-01-15"})
    call(artist, "artist_own_status_and_title_403", "PATCH", f"{t}/{mine}/", {"status": "Pending Review", "title": "Mine now"})
    call(artist, "artist_own_archive_403", "POST", f"{t}/{mine}/archive/", {})
    sent_back = task("LIM_MATTE", ids["Artist"], "Retake")
    call(artist, "artist_own_retake_to_in_progress", "PATCH", f"{t}/{sent_back}/", {"status": "In Progress"})
    call(artist, "artist_bulk_status_mixed", "POST", f"{t}/bulk-status/", {"task_ids": [mine, theirs_too], "status": "Pending Review"})
    call(artist, "artist_bulk_update_mixed", "POST", f"{t}/bulk-update/", {"ids": [sent_back, theirs_too], "changes": {"status": "Pending Review"}, "dry_run": False, "atomic": False})
    # a lead, for comparison
    lead_task = task("LIM_ROTO", ids["Other"], "Pending Review")
    call(lead, "lead_other_waiting_to_retake", "PATCH", f"{t}/{lead_task}/", {"status": "Retake"})
    call(lead, "lead_other_due_date", "PATCH", f"{t}/{lead_task}/", {"due_date": "2027-01-15"})
    call(lead, "lead_bulk_assign", "POST", f"{t}/bulk-assign/", {"task_ids": [lead_task], "assignee_id": ids["Artist"]})

    got = {k: v["status"] for k, v in FLOW.items() if not k.startswith("setup_")}
    print(json.dumps(got, indent=1))
    (OUT / "production").mkdir(parents=True, exist_ok=True)
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    (OUT / "production" / "_artist_task_limits_cr81.json").write_text(json.dumps(redact(kept), indent=1, sort_keys=True))
    allowed = {"artist_own_to_in_progress", "artist_own_retake_to_in_progress", "lead_other_waiting_to_retake", "lead_other_due_date", "lead_bulk_assign"}
    partial = {"artist_other_bulk_status", "artist_bulk_status_mixed", "artist_bulk_update_mixed"}
    for key, status in got.items():
        if key in allowed:
            assert status == 200, (key, status)
        elif key in partial:
            assert status in (200, 207), (key, status)
        else:
            assert status == 403, (key, status)
