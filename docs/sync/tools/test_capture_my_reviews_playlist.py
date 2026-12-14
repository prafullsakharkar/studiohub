"""
My Reviews' ticked rows (frontend only, after CR-93): what the playlist routes answer when a reviewer plays or keeps
the versions they ticked. No backend change; this pins the answers the page's tests read.

Project REV, supervised by Sam (VFX supervisor). Lia leads Lighting; Ben is a lighting artist. Ben submits three
lighting versions with Sam as reviewer. A second project, OTH, has one version of its own and a playlist.

Read and written as each person would:
- Sam's Assigned to me queue (three rows);
- the playlists of REV only (`?project=`), one existing (REV_PL001, holding SH010 already);
- Sam makes a playlist from two ticked rows in one call (`POST playlists/` with `entries`), and one with no code;
- Sam adds a ticked row to the existing playlist (`add-entry`), and the playlist then read again;
- a version of OTH added to REV's playlist (400), and to a new REV playlist (400, nothing made);
- Lia (lead) makes one too; Ben (artist) is refused (403).

Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_my_reviews_playlist.py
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
def test_capture_my_reviews_playlist(django_user_model, settings, tmp_path, monkeypatch, django_capture_on_commit_callbacks):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.models import Profile
    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.production.models import Playlist
    from apps.production.services import review_media as service_module

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.REVIEW_MEDIA_ENABLED = True
    monkeypatch.setattr(service_module, "enqueue", lambda media_id: None)

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Pls!1")
    enable_mfa(admin)
    people = {
        "Sam": (_user(U, "sam@example.test", "Sam-Pass-Pls!1", "vfx-supervisor"), "Supervisor", ""),
        "Lia": (_user(U, "lia@example.test", "Lia-Pass-Pls!1", "lead-artist"), "Lead", "Lighting"),
        "Ben": (_user(U, "ben@example.test", "Ben-Pass-Pls!1", "artist"), "Artist", "Lighting"),
    }
    for name, (who, _, _) in people.items():
        Profile.objects.update_or_create(user=who, defaults={"display_name": f"{name} Example"})
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Pls!1", admin)

    def project(code, name):
        pid = call(a, f"setup_project_{code}", "POST", "/api/v1/projects/", {"code": code, "name": name, "workflow_type": "standard"}).json()["id"]
        base = f"/api/organizations/projects/{pid}/members/"
        for who_name, (who, role, department) in people.items():
            added = call(a, f"setup_member_{code}_{who_name}", "POST", base, {"user_id": str(who.id), "role": role})
            assert added.status_code in (200, 201), added.content
            if department:
                patched = call(a, f"setup_department_{code}_{who_name}", "PATCH", f"{base}{added.json()['id']}/", {"department": department})
                assert patched.status_code == 200, patched.content
        sequence = call(a, f"setup_sequence_{code}", "POST", "/api/v1/sequences/", {"project": pid, "code": f"{code}_SQ010", "name": "Opening"}).json()["id"]
        return pid, sequence

    pid, sequence = project("REV", "Reviews")
    other, other_sequence = project("OTH", "Other")
    signed = {name: sign_in_plain(f"{name.lower()}@example.test", f"{name}-Pass-Pls!1")[0] for name in people}

    def submit(project_id, sequence_id, shot_code):
        shot = call(a, f"setup_{shot_code}", "POST", "/api/v1/shots/", {"project": project_id, "code": shot_code, "name": shot_code, "sequence_id": sequence_id}).json()["id"]
        body = {"project": project_id, "code": f"{shot_code}_LGT", "title": "Lighting", "department": "Lighting", "status": "In Progress", "entity_type": "Shot", "entity_id": shot, "assignee": str(people["Ben"][0].id), "reviewer": str(people["Sam"][0].id)}
        made = call(a, f"setup_{shot_code}_LGT", "POST", "/api/v1/tasks/", body)
        assert made.status_code == 201, made.content
        with django_capture_on_commit_callbacks(execute=True):
            sent = signed["Ben"].post(f"/api/v1/tasks/{made.json()['id']}/submit/", {"file": SimpleUploadedFile(f"{shot_code.lower()}.png", PNG)}, format="multipart")
        assert sent.status_code == 202, sent.content
        return sent.json()["id"]

    versions = {code: submit(pid, sequence, code) for code in ("REV_SH010", "REV_SH020", "REV_SH030")}
    elsewhere = submit(other, other_sequence, "OTH_SH010")
    existing = call(a, "setup_existing_playlist", "POST", "/api/v1/playlists/", {"project": pid, "name": "Monday dailies", "code": "REV_PL001", "entries": [{"version_id": versions["REV_SH010"]}]})
    assert existing.status_code == 201, existing.content
    existing_id = existing.json()["id"]
    assert call(a, "setup_other_playlist", "POST", "/api/v1/playlists/", {"project": other, "name": "Other dailies", "code": "OTH_PL001"}).status_code == 201

    full = {}

    def keep(key, response, status):
        assert response.status_code == status, (key, response.status_code, response.content)
        full[key] = response
        return response.json()

    sam, lia, ben = signed["Sam"], signed["Lia"], signed["Ben"]
    full["sam_me"] = call(sam, "sam_me", "GET", "/api/v1/auth/me/")
    queue = keep("sam_assigned", call(sam, "sam_assigned", "GET", f"/api/v1/versions/?project={pid}&ordering=created_at&page_size=200&to_review=mine&checked=false"), 200)
    assert [row["task_code"] for row in queue["results"]] == ["REV_SH010_LGT", "REV_SH020_LGT", "REV_SH030_LGT"]

    # The playlists of the toolbar's project only, as the picker asks for them
    listed = keep("sam_playlists", call(sam, "sam_playlists", "GET", f"/api/v1/playlists/?project={pid}&page_size=50"), 200)
    assert [row["code"] for row in listed["results"]] == ["REV_PL001"]

    # A new playlist from two ticked rows, in one call; then one without a code
    made = keep("sam_create", call(sam, "sam_create", "POST", "/api/v1/playlists/", {"project": pid, "name": "Lighting check", "code": "REV_PL002", "entries": [{"version_id": versions["REV_SH020"]}, {"version_id": versions["REV_SH030"]}]}), 201)
    assert [entry["version_id"] for entry in made["entries"]] == [versions["REV_SH020"], versions["REV_SH030"]]
    keep("sam_create_no_code", call(sam, "sam_create_no_code", "POST", "/api/v1/playlists/", {"project": pid, "name": "No code", "entries": [{"version_id": versions["REV_SH020"]}]}), 201)
    keep("sam_create_no_name", call(sam, "sam_create_no_name", "POST", "/api/v1/playlists/", {"project": pid, "code": "REV_PL009", "entries": []}), 400)

    # Adding to the existing playlist: read it first (it already holds SH010), then add the rest one by one
    before = keep("sam_existing_detail", call(sam, "sam_existing_detail", "GET", f"/api/v1/playlists/{existing_id}/"), 200)
    assert [entry["version_id"] for entry in before["entries"]] == [versions["REV_SH010"]]
    keep("sam_add_entry", call(sam, "sam_add_entry", "POST", f"/api/v1/playlists/{existing_id}/add-entry/", {"version_id": versions["REV_SH020"]}), 200)
    after = keep("sam_add_entry_again", call(sam, "sam_add_entry_again", "POST", f"/api/v1/playlists/{existing_id}/add-entry/", {"version_id": versions["REV_SH030"]}), 200)
    assert [entry["version_id"] for entry in after["entries"]] == [versions["REV_SH010"], versions["REV_SH020"], versions["REV_SH030"]]

    # Another project's version: refused on add-entry, and a create naming one makes nothing
    keep("sam_add_entry_other_project", call(sam, "sam_add_entry_other_project", "POST", f"/api/v1/playlists/{existing_id}/add-entry/", {"version_id": elsewhere}), 400)
    count = Playlist.objects.count()
    keep("sam_create_other_project", call(sam, "sam_create_other_project", "POST", "/api/v1/playlists/", {"project": pid, "name": "Mixed", "code": "REV_PL003", "entries": [{"version_id": versions["REV_SH010"]}, {"version_id": elsewhere}]}), 400)
    assert Playlist.objects.count() == count

    # Who may: the lead makes one; the artist may not make or add
    keep("lia_create", call(lia, "lia_create", "POST", "/api/v1/playlists/", {"project": pid, "name": "Lead's pick", "code": "REV_PL004", "entries": [{"version_id": versions["REV_SH030"]}]}), 201)
    keep("ben_create", call(ben, "ben_create", "POST", "/api/v1/playlists/", {"project": pid, "name": "Artist", "code": "REV_PL005", "entries": []}), 403)
    keep("ben_add_entry", call(ben, "ben_add_entry", "POST", f"/api/v1/playlists/{existing_id}/add-entry/", {"version_id": versions["REV_SH030"]}), 403)
    full["ben_me"] = call(ben, "ben_me", "GET", "/api/v1/auth/me/")
    full["lia_me"] = call(lia, "lia_me", "GET", "/api/v1/auth/me/")

    for key, resp in full.items():
        FLOW[key]["body"] = resp.json()
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    out = OUT / "production" / "_my_reviews_playlist_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(kept), indent=2, sort_keys=True) + "\n")
