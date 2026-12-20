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
    VersionFactory.create(project=mirage, code="SH010_COMP_v001", status="Retake", task=comp, shot=sh10, artist=artist)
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
    # What the action has no field for: StudioHub's rows are picked by code, or it is said.
    ("unassigned tasks", TASKS, "MIRAGE", {"Admin": 2, "Super": 2, "Lead": 0, "Artist": 2}),
    ("tasks that are not approved", TASKS, "MIRAGE", {"Super": 4, "Lead": 2}),
    ("how many shots are not approved", {**ADDED, "metric": "shot_count", "status": "Not Started"}, "MIRAGE", {"Super": "There is 1 unapproved shot in MIRAGE."}),
    ("my tasks in SQ010", {**TASKS, "assignee": "me"}, "MIRAGE", {"Artist": 3, "Super": 0}),
    ("tasks in progress or in retake", {**TASKS, "status": "In Progress"}, "MIRAGE", {"Super": 2}),
    ("my versions", {"action": "list_versions", "reviewer": "me"}, "MIRAGE", {"Artist": 1, "Super": 0}),
    ("versions by Artist", {"action": "list_versions", "reviewer": "Artist"}, "MIRAGE", {"Super": 1}),
    ("hours on SQ010", HOURS, "MIRAGE", {"Super": "Approved hours in sequence SQ010 in MIRAGE, all time: 7.5. Another 1.5 are waiting for approval."}),
    ("hours on SH010", HOURS, "MIRAGE", {"Super": "I can't add that up for one shot, only for a sequence, a department, a person or the whole project."}),
    ("log 2 hours for Lead on SH010_COMP", {"action": "log_time", "task": "SH010_COMP", "hours": 2, "note": "for Lead"}, "MIRAGE", {"Super": "I can log only your own time, not Lead Test's.", "Artist": "I can log only your own time, not Lead Test's."}),
]  # fmt: skip


def period_cases(today: date) -> list:
    """Questions over a period: the days in the sentence are worked out from today, as the assistant does."""
    from studiohub_assistant.reads import dates_of, span

    def when(period: str, words: str) -> str:
        return f"{words} ({span(*dates_of(period, today))})"

    late, later = today - timedelta(days=3), today + timedelta(days=3)  # as in ``seed``: three tasks and one
    monday = today - timedelta(days=today.weekday())
    due = {at: sum(n for day, n in ((late, 3), (later, 1)) if 0 <= (day - monday).days - at < 7) for at in (0, 7)}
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
        ("tasks due this week", TASKS, "MIRAGE", {"Super": due[0]}),
        ("tasks due next week", TASKS, "MIRAGE", {"Super": due[7]}),
    ]  # fmt: skip


# Pages whose steps each role can carry out, and pages it is told are beyond it.
GUIDE = [
    (
        "Artist",
        ("submit-sequence", "log-time", "change-status", "add-note"),
        ("assign", "approve-time", "decide", "sign-off", "give-role"),
    ),
    ("Lead", ("assign", "split-task", "approve-time", "pass-on", "my-team"), ("sign-off", "reopen", "give-role")),
    ("Super", ("sign-off", "reopen", "decide", "assign", "publish"), ("give-role",)),
    ("Admin", ("give-role", "add-member"), ()),
]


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

    page = {"page": "none"}

    def model(request: httpx.Request) -> httpx.Response:
        # The guide's page is a question of its own, told apart by what it may be answered with.
        picks = "page" in json.loads(request.content)["format"].get("properties", {})
        body = {"message": {"content": json.dumps(page if picks else chosen)}, "done": True, "done_reason": "stop"}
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

        # The guide (phase 5): what each role is told it can do is what StudioHub lets it do.
        chosen.clear()
        chosen.update({"action": "search_help", "query": "help"})
        guided: dict = {"_source": "assistant/live/test_live.py with ASSISTANT_CAPTURE_GUIDE: phase 5, the user guide"}
        for who, opens, locked in GUIDE:
            for page["page"] in (*opens, *locked):
                answer = ask(who, f"how do I {page['page']}?")
                guided.setdefault("locked" if page["page"] in locked else "open", answer)
                if (answer["link"] is None) != (page["page"] in locked):
                    wrong.append(f"{who} / guide {page['page']}: {'open' if answer['link'] else 'locked'}")
        page["page"] = "none"
        guided["nothing"] = ask("Artist", "how do I print a call sheet?")
        if capture := os.environ.get("ASSISTANT_CAPTURE_GUIDE"):
            Path(capture).write_text(json.dumps(guided, indent=1, ensure_ascii=False) + "\n")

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


STATUS = {"action": "set_task_status"}


