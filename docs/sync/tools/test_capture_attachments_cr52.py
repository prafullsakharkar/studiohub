"""
CR-52 sample capture: files on a record (a shot).

An artist uploads a file to a shot; a lead lists it, may not rename or delete it; a supervisor (``file.delete``)
deletes it. A refused file type, an unknown shot and someone else's list are captured too. Pytest test database
only, rolled back; the uploads go to a temporary folder.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_attachments_cr52.py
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
URL = "/api/v1/core/attachments/"


@pytest.mark.django_db
def test_capture_attachments(django_user_model, settings, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from django.db import connection

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    settings.MEDIA_ROOT = tmp_path
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    from apps.identity.tests.mfa_helpers import enable_mfa

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-CR52!1")
    enable_mfa(admin)
    people = {
        "artist": _user(U, "artist@example.test", "Artist-Pass-CR52!1", "artist"),
        "lead": _user(U, "lead@example.test", "Lead-Pass-CR52!1", "lead-artist"),
        "supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-CR52!1", "vfx-supervisor"),
    }
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-CR52!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "ATT", "name": "Files", "workflow_type": "standard"}).json()["id"]
    for name, who in people.items():
        call(a, f"setup_member_{name}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": "Artist"})
    sequence = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "ATT_SQ010", "name": "Opening"}).json()["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "sequence_id": sequence, "code": "ATT_0010", "name": "Opening"}).json()["id"]

    signed = {}
    for name in people:
        api = sign_in_plain(f"{name}@example.test", f"{name.capitalize()}-Pass-CR52!1")
        signed[name] = api[0] if isinstance(api, tuple) else api

    def upload(api, key, filename, record):
        # ``call`` sends JSON: a file goes as multipart
        body = {"file": SimpleUploadedFile(filename, b"%PDF-1.4\n% lens grid\n"), "name": filename, "entity_type": "Shot", "entity_id": record}
        response = api.post(URL, body, format="multipart")
        FLOW[key] = {"method": "POST", "path": URL, "status": response.status_code, "body": redact(trim(response.json()))}
        return response

    upload(signed["artist"], "upload", "lens_grid.pdf", shot)
    upload(signed["artist"], "upload_refused_type", "tool.exe", shot)
    upload(signed["artist"], "upload_unknown_shot", "lens_grid.pdf", "00000000-0000-4000-8000-000000000000")
    of_shot = f"{URL}?entity_type=Shot&entity_id={shot}"
    file_id = call(signed["lead"], "list", "GET", of_shot).json()["results"][0]["id"]
    call(signed["lead"], "list_without_a_record", "GET", URL)
    call(signed["lead"], "rename_refused", "PATCH", f"{URL}{file_id}/", {"name": "x.pdf"})
    call(signed["lead"], "delete_refused", "DELETE", f"{URL}{file_id}/")
    call(signed["supervisor"], "delete", "DELETE", f"{URL}{file_id}/")
    call(signed["artist"], "list_after", "GET", of_shot)

    (OUT / "core").mkdir(parents=True, exist_ok=True)
    (OUT / "core" / "_attachments_cr52.json").write_text(json.dumps(redact(FLOW), indent=1, sort_keys=True))
    got = {k: v["status"] for k, v in FLOW.items() if not k.startswith("setup_")}
    assert got == {
        "upload": 201, "upload_refused_type": 400, "upload_unknown_shot": 400, "list": 200, "list_without_a_record": 200,
        "rename_refused": 403, "delete_refused": 403, "delete": 204, "list_after": 200,
    }, got
