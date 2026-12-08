"""
Submit for review and My Work sample capture: what a seeded artist may do from a task, with no backend change.

The artist makes a version of their own that starts in Pending Review, uploads a still to it and moves the task; the
reviewer finds it in ``versions/?to_review=mine``. The supervisor then comments on it in a review, writes a note about
the task and sends the version and the task to Retake, and the artist reads all of it. A sequence's task and a project
task take a version too. Pytest test database only, rolled back; no ffmpeg (the copy stays queued).

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_submit_review.py
"""

from __future__ import annotations

import base64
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
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


@pytest.mark.django_db
def test_capture_submit_review(django_user_model, settings, tmp_path, monkeypatch):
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
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Sub!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Sub!1", "vfx-supervisor"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Sub!1", "artist"),
    }
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Sub!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "SUB", "name": "Submit", "workflow_type": "standard"}).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": role})
    call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "SUB_SQ010", "name": "Opening"})
    sequence = call(a, "setup_sequences", "GET", f"/api/v1/sequences/?project={pid}").json()["results"][0]["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "code": "SUB_SH010", "name": "Landing", "sequence_id": sequence}).json()["id"]
    me, reviewer = str(people["Artist"].id), str(people["Supervisor"].id)

    def task(code, **extra):
        body = {"project": pid, "code": code, "title": "Animation", "assignee": me, "reviewer": reviewer, "status": "In Progress", **extra}
        made = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        return made.json()["id"]

    on_shot = task("SUB_SH010_ANIM", entity_type="Shot", entity_id=shot, due_date="2026-12-18")
    on_sequence = task("SUB_SQ010_LAY", entity_type="Sequence", entity_id=sequence)
    general = task("SUB_LOOK", entity_type="General")

    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Sub!1")
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Sub!1")
    call(artist, "me_artist", "GET", "/api/v1/auth/me/")
    call(sup, "me_supervisor", "GET", "/api/v1/auth/me/")
    mine = f"/api/v1/tasks/?assignee_id={me}&ordering=due_date&status="
    call(artist, "mine_in_progress", "GET", f"{mine}In Progress")

    def submit(key, task_id, **extra):
        return call(artist, key, "POST", "/api/v1/versions/", {"project": pid, "task": task_id, "artist": me, "status": "Pending Review", "notes": "Softer landing", **extra})

    version = submit("submit_version", on_shot).json()["id"]
    submit("submit_version_sequence_task", on_sequence)
    submit("submit_version_general_task", general)
    newest = f"/api/v1/versions/?task_id={on_shot}&ordering=-created_at&page_size=1"
    call(artist, "newest_without_movie", "GET", newest)

    def upload(key, name, content):
        resp = artist.post(f"/api/v1/versions/{version}/review-media/", {"file": SimpleUploadedFile(name, content)}, format="multipart")
        FLOW[key] = {"status": resp.status_code, "body": redact(resp.json())}

    upload("upload_refused_400", "landing.txt", b"not a picture")
    upload("upload_202", "landing.png", PNG)
    call(artist, "task_to_review", "PATCH", f"/api/v1/tasks/{on_shot}/", {"status": "Pending Review"})
    call(artist, "mine_waiting", "GET", f"{mine}Pending Review")
    call(artist, "newest_with_job", "GET", newest)
    call(sup, "reviewer_queue", "GET", "/api/v1/versions/?to_review=mine")

    review = call(sup, "setup_review", "POST", "/api/v1/reviews/", {"project": pid, "title": "Dailies", "code": "SUB_DAILIES"}).json()["id"]
    call(sup, "setup_review_version", "POST", f"/api/v1/reviews/{review}/versions/", {"version_id": version})
    call(sup, "setup_review_comment", "POST", f"/api/v1/reviews/{review}/comments/", {"text": "The left foot slides", "frame_number": 1042, "version_id": version})
    call(sup, "setup_note", "POST", f"/api/organizations/projects/{pid}/notes/", {"subject": "Landing", "body": "More weight on impact", "task_id": on_shot})
    call(sup, "version_to_retake", "PATCH", f"/api/v1/versions/{version}/", {"status": "Retake"})
    call(artist, "newest_retake", "GET", newest)
    call(sup, "task_to_retake", "PATCH", f"/api/v1/tasks/{on_shot}/", {"status": "Retake"})
    call(artist, "mine_retake", "GET", f"{mine}Retake")
    call(artist, "reviews_of_version", "GET", f"/api/v1/reviews/?version_id={version}")
    call(artist, "notes_of_task", "GET", f"/api/organizations/projects/{pid}/notes/?task_id={on_shot}&status=Open")
    call(artist, "notes_of_version", "GET", f"/api/organizations/projects/{pid}/notes/?entity_type=Version&entity_id={version}&status=Open")
    call(artist, "task_history", "GET", f"/api/v1/tasks/{on_shot}/status-history/")
    call(artist, "version_update_by_artist_403", "PATCH", f"/api/v1/versions/{version}/", {"notes": "x"})

    got = {k: v["status"] for k, v in FLOW.items()}
    print(got)
    (OUT / "production").mkdir(parents=True, exist_ok=True)
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    (OUT / "production" / "_submit_review_flow.json").write_text(json.dumps(redact(kept), indent=1, sort_keys=True))
    assert all(s < 300 for k, s in got.items() if not k.endswith(("_400", "_403"))), got