class Desk:
    """People signed in to the running StudioHub, asking through the assistant, with the model's choice given."""

    def __init__(self, live_server, users, tmp_path, **more) -> None:
        from django.conf import settings as django
        from django.db import connection
        from starlette.testclient import TestClient

        from studiohub_assistant.app import create_app
        from studiohub_assistant.config import Settings
        from studiohub_assistant.model import ModelClient

        assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
        self.ids = seed(users)
        settings = Settings(
            api_url=live_server.url.replace("localhost", "127.0.0.1"),
            data_file=str(tmp_path / "chats"),
            people="everyone",
            time_zone=django.TIME_ZONE,
            **more,
        )
        self._steps: list[dict] = []  # what the model writes after its choice, one after the other
        self.last_lines: list[str] = []
        self._chosen: dict = {}
        self._url = live_server.url
        self.people = {name: self._sign_in(name) for name in ("Super", "Lead", "Artist", "Other")}
        self.client = TestClient(
            create_app(settings, model=ModelClient(settings, transport=httpx.MockTransport(self._model)))
        )

    def _model(self, request: httpx.Request) -> httpx.Response:
        said = json.loads(request.content)
        chosen = self._chosen
        if "page" in said["format"].get("properties", {}):
            chosen = {"page": "none"}
        elif self._steps and "looking things up" in said["messages"][0]["content"]:
            chosen = self._steps.pop(0)
        body = {"message": {"content": json.dumps(chosen)}, "done": True, "done_reason": "stop"}
        return httpx.Response(200, text=json.dumps(body))

    def _sign_in(self, name: str) -> dict[str, str]:
        answer = httpx.post(
            f"{self._url}/api/v1/auth/login/",
            json={"email": f"{name.lower()}@example.test", "password": PASSWORD},
        )
        assert answer.status_code == 200, answer.text
        return {"Authorization": f"Bearer {answer.json()['tokens']['access']}"}

    def offer(self, who: str, words: str, action: dict, project: str = "MIRAGE", **more) -> dict:
        self._chosen = dict(action)
        body = {"message": words, "project_id": self.ids[project], **more}
        answer = self.client.post("/assistant/v1/chat", json=body, headers=self.people[who])
        assert answer.status_code == 200, (who, answer.text)
        self.last_lines = answer.text.strip().splitlines()
        return json.loads(self.last_lines[-1])

    def further(self, who: str, words: str, *steps: dict, project: str = "MIRAGE", **more) -> dict:
        """A question the first choice finds nothing for, and the steps the model then writes."""
        self._steps = list(steps)
        offered = self.offer(who, words, {"action": "search_help", "query": words[:40]}, project, **more)
        assert not self._steps, (who, words, self._steps)
        return offered

    def press(self, who: str, offered: dict, choice: str = "confirm") -> httpx.Response:
        return self.client.post(f"/assistant/v1/changes/{offered['proposal_id']}/{choice}", headers=self.people[who])

    def outcome(self, who: str, words: str, action: dict, project: str = "MIRAGE") -> tuple[str, str]:
        offered = self.offer(who, words, action, project)
        if "proposal_id" not in offered:
            return "no card", offered["answer"]["text"]
        card = self.press(who, offered).json()["answer"]["card"]
        return card["state"], card["result"]


@pytest.mark.django_db(transaction=True)
def test_changes_go_through_studiohubs_own_rules(live_server, django_user_model, tmp_path):
    """
    Phase 4: each change is made only on Confirm, once, as the person, and StudioHub's own rules decide.

    The artist may move only their own task, and not to Approved (CR-81, D-47); a lead narrowed to Compositing
    does not see FX tasks; a supervisor may assign and approve. Each outcome is read back from the database.
    """
    from apps.production.models import ProjectNote, Task, Timelog
    from django.utils import timezone

    desk = Desk(live_server, django_user_model.objects, tmp_path)
    people, offer, press, outcome = desk.people, desk.offer, desk.press, desk.outcome
    flow: dict = {"_source": "assistant/live/test_live.py with ASSISTANT_CAPTURE: phase 4, changes"}

    def status(code: str) -> str:
        return Task.objects.get(code=code).status

    with desk.client as client:
        # The artist's own task, to Pending Review: made. The card first, and nothing before Confirm.
        offered = offer("Artist", "move SH010_COMP to pending review", {**STATUS, "task": "SH010_COMP", "status": "Pending Review"})  # fmt: skip
        assert offered["answer"]["card"]["rows"] == [["Status", "In Progress", "Pending Review"]]
        assert status("SH010_COMP") == "In Progress"
        assert press("Super", offered).status_code == 404, "another person cannot confirm it"
        confirmed = press("Artist", offered)
        assert confirmed.json()["answer"]["card"]["result"] == "SH010_COMP is now Pending Review."
        assert status("SH010_COMP") == "Pending Review"
        flow["status"] = {"offered": offered, "confirmed": confirmed.json()}

        # On to Approved: the artist lacks task.approve, so StudioHub refuses, in its own words.
        state, said = outcome("Artist", "approve SH010_COMP", {**STATUS, "task": "SH010_COMP", "status": "Approved"})
        assert (state, status("SH010_COMP")) == ("refused", "Pending Review")
        assert said.startswith("StudioHub refused: ") and "task.approve" in said, said
        flow["refused"] = said

        # Assigning a task that is not theirs: refused for the artist, made for the supervisor.
        assign = {"action": "assign_task", "task": "SH020_FX", "person": "Artist"}
        state, said = outcome("Artist", "assign SH020_FX to me", {**assign, "person": "me"})
        assert state == "refused" and Task.objects.get(code="SH020_FX").assignee is None, said
        assert outcome("Super", "assign SH020_FX to Artist", assign) == ("done", "SH020_FX is now assigned to Artist Test.")  # fmt: skip
        assert Task.objects.get(code="SH020_FX").assignee.email == "artist@example.test"

        # The supervisor approves what the artist sent for review.
        assert (
            outcome("Super", "approve SH010_COMP", {**STATUS, "task": "SH010_COMP", "status": "Approved"})[0] == "done"
        )
        assert status("SH010_COMP") == "Approved"

        # Time, pressed twice: logged once, as the artist, for today, waiting for approval as on the screen.
        offered = offer("Artist", "log 2 hours on SH020_COMP", {"action": "log_time", "task": "SH020_COMP", "hours": 2})
        first, again = press("Artist", offered).json(), press("Artist", offered).json()
        assert first == again and first["answer"]["card"]["state"] == "done"
        logged = Timelog.objects.filter(task__code="SH020_COMP", person__email="artist@example.test")
        assert [(str(one.duration_hours), one.date, one.status) for one in logged] == [("2.00", timezone.localdate(), "Submitted")]  # fmt: skip
        flow["time"] = {"offered": offered, "confirmed": first}

        # For another day: the model copies it into the note, and code reads it from the words.
        yesterday = {"action": "log_time", "task": "SH020_COMP", "hours": 1, "note": "yesterday"}
        assert outcome("Artist", "log 1 hour on SH020_COMP yesterday", yesterday)[0] == "done"
        one = logged.get(duration_hours=1)
        assert (one.date, one.status, one.notes) == (timezone.localdate() - timedelta(days=1), "Submitted", "")

        # A note, on the task and its shot.
        note = {"action": "add_note", "record": "SH020_COMP", "text": "the matte edge flickers at frame 1012"}
        assert outcome("Artist", "note on SH020_COMP: the matte edge flickers at frame 1012", note)[0] == "done"
        made = ProjectNote.objects.get(subject="the matte edge flickers at frame 1012")
        assert made.task.code == "SH020_COMP" and [link.entity_type for link in made.links.all()] == ["Shot"]

        # The lead, narrowed to Compositing, does not see FX tasks: no card. Their own department's task moves.
        state, said = outcome("Lead", "start SH010_FX", {**STATUS, "task": "SH010_FX", "status": "In Progress"})
        assert (state, said) == ("no card", "I can't find task SH010_FX in MIRAGE.")
        assert outcome("Lead", "SH020_COMP back to in progress", {**STATUS, "task": "SH020_COMP", "status": "In Progress"})[0] == "done"  # fmt: skip

        # Another project's person: the project is not open to them, so nothing is offered.
        assert (
            outcome("Other", "start SH010_FX", {**STATUS, "task": "SH010_FX", "status": "In Progress"})[0] == "no card"
        )

        # The record moved on under the card: nothing written, a new card from what it says now.
        offered = offer("Super", "start SH010_FX", {**STATUS, "task": "SH010_FX", "status": "In Progress"})
        Task.objects.filter(code="SH010_FX").update(status="Retake")
        changed = press("Super", offered).json()
        assert status("SH010_FX") == "Retake"
        assert changed["answer"]["card"]["rows"] == [["Status", "Retake", "In Progress"]] and changed["proposal_id"]
        cancelled = client.post(f"/assistant/v1/changes/{changed['proposal_id']}/cancel", headers=people["Super"])
        assert cancelled.json()["answer"]["card"]["state"] == "cancelled" and status("SH010_FX") == "Retake"
        flow["changed"] = changed
        flow["cancelled"] = cancelled.json()

    if capture := os.environ.get("ASSISTANT_CAPTURE_CHANGES"):
        Path(capture).write_text(json.dumps(flow, indent=1) + "\n")


