"""
Dailies sample capture (CR-72): an artist submits a split Animation task in one request, the supervisor decides.

Round 1 goes back to Retake with the other part, round 2 is approved. Also the refusals: a retake without a note, a lead
approving, a second decision, a file that is not a movie. Pytest test database only, rolled back; no ffmpeg (the copies
stay queued).

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_dailies.py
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
def test_capture_dailies(django_user_model, settings, tmp_path, monkeypatch):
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
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Day!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Day!1", "vfx-supervisor"),
        "Lead": _user(U, "lead@example.test", "Lead-Pass-Day!1", "lead-artist"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Day!1", "artist"),
    }
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Day!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "DAY", "name": "Dailies", "workflow_type": "standard"}).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": role})
    call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "DAY_SQ010", "name": "Opening"})
    sequence = call(a, "setup_sequences", "GET", f"/api/v1/sequences/?project={pid}").json()["results"][0]["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "code": "DAY_SH010", "name": "Landing", "sequence_id": sequence}).json()["id"]

    def task(code, title, assignee):
        body = {"project": pid, "code": code, "title": title, "assignee": str(people[assignee].id), "reviewer": str(people["Supervisor"].id), "status": "In Progress", "entity_type": "Shot", "entity_id": shot}
        return call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body).json()["id"]

    hero, dragon = task("DAY_SH010_ANIM", "Animation", "Artist"), task("DAY_SH010_ANIM_DRAGON", "Animation Dragon", "Lead")
    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Day!1")
    lead, _ = sign_in_plain("lead@example.test", "Lead-Pass-Day!1")
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Day!1")
    for who, api in (("artist", artist), ("lead", lead), ("supervisor", sup)):
        call(api, f"me_{who}", "GET", "/api/v1/auth/me/")

    def submit(key, name="landing.png", content=PNG, notes=""):
        resp = artist.post(f"/api/v1/tasks/{hero}/submit/", {"file": SimpleUploadedFile(name, content), "notes": notes}, format="multipart")
        FLOW[key] = {"status": resp.status_code, "body": redact(resp.json())}
        return resp.json().get("id")

    submit("submit_refused_400", "landing.txt", b"not a picture")
    first = submit("submit_202", notes="Softer landing")
    call(sup, "queue", "GET", "/api/v1/versions/?to_review=mine&ordering=created_at")
    call(sup, "tasks_of_shot", "GET", f"/api/v1/tasks/?shot_id={shot}&page_size=100")

    def decide(api, key, version, **body):
        return call(api, key, "POST", f"/api/v1/versions/{version}/decision/", body)

    decide(sup, "retake_without_note_400", first, decision="retake")
    decide(lead, "lead_approves_403", first, decision="approve")
    decide(sup, "retake", first, decision="retake", note="More weight on impact", frame_number=1042, parts=[dragon])
    decide(sup, "decided_already_409", first, decision="approve")
    call(artist, "task_history", "GET", f"/api/v1/tasks/{hero}/status-history/")
    second = submit("submit_again_202", notes="Heavier")
    call(sup, "versions_of_task", "GET", f"/api/v1/versions/?task_id={hero}&ordering=-created_at")
    call(sup, "notes_of_task", "GET", f"/api/organizations/projects/{pid}/notes/?task_id={hero}&status=Open")
    call(sup, "notes_of_version", "GET", f"/api/organizations/projects/{pid}/notes/?entity_type=Version&entity_id={first}&status=Open")
    playlist = call(sup, "setup_playlist", "POST", "/api/v1/playlists/", {"project": pid, "name": "Monday", "code": "DAY_MON"}).json()["id"]
    for version in (second, first):
        call(sup, f"setup_entry_{version}", "POST", f"/api/v1/playlists/{playlist}/add-entry/", {"version_id": version})
    call(sup, "playlist", "GET", f"/api/v1/playlists/{playlist}/")
    decide(sup, "approve", second, decision="approve")

    got = {k: v["status"] for k, v in FLOW.items()}
    print(got)
    (OUT / "production").mkdir(parents=True, exist_ok=True)
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    (OUT / "production" / "_dailies_flow.json").write_text(json.dumps(redact(kept), indent=1, sort_keys=True))
    wrong = {k: s for k, s in got.items() if k.endswith(("_400", "_403", "_409", "_202")) and s != int(k[-3:])}
    assert not wrong, wrong
    assert all(s < 300 for k, s in got.items() if not k.endswith(("_400", "_403", "_409"))), got
