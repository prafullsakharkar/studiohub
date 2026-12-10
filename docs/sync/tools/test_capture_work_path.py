"""
CR-82, before it was applied: what an artist could learn about where to work on their task. Kept as the change
request's evidence (``_work_path_cr82.json``); the capture after the change is ``test_capture_work_folder.py``.

A project with a sequence, a shot and an artist's task on it; a storage root with its three OS paths, and the project's
review folder set by an administrator. The artist reads the task (no folder in it), the project (the review folder is
left out for them, Q-RP-86), the storage roots and the publish path templates (where published files go, not a work
folder). Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_work_path.py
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


@pytest.mark.django_db
def test_capture_work_path(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.production.models import Project

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Wrk!1")
    enable_mfa(admin)
    artist_user = _user(U, "artist@example.test", "Artist-Pass-Wrk!1", "artist")
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Wrk!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "WRK", "name": "Work Paths", "workflow_type": "standard"}).json()["id"]
    call(a, "setup_member", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(artist_user.id), "role": "Artist"})
    seq = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "WRK_SQ010", "name": "Opening"}).json()["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "sequence_id": seq, "code": "WRK_SH0010", "name": "Hero", "frame_in": 1001, "frame_out": 1096, "handle_frames": 8}).json()["id"]
    made = call(a, "setup_task", "POST", "/api/v1/tasks/", {"project": pid, "code": "WRK_SH0010_COMP", "title": "Comp", "entity_type": "Shot", "entity_id": shot, "assignee": str(artist_user.id), "status": "Not Started", "department": "Compositing"})
    assert made.status_code == 201, made.content
    task = made.json()["id"]
    call(a, "setup_root", "POST", "/api/v1/publishing/storage-roots/", {"code": "PROJECTS", "name": "Projects", "linux_path": "/mnt/projects", "windows_path": "P:\\", "mac_path": "/Volumes/projects"})
    Project.objects.filter(pk=pid).update(review_source_root="STUDIO", review_source_folder="WRK/review")

    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Wrk!1")
    detail = call(artist, "artist_task_detail", "GET", f"/api/v1/tasks/{task}/")
    project = call(artist, "artist_project_detail", "GET", f"/api/v1/projects/{pid}/")
    call(a, "admin_project_detail", "GET", f"/api/v1/projects/{pid}/")
    call(artist, "artist_storage_roots", "GET", "/api/v1/publishing/storage-roots/")
    call(artist, "artist_path_templates", "GET", "/api/v1/publishing/path-templates/")

    assert detail.status_code == 200
    # before CR-82 the task named no folder; since, it carries ``work_path``, null while the project has no work folder
    assert [k for k in detail.json() if "path" in k or "folder" in k] in ([], ["work_path"])
    assert detail.json().get("work_path") is None
    assert "review_source_folder" not in project.json(), "the review folder is left out for an artist (Q-RP-86)"

    out = OUT / "production" / "_work_path_cr82.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(FLOW), indent=2, sort_keys=True) + "\n")