@pytest.mark.django_db(transaction=True)
def test_several_records_at_once_go_through_studiohubs_own_rules(live_server, django_user_model, tmp_path):
    """
    One card for several records: StudioHub's dry run says before Confirm what each person may do, Confirm writes all
    of them or none, and new records are whole ones.
    """
    from apps.audit.models import AuditLog
    from apps.masterdata.models import MasterTaskType
    from apps.production.models import Asset, Sequence, Shot, StatusHistory, Task
    from apps.production.tests.factories import TaskFactory

    desk = Desk(live_server, django_user_model.objects, tmp_path)
    offer, press, outcome = desk.offer, desk.press, desk.outcome
    for code, name in (("comp", COMP), ("roto", "Roto")):
        MasterTaskType.objects.update_or_create(code=code, defaults={"name": name, "status": "active"})
    flow: dict = {"_source": "assistant/live/test_live.py with ASSISTANT_CAPTURE_BULK: several records in one change"}

    def statuses(*codes: str) -> list[str]:
        return [Task.objects.get(code=code).status for code in codes]

    def rows(offered: dict) -> list[str]:
        return [row[0] for row in (offered["answer"]["card"] or {"rows": []})["rows"]]

    def left_out(offered: dict) -> dict[str, str]:
        return dict(offered["answer"]["card"]["left_out"])

    def many(**new) -> dict:
        return {"action": "change_many", "kind": "task", **new}

    with desk.client:
        # An artist: their own task is on the card, the others are left out with StudioHub's reason.
        words = "set SH010_COMP, SH010_FX and SH020_FX to pending review"
        offered = offer("Artist", words, many(status="Pending Review"))
        assert rows(offered) == ["SH010_COMP"] and set(left_out(offered)) == {"SH010_FX", "SH020_FX"}, offered
        assert statuses("SH010_COMP", "SH010_FX") == ["In Progress", "Not Started"], "the dry run wrote nothing"
        assert not StatusHistory.objects.filter(entity_code="SH010_COMP", to_status="Pending Review").exists()
        flow["left_out"] = offered
        assert press("Super", offered).status_code == 404, "another person cannot confirm it"
        assert press("Artist", offered).json()["answer"]["card"]["state"] == "done"
        assert statuses("SH010_COMP", "SH010_FX", "SH020_FX") == ["Pending Review", "Not Started", "Not Started"]
        assert outcome("Artist", "start all roto tasks", many(status="In Progress")) == ("no card", "There are no Roto tasks in MIRAGE to change.")  # fmt: skip
        # Assigning, a priority and a date are not the artist's: no card at all.
        for new in ({"person": "Artist"}, {"priority": "High"}, {"due": "2 Mar 2030"}):
            words = (
                f"set my tasks to {next(iter(new.values()))}"
                if "person" not in new
                else "assign all my tasks to Artist"
            )
            state, said = outcome("Artist", words, many(**new))
            assert state == "no card", (new, said)
        assert outcome("Artist", "create shots SH040 to SH060 in SQ010", {"action": "create_records", "kind": "shot"}) == (
            "no card", "You can't add shots in StudioHub, so I can't do it for you.",
        )  # fmt: skip

        # The lead, narrowed to Compositing, reaches only those; StudioHub refuses them the approval.
        assert "SH010_FX" in outcome("Lead", "start SH010_FX and SH020_COMP", many(status="In Progress"))[1]
        offered = offer("Lead", "set all tasks in SQ010 to high", many(priority="High"))
        assert rows(offered) == ["SH010_COMP", "SH020_COMP"]
        assert outcome("Lead", "approve all pending review tasks", many(status="Approved"))[0] == "no card"
        assert outcome("Other", "approve SH010_COMP and SH020_COMP", many(status="Approved"))[0] == "no card"

        # The supervisor: described by department and "unassigned", then by "these", pressed twice.
        offered = offer("Super", "assign all unassigned fx tasks in SQ010 to Artist", many(person="Artist"))
        assert offered["answer"]["card"]["rows"] == [
            [code, "Nobody", "Artist Test"] for code in ("SH010_FX", "SH020_FX")
        ]
        before = AuditLog.objects.count()
        first, again = press("Super", offered), press("Super", offered)
        assert (
            first.json() == again.json()
            and first.json()["answer"]["card"]["result"] == "2 tasks are now assigned to Artist Test."
        )
        assert AuditLog.objects.count() > before
        assert {task.assignee.email for task in Task.objects.filter(code__endswith="_FX")} == {"artist@example.test"}
        flow["assigned"] = {"offered": offered, "confirmed": first.json()}
        offered = offer("Super", "set the due date of these to 2 Mar 2030", many(due="2 Mar 2030"), conversation_id=offered["conversation_id"])  # fmt: skip
        assert press("Super", offered).json()["answer"]["card"]["state"] == "done"
        assert {str(task.due_date) for task in Task.objects.filter(code__endswith="_FX")} == {"2030-03-02"}

        # One moved on under the card: none is written.
        offered = offer("Super", "set SH010_FX and SH020_FX to in progress", many(status="In Progress"))
        Task.objects.filter(code="SH020_FX").update(status="Retake")
        card = press("Super", offered).json()["answer"]["card"]
        assert card["state"] == "changed" and statuses("SH010_FX", "SH020_FX") == ["Not Started", "Retake"], card
        flow["changed"] = card["result"]

        # Shots: one with open tasks can't be approved (CR-87), and StudioHub says so before Confirm.
        state, said = outcome("Super", "approve shots SH010 and SH020", {**many(status="Approved"), "kind": "shot"})
        assert state == "no card" and Shot.objects.get(code="SH020").status == "On Hold", said

        # New ones, by somebody who may: whole codes, in their sequence, then tasks on them, then once more.
        desk.people["Admin"] = desk._sign_in("Admin")
        from apps.identity.models import Role, UserRole

        admin = django_user_model.objects.get(email="admin@example.test")
        UserRole.objects.create(user=admin, role=Role.objects.get(code="ai-assistant"))
        make = {"action": "create_records", "kind": "shot", "names": "SH040 to SH060"}
        offered = offer("Admin", "create shots SH040 to SH060 in SQ010, step 10", make)
        codes = ["MIRAGE_SH040", "MIRAGE_SH050", "MIRAGE_SH060"]
        assert rows(offered) == codes and not Shot.objects.filter(code__in=codes).exists()
        confirmed = press("Admin", offered).json()
        assert confirmed["answer"]["card"]["result"] == "Created 3 shots in SQ010."
        assert [shot.sequence.code for shot in Shot.objects.filter(code__in=codes)] == ["SQ010"] * 3
        flow["created"] = {"offered": offered, "confirmed": confirmed}
        state, said = outcome("Admin", "create shots SH040 to SH060 in SQ010, step 10", make)
        assert state == "no card" and "already exists" in said, said
        make = {"action": "create_records", "kind": "task", "names": "comp and roto"}
        assert outcome("Admin", "create comp and roto tasks for SH040 to SH060", make) == ("done", "Created 6 tasks.")
        made = Task.objects.get(code="MIRAGE_SH040_COMP")
        assert (made.title, made.shot.code, made.task_type.code) == (COMP, "MIRAGE_SH040", "comp")
        offered = offer("Admin", "create comp tasks for SH040", {**make, "names": "comp"})
        assert "already has a Compositing task" in offered["answer"]["text"]
        assert outcome("Admin", "add sequences SQ020 and SQ030", {**make, "kind": "sequence", "names": "SQ020, SQ030"})[0] == "done"  # fmt: skip
        assert Sequence.objects.filter(code__in=["MIRAGE_SQ020", "MIRAGE_SQ030"]).count() == 2
        assert outcome("Admin", "create the props Sword and Magic Shield", {**make, "kind": "asset", "names": "Sword, Magic Shield"})[0] == "done"  # fmt: skip
        assert Asset.objects.get(code="MIRAGE_MAGIC_SHIELD").category == "Prop"

        # The most one card takes, written in one go and well inside the time the assistant waits.
        shot, roto = Shot.objects.get(code="SH020"), MasterTaskType.objects.get(code="roto")
        for n in range(50):
            TaskFactory.create(project=shot.project, code=f"MANY_{n:03d}", title="x", status="Not Started", department="Paint", task_type=roto, shot=shot)  # fmt: skip
        offered = offer("Super", "set all roto tasks on SH020 that are not started to in progress", many(status="In Progress"))  # fmt: skip
        assert len(rows(offered)) == 50, offered["answer"]["text"]
        began = time.monotonic()
        assert press("Super", offered).json()["answer"]["card"]["result"] == "50 tasks are now In Progress."
        print(f"\n50 tasks written in {time.monotonic() - began:.1f} s")
        assert time.monotonic() - began < 15

    if capture := os.environ.get("ASSISTANT_CAPTURE_BULK"):
        Path(capture).write_text(json.dumps(flow, indent=1) + "\n")


