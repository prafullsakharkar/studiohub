"""
CR-86 and CR-87 as built: a lead passes checked work on, and a shot waits for its tasks and its supervisor.

The same project as ``test_capture_lead_check.py`` (which records the behaviour before the change). The artist submits
Animation. The lead reads the version (unchecked), cannot approve it (403), cannot pass it to someone who may not
approve it (400 ``no_approver``), then passes it on with a note on a frame: the version records the check and the
task goes to the project's supervisor, whose queue (``checked=true``) and inbox (``version_checked``) show it. A second
check is 409. The lead cannot approve the shot (403). The supervisor's approval of the shot is 409 ``tasks_open``
while Compositing is In Progress, and 200 once both tasks are approved; the lead cannot reopen it (403). The
supervisor's sign-in permissions show no ``shot.approve`` for the lead. Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_version_check.py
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
def test_capture_version_check(django_user_model, settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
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

    first = shot("LCK_SH010")
    anim = task("LCK_SH010_ANIM", "Animation", first, "Lead")
    comp = task("LCK_SH010_COMP", "Compositing", first, "Lead")
    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Lead!1")
    lead, _ = sign_in_plain("lead@example.test", "Lead-Pass-Lead!1")
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Lead!1")

    with django_capture_on_commit_callbacks(execute=True):
        sent = artist.post(f"/api/v1/tasks/{anim}/submit/", {"file": SimpleUploadedFile("anim.png", PNG)}, format="multipart")
    assert sent.status_code == 202, sent.content
    version = sent.json()["id"]

    # CR-86
    seen = call(lead, "lead_reads_version", "GET", f"/api/v1/versions/{version}/")
    assert (seen.json()["checked_by_id"], seen.json()["checked_at"]) == (None, None)
    refused = call(lead, "lead_approves_version_403", "POST", f"/api/v1/versions/{version}/decision/", {"decision": "approve"})
    assert refused.status_code == 403
    wrong = call(lead, "lead_checks_to_a_lead_400", "POST", f"/api/v1/versions/{version}/check/", {"reviewer_id": str(people["Lead"].id)})
    assert wrong.status_code == 400 and wrong.json()["error"]["code"] == "no_approver", wrong.content
    with django_capture_on_commit_callbacks(execute=True):
        checked = call(lead, "lead_checks_version", "POST", f"/api/v1/versions/{version}/check/", {"note": "Arcs are good, check the hands", "frame_number": 1012})
    assert checked.status_code == 200, checked.content
    assert checked.json()["checked_by_id"] == str(people["Lead"].id)
    again = call(lead, "lead_checks_again_409", "POST", f"/api/v1/versions/{version}/check/", {})
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_checked"
    reviewer = call(lead, "task_after_check", "GET", f"/api/v1/tasks/{anim}/").json()["reviewer_id"]
    assert str(reviewer) == str(people["Supervisor"].id), reviewer
    queue = call(sup, "supervisor_queue_checked", "GET", "/api/v1/versions/?to_review=mine&checked=true")
    assert [row["id"] for row in queue.json()["results"]] == [version]
    call(sup, "supervisor_queue_unchecked", "GET", "/api/v1/versions/?to_review=mine&checked=false")
    inbox = call(sup, "supervisor_inbox", "GET", "/api/v1/notifications/")
    assert [n["kind"] for n in inbox.json()["results"]] == ["version_checked"], inbox.content
    call(sup, "supervisor_preferences", "GET", "/api/v1/notifications/preferences/")
    for who, api in (("lead", lead), ("supervisor", sup)):
        call(api, f"me_{who}", "GET", "/api/v1/auth/me/")
    call(sup, "supervisor_notes", "GET", f"/api/organizations/projects/{pid}/notes/?task={anim}")

    # CR-87
    call(lead, "lead_shot_to_pending_review", "PATCH", f"/api/v1/shots/{first}/", {"status": "Pending Review"})
    lead_approves = call(lead, "lead_approves_shot_403", "POST", f"/api/v1/shots/{first}/approve/")
    assert lead_approves.status_code == 403, lead_approves.content
    held = call(sup, "supervisor_approves_shot_tasks_open_409", "POST", f"/api/v1/shots/{first}/approve/")
    assert held.status_code == 409 and held.json()["error"]["code"] == "tasks_open", held.content
    decided = call(sup, "supervisor_approves_version", "POST", f"/api/v1/versions/{version}/decision/", {"decision": "approve"})
    assert decided.status_code == 200, decided.content
    assert decided.json()["version"]["checked_by_id"] == str(people["Lead"].id)
    call(sup, "setup_comp_waiting", "PATCH", f"/api/v1/tasks/{comp}/", {"status": "Pending Review"})
    comp_ok = call(sup, "setup_comp_approved", "PATCH", f"/api/v1/tasks/{comp}/", {"status": "Approved"})
    assert comp_ok.status_code == 200, comp_ok.content
    approved = call(sup, "supervisor_approves_shot", "POST", f"/api/v1/shots/{first}/approve/")
    assert approved.status_code == 200 and approved.json()["supervisor_approved"] is True, approved.content
    reopen = call(lead, "lead_reopens_shot_403", "POST", f"/api/v1/shots/{first}/reopen/", {"reason": "Another pass"})
    assert reopen.status_code == 403, reopen.content
    lead_me = call(lead, "lead_me", "GET", "/api/v1/identity/users/me/")
    assert "shot.approve" not in json.dumps(lead_me.json())

    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    out = OUT / "production" / "_version_check_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(kept), indent=2, sort_keys=True) + "\n")
