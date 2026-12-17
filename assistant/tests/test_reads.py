from __future__ import annotations

import asyncio

import httpx
import pytest

from studiohub_assistant import tools
from studiohub_assistant.config import Settings
from studiohub_assistant.reads import Answer, Reader
from studiohub_assistant.studiohub import Person, StudioHub, StudioHubError, connect
from tests.fake_studiohub import ANA, BO, GOA, MIRAGE, FakeStudioHub, _id


def read(words: str, action: dict, *, who="ana", project=MIRAGE, hub: FakeStudioHub | None = None) -> Answer:
    hub = hub or FakeStudioHub()

    async def run():
        async with connect(Settings(), transport=hub.transport()) as http:
            api = StudioHub(http, who)
            row = await api.get(f"projects/{project}/") if project else None
            person = Person({"ana": ANA, "bo": BO}[who], who)
            return await Reader(api, person, row, words, "UTC").answer(tools.parse(action))

    return asyncio.run(run())


def count(words: str, metric: str, group_by: str = "none", **more) -> Answer:
    return read(words, {"action": "run_metric", "metric": metric, "group_by": group_by, **more})


def figures(answer: Answer) -> dict:
    return {row["name"]: row["count"] for row in answer.table.rows}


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
        {"metric": "hours_logged", "group_by": "person"},
        {"metric": "retake_count", "group_by": "none"},
        {"metric": "task_count", "group_by": "week"},
        {"metric": "task_count", "group_by": "person"},
        {"metric": "task_count", "group_by": "none", "status": "On Hold"},
        {"metric": "task_count", "group_by": "none", "sequence": "SQ010"},
        {"metric": "shot_count", "group_by": "none", "department": "comp"},
    ],
)
def test_what_cannot_be_counted_yet_is_said(action):
    answer = read("comp SQ010", {"action": "run_metric", **action})
    assert not answer.answered
    assert not any(letter.isdigit() for letter in answer.text)


# -- the rest


def test_without_a_project_it_asks_for_one():
    assert read("my tasks", {"action": "list_tasks"}, project=None).text == "Choose a project in the toolbar first."


def test_a_change_is_not_made_and_points_to_the_page():
    answer = read("x", {"action": "set_task_status", "task": "SH010_COMP", "status": "Approved"})
    assert answer.text == "I can't change anything yet. You can do it on the page of SH010_COMP."
    assert answer.link == f"/tasks/{_id(11)}"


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
