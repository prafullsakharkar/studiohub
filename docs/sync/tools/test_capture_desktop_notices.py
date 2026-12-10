"""
B6a (frontend only): the inbox rows a desktop notice is made from, when an artist's work comes back.

The artist submits, the supervisor sends the version back with a note (a part of the split task, the lead's, goes back
with it), the artist submits again and the supervisor approves. Then the artist's and the lead's unread inboxes, newest
first: a version's move to Retake and to Approved (a Dailies decision tells the artist once, by the version's notice), a
task's own move to Retake (the lead's part). Handlers run after commit, as in a real request. Pytest test database only,
rolled back; no ffmpeg.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_desktop_notices.py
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
def test_capture_desktop_notices(django_user_model, settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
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
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Dsk!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Dsk!1", "vfx-supervisor"),
        "Lead": _user(U, "lead@example.test", "Lead-Pass-Dsk!1", "lead-artist"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Dsk!1", "artist"),
    }
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Dsk!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "DSK", "name": "Desktop notices", "workflow_type": "standard"}).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": role})
    sequence = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "DSK_SQ010", "name": "Opening"}).json()["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "code": "DSK_SH010", "name": "Landing", "sequence_id": sequence}).json()["id"]

    def task(code, title, assignee, **extra):
        body = {"project": pid, "code": code, "title": title, "assignee": str(people[assignee].id), "reviewer": str(people["Supervisor"].id), "status": "In Progress", "entity_type": "Shot", "entity_id": shot, **extra}
        made = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        return made.json()["id"]

    hero = task("DSK_SH010_ANIM", "Animation", "Artist")
    dragon = task("DSK_SH010_ANIM_DRAGON", "Animation Dragon", "Lead", split_from=hero)
    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Dsk!1")
    lead, _ = sign_in_plain("lead@example.test", "Lead-Pass-Dsk!1")
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Dsk!1")

    def submit(key):
        with django_capture_on_commit_callbacks(execute=True):
            resp = artist.post(f"/api/v1/tasks/{hero}/submit/", {"file": SimpleUploadedFile("landing.png", PNG)}, format="multipart")
        assert resp.status_code == 202, resp.content
        return resp.json()["id"]

    def decide(key, version, **body):
        with django_capture_on_commit_callbacks(execute=True):
            made = call(sup, key, "POST", f"/api/v1/versions/{version}/decision/", body)
        assert made.status_code == 200, made.content

    first = submit("setup_submit")
    decide("setup_retake", first, decision="retake", note="More weight on impact", parts=[dragon])
    second = submit("setup_submit_again")
    decide("setup_approve", second, decision="approve")

    call(artist, "artist_me", "GET", "/api/v1/auth/me/")
    call(lead, "lead_me", "GET", "/api/v1/auth/me/")
    mine = call(artist, "artist_unread", "GET", "/api/v1/notifications/?unread=true&page_size=20")
    theirs = call(lead, "lead_unread", "GET", "/api/v1/notifications/?unread=true&page_size=20")
    row = mine.json()["results"][0]
    call(artist, "artist_read_newest", "POST", f"/api/v1/notifications/{row['id']}/read/", {})

    moves = [(n["kind"], n["data"].get("to_status")) for n in mine.json()["results"]]
    assert moves[:2] == [("version_status", "Approved"), ("version_status", "Retake")], moves
    assert ("task_status", "Retake") not in moves, "a decision tells the artist once, by the version's notice"
    assert ("task_status", "Retake") in [(n["kind"], n["data"].get("to_status")) for n in theirs.json()["results"]]

    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    out = OUT / "notifications" / "_desktop_notices_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(kept), indent=2, sort_keys=True) + "\n")
