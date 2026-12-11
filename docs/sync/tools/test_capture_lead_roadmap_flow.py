"""
CR-88 to CR-91 as built (D-64 to D-67, C-120 to C-123): approving time in one action, Needs attention, a Dailies
session's notes, and the daily summary for leads and reviewers.

Project RDF: a supervisor, a lead of the whole project and two artists, Ana and Ben.
- Time (CR-88): Ana and Ben log three days each, the lead one line; the lead approves them all in one action (the
  lead's own line is skipped), then sends a repeated id (400). Ana's inbox has one ``time_approved`` row.
- Needs attention (CR-89): Ana's Animation task is sent back three times; her fourth take waits five days; Ben's
  Compositing task is three days late; a Turnover milestone is in four days. Read with the default limits, with
  ``waiting_days=1``, and out of bounds (400).
- Dailies (CR-90): three of Ana's versions in the playlist RDF_THU are decided with ``playlist_id`` (Retake with a note
  at frame 1012, Approve, Keep going with a note); a playlist that does not list the version is 400; the playlist says
  3 notes waiting while Ana's inbox stays empty; Ana cannot send them (403); the supervisor sends them (3 decisions,
  1 person: Ana is the artist and the assignee of all three); Ana's inbox then holds one ``dailies_notes`` row.
- Summary (CR-91): the lead's (Ben's late task), the supervisor's (the version waiting five days) and Ana's.

Pytest test database only, rolled back; no ffmpeg.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_lead_roadmap_flow.py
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
def test_capture_lead_roadmap_flow(django_user_model, settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from django.db import connection
    from django.utils import timezone

    from apps.identity.models import Profile
    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.production.models import Version
    from apps.production.services import review_media as service_module

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.REVIEW_MEDIA_ENABLED = True
    monkeypatch.setattr(service_module, "enqueue", lambda media_id: None)

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Rdf!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Rdf!1", "vfx-supervisor"),
        "Lead": _user(U, "lead@example.test", "Lead-Pass-Rdf!1", "lead-artist"),
        "Ana": _user(U, "ana@example.test", "Ana-Pass-Rdf!1", "artist"),
        "Ben": _user(U, "ben@example.test", "Ben-Pass-Rdf!1", "artist"),
    }
    for name, who in people.items():
        Profile.objects.update_or_create(user=who, defaults={"display_name": name})
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Rdf!1", admin)
    body = {"code": "RDF", "name": "Lead roadmap", "workflow_type": "standard", "supervisor": str(people["Supervisor"].id)}
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", body).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": role})
    sequence = call(a, "setup_sequence", "POST", "/api/v1/sequences/", {"project": pid, "code": "RDF_SQ010", "name": "Opening"}).json()["id"]
    shot = call(a, "setup_shot", "POST", "/api/v1/shots/", {"project": pid, "code": "RDF_SH010", "name": "Landing", "sequence_id": sequence}).json()["id"]
    today = date.today()

    def task(code, title, who, **extra):
        body = {"project": pid, "code": code, "title": title, "assignee": str(people[who].id), "reviewer": str(people["Supervisor"].id), "status": "In Progress", "entity_type": "Shot", "entity_id": shot, **extra}
        made = call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        return made.json()["id"]

    anim = task("RDF_SH010_ANIM", "Animation", "Ana")
    layout = task("RDF_SH010_LAYOUT", "Layout", "Ana")
    fx = task("RDF_SH010_FX", "Fx", "Ana")
    late = task("RDF_SH010_COMP", "Compositing", "Ben", due_date=str(today - timedelta(days=3)))
    call(a, "setup_milestone", "POST", "/api/v1/scheduling/milestones/", {"project_id": pid, "name": "Turnover", "due_date": str(today + timedelta(days=4)), "order": 1})

    ana, _ = sign_in_plain("ana@example.test", "Ana-Pass-Rdf!1")
    ben, _ = sign_in_plain("ben@example.test", "Ben-Pass-Rdf!1")
    lead, _ = sign_in_plain("lead@example.test", "Lead-Pass-Rdf!1")
    sup, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Rdf!1")
    for who, api in (("lead", lead), ("supervisor", sup), ("ana", ana)):
        call(api, f"me_{who}", "GET", "/api/v1/auth/me/")

    def committed(fn, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return fn(*args, **kwargs)

    def whole(key, api, path):
        resp = call(api, key, "GET", path)
        FLOW[key]["body"] = redact(resp.json())
        return resp.json()

    def submit(key, on, notes):
        with django_capture_on_commit_callbacks(execute=True):
            resp = ana.post(f"/api/v1/tasks/{on}/submit/", {"file": SimpleUploadedFile("frame.png", PNG), "notes": notes}, format="multipart")
        FLOW[key] = {"status": resp.status_code, "body": redact(resp.json())}
        assert resp.status_code == 202, resp.content
        return resp.json()["id"]

    def decide(key, version, **body):
        return committed(call, sup, key, "POST", f"/api/v1/versions/{version}/decision/", body)

    # --- CR-88: the team's week in one action ----------------------------------------------------------------------
    week = [date(2026, 12, 7) + timedelta(days=d) for d in range(3)]
    for who, api, on in (("ana", ana, anim), ("ben", ben, late)):
        for d in week:
            call(api, f"setup_log_{who}_{d}", "POST", "/api/v1/timelogs/", {"task_id": on, "duration_hours": "8", "date": str(d), "notes": "Work", "billable": True})
    call(lead, "setup_log_lead", "POST", "/api/v1/timelogs/", {"task_id": anim, "duration_hours": "2", "date": str(week[0]), "notes": "Review", "billable": False})
    rows = whole("timelogs_submitted", lead, f"/api/v1/timelogs/?project={pid}&status=Submitted&start_date={week[0]}&page_size=100")["results"]
    ids = [r["id"] for r in rows]
    committed(call, lead, "bulk_approve", "POST", "/api/v1/timelogs/bulk-approve/", {"ids": ids})
    call(lead, "bulk_approve_repeated_400", "POST", "/api/v1/timelogs/bulk-approve/", {"ids": [ids[0], ids[0]]})
    call(ana, "bulk_approve_artist_403", "POST", "/api/v1/timelogs/bulk-approve/", {"ids": ids[:1]})
    whole("ana_inbox_time", ana, "/api/v1/notifications/?kind=time_approved")

    # --- CR-89: needs attention ------------------------------------------------------------------------------------
    for n in range(1, 4):
        v = submit(f"setup_anim_v{n}", anim, f"Take {n}")
        decide(f"setup_retake_{n}", v, decision="retake", note=f"Not yet ({n})")
    waiting = submit("setup_anim_v4", anim, "Take 4")
    Version.objects.filter(pk=waiting).update(created_at=timezone.now() - timedelta(days=5))
    whole("attention", sup, f"/api/v1/projects/{pid}/attention/")
    whole("attention_one_day", sup, f"/api/v1/projects/{pid}/attention/?waiting_days=1&retakes=4")
    call(sup, "attention_out_of_bounds_400", "GET", f"/api/v1/projects/{pid}/attention/?waiting_days=31")
    call(ana, "attention_artist", "GET", f"/api/v1/projects/{pid}/attention/")

    # --- CR-91: the summaries (read while the fourth take waits) ---------------------------------------------------
    call(lead, "summary_lead", "GET", "/api/v1/notifications/summary/")
    call(sup, "summary_supervisor", "GET", "/api/v1/notifications/summary/")
    call(ana, "summary_ana", "GET", "/api/v1/notifications/summary/")

    # --- CR-90: a Dailies session ----------------------------------------------------------------------------------
    decide("setup_retake_4", waiting, decision="retake", note="Closer: the last frames")
    v_anim = submit("setup_anim_v5", anim, "Take 5")
    v_layout = submit("setup_layout_v1", layout, "Blocking")
    v_fx = submit("setup_fx_v1", fx, "Dust")
    call(ana, "setup_read_all", "POST", "/api/v1/notifications/read-all/", {})
    playlist = call(sup, "setup_playlist", "POST", "/api/v1/playlists/", {"project": pid, "name": "Thursday", "code": "RDF_THU"}).json()["id"]
    for version in (v_anim, v_layout):
        call(sup, f"setup_entry_{version}", "POST", f"/api/v1/playlists/{playlist}/add-entry/", {"version_id": version})
    decide("session_not_listed_400", v_fx, decision="keep_going", note="x", playlist_id=playlist)
    call(sup, f"setup_entry_{v_fx}", "POST", f"/api/v1/playlists/{playlist}/add-entry/", {"version_id": v_fx})
    for name, version in (("anim", v_anim), ("layout", v_layout), ("fx", v_fx)):
        call(sup, f"session_version_{name}", "GET", f"/api/v1/versions/{version}/")
    call(sup, "playlist_before", "GET", f"/api/v1/playlists/{playlist}/")
    decide("session_retake", v_anim, decision="retake", note="Heavier landing", frame_number=1012, playlist_id=playlist)
    decide("session_approve", v_layout, decision="approve", playlist_id=playlist)
    decide("session_keep_going", v_fx, decision="keep_going", note="More dust", playlist_id=playlist)
    whole("ana_inbox_during_session", ana, "/api/v1/notifications/?unread=true")
    call(sup, "playlist_detail", "GET", f"/api/v1/playlists/{playlist}/")
    call(ana, "send_notes_artist_403", "POST", f"/api/v1/playlists/{playlist}/send-notes/", {})
    committed(call, sup, "send_notes", "POST", f"/api/v1/playlists/{playlist}/send-notes/", {})
    call(sup, "send_notes_again", "POST", f"/api/v1/playlists/{playlist}/send-notes/", {})
    whole("ana_inbox_after_session", ana, "/api/v1/notifications/?unread=true")
    call(sup, "playlist_detail_after", "GET", f"/api/v1/playlists/{playlist}/")
    call(ana, "ana_preferences", "GET", "/api/v1/notifications/preferences/")
    call(ana, "mute_dailies_notes_400", "PUT", "/api/v1/notifications/preferences/", {"muted_kinds": ["dailies_notes"]})

    got = {k: v["status"] for k, v in FLOW.items()}
    print(got)
    (OUT / "production").mkdir(parents=True, exist_ok=True)
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    (OUT / "production" / "_lead_roadmap_flow.json").write_text(json.dumps(redact(kept), indent=1, sort_keys=True))
    wrong = {k: s for k, s in got.items() if k.endswith(("_400", "_403", "_404", "_409")) and s != int(k[-3:])}
    assert not wrong, wrong
    assert all(s < 300 for k, s in got.items() if not k.endswith(("_400", "_403", "_404", "_409"))), {k: s for k, s in got.items() if s >= 300}
    assert [s["reason"] for s in FLOW["bulk_approve"]["body"]["skipped"]] == ["own_time"]
    assert FLOW["ana_inbox_during_session"]["body"]["count"] == 0
    assert FLOW["playlist_detail"]["body"]["notes_waiting"] == 3
    assert FLOW["send_notes"]["body"] == {"decisions": 3, "people": 1}
    assert [r["kind"] for r in FLOW["ana_inbox_after_session"]["body"]["results"]] == ["dailies_notes"]
    assert FLOW["summary_lead"]["body"]["team_overdue"]["total"] == 1
    assert FLOW["summary_supervisor"]["body"]["review_waiting"]["over_days"] == 1
