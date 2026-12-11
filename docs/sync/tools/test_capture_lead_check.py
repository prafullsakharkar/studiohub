"""
Evidence for CR-86 (a lead's check recorded on the version) and CR-87 (approving a shot is the supervisor's).

A shot with two tasks of the artist: Animation, reviewed by the lead, and Compositing, still In Progress. The artist
submits Animation. The lead reads the version (nothing records a check), tries to approve it (403: no
``task.approve``), and hands it to the supervisor by changing the task's reviewer (200: nothing on the version says
the lead looked). Then the lead puts the shot in Pending Review and approves it, with Compositing In Progress and
Animation waiting: 200, ``supervisor_approved`` true and every pipeline step Approved. A second shot approved by the
supervisor is reopened by the lead (200). Pytest test database only, rolled back; no ffmpeg.

It records the behaviour before CR-86 and CR-87 were applied, and its assertions fail after: the built behaviour is
captured by ``test_capture_version_check.py``. Run it only on a checkout before the change.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_lead_check.py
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
def test_capture_lead_check(django_user_model, settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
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
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Lead!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Lead!1", "vfx-supervisor"),
        "Lead": _user(U, "lead@example.test", "Lead-Pass-Lead!1", "lead-artist"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Lead!1", "artist"),
    }
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Lead!1", admin)
    body = {"code": "LCK", "name": "Lead check", "workflow_type": "standard", "supervisor": str(people["Supervisor"].id)}
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", body).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": role})
    sequence = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "LCK_SQ010", "name": "Opening"}).json()["id"]

    def shot(code):
        return call(a, f"setup_{code}", "POST", "/api/v1/shots/", {"project": pid, "code": code, "name": code, "sequence_id": sequence}).json()["id"]

    def task(code, title, on, reviewer, status="In Progress"):
        body = {"project": pid, "code": code, "title": title, "assignee": str(people["Artist"].id), "reviewer": str(people[reviewer].id), "status": status, "entity_type": "Shot", "entity_id": on}
        made = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        return made.json()["id"]

    first, second = shot("LCK_SH010"), shot("LCK_SH020")
    anim = task("LCK_SH010_ANIM", "Animation", first, "Lead")
    task("LCK_SH010_COMP", "Compositing", first, "Lead")
    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Lead!1")
    lead, _ = sign_in_plain("lead@example.test", "Lead-Pass-Lead!1")
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Lead!1")

    with django_capture_on_commit_callbacks(execute=True):
        sent = artist.post(f"/api/v1/tasks/{anim}/submit/", {"file": SimpleUploadedFile("anim.png", PNG)}, format="multipart")
    assert sent.status_code == 202, sent.content
    version = sent.json()["id"]

    # CR-86: the lead can look and send back, not approve, and a hand-over leaves no trace on the version.
    seen = call(lead, "lead_reads_version", "GET", f"/api/v1/versions/{version}/")
    refused = call(lead, "lead_approves_version_403", "POST", f"/api/v1/versions/{version}/decision/", {"decision": "approve"})
    handed = call(lead, "lead_hands_task_to_supervisor", "PATCH", f"/api/v1/tasks/{anim}/", {"reviewer": str(people["Supervisor"].id)})
    after = call(lead, "lead_reads_version_after_hand_over", "GET", f"/api/v1/versions/{version}/")
    call(sup, "supervisor_queue", "GET", "/api/v1/versions/?to_review=mine")
    assert seen.status_code == 200 and refused.status_code == 403 and handed.status_code == 200
    assert not any("lead" in key or "check" in key for key in after.json()), "nothing on the version names a check"

    # CR-87: the lead approves a shot whose tasks are open, and reopens a supervisor's sign-off.
    call(lead, "lead_shot_to_pending_review", "PATCH", f"/api/v1/shots/{first}/", {"status": "Pending Review"})
    approved = call(lead, "lead_approves_shot", "POST", f"/api/v1/shots/{first}/approve/")
    tasks = call(lead, "shot_tasks_after_lead_approval", "GET", f"/api/v1/tasks/?entity_id={first}&ordering=code")
    assert approved.status_code == 200, approved.content
    assert approved.json()["supervisor_approved"] is True
    assert sorted(t["status"] for t in tasks.json()["results"]) == ["In Progress", "Pending Review"]

    call(sup, "setup_shot2_pending", "PATCH", f"/api/v1/shots/{second}/", {"status": "Pending Review"})
    call(sup, "supervisor_approves_shot2", "POST", f"/api/v1/shots/{second}/approve/")
    reopened = call(lead, "lead_reopens_supervisors_shot", "POST", f"/api/v1/shots/{second}/reopen/", {"reason": "Lead wants another pass"})
    assert reopened.status_code == 200, reopened.content

    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    out = OUT / "production" / "_lead_check_cr86_87.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(kept), indent=2, sort_keys=True) + "\n")
