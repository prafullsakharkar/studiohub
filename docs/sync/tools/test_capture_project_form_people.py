"""
The project edit form's VFX supervisor, CG supervisor and coordinator (CR-94's people, frontend only): what the routes
the form uses answer, for the form's tests.

Project PFP, made by the administrator. Its members: Sam (VFX supervisor), Mei (lead) and Cora (artist, the
coordinator). Read and written as the edit form does:
- the project before anyone is named, and its members (the pickers list them);
- one PATCH naming the three, then the project read again;
- one PATCH clearing the coordinator (null), then the project read again;
- a PATCH naming a user that does not exist (400 on the field);
- Cora (artist, no project.update) trying the same PATCH (403).

Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_project_form_people.py
"""

from __future__ import annotations

import io
import json
import os
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_capture_identity_admin import FLOW, call, redact, sign_in_plain, sign_in_with_mfa  # noqa: E402
from test_capture_production_work import _user  # noqa: E402

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])


@pytest.mark.django_db
def test_capture_project_form_people(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.models import Profile
    from apps.identity.tests.mfa_helpers import enable_mfa

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())
    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Pfp!1")
    enable_mfa(admin)
    Profile.objects.update_or_create(user=admin, defaults={"display_name": "Root Example"})
    people = {
        "Sam": (_user(U, "sam@example.test", "Sam-Pass-Pfp!1", "vfx-supervisor"), "Supervisor"),
        "Mei": (_user(U, "mei@example.test", "Mei-Pass-Pfp!1", "lead-artist"), "Lead"),
        "Cora": (_user(U, "cora@example.test", "Cora-Pass-Pfp!1", "artist"), "Artist"),
    }
    for name, (who, _) in people.items():
        Profile.objects.update_or_create(user=who, defaults={"display_name": f"{name} Example"})
    uid = {name: str(who.id) for name, (who, _) in people.items()}
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Pfp!1", admin)
    made = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "PFP", "name": "Project form people", "workflow_type": "standard"})
    assert made.status_code == 201, made.content
    pid = made.json()["id"]
    members = f"/api/organizations/projects/{pid}/members/"
    for name, (_who, role) in people.items():
        added = call(a, f"setup_member_{name}", "POST", members, {"user_id": uid[name], "role": role})
        assert added.status_code in (200, 201), added.content

    full = {}

    def keep(key, response, status):
        assert response.status_code == status, (key, response.status_code, response.content)
        full[key] = response
        return response.json()

    project = f"/api/v1/projects/{pid}/"
    full["admin_me"] = call(a, "admin_me", "GET", "/api/v1/auth/me/")
    before = keep("project_before", call(a, "project_before", "GET", project), 200)
    assert (before["supervisor_id"], before["cg_supervisor_id"], before["coordinator_id"]) == (None, None, None)
    listed = keep("members", call(a, "members", "GET", members), 200)
    assert {row["user_id"] for row in listed["results"]} >= set(uid.values())

    keep("name_people", call(a, "name_people", "PATCH", project, {"supervisor": uid["Sam"], "cg_supervisor": uid["Mei"], "coordinator": uid["Cora"]}), 200)
    named = keep("project_named", call(a, "project_named", "GET", project), 200)
    assert (named["supervisor_id"], named["cg_supervisor_id"], named["coordinator_id"]) == (uid["Sam"], uid["Mei"], uid["Cora"])
    assert (named["supervisor_name"], named["cg_supervisor_name"], named["coordinator_name"]) == ("Sam Example", "Mei Example", "Cora Example")

    keep("clear_coordinator", call(a, "clear_coordinator", "PATCH", project, {"coordinator": None}), 200)
    cleared = keep("project_cleared", call(a, "project_cleared", "GET", project), 200)
    assert (cleared["supervisor_id"], cleared["coordinator_id"], cleared["coordinator_name"]) == (uid["Sam"], None, "")

    keep("unknown_person", call(a, "unknown_person", "PATCH", project, {"supervisor": str(uuid.uuid4())}), 400)

    cora, _ = sign_in_plain("cora@example.test", "Cora-Pass-Pfp!1")
    full["cora_me"] = call(cora, "cora_me", "GET", "/api/v1/auth/me/")
    keep("artist_names", call(cora, "artist_names", "PATCH", project, {"coordinator": uid["Cora"]}), 403)

    for key, resp in full.items():
        FLOW[key]["body"] = resp.json()
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    out = OUT / "production" / "_project_form_people_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(kept), indent=2, sort_keys=True) + "\n")
