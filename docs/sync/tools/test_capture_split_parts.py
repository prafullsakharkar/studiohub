"""
The parts of a split task, sample capture (CR-78): a supervisor splits a task (the parts point to it), reads
the main task's parts, links and clears a part by update, is refused a part of a part, a part on another
shot and a type change of a task with parts, and reads the badges, where a task without a type and its
parts share one. Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_split_parts.py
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
def test_capture_split_parts(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.tests.mfa_helpers import enable_mfa
    from apps.masterdata.models import MasterTaskType

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Spl!1")
    enable_mfa(admin)
    people = {
        "Supervisor": _user(
            U, "supervisor@example.test", "Supervisor-Pass-Spl!1", "vfx-supervisor"
        ),
        "Artist": _user(U, "artist@example.test", "Artist-Pass-Spl!1", "artist"),
    }
    comp_type = MasterTaskType.objects.filter(status="active").order_by(
        "name"
    ).first() or MasterTaskType.objects.create(code="comp", name="Comp", status="active")
    roto_type = MasterTaskType.objects.filter(status="active").exclude(pk=comp_type.pk).order_by(
        "name"
    ).first() or MasterTaskType.objects.create(code="roto", name="Roto", status="active")
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Spl!1", admin)
    pid = call(
        a,
        "setup_project",
        "POST",
        "/api/v1/projects/",
        {"code": "SPL", "name": "Split", "workflow_type": "standard"},
    ).json()["id"]
    for role, who in people.items():
        call(
            a,
            f"setup_member_{role}",
            "POST",
            f"/api/organizations/projects/{pid}/members/",
            {"user_id": str(who.id), "role": role},
        )
    call(
        a,
        "setup_sequence",
        "POST",
        "/api/v1/sequences/",
        {"project": pid, "code": "SPL_SQ010", "name": "Opening"},
    )
    sequence = call(a, "setup_sequences", "GET", f"/api/v1/sequences/?project={pid}").json()[
        "results"
    ][0]["id"]

    def shot(code):
        return call(
            a,
            f"setup_{code}",
            "POST",
            "/api/v1/shots/",
            {"project": pid, "code": code, "name": code, "sequence_id": sequence},
        ).json()["id"]

    sh010, sh020 = shot("SPL_SH010"), shot("SPL_SH020")

    def task(code, title, task_type, on=sh010, status="In Progress"):
        body = {
            "project": pid,
            "code": code,
            "title": title,
            "assignee": str(people["Artist"].id),
            "status": status,
            "entity_type": "Shot",
            "entity_id": on,
            "task_type_id": str(task_type.pk) if task_type else None,
        }
        return call(a, f"setup_{code}", "POST", "/api/v1/tasks/", body).json()["id"]

    main = task("SPL_SH010_COMP", "Comp", comp_type)
    paint = task("SPL_SH010_PAINT", "Paint", None)
    other = task("SPL_SH020_COMP", "Comp", comp_type, on=sh020)
    supervisor, _ = sign_in_plain("supervisor@example.test", "Supervisor-Pass-Spl!1")

    def part(code, title, split_from, task_type=comp_type, on=sh010):
        return {
            "code": code,
            "data": {
                "title": title,
                "entity_type": "Shot",
                "entity_id": on,
                "task_type_id": str(task_type.pk) if task_type else None,
                "assignee": str(people["Artist"].id),
                "split_from": split_from,
            },
        }

    # 1. the Split dialog: every part points to the main task, all or nothing
    split = call(
        supervisor,
        "split_bulk_create",
        "POST",
        "/api/v1/tasks/bulk-create/",
        {
            "project_id": pid,
            "atomic": True,
            "items": [
                part("SPL_SH010_COMP_FG", "Comp · FG", main),
                part("SPL_SH010_COMP_BG", "Comp · BG", main),
            ],
        },
    ).json()
    fg = next(
        row["id"]
        for row in split["results"]
        if row.get("code", "").endswith("_FG")
        or row.get("entity", {}).get("code", "").endswith("_FG")
    )
    call(
        supervisor,
        "split_part_of_part_refused",
        "POST",
        "/api/v1/tasks/bulk-create/",
        {
            "project_id": pid,
            "atomic": True,
            "items": [part("SPL_SH010_COMP_FG_A", "Comp · FG · A", fg)],
        },
    )
    call(supervisor, "task_main", "GET", f"/api/v1/tasks/{main}/")
    call(supervisor, "task_part", "GET", f"/api/v1/tasks/{fg}/")
    call(supervisor, "parts_list", "GET", f"/api/v1/tasks/?split_from={main}&ordering=code")
    call(supervisor, "parts_list_malformed", "GET", "/api/v1/tasks/?split_from=nope")

    # 2. a single create and an update
    call(
        supervisor,
        "create_part_on_another_shot_400",
        "POST",
        "/api/v1/tasks/",
        {
            "project": pid,
            **part("SPL_SH020_COMP_X", "Comp · X", main, on=sh020)["data"],
            "code": "SPL_SH020_COMP_X",
        },
    )
    call(
        supervisor,
        "create_part_unknown_400",
        "POST",
        "/api/v1/tasks/",
        {
            "project": pid,
            **part("SPL_SH010_COMP_Y", "Comp · Y", str(uuid.uuid4()))["data"],
            "code": "SPL_SH010_COMP_Y",
        },
    )
    call(
        supervisor,
        "create_paint_part",
        "POST",
        "/api/v1/tasks/",
        {
            "project": pid,
            **part("SPL_SH010_PAINT_A", "Paint · A", paint, task_type=None)["data"],
            "code": "SPL_SH010_PAINT_A",
            "status": "Not Started",
        },
    )
    call(
        supervisor,
        "update_link_another_shot_400",
        "PATCH",
        f"/api/v1/tasks/{other}/",
        {"split_from": main},
    )
    call(
        supervisor,
        "update_type_with_parts_400",
        "PATCH",
        f"/api/v1/tasks/{main}/",
        {"task_type_id": str(roto_type.pk)},
    )
    call(supervisor, "update_clear", "PATCH", f"/api/v1/tasks/{fg}/", {"split_from": None})
    call(supervisor, "update_link", "PATCH", f"/api/v1/tasks/{fg}/", {"split_from": main})

    # 3. the badges: one per type, and one per typeless main task with its parts
    call(
        supervisor,
        "type_status",
        "GET",
        f"/api/v1/tasks/type-status/?entity_type=Shot&entity_ids={sh010},{sh020}",
    )

    got = {k: v["status"] for k, v in FLOW.items()}
    print(got)
    (OUT / "production").mkdir(parents=True, exist_ok=True)
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    (OUT / "production" / "_split_parts_flow.json").write_text(
        json.dumps(redact(kept), indent=1, sort_keys=True)
    )
    wrong = {k: s for k, s in got.items() if k.endswith(("_400", "_403")) and s != int(k[-3:])}
    assert not wrong, wrong
    assert all(s < 300 for k, s in got.items() if not k.endswith(("_400", "_403"))), got
    assert split["committed"] is True, split
    assert FLOW["split_part_of_part_refused"]["body"]["committed"] is False
