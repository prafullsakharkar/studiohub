"""
Evidence for the shot sign-off page (S3) and the workload beside the assignee (L4), both frontend only.

Project ``SGN``, sequence ``SGN_SQ010`` with four shots, the artists Ana and Ben, a lead and the supervisor:

* ``SGN_SH010``: Animation and Compositing approved, the shot in Pending Review: ready, approved (200).
* ``SGN_SH020``: Animation approved, Compositing In Progress (Ben), the shot In Progress: not ready; moved to Pending
  Review its approval is 409 ``tasks_open``.
* ``SGN_SH030``: Animation approved and an archived Lighting task, the shot In Progress: ready; moved to Pending Review
  (200) and approved (200).
* ``SGN_SH040``: already approved.

For the workload: the project's members, its open tasks (Not Started, In Progress, Retake, each status a list), the
scheduling resources (Ana 40 h a week, Ben 32 h) and the bookings of the week of Monday 2026-12-14 (Ana 4 + 8 h, Ben 6 h
of which 2 h fall outside the week, and an Available slot that books nothing). Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \\
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \\
      ../docs/sync/tools/test_capture_signoff_workload.py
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
S = "/api/v1/scheduling/"
WEEK = "start=2026-12-14T00:00:00Z&end=2026-12-21T00:00:00Z"


def whole(api, name, path):
    """``call`` keeps three rows of a list; the pages read these lists whole (redacted when written)."""
    resp = call(api, name, "GET", path)
    FLOW[name]["body"] = resp.json()
    return resp


@pytest.mark.django_db
def test_capture_signoff_workload(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.models import Profile
    from apps.identity.tests.mfa_helpers import enable_mfa

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Sign!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Sign!1", "vfx-supervisor"),
        "Lead": _user(U, "lead@example.test", "Lead-Pass-Sign!1", "lead-artist"),
        "Ana": _user(U, "ana@example.test", "Ana-Pass-Sign!1", "artist"),
        "Ben": _user(U, "ben@example.test", "Ben-Pass-Sign!1", "artist"),
    }
    for name, who in people.items():
        Profile.objects.update_or_create(user=who, defaults={"display_name": name})
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Sign!1", admin)
    body = {"code": "SGN", "name": "Sign-off", "workflow_type": "standard", "supervisor": str(people["Supervisor"].id)}
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", body).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": "Artist" if role in ("Ana", "Ben") else role})
    seq = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "SGN_SQ010", "name": "Opening"}).json()["id"]

    def shot(code, status="In Progress"):
        made = call(a, f"setup_{code}", "POST", "/api/v1/shots/", {"project": pid, "code": code, "name": code, "sequence_id": seq, "status": status})
        assert made.status_code == 201, made.content
        return made.json()["id"]

    def task(code, title, on, who, status):
        body = {"project": pid, "code": code, "title": title, "assignee": str(people[who].id), "reviewer": str(people["Supervisor"].id), "status": status, "entity_type": "Shot", "entity_id": on}
        made = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        return made.json()["id"]

    sh010, sh020, sh030, sh040 = shot("SGN_SH010", "Pending Review"), shot("SGN_SH020"), shot("SGN_SH030"), shot("SGN_SH040", "Pending Review")
    anim010 = task("SGN_SH010_ANIM", "Animation", sh010, "Ana", "Approved")
    made = call(a, "setup_version_sh010", "POST", "/api/v1/versions/", {"project": pid, "task": anim010, "code": "SGN_SH010_ANIM_V001", "status": "Approved"})
    assert made.status_code == 201, made.content
    task("SGN_SH010_COMP", "Compositing", sh010, "Ben", "Approved")
    task("SGN_SH020_ANIM", "Animation", sh020, "Ana", "Approved")
    task("SGN_SH020_COMP", "Compositing", sh020, "Ben", "In Progress")
    task("SGN_SH030_ANIM", "Animation", sh030, "Ana", "Approved")
    light = task("SGN_SH030_LIGHT", "Lighting", sh030, "Ben", "Not Started")
    assert a.delete(f"/api/v1/tasks/{light}/").status_code in (200, 204)
    task("SGN_SH040_COMP", "Compositing", sh040, "Ben", "Approved")
    task("SGN_OPEN_1", "Animation", sh020, "Ana", "Not Started")
    task("SGN_OPEN_2", "Fx", sh020, "Ana", "Retake")
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Sign!1")
    lead, _ = sign_in_plain("lead@example.test", "Lead-Pass-Sign!1")
    assert call(sup, "setup_sh040_approved", "POST", f"/api/v1/shots/{sh040}/approve/").status_code == 200
    for who, api in (("supervisor", sup), ("lead", lead)):
        call(api, f"me_{who}", "GET", "/api/v1/auth/me/")

    # S3: the sequence's shots and each shot's tasks, as the supervisor reads them.
    call(sup, "sequences", "GET", f"/api/v1/sequences/?project={pid}&ordering=code")
    shots = whole(sup, "shots_of_sequence", f"/api/v1/shots/?project={pid}&sequence_id={seq}&ordering=code&page_size=200")
    assert [s["code"] for s in shots.json()["results"]] == ["SGN_SH010", "SGN_SH020", "SGN_SH030", "SGN_SH040"]
    assert shots.json()["results"][0]["current_version_id"] == made.json()["id"], shots.json()["results"][0]
    for code, sid in (("sh010", sh010), ("sh020", sh020), ("sh030", sh030), ("sh040", sh040)):
        whole(sup, f"tasks_of_{code}", f"/api/v1/tasks/?shot_id={sid}&ordering=code&page_size=100")
    assert call(sup, "approve_sh010", "POST", f"/api/v1/shots/{sh010}/approve/").status_code == 200
    call(sup, "setup_sh020_pending", "PATCH", f"/api/v1/shots/{sh020}/", {"status": "Pending Review"})
    held = call(sup, "approve_sh020_tasks_open_409", "POST", f"/api/v1/shots/{sh020}/approve/")
    assert held.status_code == 409 and held.json()["error"]["code"] == "tasks_open", held.content
    moved = call(sup, "sh030_to_pending_review", "PATCH", f"/api/v1/shots/{sh030}/", {"status": "Pending Review"})
    assert moved.status_code == 200, moved.content
    assert call(sup, "approve_sh030", "POST", f"/api/v1/shots/{sh030}/approve/").status_code == 200
    lead_refused = call(lead, "lead_approve_403", "POST", f"/api/v1/shots/{sh020}/approve/")
    assert lead_refused.status_code == 403

    # L4: the lead's view of the project's people and their load.
    whole(lead, "members", f"/api/organizations/projects/{pid}/members/")
    for status in ("Not Started", "In Progress", "Retake"):
        key = status.lower().replace(" ", "_")
        whole(lead, f"open_tasks_{key}", f"/api/v1/tasks/?project={pid}&status={status}&page_size=200")
    ana = call(a, "setup_resource_ana", "POST", f"{S}resources/", {"name": "Ana", "code": "ANA", "resource_type": "Person", "user_id": str(people["Ana"].id), "capacity_hours_per_week": 40}).json()["id"]
    ben = call(a, "setup_resource_ben", "POST", f"{S}resources/", {"name": "Ben", "code": "BEN", "resource_type": "Person", "user_id": str(people["Ben"].id), "capacity_hours_per_week": 32}).json()["id"]
    for name, rid, start, end, status in (
        ("ana_1", ana, "2026-12-14T09:00:00Z", "2026-12-14T13:00:00Z", "Booked"),
        ("ana_2", ana, "2026-12-15T09:00:00Z", "2026-12-15T17:00:00Z", "Booked"),
        ("ana_free", ana, "2026-12-16T09:00:00Z", "2026-12-16T17:00:00Z", "Available"),
        ("ben_1", ben, "2026-12-20T20:00:00Z", "2026-12-21T02:00:00Z", "Booked"),
    ):
        made = call(a, f"setup_booking_{name}", "POST", f"{S}schedules/", {"resource": rid, "start_time": start, "end_time": end, "status": status})
        assert made.status_code == 201, made.content
    resources = whole(lead, "resources", f"{S}resources/?page_size=200")
    assert resources.status_code == 200, resources.content
    week = whole(lead, "bookings_of_week", f"{S}schedules/?{WEEK}")
    assert week.status_code == 200 and len(week.json()) == 4, week.content

    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    out = OUT / "production" / "_signoff_workload_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(kept), indent=2, sort_keys=True) + "\n")