@pytest.mark.django_db(transaction=True)
def test_a_file_in_the_chat_creates_and_changes_records(live_server, django_user_model, tmp_path):
    """
    A spreadsheet's rows through StudioHub's own checks: what is wrong with each, then the corrected file on one card.

    With ASSISTANT_CAPTURE_FILE the answers are kept for the web application's tests (_file_flow.json).
    """
    from apps.identity.models import Role, UserRole
    from apps.masterdata.models import MasterTaskType
    from apps.production.models import Episode, Shot, Task
    from apps.production.tests.factories import ProjectFactory

    desk = Desk(live_server, django_user_model.objects, tmp_path)
    MasterTaskType.objects.update_or_create(code="comp", defaults={"name": COMP, "status": "active"})
    series = ProjectFactory.create(code="SERIES", name="Series", workflow_type="episodic")
    desk.ids["SERIES"] = str(series.id)
    flow: dict = {"_source": "assistant/live/test_live.py with ASSISTANT_CAPTURE_FILE: a file of records in the chat"}

    def send(who: str, words: str, *lines: str, project: str = "MIRAGE", name: str = "shots.xlsx", **more) -> dict:
        file = {"name": name, "rows": [{"row": n, "cells": line.split(",")} for n, line in enumerate(lines, 1) if line]}
        return desk.offer(who, words, {}, project, file=file, **more)

    def wrong(offered: dict) -> list[tuple]:
        assert offered["answer"]["card"] is None, offered
        return [(row["row"], row["column"], row["why"]) for row in offered["answer"]["table"]["rows"]]

    def result(who: str, offered: dict) -> tuple[str, str]:
        assert offered["answer"]["card"], offered["answer"]
        card = desk.press(who, offered).json()["answer"]["card"]
        return card["state"], card["result"]

    with desk.client:
        desk.people["Admin"] = desk._sign_in("Admin")
        admin = django_user_model.objects.get(email="admin@example.test")
        UserRole.objects.create(user=admin, role=Role.objects.get(code="ai-assistant"))
        before = Shot.objects.count()

        # Every wrong row with its number: what the assistant sees itself, and what only StudioHub knows.
        words = "create these shots, and update the ones that exist"
        head = "Code,Name,Sequence,Frame in,Frame out,Status"
        offered = send(
            "Admin", words, head,
            "SH020,Alley,,1001,1080,In Progress", "SH300,Rooftop,SQ999,1001,1050,", "",
            "SH310,Roof edge,SQ010,1050,1001,", "SH 320,Space,SQ010,,,", "SH330,Street,SQ010,12a,,Nearly done",
        )  # fmt: skip
        found = wrong(offered)
        assert {(row, column) for row, column, _ in found} >= {(3, "sequence"), (7, "frame_in"), (7, "status")}, found
        assert {row for row, _, _ in found} >= {3, 5, 7} and 2 not in {row for row, _, _ in found}, found
        assert Shot.objects.count() == before and Shot.objects.get(code="SH020").status == "On Hold"
        flow["to_correct"] = offered

        # The corrected file, in the same conversation: one card, one Confirm, both parts.
        offered = send(
            "Admin", words, head,
            "SH020,Alley,,1001,1080,In Progress", "SH300,Rooftop,sq010,1001,1050,", "SH310,Roof edge,SQ010,1001,1001,Not Started",
            conversation_id=offered["conversation_id"],
        )  # fmt: skip
        assert [row[0] for row in offered["answer"]["card"]["rows"]] == ["SH020", "MIRAGE_SH300", "MIRAGE_SH310"]
        assert Shot.objects.count() == before, "the dry run wrote nothing"
        assert desk.press("Super", offered).status_code == 404, "another person cannot confirm it"
        confirmed = desk.press("Admin", offered).json()
        card = confirmed["answer"]["card"]
        assert (card["state"], card["result"]) == ("done", "Created 2 shots. Changed 1 shot.")
        flow["offered"], flow["confirmed"] = offered, confirmed
        shot = Shot.objects.get(code="SH020")
        assert (shot.name, shot.status, shot.frame_in, shot.frame_out) == ("Alley", "In Progress", 1001, 1080)
        assert Shot.objects.get(code="MIRAGE_SH300").sequence.code == "SQ010"
        # The same file again says nothing new.
        offered = send("Admin", words, head, "SH020,Alley,,1001,1080,In Progress", "SH300,Rooftop,SQ010,1001,1050,")
        assert "there is nothing to change" in offered["answer"]["text"], offered["answer"]

        # Tasks on shots, then their hours and dates; episodes of an episodic project.
        offered = send("Admin", "create these tasks", "code,title,entity,task_type,due_date,estimated_hours", "T1,Keys,SH020,comp,2030-01-31,7.5", "T2,Gate,SH300,Compositing,,", name="tasks.csv")  # fmt: skip
        assert result("Admin", offered) == ("done", "Created 2 tasks.")
        made = Task.objects.get(code="MIRAGE_T1")
        assert (made.shot.code, made.task_type.code, str(made.due_date), str(made.estimated_hours)) == ("SH020", "comp", "2030-01-31", "7.50")  # fmt: skip
        offered = send("Admin", "update these tasks", "code,title,estimated_hours", "T1,Keys,7.5", "T2,Gate,12")
        assert [row[0] for row in offered["answer"]["card"]["rows"]] == ["MIRAGE_T2"], "T1 says that already"
        assert result("Admin", offered) == ("done", "Changed 1 task.")
        offered = send("Admin", "import these episodes", "code,name,season_number,air_date", "EP1,Pilot,1,2030-02-01", "EP2,Second,1,", project="SERIES")  # fmt: skip
        assert result("Admin", offered) == ("done", "Created 2 episodes.")
        offered = send("Admin", "import these episodes", "code,name,air_date", "EP1,The pilot,2030-02-08", project="SERIES")  # fmt: skip
        assert result("Admin", offered) == ("done", "Changed 1 episode.")
        assert str(Episode.objects.get(code="SERIES_EP1").air_date) == "2030-02-08"
        offered = send("Admin", "import these sequences", "code,name,episode", "SQ1,Open,EP1", project="SERIES")
        assert result("Admin", offered) == ("done", "Created 1 sequence.")
        offered = send("Admin", "import these assets", "code,name,category", "GATE,Gate,prop", "WALL,,Prop")
        assert [one[0] for one in wrong(offered)] == [3], "StudioHub wants a name for an asset"

        # An artist may change their own task's status and nothing else, from a file as from the chat.
        offered = send("Artist", "create these shots", head, "SH400,Moat,SQ010,,,")
        assert offered["answer"]["text"] == "You can't add shots in StudioHub, so I can't do it for you."
        offered = send("Artist", "update these tasks", "code,status,priority", "SH010_COMP,Pending Review,", "SH010_FX,In Progress,", "SH020_COMP,,High")  # fmt: skip
        assert {row for row, _, _ in wrong(offered)} >= {3}, offered
        assert Task.objects.get(code="SH010_COMP").status == "In Progress"
        offered = send("Artist", "update these tasks", "code,status", "SH010_COMP,Pending Review")
        assert result("Artist", offered) == ("done", "Changed 1 task.")

        # The most a file may hold, well inside the minute the assistant waits for StudioHub.
        for what, lines in (
            ("create", [f"BIG{n:03d},Shot {n},SQ010,1001,1050,Not Started" for n in range(500)]),
            ("update", [f"BIG{n:03d},Shot {n} again,SQ010,1001,1060,In Progress" for n in range(500)]),
        ):
            began = time.monotonic()
            offered = send("Admin", f"{what} these shots", head, *lines)
            asked = time.monotonic() - began
            state = result("Admin", offered)
            print(f"\n500 shots, {what}: checked in {asked:.1f} s, written in {time.monotonic() - began - asked:.1f} s")
            assert state[0] == "done", state
        assert Shot.objects.filter(code__startswith="MIRAGE_BIG", status="In Progress", frame_out=1060).count() == 500

    if capture := os.environ.get("ASSISTANT_CAPTURE_FILE"):
        Path(capture).write_text(json.dumps(flow, indent=1) + "\n")


