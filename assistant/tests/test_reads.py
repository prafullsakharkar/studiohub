from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from studiohub_assistant import tools
from studiohub_assistant.checks import names_a_time
from studiohub_assistant.config import Settings
from studiohub_assistant.reads import Answer, Reader, dates_of, span
from studiohub_assistant.studiohub import Person, StudioHub, StudioHubError, connect
from studiohub_assistant.tools import RunMetric
from tests.fake_studiohub import ANA, BO, GOA, MIRAGE, FakeStudioHub, _id


def read(
    words: str | list[str], action: dict, *, who="ana", project=MIRAGE, hub: FakeStudioHub | None = None
) -> Answer:
    hub = hub or FakeStudioHub()

    async def run():
        async with connect(Settings(), transport=hub.transport()) as http:
            api = StudioHub(http, who)
            row = await api.get(f"projects/{project}/") if project else None
            codes = frozenset(hub.people[who]["permissions"])
            person = Person({"ana": ANA, "bo": BO}[who], who, permissions=codes)
            return await Reader(api, person, row, [words] if isinstance(words, str) else words, "UTC").answer(
                tools.parse(action)
            )

    return asyncio.run(run())


def count(words: str, metric: str, group_by: str = "none", **more) -> Answer:
    return read(words, {"action": "run_metric", "metric": metric, "group_by": group_by, **more})


def figures(answer: Answer) -> dict:
    return {row["name"]: row["count"] for row in answer.table.rows}


def figures_of(answer: Answer) -> dict:
    return {row["name"]: row["value"] for row in answer.table.rows}


def codes(answer: Answer) -> list[str]:
    return [row["code"] for row in answer.table.rows] if answer.table else []


# -- one record


def test_a_task_the_model_took_for_a_shot_is_found_by_its_code():
    answer = read("who is on sh010_comp", {"action": "find_record", "kind": "shot", "name": "sh010_comp"})
    assert answer.text == "Task SH010_COMP (Compositing work) is In Progress, assigned to Ana Iyer. It is overdue."
    assert answer.link == f"/tasks/{_id(11)}"
    assert ("Due", "2020-01-02", "date") in answer.fields


def test_an_approved_task_is_not_overdue():
    assert "overdue" not in read("x", {"action": "find_record", "kind": "task", "name": "SH010_LGT"}).text


def test_a_record_of_a_project_the_person_cannot_open_reads_like_one_that_does_not_exist():
    hidden = read("GO010", {"action": "find_record", "kind": "shot", "name": "GO010"}, who="bo")
    missing = read("GO999", {"action": "find_record", "kind": "shot", "name": "GO999"}, who="bo")
    assert hidden.text.replace("GO010", "X") == missing.text.replace("GO999", "X") == "I can't find X in MIRAGE."
    assert not hidden.answered


def test_an_unclear_name_gives_the_records_to_pick_from():
    answer = read("SH0", {"action": "find_record", "kind": "shot", "name": "SH0"})
    assert answer.text == "I found 10 that match SH0."
    assert {row["kind"] for row in answer.table.rows} == {"Shot", "Task", "Version"}


def test_a_name_may_be_written_without_its_underscore():
    assert read("castle_gate", {"action": "find_record", "kind": "asset", "name": "castle_gate"}).link.startswith(
        "/assets/"
    )


def test_a_person_by_first_name():
    assert (
        read("who is ana", {"action": "find_record", "kind": "person", "name": "ana"}).text
        == "Ana Iyer is in Compositing."
    )


# -- lists


def test_my_tasks():
    answer = read("my tasks", {"action": "list_tasks", "assignee": "me"})
    assert answer.text == "There are 2 tasks assigned to you in MIRAGE."
    assert codes(answer) == ["SH010_COMP", "SH020_COMP"]


def test_overdue_leaves_out_approved_undated_and_later_tasks():
    answer = read("overdue", {"action": "list_tasks", "overdue": True})
    assert answer.text == "There are 2 overdue tasks in MIRAGE."
    assert codes(answer) == ["SH010_COMP", "SH010_FX"]


