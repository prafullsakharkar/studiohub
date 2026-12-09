"""
A deleted project frees the people booked on it, sample capture (CR-80): an artist is booked on a show
tomorrow and yesterday; the show is deleted, so tomorrow's booking leaves the schedule and the time is
booked on another show; the show is restored, and the booking whose time was taken stays out while a
second one comes back. Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_project_bookings.py
"""

from __future__ import annotations

import io
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_capture_identity_admin import FLOW, call, redact, sign_in_with_mfa  # noqa: E402

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])


@pytest.mark.django_db
def test_capture_project_bookings(django_user_model):
    from django.core.management import call_command
    from django.db import connection
    from django.utils import timezone

    from apps.identity.tests.mfa_helpers import enable_mfa

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=io.StringIO(), stderr=io.StringIO())

    FLOW.clear()
    U = django_user_model.objects
    admin = U.create_superuser(email="root@example.test", password="Admin-Pass-Bkg!1")
    enable_mfa(admin)
    a, _ = sign_in_with_mfa("root@example.test", "Admin-Pass-Bkg!1", admin)

    def project(code):
        return call(
            a,
            f"setup_project_{code}",
            "POST",
            "/api/v1/projects/",
            {"code": code, "name": code.title(), "workflow_type": "standard"},
        ).json()["id"]

    show, other = project("BKG"), project("ALT")

    def task(pid, code):
        body = {"project": pid, "code": code, "title": code, "status": "In Progress"}
        return call(a, f"setup_task_{code}", "POST", "/api/v1/tasks/", body).json()["id"]

    comp, light, roto = task(show, "BKG_COMP"), task(show, "BKG_LIGHT"), task(other, "ALT_ROTO")
    resource = call(
        a,
        "setup_resource",
        "POST",
        "/api/v1/scheduling/resources/",
        {"name": "Ana Comp", "code": "RES-ANA", "resource_type": "Person"},
    ).json()["id"]
    day = timezone.now().replace(hour=9, minute=0, second=0, microsecond=0)

    def book(key, task_id, start, hours=8):
        return call(
            a,
            key,
            "POST",
            "/api/v1/scheduling/schedules/",
            {
                "resource": resource,
                "task": task_id,
                "status": "Booked",
                "start_time": start.isoformat(),
                "end_time": (start + timedelta(hours=hours)).isoformat(),
            },
        )

    tomorrow = day + timedelta(days=1)
    book("book_show_tomorrow", comp, tomorrow)
    book("book_show_later", light, day + timedelta(days=2))
    book("book_show_yesterday", comp, day - timedelta(days=1))
    book("book_other_tomorrow_409", roto, tomorrow)
    schedules = f"/api/v1/scheduling/schedules/?resource={resource}&ordering=start_time"
    call(a, "schedules_before", "GET", schedules)

    # 1. deleting the show frees tomorrow's time; yesterday's booking stays
    call(a, "delete_show", "DELETE", f"/api/v1/projects/{show}/")
    call(a, "schedules_after_delete", "GET", schedules)
    book("book_other_tomorrow", roto, tomorrow)

    # 2. restoring brings back what is free; the booking whose time was taken stays out
    call(a, "restore_show", "POST", f"/api/v1/projects/{show}/restore/")
    call(a, "schedules_after_restore", "GET", schedules)

    got = {k: v["status"] for k, v in FLOW.items()}
    print(got)
    (OUT / "scheduling").mkdir(parents=True, exist_ok=True)
    kept = {k: v for k, v in FLOW.items() if not k.startswith("setup_")}
    (OUT / "scheduling" / "_project_bookings_flow.json").write_text(
        json.dumps(redact(kept), indent=1, sort_keys=True)
    )
    assert got["book_other_tomorrow_409"] == 409, got
    assert all(s < 300 for k, s in got.items() if not k.endswith("_409")), got

    def tasks_of(key):
        body = FLOW[key]["body"]
        # A bare list is kept by the capture helpers as ``{"_bare_list": True, "items": [...]}``.
        rows = body if isinstance(body, list) else body.get("results", body.get("items", []))
        return [row.get("task") or row.get("task_id") for row in rows]

    assert len(tasks_of("schedules_before")) == 3
    assert len(tasks_of("schedules_after_delete")) == 1
    assert len(tasks_of("schedules_after_restore")) == 3