def test_episodes_and_what_goes_into_them(live_server, django_user_model, tmp_path):
    """The owner's conversation of 2026-12-19: an episode, its sequence and its shots, each after the one before it."""
    from apps.identity.models import Role, UserRole
    from apps.production.models import Episode, Sequence, Shot
    from apps.production.tests.factories import EpisodeFactory, ProjectFactory, SequenceFactory, ShotFactory

    desk = Desk(live_server, django_user_model.objects, tmp_path)
    series = ProjectFactory.create(code="SERIES", name="Series", workflow_type="episodic")
    desk.ids["SERIES"] = str(series.id)
    EpisodeFactory.create(project=series, code="EP101")
    # One that is numbered as the studio's own: episode, sequence and shot in each code.
    other = ProjectFactory.create(code="OTHER", name="Other", workflow_type="episodic")
    desk.ids["OTHER"] = str(other.id)
    episode = EpisodeFactory.create(project=other, code="OTHER_100")
    sequence = SequenceFactory.create(project=other, episode=episode, code="OTHER_100_001")
    ShotFactory.create(project=other, sequence=sequence, code="OTHER_100_001_0010")

    def make(words: str, kind: str, project: str = "SERIES", **more) -> dict:
        action = {"action": "create_records", "kind": kind, "names": None}
        return desk.offer("Admin", words, action, project, **more)

    def codes(offered: dict) -> list[str]:
        assert offered["answer"]["card"], offered["answer"]["text"]
        return [row[0] for row in offered["answer"]["card"]["rows"]]

    def confirm(offered: dict) -> None:
        card = desk.press("Admin", offered).json()["answer"]["card"]
        assert card["state"] == "done", card

    with desk.client:
        desk.people["Admin"] = desk._sign_in("Admin")
        admin = django_user_model.objects.get(email="admin@example.test")
        UserRole.objects.create(user=admin, role=Role.objects.get(code="ai-assistant"))

        # The model took it for a sequence.
        offered = make("create new episode E001", "sequence")
        assert codes(offered) == ["SERIES_E001"] and not Episode.objects.filter(code="SERIES_E001").exists()
        confirm(offered)
        assert Episode.objects.get(code="SERIES_E001").project_id == series.id
        assert "already exists" in make("create episode E001", "episode")["answer"]["text"]

        asked = make("new sequence 001", "sequence")
        assert asked["answer"]["text"] == "Which episode should the sequence go into? SERIES has EP101, SERIES_E001."
        offered = make("E001", "sequence", conversation_id=asked["conversation_id"])
        assert codes(offered) == ["SERIES_E001_001"]
        confirm(offered)
        assert Sequence.objects.get(code="SERIES_E001_001").episode.code == "SERIES_E001"

        offered = make("create shot 0010 to 0050 in sequence 001", "shot")
        assert codes(offered) == [f"SERIES_E001_001_{n:04d}" for n in range(10, 51, 10)]
        confirm(offered)
        made = Shot.objects.filter(project=series)
        assert made.count() == 5 and {(s.sequence.code, s.episode.code) for s in made} == {
            ("SERIES_E001_001", "SERIES_E001")
        }

        # All of it at once, in three steps.
        said = make("create shots 0010 and 0020 in sequence 002 in episode E002", "shot")
        steps = []
        for _ in range(3):
            steps += codes(said)
            confirm(said)
            said = make("go on", "shot", conversation_id=said["conversation_id"]) if len(steps) < 3 else said
        assert steps == ["SERIES_E002", "SERIES_E002_002", "SERIES_E002_002_0010", "SERIES_E002_002_0020"]

        offered = make("create episode E003 called Pilot in season 2", "episode")
        confirm(offered)
        made = Episode.objects.get(code="SERIES_E003")
        assert (made.name, made.season_number) == ("Pilot", 2)

        assert codes(make("create sequence 002 in episode 100", "sequence", "OTHER")) == ["OTHER_100_002"]
        assert codes(make("create shot 0020 in sequence 001", "shot", "OTHER")) == ["OTHER_100_001_0020"]
        assert "MIRAGE has no episodes" in make("create episode E001", "episode", "MIRAGE")["answer"]["text"]

        offered = desk.offer("Artist", "create episode E009", {"action": "create_records", "kind": "episode", "names": None}, "SERIES")  # fmt: skip
        assert offered["answer"]["card"] is None and not Episode.objects.filter(code="SERIES_E009").exists()


