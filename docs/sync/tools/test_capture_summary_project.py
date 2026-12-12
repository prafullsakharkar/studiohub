"""
CR-95 (D-71, C-127): the summary of one project, for My Work's Today card on the toolbar's project.

An artist on two projects has a task due today on each, and one version sent back on the first. They read the summary
of each project, of every project (no ``project``, as before), of a project they are not on (the empty summary,
Q-95-2 = A) and with a value that is not an id (400). Writes ``_summary_project_flow.json``. Pytest test database only,
rolled back; no ffmpeg.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_summary_project.py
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
def test_capture_summary_project(django_user_model, settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
    from datetime import date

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
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Sp!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Sp!1", "vfx-supervisor"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Sp!1", "artist"),
    }
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Sp!1", admin)
    today = date.today().isoformat()

    def project(code, name, members, assignee="Artist"):
        pid = call(a, f"setup_project_{code}", "POST", "/api/v1/projects/", {"code": code, "name": name, "workflow_type": "standard"}).json()["id"]
        for role in members:
            call(a, f"setup_member_{code}_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(people[role].id), "role": role})
        sequence = call(a, f"setup_sequence_{code}", "POST", "/api/v1/sequences/", {"project": pid, "code": f"{code}_SQ010", "name": "Opening"}).json()["id"]
        shot = call(a, f"setup_shot_{code}", "POST", "/api/v1/shots/", {"project": pid, "code": f"{code}_SH010", "name": "Landing", "sequence_id": sequence}).json()["id"]
        made = call(a, f"setup_task_{code}", "POST", "/api/v1/tasks/", {"project": pid, "code": f"{code}_SH010_ANIM", "title": "Animation", "assignee": str(people[assignee].id), "reviewer": str(people["Supervisor"].id), "status": "In Progress", "due_date": today, "entity_type": "Shot", "entity_id": shot})
        assert made.status_code == 201, made.content
        return pid, made.json()["id"]

    alpha, alpha_task = project("ALP", "Alpha", ["Supervisor", "Artist"])
    bravo, _bravo_task = project("BRV", "Bravo", ["Supervisor", "Artist"])
    hidden, _hidden_task = project("HID", "Hidden", ["Supervisor"], assignee="Supervisor")
    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Sp!1")
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Sp!1")

    with django_capture_on_commit_callbacks(execute=True):
        sent = artist.post(f"/api/v1/tasks/{alpha_task}/submit/", {"file": SimpleUploadedFile("landing.png", PNG)}, format="multipart")
    assert sent.status_code == 202, sent.content
    with django_capture_on_commit_callbacks(execute=True):
        decided = call(sup, "setup_retake", "POST", f"/api/v1/versions/{sent.json()['id']}/decision/", {"decision": "retake", "note": "More weight"})
    assert decided.status_code == 200, decided.content

    summary = "/api/v1/notifications/summary/"
    on_alpha = call(artist, "artist_summary_alpha", "GET", f"{summary}?project={alpha}")
    on_bravo = call(artist, "artist_summary_bravo", "GET", f"{summary}?project={bravo}")
    every = call(artist, "artist_summary_every_project", "GET", summary)
    not_theirs = call(artist, "artist_summary_not_their_project", "GET", f"{summary}?project={hidden}")
    bad = call(artist, "artist_summary_bad_project_400", "GET", f"{summary}?project=ALP")

    assert [t["code"] for t in on_alpha.json()["due"]] == ["ALP_SH010_ANIM"]
    assert [r["project_code"] for r in on_alpha.json()["came_back"]] == ["ALP"]
    assert ([t["code"] for t in on_bravo.json()["due"]], on_bravo.json()["came_back"]) == (["BRV_SH010_ANIM"], [])
    assert sorted(t["code"] for t in every.json()["due"]) == ["ALP_SH010_ANIM", "BRV_SH010_ANIM"]
    assert (not_theirs.status_code, not_theirs.json()["due"], not_theirs.json()["came_back"]) == (200, [], [])
    assert bad.status_code == 400

    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    out = OUT / "notifications" / "_summary_project_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(kept), indent=2, sort_keys=True) + "\n")
