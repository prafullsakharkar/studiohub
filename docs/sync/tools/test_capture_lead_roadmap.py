"""
Evidence for CR-88 (approve a week of time in one action), CR-89 (needs attention), CR-90 (one summary per Dailies
session) and CR-91 (the daily summary for leads and reviewers), steps L3, S1, S2 and R2 of the lead and supervisor
workflow.

Project RDM: a supervisor, a lead and two artists, Ana and Ben. Ana's Animation task is sent back three times; her
Layout and Fx versions are decided in the same Dailies playlist; Ben has an overdue task; both log time for the week of
2026-12-14. It records the behaviour before the four requests: approving time one log per request, no list of work at
risk, one notice per decision, and a lead's summary that names only their own work. Pytest test database only, rolled
back; no ffmpeg.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_lead_roadmap.py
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
from test_capture_submit_review import PNG  # noqa: E402

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])


@pytest.mark.django_db
def test_capture_lead_roadmap(django_user_model, settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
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
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Rdm!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Rdm!1", "vfx-supervisor"),
        "Lead": _user(U, "lead@example.test", "Lead-Pass-Rdm!1", "lead-artist"),
        "Ana": _user(U, "ana@example.test", "Ana-Pass-Rdm!1", "artist"),
        "Ben": _user(U, "ben@example.test", "Ben-Pass-Rdm!1", "artist"),
    }
    for name, who in people.items():
        Profile.objects.update_or_create(user=who, defaults={"display_name": name})
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Rdm!1", admin)
    body = {"code": "RDM", "name": "Lead roadmap", "workflow_type": "standard", "supervisor": str(people["Supervisor"].id)}
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", body).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": role})
    sequence = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "RDM_SQ010", "name": "Opening"}).json()["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "code": "RDM_SH010", "name": "Landing", "sequence_id": sequence}).json()["id"]
    today = date.today()

    def task(code, title, who, **extra):
        body = {"project": pid, "code": code, "title": title, "assignee": str(people[who].id), "reviewer": str(people["Supervisor"].id), "status": "In Progress", "entity_type": "Shot", "entity_id": shot, **extra}
        made = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        return made.json()["id"]

    anim = task("RDM_SH010_ANIM", "Animation", "Ana")
    layout = task("RDM_SH010_LAYOUT", "Layout", "Ana")
    fx = task("RDM_SH010_FX", "Fx", "Ana")
    late = task("RDM_SH010_COMP", "Compositing", "Ben", due_date=str(today - timedelta(days=3)))
    call(a, "setup_milestone", "POST", "/api/v1/scheduling/milestones/", {"project_id": pid, "name": "Turnover", "due_date": str(today + timedelta(days=4)), "order": 1})

    ana, _ = sign_in_plain("ana@example.test", "Ana-Pass-Rdm!1")
    ben, _ = sign_in_plain("ben@example.test", "Ben-Pass-Rdm!1")
    lead, _ = sign_in_plain("lead@example.test", "Lead-Pass-Rdm!1")
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Rdm!1")

    def committed(fn, *args, **kwargs):
        # Notices are written on commit; the test's transaction never commits, so run the callbacks here.
        with django_capture_on_commit_callbacks(execute=True):
            return fn(*args, **kwargs)

    def submit(key, on, notes):
        with django_capture_on_commit_callbacks(execute=True):
            resp = ana.post(f"/api/v1/tasks/{on}/submit/", {"file": SimpleUploadedFile("frame.png", PNG), "notes": notes}, format="multipart")
        FLOW[key] = {"status": resp.status_code, "body": redact(resp.json())}
        assert resp.status_code == 202, resp.content
        return resp.json()["id"]

    def decide(key, version, **body):
        return committed(call, sup, key, "POST", f"/api/v1/versions/{version}/decision/", body)

    # --- CR-88 (L3): time, one log per request ---------------------------------------------------------------------
    week = [date(2026, 12, 14) + timedelta(days=d) for d in range(3)]
    for who, api, on in (("ana", ana, anim), ("ben", ben, late)):
        for d in week:
            call(api, f"setup_log_{who}_{d}", "POST", "/api/v1/timelogs/", {"task_id": on, "duration_hours": "8", "date": str(d), "notes": "Work", "billable": True})
    call(lead, "setup_log_lead", "POST", "/api/v1/timelogs/", {"task_id": anim, "duration_hours": "2", "date": str(week[0]), "notes": "Review", "billable": False})
    submitted = call(lead, "timelogs_submitted_of_week", "GET", f"/api/v1/timelogs/?project={pid}&status=Submitted&start_date={week[0]}&end_date={week[0] + timedelta(days=6)}&page_size=100")
    rows = submitted.json()["results"]
    FLOW["timelogs_submitted_of_week"]["body"] = redact(submitted.json())
    first = next(r for r in rows if str(r.get("person_id") or r.get("person")) == str(people["Ana"].id))
    own = next(r for r in rows if str(r.get("person_id") or r.get("person")) == str(people["Lead"].id))
    committed(call, lead, "approve_one", "POST", f"/api/v1/timelogs/{first['id']}/approve/", {})
    call(lead, "approve_own_403", "POST", f"/api/v1/timelogs/{own['id']}/approve/", {})
    call(lead, "bulk_approve_405", "POST", "/api/v1/timelogs/bulk-approve/", {"ids": [r["id"] for r in rows]})
    call(ana, "ana_inbox_after_time_approved", "GET", "/api/v1/notifications/?unread=true")

    # --- CR-89 (S1): three retakes, an overdue task, a version waiting ---------------------------------------------
    for n in range(1, 4):
        v = submit(f"setup_anim_v{n}", anim, f"Take {n}")
        decide(f"setup_retake_{n}", v, decision="retake", note=f"Not yet ({n})")
    waiting = submit("setup_anim_v4", anim, "Take 4")
    call(sup, "anim_status_history", "GET", f"/api/v1/tasks/{anim}/status-history/")
    call(sup, "shot_status_history", "GET", f"/api/v1/shots/{shot}/status-history/")
    call(sup, "versions_waiting", "GET", f"/api/v1/versions/?project={pid}&status=Pending Review&ordering=created_at")
    call(sup, "tasks_by_due_date", "GET", f"/api/v1/tasks/?project={pid}&ordering=due_date&page_size=100")
    call(sup, "milestones", "GET", f"/api/v1/scheduling/milestones/?project_id={pid}")
    call(sup, "dashboard", "GET", f"/api/v1/projects/{pid}/dashboard/")
    call(sup, "attention_404", "GET", f"/api/v1/projects/{pid}/attention/")

    # --- CR-90 (S2): a Dailies session, one notice per decision ----------------------------------------------------
    decide("setup_retake_4", waiting, decision="retake", note="Closer: the last frames")
    v_anim = submit("setup_anim_v5", anim, "Take 5")
    v_layout = submit("setup_layout_v1", layout, "Blocking")
    v_fx = submit("setup_fx_v1", fx, "Dust")
    call(ana, "setup_read_all", "POST", "/api/v1/notifications/read-all/", {})
    playlist = call(sup, "setup_playlist", "POST", "/api/v1/playlists/", {"project": pid, "name": "Thursday", "code": "RDM_THU"}).json()["id"]
    for version in (v_anim, v_layout, v_fx):
        call(sup, f"setup_entry_{version}", "POST", f"/api/v1/playlists/{playlist}/add-entry/", {"version_id": version})
    call(sup, "playlist", "GET", f"/api/v1/playlists/{playlist}/")
    decide("session_retake", v_anim, decision="retake", note="Heavier landing", frame_number=1012)
    decide("session_approve", v_layout, decision="approve")
    decide("session_keep_going", v_fx, decision="keep_going", note="Good start, more dust")
    call(ana, "ana_inbox_after_session", "GET", "/api/v1/notifications/?unread=true")
    call(sup, "session_close_404", "POST", f"/api/v1/playlists/{playlist}/close/", {})
    submit("setup_fx_v2", fx, "More dust")  # waiting for the supervisor while the summaries are read

    # --- CR-91 (R2): the lead's and the supervisor's summaries -----------------------------------------------------
    call(lead, "summary_lead", "GET", "/api/v1/notifications/summary/")
    call(sup, "summary_supervisor", "GET", "/api/v1/notifications/summary/")
    call(ben, "summary_ben", "GET", "/api/v1/notifications/summary/")
    call(lead, "lead_overdue_of_team", "GET", f"/api/v1/tasks/?project={pid}&ordering=due_date&status=In Progress&page_size=100")

    got = {k: v["status"] for k, v in FLOW.items()}
    print(got)
    (OUT / "production").mkdir(parents=True, exist_ok=True)
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    (OUT / "production" / "_lead_roadmap_cr88_91.json").write_text(json.dumps(redact(kept), indent=1, sort_keys=True))
    wrong = {k: s for k, s in got.items() if k.endswith(("_400", "_403", "_404", "_405", "_409")) and s != int(k[-3:])}
    assert not wrong, wrong
    assert all(s < 300 for k, s in got.items() if not k.endswith(("_400", "_403", "_404", "_405", "_409"))), {k: s for k, s in got.items() if s >= 300}