@pytest.mark.django_db(transaction=True)
def test_step_by_step_look_ups_show_what_studiohub_shows_the_person(live_server, django_user_model, tmp_path):
    """
    The smarter assistant, stage 2: the look-ups against the real lists, as people with different reach.

    The steps are written here, so this proves the look-ups and their reach, not the model. With
    ASSISTANT_CAPTURE_FURTHER the answers are kept for the web application's tests (_further_flow.json).
    """
    from apps.identity.models import Role, UserRole

    from studiohub_assistant.records import cut

    desk = Desk(live_server, django_user_model.objects, tmp_path, look_further=True)
    flow: dict = {"_source": "assistant/live/test_live.py with ASSISTANT_CAPTURE_FURTHER: step-by-step answers"}

    def look(kind: str, *where: tuple, **more) -> dict:
        must = [{"field": field, "op": op, "values": list(values)} for field, op, *values in where]
        return {"step": "look_up", "why": "", "kind": kind, "project": None, "where": must, **more}

    def say(text: str, table: int | None = None) -> dict:
        return {"step": "answer", "text": text, "table": table}

    def codes(answered: dict) -> list[str]:
        table = answered["answer"]["table"]
        return sorted(row["code"] for row in table["rows"]) if table else []

    part = " You are shown only the Compositing department's work in MIRAGE, so there can be more."
    with desk.client:
        desk.people["Admin"] = desk._sign_in("Admin")
        admin = django_user_model.objects.get(email="admin@example.test")
        UserRole.objects.create(user=admin, role=Role.objects.get(code="ai-assistant"))

        no_light = look("tasks", ("department", "is", "lighting")), look("shots", ("code", "not_in_step", "1.on"))
        for who, text, shots in (
            ("Super", "These.", ["SH020", "SH030"]),
            ("Artist", "These.", ["SH020", "SH030"]),
            # Reaches Compositing only: the shots of its tasks, and the answer says that it is a part.
            ("Lead", "These." + part, ["SH010", "SH020"]),
        ):
            got = desk.further(who, "shots that have no lighting task", *no_light, say("These.", 2))
            assert (codes(got), got["answer"]["text"]) == (shots, text), who
            if who == "Super":
                flow["tied"] = {"lines": list(desk.last_lines)}

        mine = look("tasks", ("assignee", "is", "me"), ("status", "is_not", "Approved"), show=["status", "due"])
        for who, tasks in (("Artist", ["SH010_COMP", "SH020_COMP"]), ("Super", [])):
            assert codes(desk.further(who, "what's on my plate", mine, say("These.", 1))) == tasks, who

        late = look("tasks", ("due", "before", "today"), ("status", "is_not", "Approved"), group_by="department")
        for who, groups in (("Super", {COMP: 1, FX: 1}), ("Lead", {COMP: 1})):
            got = desk.further(who, "who is struggling", late, say("See below.", 1))
            assert {row["label"]: row["value"] for row in got["answer"]["table"]["rows"]} == groups, who
            if who == "Super":
                flow["groups"] = {"lines": list(desk.last_lines)}

        # Through the shot to its sequence, the real names of every field, and each kind once.
        there = look("tasks", ("sequence", "is", "SQ010"), show=["type", "on_kind", "estimated_hours", "logged_hours"])
        assert len(codes(desk.further("Super", "what goes on in SQ010", there, say("These.", 1)))) == 5
        for kind in ("projects", "episodes", "sequences", "assets", "versions", "people"):
            got = desk.further("Admin", "tell me something", look(kind), say("These.", 1))
            assert got["answer"]["looked_up"], (kind, got["answer"])

        # Hours: an artist's own only, as StudioHub answers it, and the step says so.
        hours = {"step": "add_up_history", "measure": "hours", "group_by": "person"}
        people = {"Super": {"artist@example.test": 5.5, "lead@example.test": 2}, "Artist": {"artist@example.test": 5.5}}
        for who, wanted in people.items():
            got = desk.further(who, "who puts in the time", hours, say("See below.", 1))["answer"]
            assert {row["label"]: row["value"] for row in got["table"]["rows"]} == wanted, who
            assert ("your own only" in got["looked_up"][0]) is (who == "Artist")

        # Another project, named by the person: there for the administrator, unknown to the supervisor.
        goa = look("tasks", project="GOA")
        assert codes(desk.further("Admin", "what about Goa", goa, say("These.", 1))) == ["GO010_COMP"]
        got = desk.further("Super", "what about Goa", goa, {"step": "ask", "question": "Which project?"})
        assert got["answer"]["text"] == "Which project?" and "GO010" not in json.dumps(got)
        flow["asked"] = {"lines": list(desk.last_lines)}
        # A deleted project's records are nobody's.
        got = desk.further("Admin", "anything in Gone", look("tasks", project="GONE"), {"step": "ask", "question": "?"})
        assert "GN010" not in json.dumps(got)

    description = httpx.get(f"{live_server.url}/api/schema/?format=json", headers=desk.people["Admin"], timeout=60)
    if description.status_code == 200:
        kept = json.loads((Path(__file__).parents[1] / "studiohub_assistant/records.json").read_text())
        assert cut(description.json()) == kept, "StudioHub's fields changed: write records.json again"
    else:
        pytest.fail(f"no API description to compare with: {description.status_code}")
    if capture := os.environ.get("ASSISTANT_CAPTURE_FURTHER"):
        Path(capture).write_text(json.dumps(flow, indent=2, ensure_ascii=False) + "\n")


