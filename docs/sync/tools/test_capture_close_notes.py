"""
Approving a task closes its open notes, sample capture (CR-79): an artist submits, the supervisor sends
it back with a note, a lead adds a thread on the task (which the artist marks addressed) and one on the
version only, the artist submits again and the supervisor approves. The task's threads are then Closed,
the version's thread stays Open, and reopening the task leaves them closed. Pytest test database only,
rolled back; no ffmpeg (the copies stay queued).

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_close_notes.py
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
def test_capture_close_notes(django_user_model, settings, tmp_path, monkeypatch):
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
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Cls!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(
            U, "supervisor@example.test", "Supervisor-Pass-Cls!1", "vfx-supervisor"
        ),
        "Lead": _user(U, "lead@example.test", "Lead-Pass-Cls!1", "lead-artist"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Cls!1", "artist"),
    }
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Cls!1", admin)
    pid = call(
        a,
        "setup_project",
        "POST",
        "/api/v1/projects/",
        {"code": "CLS", "name": "Close", "workflow_type": "standard"},
    ).json()["id"]
    for role, who in people.items():
        call(
            a,
            f"setup_member_{role}",
            "POST",
            f"/api/organizations/projects/{pid}/members/",
            {"user_id": str(who.id), "role": role},
        )
    call(
        a,
        "setup_sequence",
        "POST",
        "/api/v1/sequences/",
        {"project": pid, "code": "CLS_SQ010", "name": "Opening"},
    )
    sequence = call(a, "setup_sequences", "GET", f"/api/v1/sequences/?project={pid}").json()[
        "results"
    ][0]["id"]
    shot = call(
        a,
        "setup_shot",
        "POST",
        "/api/v1/shots/",
        {"project": pid, "code": "CLS_SH010", "name": "Landing", "sequence_id": sequence},
    ).json()["id"]
    task = call(
        a,
        "setup_task",
        "POST",
        "/api/v1/tasks/",
        {
            "project": pid,
            "code": "CLS_SH010_COMP",
            "title": "Comp",
            "assignee": str(people["Artist"].id),
            "reviewer": str(people["Supervisor"].id),
            "status": "In Progress",
            "entity_type": "Shot",
            "entity_id": shot,
        },
    ).json()["id"]
    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Cls!1")
    lead, _ = sign_in_plain("lead@example.test", "Lead-Pass-Cls!1")
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Cls!1")
    notes = f"/api/organizations/projects/{pid}/notes/"

    def submit(key, notes_text):
        resp = artist.post(
            f"/api/v1/tasks/{task}/submit/",
            {"file": SimpleUploadedFile("comp.png", PNG), "notes": notes_text},
            format="multipart",
        )
        FLOW[key] = {"status": resp.status_code, "body": redact(resp.json())}
        return resp.json().get("id")

    # 1. round one goes back with a note; the lead adds a thread on the task and one on the version
    first = submit("submit_202", "First pass")
    call(
        sup,
        "retake",
        "POST",
        f"/api/v1/versions/{first}/decision/",
        {"decision": "retake", "note": "Edges too hard", "frame_number": 1012},
    )
    on_task = call(
        lead,
        "lead_note_on_task",
        "POST",
        notes,
        {"subject": "Match the plate grain", "category": "General", "task_id": task},
    ).json()["id"]
    call(
        lead,
        "lead_note_on_version",
        "POST",
        notes,
        {
            "subject": "Grain reference for the sequence",
            "category": "General",
            "links": [{"entity_type": "Version", "entity_id": first}],
        },
    )
    call(artist, "artist_addresses", "POST", f"{notes}{on_task}/status/", {"status": "Addressed"})
    call(sup, "notes_before", "GET", f"{notes}?ordering=created_at")

    # 2. round two is approved: the task's threads are Closed, the version's stays Open
    second = submit("submit_again_202", "Softer edges, grain matched")
    call(sup, "approve", "POST", f"/api/v1/versions/{second}/decision/", {"decision": "approve"})
    call(sup, "notes_after", "GET", f"{notes}?ordering=created_at")
    call(artist, "open_notes_of_task", "GET", f"{notes}?task_id={task}&status=Open")

    # 3. reopening leaves them closed
    call(sup, "reopen", "POST", f"/api/v1/tasks/{task}/reopen/", {"reason": "Client asks for more"})
    call(sup, "notes_after_reopen", "GET", f"{notes}?task_id={task}&ordering=created_at")

    got = {k: v["status"] for k, v in FLOW.items()}
    print(got)
    (OUT / "production").mkdir(parents=True, exist_ok=True)
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    (OUT / "production" / "_close_notes_flow.json").write_text(
        json.dumps(redact(kept), indent=1, sort_keys=True)
    )
    wrong = {k: s for k, s in got.items() if k.endswith("_202") and s != 202}
    assert not wrong, wrong
    assert all(s < 300 for s in got.values()), got

    def statuses(key):
        return {n["subject"]: n["status"] for n in FLOW[key]["body"]["results"]}

    assert statuses("notes_before") == {
        "Retake: CLS_SH010_V001": "Open",
        "Match the plate grain": "Addressed",
        "Grain reference for the sequence": "Open",
    }, statuses("notes_before")
    assert statuses("notes_after") == {
        "Retake: CLS_SH010_V001": "Closed",
        "Match the plate grain": "Closed",
        "Grain reference for the sequence": "Open",
    }, statuses("notes_after")
    assert FLOW["open_notes_of_task"]["body"]["count"] == 0
    assert set(statuses("notes_after_reopen").values()) == {"Closed"}
