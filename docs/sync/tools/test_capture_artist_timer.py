"""
Artist timer sample capture: starting the timer starts the task, and a submit can log the time.

A seeded artist moves their Not Started task to In Progress (``task.update`` is enough: Not Started and In Progress
are both working states), submits it in one request (CR-72) and logs the time on it; a time log of zero hours is
refused. The artist may move another member's task too (``task.update`` is not limited to one's own tasks), so the
frontend moves only the caller's own. Pytest test database only, rolled back; no ffmpeg (the
copy stays queued).

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_artist_timer.py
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
from test_capture_submit_review import PNG  # noqa: E402

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])


@pytest.mark.django_db
def test_capture_artist_timer(django_user_model, settings, tmp_path, monkeypatch):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.production.services import review_media as service_module

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.REVIEW_MEDIA_ENABLED = True
    monkeypatch.setattr(service_module, "enqueue", lambda media_id: None)

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Tim!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Tim!1", "vfx-supervisor"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Tim!1", "artist"),
        "Other": _user(U, "other@example.test", "Other-Pass-Tim!1", "artist"),
    }
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Tim!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "TIM", "name": "Timer", "workflow_type": "standard"}).json()["id"]
    for role, who in people.items():
        member_role = "Artist" if role == "Other" else role
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": member_role})
    call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "TIM_SQ010", "name": "Opening"})
    sequence = call(a, "setup_sequences", "GET", f"/api/v1/sequences/?project={pid}").json()["results"][0]["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "code": "TIM_SH010", "name": "Landing", "sequence_id": sequence}).json()["id"]
    me, other, reviewer = str(people["Artist"].id), str(people["Other"].id), str(people["Supervisor"].id)

    def task(code, assignee):
        body = {"project": pid, "code": code, "title": "Animation", "assignee": assignee, "reviewer": reviewer, "status": "Not Started", "entity_type": "Shot", "entity_id": shot}
        made = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        return made.json()["id"]

    mine = task("TIM_SH010_ANIM", me)
    theirs = task("TIM_SH010_COMP", other)

    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Tim!1")
    call(artist, "me_artist", "GET", "/api/v1/auth/me/")
    call(artist, "mine_not_started", "GET", f"/api/v1/tasks/?assignee_id={me}&ordering=due_date&status=Not Started")
    call(artist, "task_to_in_progress", "PATCH", f"/api/v1/tasks/{mine}/", {"status": "In Progress"})
    call(artist, "other_task_to_in_progress", "PATCH", f"/api/v1/tasks/{theirs}/", {"status": "In Progress"})
    call(artist, "mine_in_progress", "GET", f"/api/v1/tasks/?assignee_id={me}&ordering=due_date&status=In Progress")

    resp = artist.post(f"/api/v1/tasks/{mine}/submit/", {"file": SimpleUploadedFile("landing.png", PNG), "notes": "Softer landing"}, format="multipart")
    FLOW["submit"] = {"status": resp.status_code, "body": redact(resp.json())}
    log = {"task_id": mine, "duration_hours": "1.75", "date": "2026-12-10", "notes": "Softer landing", "billable": True}
    call(artist, "timelog_after_submit", "POST", "/api/v1/timelogs/", log)
    call(artist, "timelog_zero_400", "POST", "/api/v1/timelogs/", {**log, "duration_hours": "0"})

    got = {k: v["status"] for k, v in FLOW.items()}
    print(got)
    (OUT / "production").mkdir(parents=True, exist_ok=True)
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    (OUT / "production" / "_artist_timer_flow.json").write_text(json.dumps(redact(kept), indent=1, sort_keys=True))
    assert got["task_to_in_progress"] == 200, got
    assert got["other_task_to_in_progress"] == 200, got
    assert got["submit"] == 202, got
    assert got["timelog_after_submit"] == 201, got
    assert got["timelog_zero_400"] == 400, got