def test_a_short_department_name_is_looked_up():
    answer = read("overdue comp tasks", {"action": "list_tasks", "department": "comp", "overdue": True})
    assert answer.text == "There is 1 overdue Compositing task in MIRAGE."


def test_a_filter_the_person_did_not_write_is_left_out():
    answer = read("what is waiting", {"action": "list_tasks", "department": "Lighting", "assignee": "Bo Rao"})
    assert answer.text == "There are 5 tasks in MIRAGE."


@pytest.mark.parametrize(
    ("words", "action", "text"),
    [
        ("tasks for zoe", {"action": "list_tasks", "assignee": "zoe"}, "I don't know anyone called zoe."),
        ("rigging tasks", {"action": "list_tasks", "department": "rigging"}, "I don't know a department called rigging."),
        ("tasks on SH999", {"action": "list_tasks", "shot": "SH999"}, "I can't find shot SH999 in MIRAGE."),
        ("shots in SQ9", {"action": "list_shots", "sequence": "SQ9"}, "I can't find sequence SQ9 in MIRAGE."),
    ],
)  # fmt: skip
def test_an_unknown_name_is_said_never_counted_as_none(words, action, text):
    answer = read(words, action)
    assert (answer.text, answer.answered, answer.table) == (text, False, None)


def test_versions_of_a_shot_come_through_its_tasks_newest_first():
    answer = read("versions of SH010", {"action": "list_versions", "shot": "SH010"})
    assert answer.text == "There are 2 versions on SH010 in MIRAGE."
    assert codes(answer) == ["SH010_COMP_v002", "SH010_COMP_v001"]


def test_versions_waiting_for_me_and_not_for_others():
    mine = {"action": "list_versions", "reviewer": "me", "status": "Pending Review"}
    assert read("my reviews", mine).text == "There is 1 version waiting for your review in MIRAGE."
    assert read("my reviews", mine, who="bo").text == "There are no versions waiting for your review in MIRAGE."
    assert not read("bo's reviews", {"action": "list_versions", "reviewer": "bo"}).answered


def test_a_long_list_says_how_many_there_are():
    hub = FakeStudioHub()
    hub.data["shots"] += [{**hub.data["shots"][0], "id": _id(1000 + n), "code": f"XX{n}"} for n in range(600)]
    answer = read("shots", {"action": "list_shots"}, hub=hub)
    assert answer.text == "There are 603 shots in MIRAGE. Here are the first 25."
    assert len(answer.table.rows) == 25


def test_overdue_is_complete_over_several_pages():
    hub = FakeStudioHub()
    hub.data["tasks"] += [{**hub.data["tasks"][0], "id": _id(1000 + n), "code": f"T{n}"} for n in range(1200)]
    assert read("overdue", {"action": "list_tasks", "overdue": True}, hub=hub).table.total == 1202


# -- counts


def test_one_figure():
    assert count("approved shots", "shot_count", status="Approved").text == "There are 2 Approved shots in MIRAGE."


def test_by_status():
    answer = count("by status", "shot_count", "status")
    assert answer.text == "There are 3 shots in MIRAGE. Approved has the most: 2."
    assert figures(answer) == {"Approved": 2, "On Hold": 1}


def test_what_belongs_to_no_group_is_shown():
    assert figures(count("by sequence", "shot_count", "sequence")) == {"SQ010": 2, "No sequence": 1}


def test_a_tie_names_no_winner():
    answer = count("by department", "task_count", "department")
    assert figures(answer) == {"Compositing": 2, "FX": 2, "Lighting": 1}
    assert "most" not in answer.text


def test_per_project_counts_only_the_projects_open_to_the_person():
    action = {"action": "run_metric", "metric": "shot_count", "group_by": "project"}
    assert figures(read("per project", action)) == {"MIRAGE": 3, "GOA": 1}
    assert figures(read("per project", action, who="bo")) == {"MIRAGE": 3}


