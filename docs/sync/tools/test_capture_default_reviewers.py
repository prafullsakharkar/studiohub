"""
Default reviewers sample capture (CR-75): a project's rules read, replaced and refused, a new task taking
its default, and filling the empty reviewers of existing tasks (dry run, then for real). Pytest test
database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_default_reviewers.py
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


@pytest.mark.django_db
def test_capture_default_reviewers(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.masterdata.models import MasterTaskType

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Rev!1")
    enable_mfa(admin)
    people = {
        "Producer": _user(U, "producer@example.test", "Producer-Pass-Rev!1", "production-admin"),
        "Supervisor": _user(U, "supervisor@example.test", "Supervisor-Pass-Rev!1", "vfx-supervisor"),
        "Lead": _user(U, "lead@example.test", "Lead-Pass-Rev!1", "vfx-supervisor"),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Rev!1", "artist"),
    }
    outsider = _user(U, "outsider@example.test", "Outsider-Pass-Rev!1", "vfx-supervisor")
    comp = MasterTaskType.objects.create(code="COMP", name="Compositing", department_name="Comp")
    MasterTaskType.objects.create(code="ANIM", name="Animation", department_name="Anim")

    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Rev!1", admin)
    pid = call(a, "setup_project", "POST", "/api/v1/projects/", {"code": "REV", "name": "Reviewers", "workflow_type": "standard"}).json()["id"]
    for role, who in people.items():
        call(a, f"setup_member_{role}", "POST", f"/api/organizations/projects/{pid}/members/", {"user_id": str(who.id), "role": role})
    producer, _ = sign_in_plain("producer@example.test", "Producer-Pass-Rev!1")
    artist, _ = sign_in_plain("artist@example.test", "Artist-Pass-Rev!1")
    url = f"/api/v1/projects/{pid}/default-reviewers/"

    def task(key, code, **body):
        return call(producer, key, "POST", "/api/v1/tasks/", {"project": pid, "code": code, "title": code, "entity_type": "Shot", **body})

    task("setup_task_comp_before", "REV_COMP_1", task_type_id=str(comp.id), assignee=str(people["Artist"].id))
    task("setup_task_plain_before", "REV_TASK_1")
    call(producer, "empty", "GET", url)
    call(producer, "apply_nothing_dry_run", "POST", f"{url}apply/", {"dry_run": True})
    rules = [
        {"task_type_id": str(comp.id), "reviewer_id": str(people["Supervisor"].id)},
        {"task_type_id": None, "reviewer_id": str(people["Lead"].id)},
    ]
    call(artist, "artist_put_403", "PUT", url, {"rules": rules})
    call(producer, "outsider_put_400", "PUT", url, {"rules": [{"task_type_id": str(comp.id), "reviewer_id": str(outsider.id)}]})
    call(producer, "duplicate_put_400", "PUT", url, {"rules": [rules[0], rules[0]]})
    call(producer, "put", "PUT", url, {"rules": rules})
    call(artist, "read_by_artist", "GET", url)
    task("task_comp_after", "REV_COMP_2", task_type_id=str(comp.id))
    task("task_plain_after", "REV_TASK_2")
    call(producer, "apply_dry_run", "POST", f"{url}apply/", {"dry_run": True})
    call(producer, "apply", "POST", f"{url}apply/", {})
    call(producer, "tasks_after", "GET", f"/api/v1/tasks/?project={pid}&page_size=100&ordering=code")

    got = {k: v["status"] for k, v in FLOW.items()}
    print(got)
    (OUT / "production").mkdir(parents=True, exist_ok=True)
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    (OUT / "production" / "_default_reviewers_flow.json").write_text(json.dumps(redact(kept), indent=1, sort_keys=True))
    wrong = {k: s for k, s in got.items() if k.endswith(("_400", "_403")) and s != int(k[-3:])}
    assert not wrong, wrong
    assert all(s < 300 for k, s in got.items() if not k.endswith(("_400", "_403"))), got
