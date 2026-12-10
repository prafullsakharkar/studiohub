"""
CR-83 (D-59, C-115): tasks and project notes ordered by priority, most urgent first.

The capture before the change, kept as the request's evidence, is ``_priority_order_cr83.json`` (alphabetical: Critical,
High, Low, Medium); this tool now writes ``_priority_order_flow.json``.

An artist's four tasks and four project notes, one of each priority (Critical, High, Medium, Low), made in the order
Low, Critical, Medium, High; then the artist's task list and the project's notes with ``ordering=priority`` and
``ordering=-priority``. Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_priority_order.py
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
MADE = ("Low", "Critical", "Medium", "High")


@pytest.mark.django_db
def test_capture_priority_order(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.tests.mfa_helpers import enable_mfa

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Pri!1")
    enable_mfa(admin)
    artist_user = _user(U, "artist@example.test", "Artist-Pass-Pri!1", "artist")
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Pri!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "PRI", "name": "Priorities", "workflow_type": "standard"}).json()["id"]
    call(a, "setup_member", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(artist_user.id), "role": "Artist"})
    for i, priority in enumerate(MADE):
        made = call(a, f"setup_task_{priority.lower()}", "POST", "/api/v1/tasks/", {"project": pid, "code": f"PRI_T{i}", "title": f"{priority} task", "assignee": str(artist_user.id), "status": "In Progress", "priority": priority})
        assert made.status_code == 201, made.content
        note = call(a, f"setup_note_{priority.lower()}", "POST", f"/api/organizations/projects/{pid}/notes/", {"subject": f"{priority} note", "content": "x", "priority": priority})
        assert note.status_code == 201, note.content

    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Pri!1")
    mine = f"/api/v1/tasks/?assignee_id={artist_user.id}&status=In%20Progress"
    up = call(artist, "tasks_by_priority", "GET", f"{mine}&ordering=priority").json()["results"]
    down = call(artist, "tasks_by_priority_desc", "GET", f"{mine}&ordering=-priority").json()["results"]
    notes = f"/api/organizations/projects/{pid}/notes/"
    n_up = call(artist, "notes_by_priority", "GET", f"{notes}?ordering=priority").json()["results"]
    n_down = call(artist, "notes_by_priority_desc", "GET", f"{notes}?ordering=-priority").json()["results"]

    urgent_first = ["Critical", "High", "Medium", "Low"]
    assert [t["priority"] for t in up] == urgent_first
    assert [t["priority"] for t in down] == urgent_first[::-1]
    assert [n["priority"] for n in n_up] == urgent_first
    assert [n["priority"] for n in n_down] == urgent_first[::-1]

    out = OUT / "production" / "_priority_order_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(redact(FLOW), indent=2, sort_keys=True) + "\n")
