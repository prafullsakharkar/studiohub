"""
Submitting from an image sequence or studio storage, sample capture (CR-77): an artist submits a sequence
(the version, the task's move and the opened upload row in one request), sends its frames and completes
it; then submits a render from the project's review folder. One source per request. Pytest test
database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_submit_sources.py
"""

from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_capture_identity_admin import FLOW, call, redact, sign_in_plain, sign_in_with_mfa, trim  # noqa: E402
from test_capture_production_work import _user  # noqa: E402

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])
EXR = b"\x76\x2f\x31\x01\x02\x00\x00\x00" + b"\x00" * 72
FOLDER = "shows/sub/renders"


@pytest.mark.django_db
def test_capture_submit_sources(django_user_model, settings, tmp_path, monkeypatch):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.production.models import Project
    from apps.production.services import review_media as service_module

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.REVIEW_MEDIA_ENABLED = True
    (tmp_path / "studio" / FOLDER).mkdir(parents=True)
    settings.PUBLISHING_STORAGE_MOUNTS = {"STUDIO": str(tmp_path / "studio")}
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
    Project.objects.filter(pk=pid).update(review_source_root="STUDIO", review_source_folder=FOLDER)
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": role})
    call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "SUB_SQ010", "name": "Opening"})
    sequence = call(a, "setup_sequences", "GET", f"/api/v1/sequences/?project={pid}").json()["results"][0]["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "code": "SUB_SH010", "name": "Landing", "sequence_id": sequence}).json()["id"]

    def task(code):
        body = {"project": pid, "code": code, "title": code, "assignee": str(people["Artist"].id), "reviewer": str(people["Supervisor"].id), "status": "In Progress", "entity_type": "Shot", "entity_id": shot}
        return call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body).json()["id"]

    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Sub!1")

    def submit(key, tid, **body):
        """Multipart, as the frontend sends it."""
        resp = artist.post(f"/api/v1/tasks/{tid}/submit/", body, format="multipart")
        FLOW[key] = {"request": {"method": "POST", "path": f"/api/v1/tasks/{tid}/submit/", "body": body}, "status": resp.status_code, "body": redact(trim(resp.json()))}
        return resp.json()

    # 1. a sequence: one request makes the version, moves the task and opens the upload; the frames follow
    comp = task("SUB_SH010_COMP")
    frames = {"name": "sub_sh010_comp_v001", "extension": "exr", "first_frame": "1001", "last_frame": "1003"}
    submit("submit_no_source_400", comp, notes="Comp v1")
    submit("submit_two_sources_400", comp, path="sh010/comp.mov", **frames)
    submit("submit_sequence_bad_extension_400", comp, **{**frames, "extension": "txt"})
    submit("submit_sequence_missing_fields_400", comp, name="sub_sh010_comp_v001")
    made = submit("submit_sequence_202", comp, notes="Comp v1", **frames)
    job = made["review_media_job"]
    call(artist, "newest_while_uploading", "GET", f"/api/v1/versions/?task_id={comp}&ordering=-created_at&page_size=1")

    def send(key, row, numbers):
        files = [SimpleUploadedFile(f"sub_sh010_comp_v001.{n}.exr", EXR) for n in numbers]
        resp = artist.post(f"/api/v1/review-media/{row}/frames/", {"frames": files}, format="multipart")
        FLOW[key] = {"request": {"method": "POST", "path": f"/api/v1/review-media/{row}/frames/", "body": {"frames": [f.name for f in files]}}, "status": resp.status_code, "body": redact(trim(resp.json()))}

    send("frames_part", job["id"], (1001,))
    send("frames_again_400", job["id"], (1001,))
    # the browser stopped: the next submit cancels the half-sent upload and opens the sequence again on the same version
    call(artist, "cancel_upload", "DELETE", f"/api/v1/review-media/{job['id']}/")
    row = call(artist, "open_sequence_on_version", "POST", f"/api/v1/versions/{made['id']}/review-media/sequence/", {k: int(v) if k.endswith("frame") else v for k, v in frames.items()}).json()["id"]
    send("frames", row, (1001, 1002, 1003))
    call(artist, "complete", "POST", f"/api/v1/review-media/{row}/complete/")
    call(artist, "task_after_sequence", "GET", f"/api/v1/tasks/{comp}/")

    # 2. a render in the project's review folder
    light = task("SUB_SH010_LIGHT")
    submit("submit_path_outside_folder_400", light, path="../other/sh010.mov")
    submit("submit_pattern_without_range_400", light, path="sh010/light/sh010_light_v001.%04d.exr")
    submit("submit_storage_202", light, path="sh010/light/sh010_light_v001.%04d.exr", first_frame="1001", last_frame="1048", notes="Light v1")
    call(artist, "task_after_storage", "GET", f"/api/v1/tasks/{light}/")

    got = {k: v["status"] for k, v in FLOW.items()}
    print(got)
    (OUT / "production").mkdir(parents=True, exist_ok=True)
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    (OUT / "production" / "_submit_sources_flow.json").write_text(json.dumps(redact(kept), indent=1, sort_keys=True))
    wrong = {k: s for k, s in got.items() if k.endswith(("_400", "_403")) and s != int(k[-3:])}
    assert not wrong, wrong
    assert all(s < 300 for k, s in got.items() if not k.endswith(("_400", "_403"))), got
