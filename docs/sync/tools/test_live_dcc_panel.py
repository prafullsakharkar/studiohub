"""
C7: the DCC panel's own client (``dcc/studiohub_panel``) against a real StudioHub over HTTP.

pytest-django's ``live_server`` serves the backend on the pytest test database; the panel's urllib client signs in
with an artist's scoped personal access token and does what the panel does: who am I, My Work, the task's work folder,
Start, the newest renders, and Submit for review with the newest (an image sequence, with its frames). A token without
``version.create`` is refused the renders with a sentence that names the token. No review copy is made (the job is
recorded, not run).

``live_server`` needs a transactional database: the pytest test database is emptied afterwards (never the development
database; the guard below refuses any other).

    cd backend
    uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q ../docs/sync/tools/test_live_dcc_panel.py
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import pytest

# the helpers read it when imported; this tool writes no sample
os.environ.setdefault("SYNC_SAMPLES_OUT", str(Path(__file__).resolve().parents[1] / "samples"))
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "dcc"))
from test_capture_identity_admin import sign_in_plain, sign_in_with_mfa  # noqa: E402
from test_capture_production_work import _user  # noqa: E402

FOLDER = "shows/dcc/renders"
SCOPES = ["task.update", "task.view", "version.create"]


@pytest.mark.django_db(transaction=True)
def test_live_dcc_panel(live_server, django_user_model, settings, tmp_path, monkeypatch):
    from django.core.management import call_command
    from django.db import connection
    from studiohub_panel import work
    from studiohub_panel.api import ApiError, Client

    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.production.models import Task, Version
    from apps.production.services import review_media

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())
    queued: list = []
    monkeypatch.setattr(review_media, "enqueue", queued.append)
    shot_dir = tmp_path / "studio" / FOLDER / "DCC_SQ010" / "DCC_SH0010" / "Compositing"
    (shot_dir / "v001").mkdir(parents=True)
    (shot_dir / "v001" / "dcc_sh0010_comp_v001.mov").write_bytes(b"movie")
    os.utime(shot_dir / "v001" / "dcc_sh0010_comp_v001.mov", (1_700_000_000, 1_700_000_000))
    (shot_dir / "v002").mkdir()
    for frame in range(1001, 1005):
        (shot_dir / "v002" / f"dcc_sh0010_comp_v002.{frame}.exr").write_bytes(b"frame")
    settings.PUBLISHING_STORAGE_MOUNTS = {"STUDIO": str(tmp_path / "studio")}
    settings.REVIEW_MEDIA_ENABLED = True

    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Live!1")
    enable_mfa(admin)
    artist = _user(U, "artist@example.test", "Artist-Pass-Live!1", "artist")
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Live!1", admin)
    pid = a.post("/api/v1/projects/", {"code": "DCC", "name": "Panel", "workflow_type": "standard"}, format="json").json()["id"]
    a.post(f"/api/organizations/projects/{pid}/members/", {"user_id": str(artist.id), "role": "Artist"}, format="json")
    seq = a.post("/api/v1/sequences/", {"project": pid, "code": "DCC_SQ010", "name": "Opening"}, format="json").json()["id"]
    shot = a.post("/api/v1/shots/", {"project": pid, "sequence_id": seq, "code": "DCC_SH0010", "name": "Hero", "frame_in": 1001, "frame_out": 1004}, format="json").json()["id"]
    body = {"project": pid, "code": "DCC_SH0010_COMP", "title": "Comp", "entity_type": "Shot", "entity_id": shot, "assignee": str(artist.id), "status": "Not Started", "department": "Compositing"}
    task_id = a.post("/api/v1/tasks/", body, format="json").json()["id"]
    a.post("/api/v1/publishing/storage-roots/", {"code": "PROJECTS", "name": "Projects", "linux_path": "/mnt/projects", "windows_path": "P:\\", "mac_path": "/Volumes/projects"}, format="json")
    folders = {"work_root": "PROJECTS", "work_folder": "{project}/{sequence}/{shot}/{department}", "review_source_root": "STUDIO", "review_source_folder": FOLDER, "render_folder": "{sequence}/{shot}/{department}"}
    assert a.patch(f"/api/v1/projects/{pid}/", folders, format="json").status_code == 200

    session, _ = sign_in_plain("artist@example.test", "Artist-Pass-Live!1")
    secret = session.post("/api/v1/identity/personal-access-tokens/", {"name": "DCC panel", "scopes": SCOPES}, format="json").json()["secret"]
    narrow = session.post("/api/v1/identity/personal-access-tokens/", {"name": "Lists only", "scopes": ["task.view"]}, format="json").json()["secret"]

    client = Client(live_server.url + "/", secret)
    me = work.me(client)
    assert me["id"] == str(artist.id)
    sections = work.my_work(client, me["id"])
    assert [(s["title"], [t["code"] for t in s["tasks"]]) for s in sections] == [("Fix first", []), ("Working on", []), ("Up next", ["DCC_SH0010_COMP"]), ("Waiting for review", [])]
    detail = work.task(client, task_id)
    assert work.work_folder(detail, "linux") == "/mnt/projects/DCC/DCC_SQ010/DCC_SH0010/Compositing"
    assert work.work_folder(detail, "win32") == "P:\\DCC\\DCC_SQ010\\DCC_SH0010\\Compositing"
    assert work.start(client, task_id)["status"] == "In Progress"
    assert [t["code"] for t in work.my_work(client, me["id"])[1]["tasks"]] == ["DCC_SH0010_COMP"]

    found = work.renders(client, task_id)
    assert [work.render_label(r) for r in found["renders"]] == ["dcc_sh0010_comp_v002.%04d.exr (1001-1004, 4 frames)", "dcc_sh0010_comp_v001.mov"]
    version = work.submit(client, task_id, found["renders"][0], "From the panel")
    assert version["code"] == "DCC_SH0010_V001"
    made = Version.objects.get(pk=version["id"])
    assert (version["notes"], made.status) == ("From the panel", "Pending Review")
    assert Task.objects.get(pk=task_id).status == "Pending Review"
    assert len(queued) == 1, "one review copy job, recorded instead of run"
    assert [t["code"] for t in work.my_work(client, me["id"])[3]["tasks"]] == ["DCC_SH0010_COMP"]

    with pytest.raises(ApiError) as refused:
        work.renders(Client(live_server.url, narrow), task_id)
    assert refused.value.status == 403
    assert "Token for the DCC panel" in work.error_text(refused.value)

    with pytest.raises(ApiError) as revoked:
        work.me(Client(live_server.url, "not-a-token"))
    assert revoked.value.status == 401 and "Make a new one" in revoked.value.message
