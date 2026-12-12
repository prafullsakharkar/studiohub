"""
CR-94 (D-70, C-126): review routing by department and by asset or shot, captured for the frontend's tests.

Project RTE. Its people:
- Sam, the VFX supervisor (``supervisor``); Mei, the CG supervisor (``cg_supervisor``);
- Cora, the coordinator; Tia, the Texturing lead (her membership names Texturing);
- Leo, a lead of the whole project; Ana, a texturing artist; Ben, a lighting artist.

The administrator names the three on the project and one rule, Texturing -> Tia. New tasks then get:
an asset's Texture and Look Dev tasks Tia (the department's rule), an asset's Rigging task Mei (the CG
supervisor), a shot's Lighting task Sam. Tia passes Ana's texture work on: it reaches Mei. Leo passes
Ben's shot work on: it reaches Sam. With the supervisor taken off, Ben submits a shot task nobody can
review: Cora and Mei are told (``review_unrouted``). Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_review_routing.py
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
def test_capture_review_routing(django_user_model, settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.models import Profile
    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.masterdata.models import MasterTaskType
    from apps.production.services import review_media as service_module

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.REVIEW_MEDIA_ENABLED = True
    monkeypatch.setattr(service_module, "enqueue", lambda media_id: None)

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Rte!1")
    enable_mfa(admin)
    people = {
        "Sam": (_user(U, "sam@example.test", "Sam-Pass-Rte!1", "vfx-supervisor"), "Supervisor", ""),
        "Mei": (_user(U, "mei@example.test", "Mei-Pass-Rte!1", "vfx-supervisor"), "Supervisor", ""),
        "Cora": (_user(U, "cora@example.test", "Cora-Pass-Rte!1", "production-admin"), "Coordinator", ""),
        "Tia": (_user(U, "tia@example.test", "Tia-Pass-Rte!1", "lead-artist"), "Lead", "Texturing"),
        "Leo": (_user(U, "leo@example.test", "Leo-Pass-Rte!1", "lead-artist"), "Lead", ""),
        "Ana": (_user(U, "ana@example.test", "Ana-Pass-Rte!1", "artist"), "Artist", "Texturing"),
        "Ben": (_user(U, "ben@example.test", "Ben-Pass-Rte!1", "artist"), "Artist", "Lighting"),
    }
    for name, (who, _, _) in people.items():
        Profile.objects.update_or_create(user=who, defaults={"display_name": f"{name} Example"})
    uid = {name: str(who.id) for name, (who, _, _) in people.items()}
    types = {
        name: str(MasterTaskType.objects.create(code=f"RTE_{code}", name=name, department_name=department).pk)
        for code, name, department in (
            ("TEX", "Texture", "Texturing"),
            ("LDV", "Look Dev", "Texturing"),
            ("RIG", "Rigging", "Rigging"),
            ("LGT", "Lighting", "Lighting"),
        )
    }

    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Rte!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "RTE", "name": "Routing", "workflow_type": "standard"}).json()["id"]
    base = f"/api/organizations/projects/{pid}/members/"
    for name, (who, role, department) in people.items():
        added = call(a, f"setup_member_{name}", "POST", base, {"user_id": str(who.id), "role": role})
        assert added.status_code in (200, 201), added.content
        if department:
            patched = call(a, f"setup_department_{name}", "PATCH", f"{base}{added.json()['id']}/", {"department": department})
            assert patched.status_code == 200, patched.content

    # the three people, written as the Reviewers tab writes them
    named = call(a, "project_name_people", "PATCH", f"/api/v1/projects/{pid}/", {"supervisor": uid["Sam"], "cg_supervisor": uid["Mei"], "coordinator": uid["Cora"]})
    assert named.status_code == 200, named.content
    project = call(a, "project_read", "GET", f"/api/v1/projects/{pid}/")
    body = project.json()
    assert (body["supervisor_name"], body["cg_supervisor_name"], body["coordinator_name"]) == ("Sam Example", "Mei Example", "Cora Example")

    rules = f"/api/v1/projects/{pid}/default-reviewers/"
    saved = call(a, "rules_saved", "PUT", rules, {"rules": [{"department": "Texturing", "reviewer_id": uid["Tia"]}]})
    assert saved.status_code == 200, saved.content
    both = call(a, "rules_both_400", "PUT", rules, {"rules": [{"task_type_id": types["Texture"], "department": "Texturing", "reviewer_id": uid["Tia"]}]})
    assert both.status_code == 400, both.content
    twice = call(a, "rules_second_department_400", "PUT", rules, {"rules": [{"department": "Texturing", "reviewer_id": uid["Tia"]}, {"department": "TEXTURING", "reviewer_id": uid["Tia"]}]})
    assert twice.status_code == 400, twice.content
    read_rules = call(a, "rules_read", "GET", rules)
    assert read_rules.json()["cg_supervisor"]["name"] == "Mei Example"
    assert [r["department"] for r in read_rules.json()["rules"]] == ["Texturing"]

    asset = call(a, "setup_asset", "POST", "/api/v1/assets/", {"project": pid, "code": "RTE_CHAIR", "name": "Chair", "category": "Prop"})
    assert asset.status_code == 201, asset.content
    sequence = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "RTE_SQ010", "name": "Opening"}).json()["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "code": "RTE_SH010", "name": "RTE_SH010", "sequence_id": sequence}).json()["id"]

    def task(key, code, kind, record, task_type, assignee, reviewer=None):
        body = {"project": pid, "code": code, "title": task_type, "task_type_id": types[task_type], "status": "In Progress", "entity_type": kind, "entity_id": record, "assignee": uid[assignee]}
        if reviewer:
            body["reviewer"] = uid[reviewer]
        made = call(a, key, "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        return made.json()

    texture = task("task_asset_texture", "RTE_CHAIR_TEX", "Asset", asset.json()["id"], "Texture", "Ana")
    lookdev = task("task_asset_lookdev", "RTE_CHAIR_LDV", "Asset", asset.json()["id"], "Look Dev", "Ana")
    rigging = task("task_asset_rigging", "RTE_CHAIR_RIG", "Asset", asset.json()["id"], "Rigging", "Leo")
    lighting = task("task_shot_lighting", "RTE_SH010_LGT", "Shot", shot, "Lighting", "Ben", reviewer="Leo")
    lighting_new = task("task_shot_lighting_default", "RTE_SH010_LGT2", "Shot", shot, "Lighting", "Ben")
    assert (texture["reviewer"], lookdev["reviewer"], rigging["reviewer"], lighting_new["reviewer"]) == (uid["Tia"], uid["Tia"], uid["Mei"], uid["Sam"])

    signed = {name: sign_in_plain(f"{name.lower()}@example.test", f"{name}-Pass-Rte!1")[0] for name in people}

    def submit(who, task_id, name):
        with django_capture_on_commit_callbacks(execute=True):
            sent = signed[who].post(f"/api/v1/tasks/{task_id}/submit/", {"file": SimpleUploadedFile(name, PNG)}, format="multipart")
        assert sent.status_code == 202, sent.content
        return sent.json()["id"]

    tex_version = submit("Ana", texture["id"], "chair_tex.png")
    shot_version = submit("Ben", lighting["id"], "sh010_lgt.png")
    with django_capture_on_commit_callbacks(execute=True):  # the receiver's notice is sent after commit
        to_mei = call(signed["Tia"], "tia_passes_asset", "POST", f"/api/v1/versions/{tex_version}/check/", {})
    assert to_mei.status_code == 200, to_mei.content
    with django_capture_on_commit_callbacks(execute=True):
        to_sam = call(signed["Leo"], "leo_passes_shot", "POST", f"/api/v1/versions/{shot_version}/check/", {})
    assert to_sam.status_code == 200, to_sam.content
    mei_passed = call(signed["Mei"], "mei_passed", "GET", f"/api/v1/versions/?project={pid}&to_review=mine&checked=true")
    assert [row["id"] for row in mei_passed.json()["results"]] == [tex_version]
    sam_passed = call(signed["Sam"], "sam_passed", "GET", f"/api/v1/versions/?project={pid}&to_review=mine&checked=true")
    assert [row["id"] for row in sam_passed.json()["results"]] == [shot_version]

    # nobody to review a shot's task: the supervisor taken off, no rule for Lighting
    call(a, "setup_supervisor_off", "PATCH", f"/api/v1/projects/{pid}/", {"supervisor": None})
    orphan = task("task_shot_unrouted", "RTE_SH010_LGT3", "Shot", shot, "Lighting", "Ben")
    assert orphan["reviewer"] is None
    orphan_version = submit("Ben", orphan["id"], "sh010_lgt3.png")
    cora_inbox = call(signed["Cora"], "cora_inbox", "GET", "/api/v1/notifications/?kind=review_unrouted")
    assert [(n["kind"], n["target"]["id"]) for n in cora_inbox.json()["results"]] == [("review_unrouted", orphan_version)]
    mei_inbox = call(signed["Mei"], "mei_inbox", "GET", "/api/v1/notifications/")
    assert sorted(n["kind"] for n in mei_inbox.json()["results"]) == ["review_unrouted", "version_checked"]
    ben_inbox = call(signed["Ben"], "ben_inbox_unrouted", "GET", "/api/v1/notifications/?kind=review_unrouted")
    assert ben_inbox.json()["results"] == []
    no_cg = call(a, "rules_read_no_supervisor", "GET", rules)
    assert no_cg.json()["supervisor"] is None

    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    out = OUT / "production" / "_review_routing_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(kept), indent=2, sort_keys=True) + "\n")
