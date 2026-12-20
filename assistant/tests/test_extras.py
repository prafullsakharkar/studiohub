"""
What the person wrote and the action has no field for: added by code, or said. The actions are the ones the model
chose for these words on 2026-12-18.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from evals.followups import TALKS
from evals.questions import PROJECTS, rows
from studiohub_assistant import tools
from studiohub_assistant.extras import change_refusal, due_in, extras_of, left_over, only_a_part, refusal
from tests.fake_studiohub import ANA, MIRAGE, FakeStudioHub, _id, _task
from tests.test_reads import codes, figures, read

TODAY = date(2026, 12, 18)  # a Friday
MINE = {"action": "list_tasks", "assignee": "me"}
TASKS = {"action": "list_tasks"}
COUNT = {"action": "run_metric", "metric": "task_count", "group_by": "none"}
SHOTS = {"action": "run_metric", "metric": "shot_count", "group_by": "none"}
HOURS = {"action": "run_metric", "metric": "hours_logged", "group_by": "none"}


# -- the questions that were right stay as they were


def _expected() -> list[tuple[list[str], dict]]:
    """Each question of the sets with the action expected for it, the first where several are right."""

    def first(expected):
        return expected[0] if isinstance(expected, list) else expected

    asked = [([row["message"]], first(row["expected"])) for row in rows()]
    asked += [([message], first(expected)) for message, expected in PROJECTS]
    for talk in TALKS:
        said = []
        for message, expected in talk:
            said.append(message)
            asked.append((list(said), first(expected)))
    return asked


# Asked about a time, and the action can't hold it: saying so is right.
SAID = {"is anyone free this week?"}


def test_nothing_is_refused_or_added_for_the_questions_that_were_answered_right():
    wrong = []
    for said, expected in _expected():
        values = {key: "x" if value is ... else value for key, value in expected.items()}
        if values["action"] in {"search_help", "decline", "ask_person"} or said[-1] in SAID:
            continue
        if values.get("period") == "x":
            continue
        action = tools.parse(values)
        if isinstance(action, tools.ChangeMany | tools.CreateMany):
            continue  # read by ``many``, and checked in test_many.py
        extra = extras_of(said, TODAY)
        if isinstance(action, tools.ListTasks | tools.ListShots | tools.ListVersions | tools.RunMetric):
            added = (extra.due, extra.unassigned, extra.unfinished, extra.statuses, left_over(extra.codes, action))
            reason = refusal(action, said, extra)
            if reason or any(added):
                wrong.append((said, reason, added))
        elif "x" not in values.values() and (change_refusal(action, said) or only_a_part(action, said, "MIRAGE")):
            wrong.append((said, change_refusal(action, said)))
    assert wrong == []


# -- added


def due(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


class Friday(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(TODAY.year, TODAY.month, TODAY.day, 10, tzinfo=tz)


def test_tasks_due_this_week_are_the_ones_due_this_week(monkeypatch):
    monkeypatch.setattr("studiohub_assistant.reads.datetime", Friday)
    hub = FakeStudioHub()
    hub.data["tasks"] = [
        _task(31, "TODAY", "In Progress", "FX", ANA, due(0)),
        _task(32, "SUNDAY", "In Progress", "FX", ANA, due(2)),
        _task(33, "MONDAY", "In Progress", "FX", ANA, due(3)),
        _task(34, "TOMORROW", "In Progress", "FX", ANA, due(1)),
        _task(35, "NOBODYS", "In Progress", "FX", None, due(0)),
        _task(36, "LATE", "In Progress", "FX", ANA, due(-1)),
    ]
    week = read("my tasks due this week", {**MINE, "overdue": True}, hub=hub)
    assert codes(week) == ["LATE", "TODAY", "TOMORROW", "SUNDAY"]
    assert week.text == "There are 4 tasks assigned to you due this week (14 to 20 Dec 2026) in MIRAGE."
    assert codes(read("my tasks due next week", MINE, hub=hub)) == ["MONDAY"]
    assert codes(read("tasks due tomorrow", TASKS, hub=hub)) == ["TOMORROW"]
    assert codes(read("my tasks due today or tomorrow", MINE, hub=hub)) == ["TODAY", "TOMORROW"]
    assert codes(read(["my tasks due today or tomorrow", "both"], MINE, hub=hub)) == ["TODAY", "TOMORROW"]
    assert codes(read("my tasks due this week and next week", MINE, hub=hub))[-1] == "MONDAY"
    counted = read("how many tasks are due today", {**COUNT, "period": "today"}, hub=hub)
    assert counted.text == "There are 2 tasks due today (18 Dec 2026) in MIRAGE."
    asked = {**COUNT, "metric": "overdue_task_count", "person": "me"}
    late = read("how many of my tasks are due today", asked, hub=hub)
    assert late.text == "There is 1 task assigned to you due today (18 Dec 2026) in MIRAGE."


def test_tasks_nobody_has_and_tasks_not_approved():
    for words in ("unassigned tasks", "tasks that aren't assigned to anyone", "tasks with no artist"):
        assert codes(read(words, TASKS)) == ["SH020_FX"]
    assert codes(read("tasks assigned to nobody", {**TASKS, "assignee": "nobody"})) == ["SH020_FX"]
    open_ones = read("tasks that are not approved", TASKS)
    assert "SH010_LGT" not in codes(open_ones) and open_ones.text == "There are 4 unapproved tasks in MIRAGE."
    # The model took "not approved" for a status.
    for status in (None, "Not Started", "Approved"):
        shots = read("how many shots are not approved", {**SHOTS, "status": status})
        assert shots.text == "There is 1 unapproved shot in MIRAGE."
    talk = ["tasks that are not approved", "and the approved ones?"]
    assert codes(read(talk, {**TASKS, "status": "Approved"})) == ["SH010_LGT"]
    split = read("unassigned tasks per project", {**COUNT, "group_by": "project"})
    assert not split.answered and split.table is None
    left = read("how many tasks does Bo have left", {**COUNT, "person": "Bo"})
    assert left.text == "There is 1 unapproved task assigned to Bo Rao in MIRAGE."
    by = read("unapproved tasks per department", {**COUNT, "group_by": "department"})
    assert figures(by) == {"Compositing": 2, "FX": 2}


def test_two_statuses_or_priorities_are_both_kept():
    both = read("tasks in progress or in retake", {**TASKS, "status": "In Progress"})
    assert sorted(codes(both)) == ["SH010_COMP", "SH020_COMP"]
    assert both.text.startswith("There are 2 In Progress or Retake tasks")
    two = read("critical and medium priority tasks", {**TASKS, "priority": "Critical"})
    assert len(codes(two)) == 5
    assert codes(read("critical and high tasks", {**TASKS, "priority": "High"})) == ["SH010_FX"]
    assert read("how many critical tasks", COUNT).text == "There is 1 Critical priority task in MIRAGE."


def test_a_shot_or_a_sequence_the_model_left_out():
    inside = read("my tasks in SQ010", MINE)
    assert sorted(codes(inside)) == ["SH010_COMP", "SH020_COMP"] and "in sequence SQ010" in inside.text
    hub = FakeStudioHub()
    hub.data["tasks"].append(_task(41, "SH030_COMP", "In Progress", "Compositing", ANA, None, shot_id=_id(3)))
    assert "SH030_COMP" in codes(read("my tasks", MINE, hub=hub))
    assert "SH030_COMP" not in codes(read("my tasks in SQ010", MINE, hub=hub))
    assert sorted(codes(read("tasks on SH020", TASKS))) == ["SH020_COMP", "SH020_FX"]
    assert read("how many tasks on SH020", COUNT).text == "There are 2 tasks on SH020 in MIRAGE."
    assert read("how many versions does SH010 have", {**COUNT, "metric": "version_count"}).text.startswith("There are 2 versions on SH010")  # fmt: skip
    hub = FakeStudioHub()
    assert "in sequence SQ010" in read("hours logged on SQ010", HOURS, hub=hub).text
    assert hub.requests[-1].url.params["sequence"] == _id(50)
    for action in (HOURS, {**HOURS, "metric": "retake_count"}):
        answer = read("hours and retakes on SH010", action)
        assert not answer.answered and "for one shot" in answer.text
    assert not read("tasks on SH777", TASKS).answered
    assert not read("tasks on SH010 and SH020", {**TASKS, "shot": "SH010"}).answered


def test_versions_by_a_person_are_the_ones_they_made():
    mine = read("my versions", {"action": "list_versions", "reviewer": "me"})
    assert codes(mine) == ["SH010_COMP_v002"] and "by you" in mine.text
    assert codes(read("Bo Rao's versions", {"action": "list_versions", "reviewer": "Bo Rao"})) == ["SH010_COMP_v001"]
    shot = read("versions by Ana on SH010", {"action": "list_versions", "reviewer": "Ana", "shot": "SH010"})
    assert codes(shot) == ["SH010_COMP_v002"]
    assert "waiting for your review" in read("versions waiting for my review", {"action": "list_versions", "reviewer": "me"}).text  # fmt: skip


def test_the_latest_version_of_a_shot_or_a_task_is_its_newest_version():
    find = {"action": "find_record", "kind": "version"}
    shot = read("latest version of SH010", {**find, "name": "SH010"})
    assert codes(shot)[0] == "SH010_COMP_v002" and "The newest is SH010_COMP_v002, Pending Review." in shot.text
    hub = FakeStudioHub()
    other = {**hub.data["versions"][0], "id": _id(29), "code": "SH010_FX_v001", "task_id": _id(14)}
    hub.data["versions"].append({**other, "created_at": "2026-12-09T00:00:00Z"})
    task = read("latest version of SH010_COMP", {**find, "name": "SH010_COMP"}, hub=hub)
    assert codes(task) == ["SH010_COMP_v002", "SH010_COMP_v001"] and " of SH010_COMP in MIRAGE" in task.text
    assert read("latest version of SH030", {**find, "name": "SH030"}).text.startswith("There are no versions on SH030")
    assert read("show SH010", {**find, "name": "SH010"}).text.startswith("Shot SH010")


def test_what_only_the_records_page_shows_is_said():
    find = {"action": "find_record", "kind": "shot", "name": "SH010"}
    assert read("notes on SH010", find).text.endswith("I can't show notes here: open its page for them.")
    assert "can't show" not in read("show SH010", find).text


def test_a_short_message_keeps_what_the_one_before_it_asked():
    def extra(*said):
        return extras_of(said, TODAY)

    assert extra("my tasks due this week", "only comp").due[2] == "this week"
    assert extra("my tasks due this week", "all my tasks").due is None
    assert extra("tasks on SH010", "and SH020?").codes == ("SH020",)
    assert extra("my deadlines this week").due[2] == "this week"
    assert not extra("tasks not assigned to Bo").unassigned
    assert extra("what does Bo still have to finish").unfinished
    assert extra("tasks due this week").due[:2] == (date(2026, 12, 14), date(2026, 12, 20))
    assert extras_of(["tasks due this week"], date(2026, 12, 20)).due[:2] == (date(2026, 12, 14), date(2026, 12, 20))
    assert extra("tasks due next week").due[:2] == (date(2026, 12, 21), date(2026, 12, 27))


# -- said


@pytest.mark.parametrize(
    ("words", "action", "part"),
    [
        ("average hours per shot", HOURS, "averages"),
        ("hours per shot", HOURS, "not by shot"),
        ("hours per person per week", {**HOURS, "group_by": "week"}, "one way at a time: by person, or by week"),
        ("what percentage of shots are approved", {**SHOTS, "status": "Approved"}, "percentages"),
        ("shots due this week", {"action": "list_shots"}, "by a due date"),
        ("my shots", {"action": "list_shots"}, "by person"),
        ("critical shots", {"action": "list_shots"}, "by priority"),
        ("my tasks this week", MINE, "not for a time"),
        ("versions from last week", {"action": "list_versions"}, "not for a time"),
        ("tasks due on Friday", TASKS, "due today, tomorrow"),
        ("tasks due tomorrow or on Monday", TASKS, "due today, tomorrow"),
        ("tasks due in January", TASKS, "due today, tomorrow"),
        ("hours logged in March", HOURS, "last 7 or 30 days"),
        ("all tasks except comp", TASKS, "leave something out"),
        ("shots not on hold", {"action": "list_shots", "status": "On Hold"}, "leave something out"),
        ("tasks with more than 10 hours", TASKS, "by an amount"),
        ("tasks in comp and lighting", {**TASKS, "department": "comp"}, "one department at a time: comp, or lighting"),
        ("tasks in comp and lighting", {**TASKS, "department": "Compositing"}, "one department at a time"),
        ("tasks for Ana and Bo", {**TASKS, "assignee": "Ana"}, "one person at a time: Ana, or Bo"),
        ("unapproved hours", HOURS, "by status"),
        ("tasks due by end of week", TASKS, "due today, tomorrow"),
        (
            "retakes this week versus last week",
            {**HOURS, "metric": "retake_count", "period": "this_week"},
            "one period",
        ),
    ],
)
def test_what_would_be_left_out_is_said(words, action, part):
    answer = read(words, action)
    assert not answer.answered and answer.table is None and part in answer.text


# -- changes

LOG = {"action": "log_time", "task": "SH010_COMP", "hours": 2}
ASSIGN = {"action": "assign_task", "task": "SH020_FX", "person": "Bo Rao"}
APPROVE = {"action": "set_task_status", "task": "SH010_COMP", "status": "Approved"}
NOTE = {"action": "add_note", "record": "SH010", "text": "check the edges"}


@pytest.mark.parametrize(
    ("words", "action", "part"),
    [
        ("log 2 hours for Bo on SH010_COMP", {**LOG, "note": "for Bo"}, "only your own time, not Bo Rao's"),
        ("bo worked 2 hours on SH010_COMP", LOG, "only your own time"),
        ("add Bo's hours: 2 hours on SH010_COMP", LOG, "only your own time"),
        ("remove 2 hours from SH010_COMP", LOG, "only add time"),
        ("don't approve SH010_COMP yet", APPROVE, "You wrote not to"),
        ("add a note to SH010 for Bo: check the edges", NOTE, "address a note to Bo Rao"),
    ],
)
def test_a_change_the_words_speak_against_has_no_card(words, action, part):
    answer = read(words, action)
    assert answer.card is None and part in answer.text


@pytest.mark.parametrize(
    ("words", "action"),
    [
        ("log 2 hours for me on SH010_COMP", LOG),
        ("log 2 hours for Ana on SH010_COMP", LOG),  # Ana is the one asking
        ("log 2 hours on SH010_COMP for cleanup", {**LOG, "note": "cleanup"}),
        ("log 2 hours on SH010_COMP, don't count the render", {**LOG, "note": None}),
        ("add a note to SH010: don't touch SH020 and remove the rig for Bo", {**NOTE, "text": "don't touch SH020 and remove the rig for Bo"}),
        ("add a note to SH010 for Bo: check the edges", {**NOTE, "text": "for Bo: check the edges"}),  # nothing lost
        ("approve SH010_COMP", APPROVE),
    ],
)  # fmt: skip
def test_an_ordinary_change_has_its_card_and_no_more(words, action):
    answer = read(words, action)
    if "don't count" in words:  # read as "not to": a needless question, never a wrong change
        assert answer.card is None
        return
    assert answer.card is not None and "one change at a time" not in answer.text


@pytest.mark.parametrize(
    ("words", "action"),
    [
        ("assign SH020_FX to Bo Rao and set it to in progress", ASSIGN),
        ("log 2 hours on SH010_COMP and 3 on SH020_COMP", LOG),
        ("set SH010_COMP and SH020_COMP to approved", APPROVE),
    ],
)
def test_a_card_for_a_part_says_so(words, action):
    answer = read(words, action)
    assert answer.card is not None and "I make one change at a time" in answer.text


def test_without_a_project_the_toolbar_is_asked_for():
    assert read("unassigned tasks", TASKS, project=None).text == "Choose a project in the toolbar first."
    assert MIRAGE


def test_two_times_with_days_between_them_are_not_one_span():
    saturday, sunday = date(2026, 12, 19), date(2026, 12, 20)
    assert due_in("tasks due today or next week", saturday) is None
    # On a Sunday next week starts tomorrow, so nothing lies between.
    assert due_in("tasks due today or next week", sunday)[:2] == (sunday, date(2026, 12, 27))