def test_overdue_per_person():
    assert figures(count("who", "overdue_task_count", "person")) == {"Ana Iyer": 1, "Bo Rao": 1}


@pytest.mark.parametrize(
    "action",
    [
        {"metric": "hours_logged", "group_by": "status"},
        {"metric": "retake_count", "group_by": "none", "status": "Retake"},
        {"metric": "task_count", "group_by": "week"},
        {"metric": "task_count", "group_by": "person"},
        {"metric": "task_count", "group_by": "none", "status": "On Hold"},
        {"metric": "task_count", "group_by": "none", "sequence": "SQ010"},
        {"metric": "shot_count", "group_by": "none", "department": "comp"},
    ],
)
def test_what_cannot_be_counted_yet_is_said(action):
    answer = read("comp", {"action": "run_metric", **action})
    assert not answer.answered
    assert not any(letter.isdigit() for letter in answer.text)


# -- added up by StudioHub (CR-104)

TODAY = date(2026, 12, 17)  # a Thursday


def added_up(words: str, metric: str, group_by: str = "none", *, figures=None, hub=None, **more) -> tuple[Answer, dict]:
    """The answer, and what was asked of ``analytics/query/``."""
    hub = hub or FakeStudioHub()
    hub.added_up = figures or {}
    answer = read(words, {"action": "run_metric", "metric": metric, "group_by": group_by, **more}, hub=hub)
    asked = [dict(one.url.params) for one in hub.requests if one.url.path.endswith("/analytics/query/")]
    assert len(asked) <= 1
    return answer, asked[0] if asked else {}


def now() -> date:
    return datetime.now(UTC).date()


@pytest.mark.parametrize(
    ("period", "first", "last"),
    [
        ("today", date(2026, 12, 17), date(2026, 12, 17)),
        ("yesterday", date(2026, 12, 16), date(2026, 12, 16)),
        ("this_week", date(2026, 12, 14), date(2026, 12, 17)),
        ("last_week", date(2026, 12, 7), date(2026, 12, 13)),
        ("this_month", date(2026, 12, 1), date(2026, 12, 17)),
        ("last_month", date(2026, 11, 1), date(2026, 11, 30)),
        ("last_7_days", date(2026, 12, 11), date(2026, 12, 17)),
        ("last_30_days", date(2026, 11, 18), date(2026, 12, 17)),
        ("this_year", date(2026, 1, 1), date(2026, 12, 17)),
    ],
)
def test_a_period_is_worked_out_by_code(period, first, last):
    assert dates_of(period, TODAY) == (first, last)


def test_periods_across_a_year_and_on_a_monday():
    assert dates_of("last_month", date(2027, 1, 5)) == (date(2026, 12, 1), date(2026, 12, 31))
    assert dates_of("last_week", date(2027, 1, 1)) == (date(2026, 12, 21), date(2026, 12, 27))
    assert dates_of("this_week", date(2026, 12, 14)) == (date(2026, 12, 14), date(2026, 12, 14))
    assert dates_of("last_month", date(2026, 3, 31)) == (date(2026, 2, 1), date(2026, 2, 28))


def test_the_days_in_words():
    assert span(date(2026, 12, 7), date(2026, 12, 7)) == "7 Dec 2026"
    assert span(date(2026, 12, 7), date(2026, 12, 13)) == "7 to 13 Dec 2026"
    assert span(date(2026, 11, 18), date(2026, 12, 17)) == "18 Nov to 17 Dec 2026"
    assert span(date(2026, 12, 28), date(2027, 1, 3)) == "28 Dec 2026 to 3 Jan 2027"


@pytest.mark.parametrize(
    ("words", "named"),
    [
        ("hours per week for Meera", False),
        ("weekly retake trend", False),
        ("who logged the most hours", False),
        ("hours in the last fortnight", True),
        ("retakes in March", True),
        ("completed tasks since monday", True),
        ("hours in the last two weeks", True),
        ("versions in 2025", True),
    ],
)
def test_what_names_a_span_of_time(words, named):
    assert names_a_time(words) is named


