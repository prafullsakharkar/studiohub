"""
CR-104: figures added up for a question (``GET analytics/query/``); docs/production DECISIONS D-74, CONTRACTS C-130.

``QUESTIONS`` is the gate: an invented studio small enough to add up by hand, and the answers written down from the
tables in ``studio`` before the route was run. Nothing in them is computed.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.models import Profile
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import ProjectMembership, StatusHistory, Task, Version
from apps.production.tests.factories import (
    AssetFactory,
    ProjectFactory,
    SequenceFactory,
    ShotFactory,
    TaskFactory,
    TimelogFactory,
    VersionFactory,
)

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
URL = "/api/v1/analytics/query/"


def _user(role, name, *memberships):
    user = UserFactory.create()
    if role:
        grant_permissions(user, *ROLES[role])
    Profile.objects.update_or_create(user=user, defaults={"display_name": name})
    for project, extra in memberships:
        ProjectMembership.objects.create(
            user=user, project=project, **{"status": "active", "role": "Artist", **extra}
        )
    return user


def _ask(user, **params):
    api = APIClient()
    api.force_authenticate(user=user)
    return api.get(URL, params)


def _day(text):
    return date.fromisoformat(f"2026-{text}")


def _moment(text):
    return datetime.fromisoformat(f"2026-{text}").replace(tzinfo=UTC)


@pytest.fixture(autouse=True)
def utc(settings):
    settings.TIME_ZONE = "UTC"


@pytest.fixture
def studio():
    """March 2026: the 2nd, 9th and 16th are Mondays."""
    mir, goa = ProjectFactory.create(code="MIR"), ProjectFactory.create(code="GOA")
    s10, s20 = (SequenceFactory.create(project=mir, code=code) for code in ("SQ010", "SQ020"))
    g10 = SequenceFactory.create(project=goa, code="SQ010")
    shot1 = ShotFactory.create(project=mir, code="SH010", sequence=s10)
    shot2 = ShotFactory.create(project=mir, code="SH020", sequence=s20)
    shot3 = ShotFactory.create(project=goa, code="SH010", sequence=g10)
    vendor = str(uuid.uuid4())

    ana = _user("artist", "Ana", (mir, {}))
    ben = _user("artist", "Ben", (mir, {}))
    gia = _user("artist", "Gia", (goa, {}))
    people = SimpleNamespace(
        ana=ana,
        ben=ben,
        gia=gia,
        sam=_user("vfx-supervisor", "Sam", (mir, {})),
        priya=_user("lead-artist", "Priya", (mir, {"department": "Compositing"})),
        both=_user("vfx-supervisor", "Both", (mir, {}), (goa, {})),
        vic=_user("artist", "Vic", (mir, {"vendor_id": vendor})),
        vera=_user("vfx-supervisor", "Vera", (mir, {}), (goa, {"vendor_id": vendor})),
        none=_user("vfx-supervisor", "Nobody"),
        root=UserFactory.create(is_superuser=True),
    )

    def task(code, project, department, who, **on):
        return TaskFactory.create(code=code, project=project, department=department, assignee=who, **on)

    t = SimpleNamespace(
        comp=task("T1", mir, "Compositing", ana, shot=shot1, vendor_id=vendor),
        fx=task("T2", mir, "FX", ben, shot=shot1),
        comp2=task("T3", mir, "compositing", ben, shot=shot2),
        light=task("T4", mir, "Lighting", None, sequence=s20),
        asset=task("T5", mir, "", ana, asset=AssetFactory.create(project=mir)),
        goa=task("T6", goa, "Compositing", gia, shot=shot3, vendor_id=vendor),
        gone=task("T7", mir, "Compositing", ana, shot=shot1),
    )

    for on, who, day, hours, status in (
        (t.comp, ana, "03-02", "4.00", "Approved"),
        (t.comp, ana, "03-03", "3.50", "Approved"),
        (t.comp, ana, "03-04", "2.00", "Submitted"),
        (t.comp, ana, "03-05", "1.00", "Rejected"),
        (t.comp, ana, "03-06", "1.00", "Draft"),
        (t.comp, ana, "03-09", "-0.50", "Approved"),  # a correction
        (t.fx, ben, "03-08", "8.00", "Approved"),  # Sunday
        (t.fx, ben, "03-09", "6.00", "Approved"),  # Monday
        (t.comp2, ben, "03-10", "2.25", "Approved"),
        (t.comp2, ana, "03-10", "1.25", "Approved"),  # on Ben's task
        (t.light, ben, "03-17", "1.50", "Submitted"),
        (t.asset, ana, "03-18", "3.00", "Approved"),
        (t.goa, gia, "03-03", "5.00", "Approved"),
    ):
        TimelogFactory.create(
            task=on, person=who, date=_day(day), duration_hours=Decimal(hours), status=status
        )

    for on, was, now, at in (
        (t.comp, "Pending Review", "Retake", "03-03T10:00"),
        (t.comp, "Pending Review", "Approved", "03-05T10:00"),
        (t.comp, "Approved", "Retake", "03-10T10:00"),
        (t.comp, "Archived", "Retake", "03-11T10:00"),  # a restore
        (t.comp, "Pending Review", "Approved", "03-12T10:00"),  # finished a second time
        (t.comp, "Approved", "Completed", "03-13T10:00"),  # finished already
        (t.fx, "Pending Review", "Retake", "03-08T23:59:59"),  # the last second of a week
        (t.fx, "Pending Review", "Retake", "03-09T00:00:00"),  # the first of the next
        (t.fx, "Pending Review", "Approved", "03-12T10:00"),
        (t.comp2, "Pending Review", "Retake", "03-10T10:00"),
        (t.comp2, "Pending Review", "done", "03-13T10:00"),
        (t.asset, "Archived", "Approved", "03-18T10:00"),  # a restore
        (t.goa, "Pending Review", "Retake", "03-04T10:00"),
        (t.goa, "Pending Review", "Approved", "03-06T10:00"),
        (t.gone, "Pending Review", "Retake", "03-04T10:00"),
        (t.gone, "Pending Review", "Approved", "03-04T11:00"),
    ):
        StatusHistory.objects.create(
            project=on.project, entity_type="Task", entity_id=on.pk, entity_code=on.code,
            from_status=was, to_status=now, changed_at=_moment(at),
        )  # fmt: skip
    StatusHistory.objects.create(  # not a task's
        project=mir, entity_type="Shot", entity_id=shot1.pk, entity_code="SH010",
        from_status="Pending Review", to_status="Retake", changed_at=_moment("03-04T10:00"),
    )  # fmt: skip
    Task.all_objects.filter(pk=t.gone.pk).update(is_deleted=True)

    for number, (project, on, shot, who, at) in enumerate(
        (
            (mir, t.comp, shot1, ana, "03-03T10:00"),
            (mir, t.fx, shot1, ben, "03-08T10:00"),
            (mir, t.comp, shot1, ana, "03-09T10:00"),
            (mir, None, shot2, ana, "03-10T10:00"),  # made without a task
            (goa, t.goa, shot3, gia, "03-04T10:00"),
        )
    ):
        version = VersionFactory.create(
            project=project, task=on, shot=shot, artist=who, code=f"V{number}", version_index=number + 1
        )
        Version.objects.filter(pk=version.pk).update(created_at=_moment(at))

    ids = {"MIR": mir, "GOA": goa, "SQ010": s10, "SQ020": s20, "GOA SQ010": g10}
    ids |= {name: person for name, person in vars(people).items()}
    return SimpleNamespace(people=people, tasks=t, ids=ids)


H, R, C, V = "hours", "retakes", "completed_tasks", "submitted_versions"
MARCH = {"start_date": "2026-03-02", "end_date": "2026-03-22"}

# who asks, the question, the total, the groups as (label, value) in order
QUESTIONS = [
    # -- hours: approved ones
    ("sam", {"measure": H}, "27.50", []),
    ("sam", {"measure": H, "group_by": "person"}, "27.50", [("Ben", "16.25"), ("Ana", "11.25")]),
    ("sam", {"measure": H, "group_by": "department"}, "27.50",
     [("FX", "14.00"), ("Compositing", "10.50"), ("", "3.00"), ("Lighting", "0.00")]),
    ("sam", {"measure": H, "group_by": "sequence", "project": "MIR"}, "27.50",
     [("SQ010", "21.00"), ("SQ020", "3.50"), ("", "3.00")]),
    ("sam", {"measure": H, "group_by": "week", **MARCH}, "27.50",
     [("2026-03-02", "15.50"), ("2026-03-09", "9.00"), ("2026-03-16", "3.00")]),
    ("sam", {"measure": H, "person": "ana"}, "11.25", []),
    ("sam", {"measure": H, "department": "COMPOSITING"}, "10.50", []),
    ("sam", {"measure": H, "department": "Compositing", "group_by": "person"}, "10.50",
     [("Ana", "8.25"), ("Ben", "2.25")]),
    ("sam", {"measure": H, "department": "Lighting"}, "0.00", []),
    ("sam", {"measure": H, "sequence": "SQ020"}, "3.50", []),
    ("sam", {"measure": H, "person": "ben", "group_by": "department"}, "16.25",
     [("FX", "14.00"), ("compositing", "2.25"), ("Lighting", "0.00")]),
    ("sam", {"measure": H, "start_date": "2026-03-09", "end_date": "2026-03-10"}, "9.00", []),
    ("sam", {"measure": H, "start_date": "2026-03-08", "end_date": "2026-03-08"}, "8.00", []),
    ("sam", {"measure": H, "start_date": "2026-03-19"}, "0.00", []),
    ("sam", {"measure": H, "end_date": "2026-03-02"}, "4.00", []),
    ("sam", {"measure": H, "start_date": "2026-04-01", "group_by": "person"}, "0.00", []),
    ("root", {"measure": H}, "32.50", []),
    ("root", {"measure": H, "group_by": "project"}, "32.50", [("MIR", "27.50"), ("GOA", "5.00")]),
    ("root", {"measure": H, "project": "GOA"}, "5.00", []),
    ("both", {"measure": H, "group_by": "sequence"}, "32.50",
     [("MIR SQ010", "21.00"), ("GOA SQ010", "5.00"), ("MIR SQ020", "3.50"), ("", "3.00")]),
    ("priya", {"measure": H}, "10.50", []),
    ("priya", {"measure": H, "group_by": "person"}, "10.50", [("Ana", "8.25"), ("Ben", "2.25")]),
    ("ana", {"measure": H}, "11.25", []),
    ("ana", {"measure": H, "person": "ana"}, "11.25", []),
    ("ana", {"measure": H, "group_by": "person"}, "11.25", [("Ana", "11.25")]),
    ("ana", {"measure": H, "group_by": "week", **MARCH}, "11.25",
     [("2026-03-02", "7.50"), ("2026-03-09", "0.75"), ("2026-03-16", "3.00")]),
    ("gia", {"measure": H}, "5.00", []),
    ("vic", {"measure": H}, "0.00", []),
    ("none", {"measure": H}, "0.00", []),
    # -- retakes
    ("sam", {"measure": R}, 5, []),
    ("sam", {"measure": R, "group_by": "department"}, 5, [("Compositing", 3), ("FX", 2)]),
    ("sam", {"measure": R, "group_by": "person"}, 5, [("Ben", 3), ("Ana", 2)]),
    ("sam", {"measure": R, "group_by": "sequence", "project": "MIR"}, 5, [("SQ010", 4), ("SQ020", 1)]),
    ("sam", {"measure": R, "group_by": "week", **MARCH}, 5,
     [("2026-03-02", 2), ("2026-03-09", 3), ("2026-03-16", 0)]),
    ("sam", {"measure": R, "sequence": "SQ010"}, 4, []),
    ("sam", {"measure": R, "person": "ana"}, 2, []),
    ("sam", {"measure": R, "department": "fx"}, 2, []),
    ("sam", {"measure": R, "start_date": "2026-03-08", "end_date": "2026-03-08"}, 1, []),
    ("sam", {"measure": R, "start_date": "2026-03-09", "end_date": "2026-03-09"}, 1, []),
    # two each in a tie: by name
    ("sam", {"measure": R, "sequence": "SQ010", "group_by": "department"}, 4, [("Compositing", 2), ("FX", 2)]),
    ("root", {"measure": R, "group_by": "project"}, 6, [("MIR", 5), ("GOA", 1)]),
    ("ana", {"measure": R}, 5, []),
    ("ana", {"measure": R, "group_by": "person"}, 5, [("Ben", 3), ("Ana", 2)]),
    ("priya", {"measure": R}, 3, []),
    ("priya", {"measure": R, "group_by": "department"}, 3, [("Compositing", 3)]),
    ("vic", {"measure": R}, 0, []),
    ("vera", {"measure": R}, 5, []),
    ("vera", {"measure": R, "group_by": "project"}, 5, [("MIR", 5)]),
    # -- completed tasks: each once
    ("sam", {"measure": C}, 3, []),
    ("sam", {"measure": C, "group_by": "week", **MARCH}, 3,
     [("2026-03-02", 1), ("2026-03-09", 3), ("2026-03-16", 0)]),
    ("sam", {"measure": C, "group_by": "person"}, 3, [("Ben", 2), ("Ana", 1)]),
    ("sam", {"measure": C, "group_by": "department"}, 3, [("Compositing", 2), ("FX", 1)]),
    ("sam", {"measure": C, "start_date": "2026-03-13"}, 1, []),
    ("root", {"measure": C}, 4, []),
    ("priya", {"measure": C}, 2, []),
    ("gia", {"measure": C}, 1, []),
    # -- submitted versions
    ("sam", {"measure": V}, 4, []),
    ("sam", {"measure": V, "group_by": "person"}, 4, [("Ana", 3), ("Ben", 1)]),
    ("sam", {"measure": V, "group_by": "department"}, 4, [("Compositing", 2), ("", 1), ("FX", 1)]),
    ("sam", {"measure": V, "group_by": "sequence", "project": "MIR"}, 4, [("SQ010", 3), ("SQ020", 1)]),
    ("sam", {"measure": V, "sequence": "SQ020"}, 1, []),
    ("sam", {"measure": V, "group_by": "week", **MARCH}, 4,
     [("2026-03-02", 2), ("2026-03-09", 2), ("2026-03-16", 0)]),
    ("root", {"measure": V}, 5, []),
    ("vera", {"measure": V}, 4, []),
    ("vic", {"measure": V}, 0, []),
]  # fmt: skip


def _params(studio, question):
    """Names in the question become the ids the route takes."""
    return {
        key: str(studio.ids[value].pk) if key in ("project", "person", "sequence") else value
        for key, value in question.items()
    }


@pytest.mark.parametrize(
    ("who", "question", "total", "groups"),
    QUESTIONS,
    ids=[f"{n:02d}-{q[0]}-{'-'.join(q[1].values())}" for n, q in enumerate(QUESTIONS)],
)
def test_the_answer_worked_out_by_hand(studio, who, question, total, groups):
    answer = _ask(studio.ids[who], **_params(studio, question))

    assert answer.status_code == 200, answer.json()
    body = answer.json()
    assert body["total"] == total
    assert [(group["label"], group["value"]) for group in body["groups"]] == groups
    assert body["more"] == 0


def test_the_gate_has_fifty_questions_or_more():
    assert len(QUESTIONS) >= 50


class TestTheAnswerSaysWhatItIs:
    def test_hours_waiting_for_approval_stand_beside(self, studio):
        body = _ask(studio.people.sam, measure=H, group_by="department").json()

        assert (body["unit"], body["total"], body["pending"], body["since"]) == ("hours", "27.50", "3.50", None)
        assert {g["label"]: g["pending"] for g in body["groups"]} == {
            "FX": "0.00", "Compositing": "2.00", "": "0.00", "Lighting": "1.50",
        }  # fmt: skip

    def test_own_hours_only_is_said(self, studio):
        assert _ask(studio.people.ana, measure=H).json()["own_only"] is True
        assert _ask(studio.people.sam, measure=H).json()["own_only"] is False
        assert _ask(studio.people.ana, measure=R).json()["own_only"] is False

    def test_where_the_history_starts(self, studio):
        body = _ask(studio.people.sam, measure=R, start_date="2026-03-09").json()
        assert body["since"].startswith("2026-03-03T10:00")
        assert "pending" not in body

    def test_groups_carry_the_ids_of_their_records(self, studio):
        body = _ask(studio.people.sam, measure=H, group_by="sequence").json()
        assert [g["id"] for g in body["groups"]] == [
            str(studio.ids["SQ010"].pk), str(studio.ids["SQ020"].pk), None,
        ]  # fmt: skip

    def test_filters_and_time_zone_are_given_back(self, studio):
        project = str(studio.ids["MIR"].pk)
        body = _ask(studio.people.sam, measure=R, project=project, start_date="2026-03-09").json()
        assert body["filters"] == {
            "project": project, "department": None, "person": None, "sequence": None,
            "start_date": "2026-03-09", "end_date": None,
        }  # fmt: skip
        assert body["time_zone"] == "UTC"

    def test_a_week_question_without_dates_is_the_last_twelve_weeks(self, studio, monkeypatch):
        monkeypatch.setattr("django.utils.timezone.localdate", lambda *a, **k: date(2026, 3, 18))
        body = _ask(studio.people.sam, measure=R, group_by="week").json()

        assert len(body["groups"]) == 12
        assert (body["groups"][0]["id"], body["groups"][-1]["id"]) == ("2025-12-29", "2026-03-16")
        assert (body["filters"]["start_date"], body["filters"]["end_date"]) == ("2025-12-29", "2026-03-18")
        assert body["total"] == 5

    def test_a_hundred_groups_at_most_and_the_rest_still_count(self, studio):
        fx = studio.tasks.fx
        for number in range(103):
            task = TaskFactory.create(project=fx.project, department=f"Dept {number:03d}", code=f"M{number}")
            TimelogFactory.create(
                task=task, person=studio.people.ben, date=_day("03-20"), duration_hours=1, status="Approved"
            )
        body = _ask(studio.people.sam, measure=H, group_by="department", start_date="2026-03-20").json()
        assert (body["total"], len(body["groups"]), body["more"]) == ("103.00", 100, 3)


class TestDaysFollowTheServersTimeZone:
    def test_an_evening_in_utc_is_the_next_day_in_india(self, studio, settings):
        settings.TIME_ZONE = "Asia/Kolkata"
        sam = studio.people.sam
        # 2026-03-08 23:59:59 UTC is 05:29:59 on Monday the 9th there
        weeks = _ask(sam, measure=R, group_by="week", **MARCH).json()["groups"]
        assert [w["value"] for w in weeks] == [1, 4, 0]
        assert _ask(sam, measure=R, start_date="2026-03-08", end_date="2026-03-08").json()["total"] == 0


class TestWhoMayAsk:
    def test_nobody_signed_out(self):
        assert APIClient().get(URL, {"measure": H}).status_code == 401

    @pytest.mark.parametrize(
        ("measure", "held"), [(H, "task.view"), (R, "timelog.view"), (C, "version.view"), (V, "task.view")]
    )
    def test_each_figure_needs_the_permission_of_its_list(self, studio, measure, held):
        user = _user(None, "Some", (studio.ids["MIR"], {}))
        grant_permissions(user, held)
        assert _ask(user, measure=measure).status_code == 403

    def test_hours_of_somebody_else_are_refused_not_zero(self, studio):
        answer = _ask(studio.people.ana, measure=H, person=str(studio.people.ben.pk))
        assert answer.status_code == 403

    def test_taking_one_figure_from_another_shows_nothing_hidden(self, studio):
        """The narrowed lead's total is the sum of what they see: no group, and no rest, for FX."""
        body = _ask(studio.people.priya, measure=R, group_by="person").json()
        assert body["total"] == sum(group["value"] for group in body["groups"]) == 3

    def test_changing_is_not_possible(self, studio):
        api = APIClient()
        api.force_authenticate(user=studio.people.root)
        assert api.post(URL, {"measure": H}).status_code == 405