@pytest.mark.django_db(transaction=True)
def test_a_change_of_several_steps_goes_through_studiohubs_own_rules(live_server, django_user_model, tmp_path):
    """
    The smarter assistant, stage 3: one card for several steps, each carried out by StudioHub's own routes as the
    person, with the ids StudioHub gives the new records.

    The model's steps are written here. ASSISTANT_CAPTURE_PLANS keeps the answers for the web application's tests.
    """
    from apps.masterdata.models import MasterTaskType
    from apps.production.models import Sequence, Shot, StatusHistory, Task

    desk = Desk(live_server, django_user_model.objects, tmp_path, look_further=True, plan_changes=True)
    for code, name in (("comp", COMP), ("roto", "Roto")):
        MasterTaskType.objects.update_or_create(code=code, defaults={"name": name, "status": "active"})
    flow: dict = {"_source": "assistant/live/test_live.py with ASSISTANT_CAPTURE_PLANS: several steps in one change"}

    def look(kind: str, *where: tuple) -> dict:
        must = [{"field": field, "op": op, "values": list(values)} for field, op, *values in where]
        return {"step": "look_up", "why": "", "kind": kind, "project": None, "where": must}

    def propose(*changes: dict) -> dict:
        return {"step": "propose", "changes": list(changes)}

    def card(offered: dict) -> dict:
        assert offered["answer"]["card"], offered["answer"]
        return offered["answer"]["card"]

    copy = "make a new sequence SQ050 with the same shots as SQ010, each with a roto task for Artist"
    copied = [
        look("shots", ("sequence", "is", "SQ010")),
        propose(
            {"do": "create", "kind": "sequence", "codes": ["SQ050"]},
            {"do": "create", "kind": "shot", "codes": ["step 1"], "into": "SQ050"},
            {"do": "create", "kind": "task", "work": ["roto"], "on": ["change 2"], "person": "Artist"},
        ),
    ]
    finish = "approve all the open tasks of SH020 and then the shot"
    finished = [
        look("tasks", ("on", "is", "SH020"), ("status", "is_not", "Approved")),
        look("shots", ("code", "is", "SH020")),
        propose({"do": "set", "rows": 1, "status": "Approved"}, {"do": "set", "rows": 2, "status": "Approved"}),
    ]
    with desk.client:
        desk.people["Admin"] = desk._sign_in("Admin")

        # An artist has no right to either: the answer is StudioHub's, and nothing is offered.
        said = desk.further("Artist", copy, *copied)
        assert (said["answer"]["card"], said["answer"]["text"]) == (
            None, "You can't add sequences in StudioHub, so I can't do it for you.",
        )  # fmt: skip
        said = desk.further("Artist", finish, *finished)
        assert said["answer"]["card"] is None and not StatusHistory.objects.filter(entity_code="SH020").exists(), said

        # What stands on new records gets their ids from StudioHub, step after step.
        offered = desk.further("Super", copy, *copied)
        flow["steps"] = {"lines": list(desk.last_lines)}
        assert [row[0] for row in card(offered)["rows"]] == [
            "MIRAGE_SQ050", "MIRAGE_SH010", "MIRAGE_SH020", "MIRAGE_SH010_ROTO", "MIRAGE_SH020_ROTO",
        ], offered["answer"]  # fmt: skip
        assert not Sequence.objects.filter(code="MIRAGE_SQ050").exists(), "nothing before Confirm"
        assert desk.press("Artist", offered).status_code == 404
        ended = desk.press("Super", offered).json()
        flow["done"] = ended
        assert ended["answer"]["card"]["state"] == "done", ended
        new = Shot.objects.filter(sequence__code="MIRAGE_SQ050")
        assert sorted(new.values_list("code", flat=True)) == ["MIRAGE_SH010", "MIRAGE_SH020"]
        made = Task.objects.filter(shot__in=new)
        assert {(one.code, one.assignee.email, one.task_type.code) for one in made} == {
            ("MIRAGE_SH010_ROTO", "artist@example.test", "roto"), ("MIRAGE_SH020_ROTO", "artist@example.test", "roto"),
        }  # fmt: skip

        # Again: every code is taken now, so there is no card.
        said = desk.further("Super", copy, *copied)
        assert said["answer"]["card"] is None, said["answer"]

        # StudioHub's workflow decides which status can follow which: its reason is the answer.
        said = desk.further("Super", finish, *finished)
        assert said["answer"]["card"] is None
        assert "SH020_COMP: A task cannot move from 'Retake' to 'Approved'." in said["answer"]["text"], said["answer"]

        # A shot is approved once its tasks are (CR-87): refused as it is now, and done when the step runs.
        Task.objects.filter(shot__code="SH020").update(status="Pending Review")
        Shot.objects.filter(code="SH020").update(status="Pending Review")
        offered = desk.further("Super", finish, *finished)
        assert card(offered)["notes"][0].startswith("As things are now StudioHub would refuse SH020: "), offered
        flow["refused_now"] = offered
        ended = desk.press("Super", offered).json()["answer"]["card"]
        assert ended["state"] == "done", ended
        assert set(Task.objects.filter(shot__code="SH020").values_list("status", flat=True)) == {"Approved"}
        assert Shot.objects.get(code="SH020").status == "Approved"

        # The shot alone, with a task still open: StudioHub's reason, and no card.
        alone = [look("shots", ("code", "is", "SH010")), propose({"do": "set", "rows": 1, "status": "Approved"})]
        Shot.objects.filter(code="SH010").update(status="Pending Review")
        said = desk.further("Super", "approve the shot SH010 with the open work on it", *alone)
        assert (
            said["answer"]["card"] is None
            and "Approve these tasks first: SH010_COMP, SH010_FX." in said["answer"]["text"]
        ), said["answer"]

        # A step refused after others were made: they stay, and the card says where it stopped.
        words = "make sequence SQ060 with shot SH600, then start the comp tasks that are not approved"
        steps = [
            look("tasks", ("department", "is", COMP), ("status", "is_not", "Approved")),
            propose(
                {"do": "create", "kind": "sequence", "codes": ["SQ060"]},
                {"do": "create", "kind": "shot", "codes": ["SH600"], "into": "SQ060"},
                {"do": "set", "rows": 1, "status": "Retake"},
            ),
        ]
        said = desk.further("Super", words, *steps, {"step": "ask", "question": "Which status?"})
        assert said["answer"]["text"] == "Which status?", "Retake is not what they wrote"
        steps[1]["changes"][2]["status"] = "In Progress"
        Task.objects.filter(code="SH010_COMP").update(status="Retake")
        offered = desk.further("Super", words, *steps)
        Shot.objects.create(code="MIRAGE_SH600", name="x", project_id=desk.ids["MIRAGE"])  # somebody was faster
        ended = desk.press("Super", offered).json()
        flow["partly"] = ended
        assert ended["answer"]["card"]["state"] == "partly", ended
        assert ended["answer"]["card"]["result"].startswith("Created sequence MIRAGE_SQ060. Then it stopped at “create the shot MIRAGE_SH600")  # fmt: skip
        assert "Not tried: Move" in ended["answer"]["card"]["result"]
        assert Sequence.objects.filter(code="MIRAGE_SQ060").exists()
        assert Task.objects.get(code="SH010_COMP").status == "Retake"

    if capture := os.environ.get("ASSISTANT_CAPTURE_PLANS"):
        Path(capture).write_text(json.dumps(flow, indent=2, ensure_ascii=False) + "\n")
