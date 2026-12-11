"""
L1 My Team (lead and supervisor workflow, frontend only): what a lead reads to see their department's work.

Project TEAM. The lead's membership names the Animation department (owner's decision 2026-12-11: "my team" is everyone
in the lead's department on the project). Animation has two artists: Ana has a task in Retake and an overdue one In
Progress; Ben has none open (free). Cara works in Compositing. The lead has a task waiting for review, and one Animation
task is not started and has no assignee. The lead reads who they are (the membership and its department), the
project's members, and the Animation tasks of the project one status at a time, as My Work reads its groups; then the
plain task list, to show what a department membership narrows. A membership naming a department is not whole-project
access, so the members list answers that lead 404; Lena, a lead whose membership names no department, reads it. Pytest test database only, rolled back.

Kept as the "before" of CR-92: since CR-92 (D-68) the lead's members request is 200 with their department's members,
so this tool's 404 assertion fails; ``test_capture_department_team.py`` captures the "after".

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_my_team.py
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
def test_capture_my_team(django_user_model):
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
    me = call(lead, "lead_me", "GET", "/api/v1/auth/me/")
    members = call(lead, "lead_members", "GET", base)
    lists = {status: call(lead, f"lead_tasks_{status.lower().replace(' ', '_')}", "GET", f"/api/v1/tasks/?project={pid}&department=Animation&status={status}&ordering=due_date&page_size=200") for status in STATUSES}
    plain = call(lead, "lead_tasks_plain", "GET", f"/api/v1/tasks/?project={pid}&page_size=200")

    mine = [m for m in me.json()["project_memberships"] if m["project_id"] == pid]
    assert [m["department"] for m in mine] == ["Animation"], mine
    # A membership naming a department covers part of the project, so the members list (a whole-project view) is 404.
    assert members.status_code == 404, members.content
    everyone = call(a, "admin_members", "GET", base)
    assert sorted(m["department"] for m in everyone.json()["results"]) == ["", "", "Animation", "Animation", "Animation", "Compositing"]
    codes = {status: [t["code"] for t in resp.json()["results"]] for status, resp in lists.items()}
    assert codes == {"Retake": ["TEAM_SH010_ANIM"], "In Progress": ["TEAM_SH010_ANIM_FACE"], "Not Started": ["TEAM_SH010_CLEANUP"], "Pending Review": ["TEAM_SH010_BLOCK"]}, codes
    # A lead whose membership covers the whole project reads the members, so the department's people with no open task
    # are known too; the department comes from the members.
    full = {}  # the lists the page reads, whole (call() keeps three rows)
    for status, resp in lists.items():
        full[f"lead_tasks_{status.lower().replace(' ', '_')}"] = resp
    lena, _ = sign_in_plain("lena@example.test", "Lena-Pass-Team!1")
    call(lena, "whole_lead_me", "GET", "/api/v1/auth/me/")
    whole = call(lena, "whole_lead_members", "GET", base)
    assert whole.status_code == 200, whole.content
    full["whole_lead_members"] = whole
    full["whole_lead_tasks_in_progress"] = call(lena, "whole_lead_tasks_in_progress", "GET", f"/api/v1/tasks/?project={pid}&department=Animation&status=In Progress&ordering=due_date&page_size=200")
    FLOW["note_plain_list_codes"] = {"status": 0, "body": sorted(t["code"] for t in plain.json()["results"])}

    for key, resp in full.items():
        FLOW[key]["body"] = resp.json()
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    out = OUT / "production" / "_my_team_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(kept), indent=2, sort_keys=True) + "\n")
