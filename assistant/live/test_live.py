"""
The assistant's reads against the real StudioHub, as people with different reach.

Runs StudioHub on a local port against the pytest test database (throwaway; the name is checked), signs each person
in through the real login, and asks through the assistant's own service. Only the model is replaced: each question
brings its action. The expected numbers are written out by hand from the seed below.

    cd backend && uv run --with "httpx>=0.28" --with "starlette>=1.0" pytest -c pyproject.toml --rootdir . \
        -p no:cacheprovider --no-cov -q ../assistant/live/test_live.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

PASSWORD = "Live-Assistant-Pass!9"  # noqa: S105
COMP, FX = "Compositing", "FX"


def seed(users) -> dict:
    from apps.identity.models import Role, UserRole
    from apps.masterdata.models import Person
    from apps.production.models import ProjectMembership, StatusHistory
    from apps.production.tests.factories import (
        ProjectFactory,
        SequenceFactory,
        ShotFactory,
        TaskFactory,
        TimelogFactory,
        VersionFactory,
    )
    from django.core.management import call_command
    from django.utils import timezone

    with open(os.devnull, "w") as quiet:
        call_command("init_platform", stdout=quiet, stderr=quiet)
    today = timezone.localdate()
    late, later = today - timedelta(days=3), today + timedelta(days=3)

    mirage, goa = ProjectFactory.create(code="MIRAGE", name="Mirage"), ProjectFactory.create(code="GOA", name="Goa")
    gone = ProjectFactory.create(code="GONE", name="Gone")
    sequence = SequenceFactory.create(project=mirage, code="SQ010")

    def person(name: str, role: str, project=None, *, ticked: bool = True, **membership):
        user = users.create_user(email=f"{name.lower()}@example.test", password=PASSWORD)
        user.is_active = True
        user.save()
        for code in (role, "ai-assistant") if ticked else (role,):
            UserRole.objects.create(user=user, role=Role.objects.get(code=code))
        Person.objects.update_or_create(user=user, defaults={"name": f"{name} Test"})
        for one in [project] if project else []:
            ProjectMembership.objects.create(user=user, project=one, status="active", role=role, **membership)
        return user

    people = {
        "Admin": person("Admin", "platform-admin", ticked=False),
        "Super": person("Super", "vfx-supervisor", mirage),
        "Lead": person("Lead", "lead-artist", mirage, department=COMP),
        "Artist": person("Artist", "artist", mirage),
        "Other": person("Other", "artist", goa),
        "Vendor": person("Vendor", "artist", mirage, vendor_id="11111111-1111-4111-8111-111111111111"),
        "Unticked": person("Unticked", "artist", mirage, ticked=False),
        "Norole": users.create_user(email="norole@example.test", password=PASSWORD),
    }

    def shot(project, code, status, **more):
        return ShotFactory.create(project=project, code=code, name=f"Shot {code}", status=status, **more)

    def task(project, code, status, department, **more):
        return TaskFactory.create(
            project=project, code=code, title=f"{code} work", status=status, department=department, **more
        )

    sh10 = shot(mirage, "SH010", "Approved", sequence=sequence)
    sh20 = shot(mirage, "SH020", "On Hold", sequence=sequence)
    shot(mirage, "SH030", "Approved", sequence=None)
    shot(goa, "GO010", "Approved", sequence=None)
    hidden = shot(gone, "GN010", "Approved", sequence=None)

    artist = people["Artist"]
    comp = task(
        mirage, "SH010_COMP", "In Progress", COMP, shot=sh10, assignee=artist, reviewer=people["Super"], due_date=late
    )
    light = task(mirage, "SH010_LGT", "Approved", "Lighting", shot=sh10, assignee=artist, due_date=late)
    task(mirage, "SH010_FX", "Not Started", FX, shot=sh10, assignee=None, due_date=late, priority="Critical")
    comp2 = task(mirage, "SH020_COMP", "Retake", COMP, shot=sh20, assignee=artist, due_date=later)
    task(mirage, "SH020_FX", "Not Started", FX, shot=sh20, assignee=None, due_date=None)
    in_goa = task(goa, "GO010_COMP", "In Progress", COMP, assignee=people["Other"], due_date=late)
    # For the figures StudioHub adds up (CR-104): days before today.
    for on, who, before, hours, status in (
        (comp, artist, 0, "3.50", "Approved"),
        (comp, artist, 0, "1.50", "Submitted"),
        (light, artist, 40, "2.00", "Approved"),
        (comp, people["Lead"], 0, "2.00", "Approved"),
        (in_goa, people["Other"], 0, "5.00", "Approved"),
    ):
        TimelogFactory.create(
            task=on, person=who, date=today - timedelta(days=before), duration_hours=Decimal(hours), status=status
        )
    for on, was, now, before in (
        (comp, "Pending Review", "Retake", 10),
        (comp2, "Pending Review", "Retake", 2),
        (light, "Pending Review", "Approved", 0),
        (in_goa, "Pending Review", "Retake", 0),
    ):
        StatusHistory.objects.create(
            project=on.project, entity_type="Task", entity_id=on.pk, entity_code=on.code,
            from_status=was, to_status=now, changed_at=timezone.now() - timedelta(days=before),
        )  # fmt: skip
    task(gone, "GN010_COMP", "In Progress", COMP, shot=hidden, due_date=late)
    VersionFactory.create(project=mirage, code="SH010_COMP_v001", status="Retake", task=comp, shot=sh10)
    VersionFactory.create(
        project=mirage,
        code="SH010_COMP_v002",
        status="Pending Review",
        task=comp,
        shot=sh10,
        version_index=2,
        version_number="v002",
    )
    VersionFactory.create(project=mirage, code="SH020_OLD_v001", status="Approved", task=None, shot=sh20)
    gone.delete()
    return {"MIRAGE": str(mirage.pk), "GOA": str(goa.pk), "task": str(comp.pk)}


TASKS = {"action": "list_tasks"}
BY_DEPARTMENT = {"action": "run_metric", "metric": "task_count", "group_by": "department"}
LATE_BY_DEPARTMENT = {"action": "run_metric", "metric": "overdue_task_count", "group_by": "department"}
ADDED = {"action": "run_metric", "group_by": "none"}
HOURS = {**ADDED, "metric": "hours_logged"}

# (what the person wrote, the action chosen, the project, person -> the answer's text or its {name: count})
CASES = [
    ("tasks", TASKS, "MIRAGE", {"Admin": 5, "Super": 5, "Lead": 2, "Artist": 5, "Other": None}),
    ("tasks", TASKS, "GOA", {"Admin": 1, "Super": None, "Lead": None, "Artist": None, "Other": 1}),
    ("my tasks", {**TASKS, "assignee": "me"}, "MIRAGE", {"Artist": 3, "Super": 0, "Lead": 0}),
    ("tasks of Artist", {**TASKS, "assignee": "Artist"}, "MIRAGE", {"Super": 3, "Lead": 2}),
    ("tasks on SH010", {**TASKS, "shot": "SH010"}, "MIRAGE", {"Super": 3}),
    ("comp tasks", {**TASKS, "department": "comp"}, "MIRAGE", {"Super": 2, "Artist": 2}),
    ("critical", {**TASKS, "priority": "Critical"}, "MIRAGE", {"Super": 1}),
    ("overdue", {**TASKS, "overdue": True}, "MIRAGE", {"Admin": 2, "Super": 2, "Lead": 1}),
    ("shots", {"action": "list_shots"}, "MIRAGE", {"Admin": 3, "Super": 3, "Artist": 3}),
    ("approved shots", {"action": "list_shots", "status": "Approved"}, "MIRAGE", {"Super": 2}),
    ("shots in SQ010", {"action": "list_shots", "sequence": "SQ010"}, "MIRAGE", {"Super": 2}),
    ("versions", {"action": "list_versions"}, "MIRAGE", {"Super": 3}),
    ("versions of SH010", {"action": "list_versions", "shot": "SH010"}, "MIRAGE", {"Super": 2}),
    ("versions of SH020", {"action": "list_versions", "shot": "SH020"}, "MIRAGE", {"Super": 1}),
    ("my reviews", {"action": "list_versions", "reviewer": "me"}, "MIRAGE", {"Super": 1, "Artist": 0}),
    ("by department", BY_DEPARTMENT, "MIRAGE", {"Super": {COMP: 2, FX: 2, "Lighting": 1}, "Lead": {COMP: 2}}),
    ("late by department", LATE_BY_DEPARTMENT, "MIRAGE", {"Super": {COMP: 1, FX: 1}, "Lead": {COMP: 1}}),
    ("shots by status", {"action": "run_metric", "metric": "shot_count", "group_by": "status"}, "MIRAGE", {"Super": {"Approved": 2, "On Hold": 1}}),
    ("shots by sequence", {"action": "run_metric", "metric": "shot_count", "group_by": "sequence"}, "MIRAGE", {"Super": {"SQ010": 2, "No sequence": 1}}),
    ("tasks in GOA", {**TASKS, "project": "GOA"}, "MIRAGE", {"Admin": 1, "Super": "I can't find a project called GOA."}),
    ("per project", {"action": "run_metric", "metric": "shot_count", "group_by": "project"}, "MIRAGE", {"Admin": {"MIRAGE": 3, "GOA": 1}, "Artist": {"MIRAGE": 3}, "Other": {"GOA": 1}}),
    # Added up by StudioHub (CR-104). Hours: approved ones, submitted ones beside them; artists see only their own.
    ("hours per person", {**HOURS, "group_by": "person"}, "MIRAGE", {"Super": {"artist@example.test": 5.5, "lead@example.test": 2.0}, "Artist": {"artist@example.test": 5.5}, "Other": None}),
    ("hours per project", {**HOURS, "group_by": "project"}, "MIRAGE", {"Admin": {"MIRAGE": 7.5, "GOA": 5.0}, "Super": {"MIRAGE": 7.5}, "Other": {"GOA": 5.0}}),
    ("hours Lead logged", {**HOURS, "person": "Lead"}, "MIRAGE", {"Super": "Lead Test's approved hours in MIRAGE, all time: 2.", "Artist": "You can see only your own logged hours, not another person's."}),
    ("retakes per department", {**ADDED, "metric": "retake_count", "group_by": "department"}, "MIRAGE", {"Super": {COMP: 2}, "Lead": {COMP: 2}, "Artist": {COMP: 2}}),
    ("retakes per project", {**ADDED, "metric": "retake_count", "group_by": "project"}, "MIRAGE", {"Admin": {"MIRAGE": 2, "GOA": 1}, "Super": {"MIRAGE": 2}}),
    ("submitted versions by status", {**ADDED, "metric": "submitted_version_count", "group_by": "status"}, "MIRAGE", {"Super": "I can't add up submitted versions by status."}),
]  # fmt: skip


def period_cases(today: date) -> list:
    """Questions over a period: the days in the sentence are worked out from today, as the assistant does."""
    from studiohub_assistant.reads import dates_of, span

    def when(period: str, words: str) -> str:
        return f"{words} ({span(*dates_of(period, today))})"

    month, week, days = (
        when("last_30_days", "in the last 30 days"),
        when("this_week", "this week"),
        when("last_7_days", "in the last 7 days"),
    )
    return [
        ("hours in the last 30 days", {**HOURS, "period": "last_30_days"}, "MIRAGE", {
            "Super": f"Approved hours in MIRAGE, {month}: 5.5. Another 1.5 are waiting for approval.",
            "Artist": f"Your approved hours in MIRAGE, {month}: 3.5. Another 1.5 are waiting for approval. You can see only your own hours.",
        }),
        ("tasks completed this week", {**ADDED, "metric": "completed_task_count", "period": "this_week"}, "MIRAGE", {"Super": f"Completed tasks in MIRAGE, {week}: 1."}),
        ("versions submitted in the last 7 days", {**ADDED, "metric": "submitted_version_count", "period": "last_7_days"}, "MIRAGE", {"Super": f"Versions submitted in MIRAGE, {days}: 3."}),
    ]  # fmt: skip


def record(client, headers: dict[str, str], ids: dict, chosen: dict) -> dict:
    """The answers the web application's tests are pinned to: docs/sync/samples/assistant/_chat_flow.json."""
    said = {
        "counts": ("How many tasks per department?", BY_DEPARTMENT),
        "list": ("Which tasks are overdue?", {**TASKS, "overdue": True}),
        "hours": ("Approved hours per person?", {**HOURS, "group_by": "person"}),
        "record": ("SH010_COMP", {}),
        "not_found": ("SH999", {}),
        "refused": ("What is the capital of Spain?", {"action": "decline"}),
    }
    flow: dict = {"_source": "assistant/live/test_live.py with ASSISTANT_CAPTURE, signed in as a vfx-supervisor"}
    conversation = None
    for name, (words, action) in said.items():
        chosen.clear()
        chosen.update(action)
        body = {"message": words, "project_id": ids["MIRAGE"], "conversation_id": conversation}
        answer = client.post("/assistant/v1/chat", json=body, headers=headers)
        flow[name] = {"request": body, "status": answer.status_code, "lines": answer.text.splitlines()}
        conversation = json.loads(flow[name]["lines"][-1]).get("conversation_id")
    flow["conversations"] = client.get("/assistant/v1/conversations", headers=headers).json()
    flow["conversation"] = client.get(f"/assistant/v1/conversations/{conversation}", headers=headers).json()
    hidden = client.get("/assistant/v1/conversations/11111111-1111-4111-8111-111111111111", headers=headers)
    flow["hidden"] = {"status": hidden.status_code, "body": hidden.json()}
    return flow