class TestNothingIsIgnored:
    @pytest.mark.parametrize(
        ("params", "field"),
        [
            ({}, "measure"),
            ({"measure": "money"}, "measure"),
            ({"measure": H, "group_by": "month"}, "group_by"),
            ({"measure": H, "departmnt": "FX"}, "departmnt"),
            ({"measure": H, "department": "Catering"}, "department"),
            ({"measure": H, "department": ""}, "department"),
            ({"measure": H, "project": "MIR"}, "project"),
            ({"measure": H, "project": ""}, "project"),
            ({"measure": H, "end_date": " "}, "end_date"),
            ({"measure": H, "project": "00000000-0000-4000-8000-000000000000"}, "project"),
            ({"measure": H, "person": "00000000-0000-4000-8000-000000000000"}, "person"),
            ({"measure": H, "sequence": "00000000-0000-4000-8000-000000000000"}, "sequence"),
            ({"measure": H, "start_date": "yesterday"}, "start_date"),
            ({"measure": H, "end_date": "9999-12-31"}, "end_date"),
            ({"measure": H, "start_date": "2026-03-10", "end_date": "2026-03-09"}, "start_date"),
            ({"measure": H, "group_by": "week", "start_date": "2024-01-01", "end_date": "2026-03-09"}, "start_date"),
            ({"measure": [H, R]}, "measure"),
        ],
        ids=lambda value: value if isinstance(value, str) else "",
    )  # fmt: skip
    def test_a_slip_is_named(self, studio, params, field):
        answer = _ask(studio.people.sam, **params)
        assert answer.status_code == 400
        assert field in str(answer.json())

    def test_a_project_out_of_reach_reads_as_one_that_does_not_exist(self, studio):
        there = _ask(studio.people.sam, measure=H, project=str(studio.ids["GOA"].pk))
        nowhere = _ask(studio.people.sam, measure=H, project=str(uuid.uuid4()))
        assert there.status_code == nowhere.status_code == 400

        def words(answer):
            return answer.json()["project"]

        assert words(there) == words(nowhere) == ["There is no such project, or you can't open it."]

    def test_a_vendor_member_is_not_given_the_project(self, studio):
        assert _ask(studio.people.vera, measure=R, project=str(studio.ids["GOA"].pk)).status_code == 400

    def test_a_sequence_of_another_project(self, studio):
        answer = _ask(
            studio.people.both, measure=H,
            project=str(studio.ids["MIR"].pk), sequence=str(studio.ids["GOA SQ010"].pk),
        )  # fmt: skip
        assert answer.status_code == 400

    def test_a_year_of_weeks_is_the_most(self, studio):
        start = date(2026, 3, 2)
        for weeks, status in ((52, 200), (53, 400)):
            end = start + timedelta(weeks=weeks)
            answer = _ask(studio.people.sam, measure=H, group_by="week", start_date=start, end_date=end)
            assert answer.status_code == status


def test_the_number_of_queries_does_not_grow(studio, django_assert_max_num_queries):
    for measure in (H, R, C, V):
        with django_assert_max_num_queries(20):
            assert _ask(studio.people.sam, measure=measure, group_by="sequence").status_code == 200
