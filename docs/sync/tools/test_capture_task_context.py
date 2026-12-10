"""
A3 (the artist's "What you need" panel): what an artist reads about the shot of their task.

A shot with frame range and handles; an animator's animation approved by the supervisor, and a layout sent back; media
on the shot (a plate, a reference) and on another shot; a file attached to the shot; an asset task with nothing. The
compositor (a seeded artist) reads their task, the shot, the approved versions, the media and the files of the shot,
and the approved versions of the asset. Pytest test database only, rolled back; no ffmpeg (copies are not made).

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_task_context.py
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
def test_capture_task_context(django_user_model, settings, tmp_path, monkeypatch):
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
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Ctx!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Ctx!1", "vfx-supervisor"),
        "Animator": _user(U, "animator@example.test", "Animator-Pass-Ctx!1", "artist"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Ctx!1", "artist"),
    }
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Ctx!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "CTX", "name": "Context", "workflow_type": "standard"}).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": "Supervisor" if role == "Supervisor" else "Artist"})
    seq = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "CTX_SQ010", "name": "Opening"}).json()["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "sequence_id": seq, "code": "CTX_SH0010", "name": "Hero", "frame_in": 1001, "frame_out": 1096, "handle_frames": 8}).json()["id"]
    other_shot = call(a, "setup_shot_two", "POST", "/api/v1/shots/", {"project": pid, "sequence_id": seq, "code": "CTX_SH0020", "name": "Wide"}).json()["id"]
    asset = call(a, "setup_asset", "POST", "/api/v1/assets/", {"project": pid, "code": "CTX_DRAGON", "name": "Dragon", "category": "Character"}).json()["id"]

    def task(code, title, who, entity_type="Shot", entity_id=shot, department=""):
        body = {"project": pid, "code": code, "title": title, "assignee": str(people[who].id), "reviewer": str(people["Supervisor"].id), "status": "In Progress", "entity_type": entity_type, "entity_id": entity_id, "department": department}
        made = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        return made.json()["id"]

    anim = task("CTX_SH0010_ANIM", "Animation", "Animator", department="Animation")
    layout = task("CTX_SH0010_LAY", "Layout", "Animator", department="Layout")
    comp = task("CTX_SH0010_COMP", "Comp", "Artist", department="Compositing")
    lookdev = task("CTX_DRAGON_LOOK", "Look", "Artist", entity_type="Asset", entity_id=asset, department="Lookdev")

    animator, _ = sign_in_plain("animator@example.test", "Animator-Pass-Ctx!1")
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Ctx!1")
    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Ctx!1")

    def submit(task_id, name):
        resp = animator.post(f"/api/v1/tasks/{task_id}/submit/", {"file": SimpleUploadedFile(name, PNG), "notes": name}, format="multipart")
        assert resp.status_code == 202, resp.content
        return resp.json()["id"]

    call(sup, "setup_approve_anim", "POST", f"/api/v1/versions/{submit(anim, 'anim.png')}/decision/", {"decision": "approve"})
    call(sup, "setup_retake_layout", "POST", f"/api/v1/versions/{submit(layout, 'layout.png')}/decision/", {"decision": "retake", "note": "Lower camera"})

    # media create takes no name, title, code or file name: a medium is known by its links and category
    media = "/api/v1/media/"
    for key, body in (
        ("plate", {"entity_id": shot, "category": "Plate", "media_type": "image_sequence", "file_format": "exr", "resolution": "4096x2160", "source_url": "https://example.test/plates/ctx_sh0010.exr", "preview_url": "https://example.test/plates/ctx_sh0010.mp4", "thumbnail_url": "https://example.test/plates/ctx_sh0010.jpg"}),
        ("reference", {"entity_id": shot, "category": "Reference", "media_type": "image", "file_format": "jpg", "source_url": "https://example.test/ref/hero.jpg"}),
        ("other_shot_plate", {"entity_id": other_shot, "category": "Plate", "media_type": "image_sequence", "file_format": "exr"}),
    ):
        made = call(a, f"setup_media_{key}", "POST", media, {"project": pid, "entity_type": "Shot", **body})
        assert made.status_code == 201, made.content
    attachments = "/api/v1/core/attachments/"
    up = a.post(attachments, {"file": SimpleUploadedFile("lens_grid.pdf", b"%PDF-1.4\n% lens grid\n"), "name": "lens_grid.pdf", "entity_type": "Shot", "entity_id": shot}, format="multipart")
    assert up.status_code == 201, up.content

    call(artist, "me_artist", "GET", "/api/v1/auth/me/")
    call(artist, "task", "GET", f"/api/v1/tasks/{comp}/")
    call(artist, "asset_task", "GET", f"/api/v1/tasks/{lookdev}/")
    call(artist, "shot", "GET", f"/api/v1/shots/{shot}/")
    call(artist, "approved_on_shot", "GET", f"/api/v1/versions/?entity_type=Shot&entity_id={shot}&status=Approved&ordering=-created_at&page_size=100")
    call(artist, "approved_on_asset", "GET", f"/api/v1/versions/?entity_type=Asset&entity_id={asset}&status=Approved&ordering=-created_at&page_size=100")
    call(artist, "media_of_shot", "GET", f"{media}?entity_type=Shot&entity_id={shot}")
    call(artist, "media_of_asset", "GET", f"{media}?entity_type=Asset&entity_id={asset}")
    call(artist, "files_of_shot", "GET", f"{attachments}?entity_type=Shot&entity_id={shot}")

    got = {k: v["status"] for k, v in FLOW.items() if not k.startswith("setup_")}
    assert all(s == 200 for s in got.values()), got
    approved = FLOW["approved_on_shot"]["body"]["results"]
    assert [v["task_code"] for v in approved] == ["CTX_SH0010_ANIM"], approved
    # the media list is a bare array (``redact`` keeps it under ``items``), filtered by the server: not the other shot's plate
    assert sorted(m["category"] for m in FLOW["media_of_shot"]["body"]["items"]) == ["Plate", "Reference"]
    assert [f["name"] for f in FLOW["files_of_shot"]["body"]["results"]] == ["lens_grid.pdf"]
    assert FLOW["approved_on_asset"]["body"]["count"] == 0 and FLOW["media_of_asset"]["body"]["items"] == []

    out = OUT / "production" / "_task_context_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact({k: v for k, v in FLOW.items() if not k.startswith("setup_")}), indent=1, sort_keys=True) + "\n")