def test_hours_last_week_with_those_waiting_for_approval():
    answer, asked = added_up(
        "hours logged last week", "hours_logged", period="last_week", figures={"total": "1234.50", "pending": "3.00"}
    )
    first, last = dates_of("last_week", now())
    assert asked == {
        "measure": "hours",
        "group_by": "none",
        "project": MIRAGE,
        "start_date": first.isoformat(),
        "end_date": last.isoformat(),
    }
    assert (
        answer.text
        == f"Approved hours in MIRAGE, last week ({span(first, last)}): 1,234.5. Another 3 are waiting for approval."
    )
    assert answer.table is None and answer.chart is None and answer.answered


def test_only_their_own_hours_are_said_to_be_theirs():
    answer, _ = added_up("how many hours were logged", "hours_logged", figures={"total": "4.00", "own_only": True})
    assert answer.text == "Your approved hours in MIRAGE, all time: 4. You can see only your own hours."


def test_a_person_is_asked_for_by_their_account():
    answer, asked = added_up("hours Bo logged", "hours_logged", person="bo", figures={"total": "7.25"})
    assert (asked["person"], answer.text) == (BO, "Bo Rao's approved hours in MIRAGE, all time: 7.25.")
    answer, asked = added_up("my hours", "hours_logged", person="me", figures={"total": "2.00"})
    assert (asked["person"], answer.text) == (ANA, "Your approved hours in MIRAGE, all time: 2.")


def test_another_persons_hours_without_the_right_are_refused_without_a_figure():
    def refusing() -> FakeStudioHub:
        hub = FakeStudioHub()
        hub.answers["analytics/query/"] = httpx.Response(403, json={"detail": "no"})
        return hub

    answer, _ = added_up("hours Bo logged", "hours_logged", person="bo", hub=refusing())
    assert (answer.text, answer.answered) == ("You can see only your own logged hours, not another person's.", False)
    answer, _ = added_up("retakes", "retake_count", hub=refusing())
    assert answer.text == "The retakes aren't open to you."


def test_retakes_by_department_ranked_with_a_chart():
    groups = [
        {"id": "Compositing", "label": "Compositing", "value": 3},
        {"id": "FX", "label": "FX", "value": 1},
        {"id": None, "label": "", "value": 1},
    ]
    answer, asked = added_up(
        "retakes per department",
        "retake_count",
        "department",
        figures={"total": 5, "groups": groups, "since": "2020-01-01T00:00:00+00:00"},
    )
    assert asked == {"measure": "retakes", "group_by": "department", "project": MIRAGE}
    assert (
        answer.text
        == "Retakes in MIRAGE, all time: 5. The status history starts on 1 Jan 2020. Compositing has the most: 3."
    )
    assert figures_of(answer) == {"Compositing": 3, "FX": 1, "No department": 1}
    assert answer.table.columns[0] == ("name", "Department", "text") and answer.chart == "bar"


def test_retakes_per_person_are_by_who_has_the_task_now():
    groups = [{"id": BO, "label": "Bo Rao", "value": 2}, {"id": None, "label": "", "value": 2}]
    answer, _ = added_up("who got the most retakes", "retake_count", "person", figures={"total": 4, "groups": groups})
    assert answer.table.columns[0][1] == "Assigned to" and figures_of(answer) == {"Bo Rao": 2, "Nobody": 2}
    assert "most" not in answer.text


def test_history_that_starts_inside_the_period_is_said_and_one_before_it_is_not():
    first, _ = dates_of("this_year", now())
    later = (first + timedelta(days=40)).isoformat() + "T09:00:00+00:00"
    answer, _ = added_up("retakes this year", "retake_count", period="this_year", figures={"total": 2, "since": later})
    assert (
        f"The status history starts on {span(first + timedelta(days=40), first + timedelta(days=40))}." in answer.text
    )
    answer, _ = added_up(
        "retakes last week",
        "retake_count",
        period="last_week",
        figures={"total": 2, "since": "2020-01-01T00:00:00+00:00"},
    )
    assert "history" not in answer.text


