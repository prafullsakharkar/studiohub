"""
CR-85 (proposed): what a person has to piece together each morning, with no daily summary.

The artist's version is sent back with a note, a second task of theirs is due today, and a second version waits for the
supervisor's review. Then what each has to ask for separately: the artist's unread inbox (the note and the move), their
open tasks due by today, the supervisor's versions waiting for review; the preferences (no summary to turn on, no
e-mail, Q-RP-7); and a summary route that does not exist. Handlers run after commit. Pytest test database only,
rolled back; no ffmpeg.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_daily_summary.py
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
def test_capture_daily_summary(django_user_model, settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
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
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Sum!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Sum!1", "vfx-supervisor"),
        "Lead": _user(U, "lead@example.test", "Lead-Pass-Sum!1", "lead-artist"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Sum!1", "artist"),
    }
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Sum!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "DAY", "name": "Daily summary", "workflow_type": "standard"}).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": role})
    sequence = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "DAY_SQ010", "name": "Opening"}).json()["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "code": "DAY_SH010", "name": "Landing", "sequence_id": sequence}).json()["id"]

    def task(code, title, assignee, **extra):
        body = {"project": pid, "code": code, "title": title, "assignee": str(people[assignee].id), "reviewer": str(people["Supervisor"].id), "status": "In Progress", "entity_type": "Shot", "entity_id": shot, **extra}
        made = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        return made.json()["id"]

    from datetime import date

    hero = task("DAY_SH010_ANIM", "Animation", "Artist")
    task("DAY_SH010_FX", "FX", "Artist", due_date=date.today().isoformat())
    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Sum!1")
    lead, _ = sign_in_plain("lead@example.test", "Lead-Pass-Sum!1")
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Sum!1")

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
    decide("setup_retake", first, decision="retake", note="More weight on impact")
    submit("setup_submit_again")

    call(artist, "artist_unread", "GET", "/api/v1/notifications/?unread=true&page_size=20")
    # My Work asks once per status and sorts by due date: the list has no due-date filter
    call(artist, "artist_in_progress_by_due", "GET", f"/api/v1/tasks/?assignee_id={people['Artist'].id}&status=In Progress&ordering=due_date")
    call(sup, "supervisor_to_review", "GET", "/api/v1/versions/?to_review=mine")
    prefs = call(artist, "artist_preferences", "GET", "/api/v1/notifications/preferences/")
    summary = call(artist, "artist_summary_404", "GET", "/api/v1/notifications/summary/")

    assert summary.status_code == 404, "no summary route"
    assert not any("summary" in k for k in prefs.json()["mutable_kinds"]), "no summary kind"

    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    out = OUT / "notifications" / "_daily_summary_cr85.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(kept), indent=2, sort_keys=True) + "\n")