@pytest.mark.skipif("ASSISTANT_SERVE" not in os.environ, reason="only to look at it by hand")
@pytest.mark.django_db(transaction=True)
def test_serve(live_server, django_user_model):
    """Keeps the seeded StudioHub running until the file ASSISTANT_SERVE is deleted; its address is written there."""
    from django.db import connection

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    seed(django_user_model.objects)
    running = Path(os.environ["ASSISTANT_SERVE"])
    running.write_text(live_server.url.replace("localhost", "127.0.0.1"))
    while running.exists():
        time.sleep(0.5)


@pytest.mark.django_db(transaction=True)
def test_every_person_gets_what_studiohub_shows_them(live_server, django_user_model, tmp_path):
    from apps.identity.models import Role
    from apps.identity.services.rbac import RoleService
    from apps.identity.tests.mfa_helpers import enable_mfa
    from django.db import connection
    from starlette.testclient import TestClient

    from studiohub_assistant.app import create_app
    from studiohub_assistant.config import Settings
    from studiohub_assistant.model import ModelClient

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    ids = seed(django_user_model.objects)
    from django.conf import settings as django

    settings = Settings(
        api_url=live_server.url.replace("localhost", "127.0.0.1"),
        data_file=str(tmp_path / "chats"),
        people="everyone",
        time_zone=django.TIME_ZONE,  # as compose.prod.yml passes it: "last week" is the same days on both sides
    )
    chosen: dict = {}

    def model(_: httpx.Request) -> httpx.Response:
        body = {"message": {"content": json.dumps(chosen)}, "done": True, "done_reason": "stop"}
        return httpx.Response(200, text=json.dumps(body))

    def sign_in(name: str) -> dict[str, str]:
        answer = httpx.post(
            f"{live_server.url}/api/v1/auth/login/",
            json={"email": f"{name.lower()}@example.test", "password": PASSWORD},
        )
        assert answer.status_code == 200, answer.text
        return {"Authorization": f"Bearer {answer.json()['tokens']['access']}"}

    wrong: list[str] = []
    people = {
        name: sign_in(name) for name in ("Admin", "Super", "Lead", "Artist", "Other", "Vendor", "Unticked", "Norole")
    }
    with TestClient(create_app(settings, model=ModelClient(settings, transport=httpx.MockTransport(model)))) as client:

        def ask(who: str, words: str, project: str = "MIRAGE") -> dict:
            body = {"message": words, "project_id": ids[project]}
            answer = client.post("/assistant/v1/chat", json=body, headers=people[who])
            assert answer.status_code == 200, (who, answer.text)
            return json.loads(answer.text.strip().splitlines()[-1]).get("answer") or {"text": answer.text}

        offered = {who: client.get("/assistant/v1/me", headers=head).status_code for who, head in people.items()}
        # StudioHub lets a vendor do nothing before two-factor sign-in is set up; after it, the service refuses them.
        assert offered == {
            **dict.fromkeys(("Admin", "Super", "Lead", "Artist", "Other"), 204),
            "Vendor": 403,
            "Unticked": 403,
            "Norole": 403,
        }
        # A tick on Access -> People (CR-103), and clearing it, count at the next request.
        role = Role.objects.get(code="ai-assistant")
        change = {"role": role, "user": django_user_model.objects.get(email="unticked@example.test")}
        boss = django_user_model.objects.create_superuser(email="boss@example.test", password=PASSWORD)
        RoleService.assign_user(**change, actor=boss)
        assert client.get("/assistant/v1/me", headers=people["Unticked"]).status_code == 204
        RoleService.unassign_user(**change, actor=boss)
        assert client.get("/assistant/v1/me", headers=people["Unticked"]).status_code == 403
        named = settings.model_copy(update={"people": "lead@example.test"})
        with TestClient(create_app(named)) as few:
            codes = {who: few.get("/assistant/v1/me", headers=people[who]).status_code for who in ("Lead", "Admin")}
        assert codes == {"Lead": 204, "Admin": 403}
        enable_mfa(django_user_model.objects.get(email="vendor@example.test"))
        vendor = client.get("/assistant/v1/me", headers=people["Vendor"])
        assert (vendor.status_code, vendor.json()) == (403, {"error": "not_offered"})

        if capture := os.environ.get("ASSISTANT_CAPTURE"):
            Path(capture).write_text(json.dumps(record(client, people["Super"], ids, chosen), indent=1) + "\n")

        from django.utils import timezone

        for words, action, project, expected in [*CASES, *period_cases(timezone.localdate())]:
            for who, wanted in expected.items():
                chosen.clear()
                chosen.update(action)
                answer = ask(who, words, project)
                table = answer.get("table")
                if wanted is None:
                    got = None if answer["text"] == "Choose a project in the toolbar first." else answer["text"]
                elif isinstance(wanted, dict):
                    got = (
                        {row["name"]: row.get("count", row.get("value")) for row in table["rows"]}
                        if table
                        else answer["text"]
                    )
                else:
                    got = (
                        table["total"] if table else 0 if answer["text"].startswith("There are no") else answer["text"]
                    )
                if got != wanted:
                    wrong.append(f"{who} / {words} / {project}: {got!r}, expected {wanted!r} ({answer['text']})")

        for who, code, project, text in (
            ("Super", "SH010_COMP", "MIRAGE", "Task SH010_COMP (SH010_COMP work) is In Progress, assigned to"),
            ("Lead", "SH010_FX", "MIRAGE", "I can't find SH010_FX in MIRAGE."),
            ("Super", "GO010", "MIRAGE", "I can't find GO010 in MIRAGE."),
            ("Super", "SH010_COMP_v002", "MIRAGE", "Version SH010_COMP_v002 is Pending Review."),
            ("Super", "SQ010", "MIRAGE", "Sequence SQ010"),
        ):
            answer = ask(who, code, project)
            if not answer["text"].startswith(text):
                wrong.append(f"{who} / {code}: {answer['text']}")
    assert not wrong, "\n" + "\n".join(wrong)