def test_completed_tasks_by_week_draw_a_line_and_say_when_weeks_add_up_to_more():
    weeks = [
        {"id": "2026-11-30", "label": "2026-11-30", "value": 2},
        {"id": "2026-12-07", "label": "2026-12-07", "value": 1},
    ]
    answer, asked = added_up(
        "tasks completed per week", "completed_task_count", "week", figures={"total": 2, "groups": weeks}
    )
    assert asked["group_by"] == "week" and "start_date" not in asked
    assert (
        answer.text
        == "Completed tasks in MIRAGE, all time: 2. A task finished again in another week counts in both weeks."
    )
    assert answer.chart == "line" and answer.table.columns[0] == ("name", "Week of", "date")
    assert [row["name"] for row in answer.table.rows] == ["2026-11-30", "2026-12-07"]


def test_hours_by_person_have_the_waiting_hours_beside_them():
    groups = [
        {"id": BO, "label": "Bo Rao", "value": "10.50", "pending": "1.00"},
        {"id": ANA, "label": "Ana Iyer", "value": "2.00", "pending": "0.00"},
    ]
    answer, _ = added_up(
        "who logged the most hours",
        "hours_logged",
        "person",
        figures={"total": "12.50", "pending": "1.00", "groups": groups},
    )
    assert (
        answer.text
        == "Approved hours in MIRAGE, all time: 12.5. Another 1 are waiting for approval. Bo Rao has the most: 10.5."
    )
    assert answer.table.rows[0] == {"name": "Bo Rao", "value": 10.5, "pending": 1.0}
    assert [key for key, _, _ in answer.table.columns] == ["name", "value", "pending"]


def test_groups_left_out_are_said():
    groups = [{"id": str(n), "label": f"SQ{n:03d}", "value": 100 - n} for n in range(100)]
    answer, _ = added_up(
        "retakes per sequence", "retake_count", "sequence", figures={"total": 9999, "groups": groups, "more": 7}
    )
    assert answer.text.endswith("The table shows the first 100 of 107.") and answer.table.total == 107
    assert answer.chart is None  # too many bars to read


def test_per_project_is_over_every_project_open_to_them():
    answer, asked = added_up("hours per project", "hours_logged", "project", figures={"total": "3.00"})
    assert "project" not in asked and answer.text.startswith("Approved hours in the projects open to you, all time")


def test_filters_are_looked_up_and_one_not_written_is_left_out():
    _, asked = added_up(
        "comp retakes in SQ010 for Bo", "retake_count", department="comp", sequence="SQ010", person="bo"
    )
    assert (asked["department"], asked["sequence"], asked["person"]) == ("Compositing", _id(50), BO)
    _, asked = added_up("how many retakes", "retake_count", department="Lighting")
    assert "department" not in asked
    answer, asked = added_up("retakes in xyz dept", "retake_count", department="xyz")
    assert (asked, answer.text) == ({}, "I don't know a department called xyz.")


def test_a_period_nobody_wrote_is_left_out_and_one_they_wrote_otherwise_is_said():
    answer, asked = added_up("how many retakes", "retake_count", period="last_week")
    assert "start_date" not in asked and ", all time:" in answer.text
    answer, asked = added_up("retakes in March", "retake_count", period="last_month")
    assert asked == {} and not answer.answered and answer.text.startswith("I can add up figures for today")


def test_versions_over_a_period_are_the_versions_submitted_then():
    _, asked = added_up("how many versions last week", "version_count", period="last_week")
    assert asked["measure"] == "submitted_versions"
    _, asked = added_up("versions per week", "version_count", "week")
    assert asked["measure"] == "submitted_versions"
    answer, asked = added_up(
        "pending review versions last week", "version_count", period="last_week", status="Pending Review"
    )
    assert asked == {} and not answer.answered
    answer, _ = added_up("versions Bo submitted", "submitted_version_count", person="bo", figures={"total": 3})
    assert answer.text == "Versions submitted by Bo Rao in MIRAGE, all time: 3."


