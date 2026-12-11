"""
CR-92 (D-68, C-124), after: a department lead reads the members of their own department.

The same project as ``test_capture_my_team.py`` (TEAM: the lead, Ana and Ben in Animation, Cara in Compositing, Sam the
supervisor and Lena, a whole-project lead). Before CR-92 the lead's members request was 404. Now it answers the active,
internal members of Animation only, so My Team can list Ben, who has no open task, as free. Ana, an artist of the same
department, gets the same rows (Q-92-2 = A). Adding a member is still 404 for the lead. Pytest test database only,
rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_department_team.py
"""

from __future__ import annotations

import io
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_capture_identity_admin import FLOW, call, redact, sign_in_plain, sign_in_with_mfa  # noqa: E402
from test_capture_production_work import _user  # noqa: E402

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])
STATUSES = ("Retake", "In Progress", "Not Started", "Pending Review")


@pytest.mark.django_db
def test_capture_department_team(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.tests.mfa_helpers import enable_mfa

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Team!1")
    enable_mfa(admin)
    people = {
        "Lead": (_user(U, "lead@example.test", "Lead-Pass-Team!1", "lead-artist"), "Lead", "Animation"),
        "Ana": (_user(U, "ana@example.test", "Ana-Pass-Team!1", "artist"), "Artist", "Animation"),
        "Ben": (_user(U, "ben@example.test", "Ben-Pass-Team!1", "artist"), "Artist", "Animation"),
        "Cara": (_user(U, "cara@example.test", "Cara-Pass-Team!1", "artist"), "Artist", "Compositing"),
        "Sam": (_user(U, "sam@example.test", "Sam-Pass-Team!1", "vfx-supervisor"), "Supervisor", ""),
        "Lena": (_user(U, "lena@example.test", "Lena-Pass-Team!1", "lead-artist"), "Lead", ""),
    }
    from apps.identity.models import Profile

    for name, (who, _, _) in people.items():
        Profile.objects.update_or_create(user=who, defaults={"display_name": f"{name} Example"})
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Team!1", admin)
    body = {"code": "TEAM", "name": "My team", "workflow_type": "standard", "supervisor": str(people["Sam"][0].id)}
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", body).json()["id"]
    base = f"/api/organizations/projects/{pid}/members/"
    for name, (who, role, department) in people.items():
        added = call(a, f"setup_member_{name}", "POST", base, {"user_id": str(who.id), "role": role})
        assert added.status_code in (200, 201), added.content
        if department:
            patched = call(a, f"setup_department_{name}", "PATCH", f"{base}{added.json()['id']}/", {"department": department})
            assert patched.status_code == 200, patched.content
    sequence = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "TEAM_SQ010", "name": "Opening"}).json()["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "code": "TEAM_SH010", "name": "Landing", "sequence_id": sequence}).json()["id"]

    def task(code, title, department, status, assignee=None, **extra):
        body = {"project": pid, "code": code, "title": title, "department": department, "status": status, "entity_type": "Shot", "entity_id": shot, "reviewer": str(people["Sam"][0].id), **extra}
        if assignee:
            body["assignee"] = str(people[assignee][0].id)
        made = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content

    yesterday = (date.today() - timedelta(days=1)).isoformat()
    task("TEAM_SH010_ANIM", "Animation", "Animation", "Retake", "Ana", priority="High")
    task("TEAM_SH010_ANIM_FACE", "Facial animation", "Animation", "In Progress", "Ana", due_date=yesterday)
    task("TEAM_SH010_BLOCK", "Blocking", "Animation", "Pending Review", "Lead")
    task("TEAM_SH010_CLEANUP", "Cleanup", "Animation", "Not Started")
    task("TEAM_SH010_COMP", "Compositing", "Compositing", "In Progress", "Cara")

    lead, _ = sign_in_plain("lead@example.test", "Lead-Pass-Team!1")
    call(lead, "lead_me", "GET", "/api/v1/auth/me/")
    members = call(lead, "lead_members", "GET", base)
    lists = {status: call(lead, f"lead_tasks_{status.lower().replace(' ', '_')}", "GET", f"/api/v1/tasks/?project={pid}&department=Animation&status={status}&ordering=due_date&page_size=200") for status in STATUSES}

    # CR-92: the department lead reads the members who share the department, and only those.
    assert members.status_code == 200, members.content
    rows = members.json()["results"]
    assert sorted(m["name"] for m in rows) == ["Ana Example", "Ben Example", "Lead Example"], rows
    assert {m["department"] for m in rows} == {"Animation"}, rows
    ana, _ = sign_in_plain("ana@example.test", "Ana-Pass-Team!1")
    artist = call(ana, "artist_members", "GET", base)
    assert sorted(m["name"] for m in artist.json()["results"]) == ["Ana Example", "Ben Example", "Lead Example"], artist.content
    refused = call(lead, "lead_add_member", "POST", base, {"user_id": str(people["Cara"][0].id), "role": "Artist"})
    assert refused.status_code == 403, refused.content  # the seeded lead has no project.update; whole-project access is checked after
    everyone = call(a, "admin_members", "GET", base)
    assert len(everyone.json()["results"]) == 6, everyone.content

    full = {"lead_members": members, "artist_members": artist}  # the lists the page reads, whole (call() keeps three rows)
    for status, resp in lists.items():
        full[f"lead_tasks_{status.lower().replace(' ', '_')}"] = resp
    for key, resp in full.items():
        FLOW[key]["body"] = resp.json()
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    out = OUT / "production" / "_department_team_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(kept), indent=2, sort_keys=True) + "\n")
