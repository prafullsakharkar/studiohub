"""
CR-93 (D-69, C-125): the queues of My Reviews, captured for the frontend's tests.

Project REV has no supervisor and no default reviewer, as MUS on the development stack. Its people:
- Sam, the VFX supervisor;
- Lia, the Texturing lead (her membership names Texturing);
- Leo, a lead of the whole project;
- Ana, a texturing artist; Ben, a lighting artist.

Ana and Ben submit five versions:
- SH010 Texturing (reviewer Lia): it waits for Lia;
- SH020 Texturing (reviewer Lia): Lia checks it and passes it to Sam;
- SH030 Texturing: no reviewer;
- SH010 Lighting: no reviewer;
- SH020 Lighting (reviewer Sam): it waits for Sam.

Each queue is then read as each person would. Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_my_reviews.py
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
PENDING = "Pending%20Review"


@pytest.mark.django_db
def test_capture_my_reviews(django_user_model, settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.models import Profile
    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.production.services import review_media as service_module

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.REVIEW_MEDIA_ENABLED = True
    monkeypatch.setattr(service_module, "enqueue", lambda media_id: None)

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Rev!1")
    enable_mfa(admin)
    people = {
        "Sam": (_user(U, "sam@example.test", "Sam-Pass-Rev!1", "vfx-supervisor"), "Supervisor", ""),
        "Lia": (_user(U, "lia@example.test", "Lia-Pass-Rev!1", "lead-artist"), "Lead", "Texturing"),
        "Leo": (_user(U, "leo@example.test", "Leo-Pass-Rev!1", "lead-artist"), "Lead", ""),
        "Ana": (_user(U, "ana@example.test", "Ana-Pass-Rev!1", "artist"), "Artist", "Texturing"),
        "Ben": (_user(U, "ben@example.test", "Ben-Pass-Rev!1", "artist"), "Artist", "Lighting"),
    }
    for name, (who, _, _) in people.items():
        Profile.objects.update_or_create(user=who, defaults={"display_name": f"{name} Example"})
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Rev!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "REV", "name": "Reviews", "workflow_type": "standard"}).json()["id"]
    base = f"/api/organizations/projects/{pid}/members/"
    for name, (who, role, department) in people.items():
        added = call(a, f"setup_member_{name}", "POST", base, {"user_id": str(who.id), "role": role})
        assert added.status_code in (200, 201), added.content
        if department:
            patched = call(a, f"setup_department_{name}", "PATCH", f"{base}{added.json()['id']}/", {"department": department})
            assert patched.status_code == 200, patched.content
    sequence = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "REV_SQ010", "name": "Opening"}).json()["id"]
    shots = {
        code: call(a, f"setup_{code}", "POST", "/api/v1/shots/", {"project": pid, "code": code, "name": code, "sequence_id": sequence}).json()["id"]
        for code in ("REV_SH010", "REV_SH020", "REV_SH030")
    }

    def task(code, title, shot, department, assignee, reviewer=None):
        body = {"project": pid, "code": code, "title": title, "department": department, "status": "In Progress", "entity_type": "Shot", "entity_id": shots[shot], "assignee": str(people[assignee][0].id)}
        if reviewer:
            body["reviewer"] = str(people[reviewer][0].id)
        made = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        return made.json()["id"]

    tasks = {
        "REV_SH010_TEX": task("REV_SH010_TEX", "Texturing", "REV_SH010", "Texturing", "Ana", "Lia"),
        "REV_SH020_TEX": task("REV_SH020_TEX", "Texturing", "REV_SH020", "Texturing", "Ana", "Lia"),
        "REV_SH030_TEX": task("REV_SH030_TEX", "Texturing", "REV_SH030", "Texturing", "Ana"),
        "REV_SH010_LGT": task("REV_SH010_LGT", "Lighting", "REV_SH010", "Lighting", "Ben"),
        "REV_SH020_LGT": task("REV_SH020_LGT", "Lighting", "REV_SH020", "Lighting", "Ben", "Sam"),
    }
    signed = {name: sign_in_plain(f"{name.lower()}@example.test", f"{name}-Pass-Rev!1")[0] for name in people}
    versions = {}
    for code, task_id in tasks.items():
        artist = signed["Ana"] if code.endswith("_TEX") else signed["Ben"]
        with django_capture_on_commit_callbacks(execute=True):
            sent = artist.post(f"/api/v1/tasks/{task_id}/submit/", {"file": SimpleUploadedFile(f"{code.lower()}.png", PNG)}, format="multipart")
        assert sent.status_code == 202, sent.content
        versions[code] = sent.json()["id"]
    passed = call(signed["Lia"], "lia_passes_to_sam", "POST", f"/api/v1/versions/{versions['REV_SH020_TEX']}/check/", {"reviewer_id": str(people["Sam"][0].id), "note": "Ready for you"})
    assert passed.status_code == 200, passed.content

    queue = f"/api/v1/versions/?project={pid}&ordering=created_at&page_size=200"
    full = {}

    def read(key, who, url):
        response = call(signed[who], key, "GET", url)
        assert response.status_code == 200, response.content
        full[key] = response
        return sorted(row["task_code"] for row in response.json()["results"])

    for who in ("Sam", "Lia", "Leo"):
        full[f"{who.lower()}_me"] = call(signed[who], f"{who.lower()}_me", "GET", "/api/v1/auth/me/")
    # Assigned to me, Passed to me
    assert read("sam_assigned", "Sam", f"{queue}&to_review=mine&checked=false") == ["REV_SH020_LGT"]
    assert read("sam_passed", "Sam", f"{queue}&to_review=mine&checked=true") == ["REV_SH020_TEX"]
    assert read("lia_assigned", "Lia", f"{queue}&to_review=mine&checked=false") == ["REV_SH010_TEX"]
    assert read("lia_passed", "Lia", f"{queue}&to_review=mine&checked=true") == []
    # No reviewer: the supervisor sees every one; the Texturing lead only her department's
    assert read("sam_no_reviewer", "Sam", f"{queue}&to_review=none") == ["REV_SH010_LGT", "REV_SH030_TEX"]
    assert read("lia_no_reviewer", "Lia", f"{queue}&to_review=none") == ["REV_SH030_TEX"]
    # My department, everything waiting (Q-93-1 = B)
    assert read("lia_department", "Lia", f"{queue}&status={PENDING}&task_department=Texturing") == ["REV_SH010_TEX", "REV_SH020_TEX", "REV_SH030_TEX"]
    assert read("leo_department_texturing", "Leo", f"{queue}&status={PENDING}&task_department=texturing") == ["REV_SH010_TEX", "REV_SH020_TEX", "REV_SH030_TEX"]
    assert read("leo_department_lighting", "Leo", f"{queue}&status={PENDING}&task_department=Lighting") == ["REV_SH010_LGT", "REV_SH020_LGT"]
    # The whole-project lead's department choices: the members' departments and the waiting work's (Q-93-3 = A)
    waiting = read("leo_waiting", "Leo", f"{queue}&status={PENDING}")
    assert len(waiting) == 5
    assert sorted({row["task_department"] for row in full["leo_waiting"].json()["results"]}) == ["Lighting", "Texturing"]
    members = call(signed["Leo"], "leo_members", "GET", base)
    full["leo_members"] = members
    # the response fields
    rows = {row["task_code"]: row for row in full["sam_no_reviewer"].json()["results"]}
    assert rows["REV_SH030_TEX"]["task_department"] == "Texturing" and rows["REV_SH030_TEX"]["task_reviewer_id"] is None
    assert rows["REV_SH030_TEX"]["department"] == ""  # what Submit leaves on the version
    passed_row = full["sam_passed"].json()["results"][0]
    assert passed_row["task_reviewer_name"] == "Sam Example" and passed_row["checked_by_name"] == "Lia Example"
    # tab counts, one row each
    for key, who, params in (("sam_count_assigned", "Sam", "to_review=mine&checked=false"), ("sam_count_no_reviewer", "Sam", "to_review=none")):
        counted = call(signed[who], key, "GET", f"/api/v1/versions/?project={pid}&{params}&page_size=1")
        assert counted.json()["count"] >= 1
        full[key] = counted

    for key, resp in full.items():
        FLOW[key]["body"] = resp.json()
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    out = OUT / "production" / "_my_reviews_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(kept), indent=2, sort_keys=True) + "\n")