def test_figures_as_they_are_now_have_no_period():
    answer = count("tasks this week", "task_count", period="this_week")
    assert not answer.answered and answer.text.startswith("I count tasks, shots and versions as they are now.")


def test_a_chart_only_beside_a_table_of_two_rows_or_more():
    assert count("by status", "shot_count", "status").chart == "bar"
    assert count("approved shots", "shot_count", status="Approved").chart is None
    assert count("per project", "shot_count", "project").chart == "bar"


def test_the_model_may_choose_a_period():
    assert (
        RunMetric(action="run_metric", metric="hours_logged", group_by="none", period="last_week").period == "last_week"
    )
    with pytest.raises(ValueError):
        tools.parse({"action": "run_metric", "metric": "hours_logged", "group_by": "none", "period": "last_quarter"})


# -- the rest


def test_without_a_project_it_asks_for_one():
    assert read("my tasks", {"action": "list_tasks"}, project=None).text == "Choose a project in the toolbar first."


def test_a_change_is_offered_as_a_card_and_not_made():
    hub = FakeStudioHub()
    answer = read("x", {"action": "set_task_status", "task": "SH010_COMP", "status": "Approved"}, hub=hub)
    assert answer.text == "Shall I move SH010_COMP from In Progress to Approved?"
    assert answer.link == f"/tasks/{_id(11)}" and answer.card and answer.card.link == answer.link
    assert {request.method for request in hub.requests} == {"GET"}


def test_a_failing_studiohub_is_an_error_never_an_empty_answer():
    hub = FakeStudioHub()
    hub.answers["tasks/"] = httpx.Response(500, json={"detail": "no"})
    with pytest.raises(StudioHubError):
        read("tasks", {"action": "list_tasks"}, hub=hub)


def test_the_persons_token_goes_with_every_call_and_stays_out_of_sight():
    hub = FakeStudioHub()
    read("my tasks", {"action": "list_tasks", "assignee": "me"}, hub=hub)
    assert {request.headers["authorization"] for request in hub.requests} == {"Bearer ana"}
    assert "secret" not in repr(StudioHub(connect(Settings(), transport=hub.transport()), "secret"))


def test_goa_is_only_goa():
    assert codes(read("tasks", {"action": "list_tasks"}, project=GOA)) == ["GO010_COMP"]


# -- a project named in the question


def test_a_named_project_takes_the_place_of_the_toolbars():
    for said in ("GOA", "goa nights"):
        answer = read(f"tasks in {said}", {"action": "list_tasks", "project": said})
        assert (answer.text, codes(answer)) == ("There is 1 task in GOA.", ["GO010_COMP"])
    assert read("tasks in goa", {"action": "list_tasks", "project": "goa"}, project=None).text.endswith("in GOA.")


def test_a_named_project_the_person_cannot_see_is_said_and_not_answered_for_the_toolbars():
    hidden = read("tasks in GOA", {"action": "list_tasks", "project": "GOA"}, who="bo")
    missing = read("tasks in XYZ", {"action": "list_tasks", "project": "XYZ"}, who="bo")
    assert (hidden.text, missing.text) == ("I can't find a project called GOA.", "I can't find a project called XYZ.")
    assert hidden.table is None and not hidden.answered


def test_a_department_the_model_took_for_a_project_is_read_as_the_department():
    """The re-run of 2026-12-17 chose the project "FX" for "how many tasks are late in FX"."""
    for name in ("Compositing", "FX"):
        words = f"how many tasks in {name.lower()}"
        wrong = count(words, "task_count", project=name.lower())
        assert wrong.answered and wrong.text == count(words, "task_count", department=name).text
    assert count("late in xyz", "overdue_task_count", project="xyz").text == "I can't find a project called xyz."


def test_a_project_the_person_did_not_name_is_left_out():
    for action in ({"project": "GOA"}, {"project": "this project"}):
        assert read("tasks in this project", {"action": "list_tasks", **action}).text.endswith("in MIRAGE.")
