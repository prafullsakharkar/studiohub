"""
CR-84 (proposed): what an artist can learn today about the renders waiting in their task's review folder.

A project whose review folder (root STUDIO, a temporary directory) holds, under ``WRK_SQ010/WRK_SH0010/Compositing``,
an older movie and a newer EXR sequence of the artist's task. The artist reads the task, the project (the folder is
left out for them, Q-RP-86), the storage roots, and asks for a listing route that does not exist. Pytest test database
only, rolled back; nothing is read from the files.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_newest_render.py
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
FOLDER = "shows/wrk/renders"


@pytest.mark.django_db
def test_capture_newest_render(django_user_model, settings, tmp_path):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.production.models import Project

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())
    studio = tmp_path / "studio"
    shot_dir = studio / FOLDER / "WRK_SQ010" / "WRK_SH0010" / "Compositing"
    (shot_dir / "v001").mkdir(parents=True)
    (shot_dir / "v001" / "wrk_sh0010_comp_v001.mov").write_bytes(b"older movie")
    os.utime(shot_dir / "v001" / "wrk_sh0010_comp_v001.mov", (1_700_000_000, 1_700_000_000))
    (shot_dir / "v002").mkdir()
    for frame in range(1001, 1049):
        (shot_dir / "v002" / f"wrk_sh0010_comp_v002.{frame}.exr").write_bytes(b"frame")
    settings.PUBLISHING_STORAGE_MOUNTS = {"STUDIO": str(studio)}
    settings.REVIEW_MEDIA_ENABLED = True

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Ren!1")
    enable_mfa(admin)
    artist_user = _user(U, "artist@example.test", "Artist-Pass-Ren!1", "artist")
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Ren!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "WRK", "name": "Renders", "workflow_type": "standard"}).json()["id"]
    call(a, "setup_member", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(artist_user.id), "role": "Artist"})
    seq = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "WRK_SQ010", "name": "Opening"}).json()["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "sequence_id": seq, "code": "WRK_SH0010", "name": "Hero", "frame_in": 1001, "frame_out": 1048}).json()["id"]
    made = call(a, "setup_task", "POST", "/api/v1/tasks/", {"project": pid, "code": "WRK_SH0010_COMP", "title": "Comp", "entity_type": "Shot", "entity_id": shot, "assignee": str(artist_user.id), "status": "In Progress", "department": "Compositing"})
    assert made.status_code == 201, made.content
    task = made.json()["id"]
    folder = call(a, "setup_review_folder", "PATCH", f"/api/v1/projects/{pid}/", {"review_source_root": "STUDIO", "review_source_folder": FOLDER})
    assert folder.status_code == 200, folder.content
    assert Project.objects.get(pk=pid).review_source_folder == FOLDER

    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Ren!1")
    detail = call(artist, "artist_task_detail", "GET", f"/api/v1/tasks/{task}/")
    project = call(artist, "artist_project_detail", "GET", f"/api/v1/projects/{pid}/")
    call(artist, "artist_storage_roots", "GET", "/api/v1/publishing/storage-roots/")
    listing = call(artist, "artist_task_renders_404", "GET", f"/api/v1/tasks/{task}/renders/")

    assert detail.status_code == 200
    assert "review_source_folder" not in project.json(), "the review folder is left out for an artist (Q-RP-86)"
    assert listing.status_code == 404, "no route lists a folder"
    assert str(tmp_path) not in json.dumps(FLOW, default=str), "a server path reached the capture"

    out = OUT / "production" / "_newest_render_cr84.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(FLOW), indent=2, sort_keys=True) + "\n")
