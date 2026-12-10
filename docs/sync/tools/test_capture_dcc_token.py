"""
C7 (the DCC panel): what an artist's personal access token can do today, before anything is built.

An artist creates a token on their own (no permission code) scoped to ``task.view``, ``task.update`` and
``version.create``, the codes My Work and Submit for review use, and the panel would then call the API with
``Authorization: Token <secret>``. With it the artist reads who they are (``identity/users/me/``; the browser's ``auth/me`` takes a session only), lists their tasks, opens one (its work folder),
starts it, lists its newest renders and submits the newest by path. Routes that check no permission code (the inbox)
refuse any scoped token, and a code outside the scopes is refused. A scope the artist does not hold cannot be asked for.

Pytest test database only, rolled back; the render is a few bytes and no job runs.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \\
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \\
      ../docs/sync/tools/test_capture_dcc_token.py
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
FOLDER = "shows/dcc/renders"
SCOPES = ["task.update", "task.view", "version.create"]


@pytest.mark.django_db
def test_capture_dcc_token(django_user_model, settings, tmp_path):
    from django.core.management import call_command
    from django.db import connection
    from rest_framework.test import APIClient

    from apps.identity.tests.mfa_helpers import enable_mfa

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())
    studio = tmp_path / "studio"
    shot_dir = studio / FOLDER / "DCC_SQ010" / "DCC_SH0010" / "Compositing"
    shot_dir.mkdir(parents=True)
    (shot_dir / "dcc_sh0010_comp_v001.mov").write_bytes(b"movie")
    settings.PUBLISHING_STORAGE_MOUNTS = {"STUDIO": str(studio)}
    settings.REVIEW_MEDIA_ENABLED = True

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Dcc!1")
    enable_mfa(admin)
    artist_user = _user(U, "artist@example.test", "Artist-Pass-Dcc!1", "artist")
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Dcc!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "DCC", "name": "Panel", "workflow_type": "standard"}).json()["id"]
    call(a, "setup_member", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(artist_user.id), "role": "Artist"})
    seq = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "DCC_SQ010", "name": "Opening"}).json()["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "sequence_id": seq, "code": "DCC_SH0010", "name": "Hero", "frame_in": 1001, "frame_out": 1048}).json()["id"]
    made = call(a, "setup_task", "POST", "/api/v1/tasks/", {"project": pid, "code": "DCC_SH0010_COMP", "title": "Comp", "entity_type": "Shot", "entity_id": shot, "assignee": str(artist_user.id), "status": "Not Started", "department": "Compositing"})
    assert made.status_code == 201, made.content
    task = made.json()["id"]
    call(a, "setup_root", "POST", "/api/v1/publishing/storage-roots/", {"code": "PROJECTS", "name": "Projects", "linux_path": "/mnt/projects", "windows_path": "P:\\", "mac_path": "/Volumes/projects"})
    folders = call(a, "setup_folders", "PATCH", f"/api/v1/projects/{pid}/", {"work_root": "PROJECTS", "work_folder": "{project}/{sequence}/{shot}/{department}", "review_source_root": "STUDIO", "review_source_folder": FOLDER, "render_folder": "{sequence}/{shot}/{department}"})
    assert folders.status_code == 200, folders.content

    session, me = sign_in_plain("artist@example.test", "Artist-Pass-Dcc!1")
    too_much = call(session, "artist_token_scope_not_held_400", "POST", "/api/v1/identity/personal-access-tokens/", {"name": "Nuke", "scopes": [*SCOPES, "task.approve"]})
    assert too_much.status_code == 400, too_much.content
    empty = call(session, "artist_token_no_scope_400", "POST", "/api/v1/identity/personal-access-tokens/", {"name": "Nuke", "scopes": []})
    assert empty.status_code == 400, empty.content
    created = call(session, "artist_creates_token", "POST", "/api/v1/identity/personal-access-tokens/", {"name": "Nuke panel", "scopes": SCOPES})
    assert created.status_code == 201, created.content
    secret = created.json()["secret"]

    pat = APIClient()
    pat.credentials(HTTP_AUTHORIZATION=f"Token {secret}")
    browser_me = call(pat, "token_auth_me_401", "GET", "/api/v1/auth/me/")
    who = call(pat, "token_users_me", "GET", "/api/v1/identity/users/me/")
    mine = call(pat, "token_my_tasks", "GET", f"/api/v1/tasks/?assignee_id={artist_user.id}&status=Not%20Started&ordering=due_date")
    detail = call(pat, "token_task_detail", "GET", f"/api/v1/tasks/{task}/")
    start = call(pat, "token_task_starts", "PATCH", f"/api/v1/tasks/{task}/", {"status": "In Progress"})
    renders = call(pat, "token_task_renders", "GET", f"/api/v1/tasks/{task}/renders/")
    newest = renders.json()["renders"][0]["path"] if renders.status_code == 200 and renders.json().get("renders") else ""
    resp = pat.post(f"/api/v1/tasks/{task}/submit/", {"path": newest, "notes": "From Nuke"}, format="multipart")
    FLOW["token_submits_path"] = {"request": {"method": "POST", "path": f"/api/v1/tasks/{task}/submit/", "body": {"path": newest, "notes": "From Nuke"}}, "status": resp.status_code, "body": redact(resp.json())}
    inbox = call(pat, "token_inbox_403", "GET", "/api/v1/notifications/unread-count/")
    versions = call(pat, "token_versions_out_of_scope_403", "GET", f"/api/v1/versions/?task={task}")
    timelog = call(pat, "token_time_log_out_of_scope_403", "POST", "/api/v1/timelogs/", {"task_id": task, "duration_hours": 1, "date": "2026-12-10"})

    statuses = {k: v["status"] for k, v in FLOW.items() if k.startswith("token_")}
    print(json.dumps(statuses, indent=1))
    assert browser_me.status_code == 401, "the browser's /auth/me takes the session only"
    assert who.status_code == 200 and str(artist_user.id) in json.dumps(who.json()), who.content
    assert mine.status_code == 200 and [t["code"] for t in mine.json()["results"]] == ["DCC_SH0010_COMP"], mine.content
    assert detail.status_code == 200 and detail.json()["work_path"]["linux"] == "/mnt/projects/DCC/DCC_SQ010/DCC_SH0010/Compositing", detail.content
    assert start.status_code == 200 and start.json()["status"] == "In Progress", start.content
    assert newest == "DCC_SQ010/DCC_SH0010/Compositing/dcc_sh0010_comp_v001.mov", renders.content
    assert resp.status_code == 202 and resp.json()["code"] == "DCC_SH0010_V001", resp.content
    assert inbox.status_code == 403 and "credential_scope_not_applicable" in json.dumps(inbox.json()), inbox.content
    assert versions.status_code == 403, versions.content
    assert timelog.status_code == 403, timelog.content
    assert str(tmp_path) not in json.dumps(FLOW, default=str), "a server path reached the capture"
    assert secret not in json.dumps(redact(FLOW), default=str), "the token's secret reached the capture"

    out = OUT / "identity" / "_dcc_token_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(FLOW), indent=2, sort_keys=True) + "\n")
