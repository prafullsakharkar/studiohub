"""
CR-82 (D-58, C-114): a project's work folder, and the folder each task's artist works in.

A project with a sequence, a shot, an asset and a task on each, plus a task on neither; storage roots PROJECTS (three OS
paths), LINUXONLY (a Linux path only) and RETIRED (inactive). The administrator is refused for a bad root or pattern,
sets the work folder, and the artist reads the project and the tasks' details (and the list, which leaves the folder
out); an artist cannot set it. Then a root with a Linux path only, and switching it off. Pytest test database only,
rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_work_folder.py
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
PATTERN = "{project}/{sequence}/{shot}/{department}"


@pytest.mark.django_db
def test_capture_work_folder(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.tests.mfa_helpers import enable_mfa

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Wrk!1")
    enable_mfa(admin)
    artist_user = _user(U, "artist@example.test", "Artist-Pass-Wrk!1", "artist")
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Wrk!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "WRK", "name": "Work Folders", "workflow_type": "standard"}).json()["id"]
    call(a, "setup_member", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(artist_user.id), "role": "Artist"})
    seq = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "WRK_SQ010", "name": "Opening"}).json()["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "sequence_id": seq, "code": "WRK_SH0010", "name": "Hero", "frame_in": 1001, "frame_out": 1096, "handle_frames": 8}).json()["id"]
    asset = call(a, "setup_asset", "POST", "/api/v1/assets/", {"project": pid, "code": "WRK_DRAGON", "name": "Dragon"}).json()["id"]

    def task(key: str, body: dict) -> str:
        made = call(a, key, "POST", "/api/v1/tasks/", {"project": pid, "assignee": str(artist_user.id), "status": "Not Started", **body})
        assert made.status_code == 201, made.content
        return made.json()["id"]

    on_shot = task("setup_task", {"code": "WRK_SH0010_COMP", "title": "Comp", "entity_type": "Shot", "entity_id": shot, "department": "Compositing"})
    on_asset = task("setup_asset_task", {"code": "WRK_DRAGON_LOOK", "title": "Look", "entity_type": "Asset", "entity_id": asset, "department": "Lookdev"})
    general = task("setup_general_task", {"code": "WRK_EDIT", "title": "Cut review", "department": "Editorial"})
    roots = "/api/v1/publishing/storage-roots/"
    call(a, "setup_root", "POST", roots, {"code": "PROJECTS", "name": "Projects", "linux_path": "/mnt/projects", "windows_path": "P:\\", "mac_path": "/Volumes/projects"})
    call(a, "setup_linux_root", "POST", roots, {"code": "LINUXONLY", "name": "Linux only", "linux_path": "/mnt/linux"})
    call(a, "setup_retired_root", "POST", roots, {"code": "RETIRED", "name": "Retired", "linux_path": "/mnt/old", "is_active": False})

    call(a, "admin_storage_roots", "GET", roots)
    call(a, "admin_project_detail", "GET", f"/api/v1/projects/{pid}/")

    project = f"/api/v1/projects/{pid}/"
    refused = {
        "folder_unknown_token_400": {"work_root": "PROJECTS", "work_folder": "{project}/{colour}"},
        "folder_version_token_400": {"work_root": "PROJECTS", "work_folder": "{project}/{shot}/v{version:03}"},
        "folder_dot_dot_400": {"work_root": "PROJECTS", "work_folder": "{project}/../{shot}"},
        "folder_no_root_400": {"work_folder": PATTERN},
        "root_unknown_400": {"work_root": "NOPE", "work_folder": PATTERN},
        "root_retired_400": {"work_root": "RETIRED", "work_folder": PATTERN},
    }
    for key, body in refused.items():
        assert call(a, key, "PATCH", project, body).status_code == 400, key
    set_ = call(a, "folder_set_200", "PATCH", project, {"work_root": "projects", "work_folder": f"/{PATTERN}/"})
    assert set_.status_code == 200, set_.content
    assert (set_.json()["work_root"], set_.json()["work_folder"]) == ("PROJECTS", PATTERN)

    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Wrk!1")
    assert call(artist, "artist_sets_folder_403", "PATCH", project, {"work_root": "LINUXONLY"}).status_code == 403
    seen = call(artist, "artist_project_detail", "GET", project).json()
    assert (seen["work_root"], seen["work_folder"]) == ("PROJECTS", PATTERN)
    detail = call(artist, "artist_task_detail", "GET", f"/api/v1/tasks/{on_shot}/").json()
    assert detail["work_path"] == {
        "linux": "/mnt/projects/WRK/WRK_SQ010/WRK_SH0010/Compositing",
        "windows": "P:\\WRK\\WRK_SQ010\\WRK_SH0010\\Compositing",
        "mac": "/Volumes/projects/WRK/WRK_SQ010/WRK_SH0010/Compositing",
    }
    # the pattern names a shot, which the asset's task and the general task have not
    assert call(artist, "artist_asset_task_detail", "GET", f"/api/v1/tasks/{on_asset}/").json()["work_path"] is None
    listed = call(artist, "artist_task_list", "GET", f"/api/v1/tasks/?project_id={pid}").json()["results"]
    assert listed and all("work_path" not in row for row in listed)

    call(a, "folder_by_department_200", "PATCH", project, {"work_root": "LINUXONLY", "work_folder": "{project}/{department}/{task}"})
    linux_only = call(artist, "artist_general_task_detail", "GET", f"/api/v1/tasks/{general}/").json()["work_path"]
    assert linux_only == {"linux": "/mnt/linux/WRK/Editorial/WRK_EDIT", "windows": "", "mac": ""}

    cleared = call(a, "folder_cleared_200", "PATCH", project, {"work_root": "", "work_folder": ""})
    assert (cleared.json()["work_root"], cleared.json()["work_folder"]) == ("", "")
    assert call(artist, "artist_task_detail_off", "GET", f"/api/v1/tasks/{on_shot}/").json()["work_path"] is None

    out = OUT / "production" / "_work_folder_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(FLOW), indent=2, sort_keys=True) + "\n")
