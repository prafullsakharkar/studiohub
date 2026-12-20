"""The step-by-step route in the service: when it takes over, what the person gets, and that the first answer stands."""

from __future__ import annotations

import json

import httpx
import pytest
from starlette.testclient import TestClient

from evals.questions import rows
from studiohub_assistant.app import log
from studiohub_assistant.further import answer_from, follows_on, goes_further, ties_records
from studiohub_assistant.guide import topics
from studiohub_assistant.lookups import Found, LookUp, in_words
from studiohub_assistant.loop import Outcome
from studiohub_assistant.reads import SHOWN, Answer
from studiohub_assistant.studiohub import _parts
from studiohub_assistant.tools import parse
from tests.fake_studiohub import BO, GOA, MIRAGE
from tests.test_app import CHAT, Site, ask, sign
from tests.test_trial import look, must, say

NO_IDEA = {"action": "search_help", "query": "x"}
NO_PAGE = {"page": "none"}
ALL_SHOTS = {"action": "list_shots"}
FIRST = "The user guide has nothing on that yet. Your lead or coordinator may know."


def site(tmp_path, *answers, **settings) -> Site:
    return Site(tmp_path, *answers, **{"look_further": True} | settings)


def lines(client: TestClient, message: str, **more) -> list[dict]:
    body = {"message": message, "project_id": MIRAGE, **more}
    return [json.loads(one) for one in client.post(CHAT, json=body, headers=sign("ana")).text.splitlines()]


def test_off_by_default_and_then_no_record_reaches_the_model(tmp_path):
    one = Site(tmp_path, NO_IDEA, NO_PAGE)
    with TestClient(one.app) as client:
        assert ask(client, "which shot isn't in any sequence?")["answer"]["text"] == FIRST
    assert len(one.asked) == 2


def test_it_takes_over_when_the_first_route_has_no_answer(tmp_path):
    one = site(
        tmp_path,
        NO_IDEA,
        NO_PAGE,
        look("tasks", must("assignee", "is", "me"), show=["status", "due"]),
        say("These are yours.", 1),
    )
    with TestClient(one.app) as client:
        kept = ask(client, "what's on my plate, anything late or stuck")
        answer = kept["answer"]
        assert answer["text"] == "These are yours." and answer["answered"]
        assert answer["table"]["columns"] == [
            ["code", "Code", "link"],
            ["status", "Status", "text"],
            ["due", "Due", "date"],
            ["assignee", "Assignee", "text"],
        ]
        assert {row["assignee"] for row in answer["table"]["rows"]} == {"Ana Iyer"}
        assert all(row["link"].startswith("/tasks/") for row in answer["table"]["rows"])
        assert answer["table"]["total"] == len(answer["table"]["rows"]) > 0
        assert answer["looked_up"] == ["1. Tasks in MIRAGE where assignee is me"]
        again = client.get(f"/assistant/v1/conversations/{kept['conversation_id']}", headers=sign("ana")).json()
        assert again["messages"][0]["answer"] == answer
    assert one.hub.writes == []


def test_it_takes_over_when_one_action_would_leave_a_part_out(tmp_path):
    one = site(
        tmp_path,
        ALL_SHOTS,
        look("tasks", must("department", "is", "Compositing")),
        look("shots", must("code", "not_in_step", "1.on")),
        say("These have none.", 2),
    )
    with TestClient(one.app) as client:
        answer = ask(client, "shots that have no comp task")["answer"]
    assert answer["text"] == "These have none."
    assert answer["looked_up"][1] == "2. Shots in MIRAGE where code is not among the shots and assets of step 1"


@pytest.mark.parametrize(
    ("words", "answers", "asked"),
    [
        ("my tasks", [{"action": "list_tasks", "assignee": "me"}], 1),
        ("SH999", [], 0),
        ("how do I print a call sheet", [NO_IDEA, NO_PAGE], 2),
        ("what's the capital of Spain", [{"action": "decline"}, NO_PAGE], 2),
        ("how do I assign a task", [NO_IDEA, {"page": "assign"}], 2),
        ("set SH999_COMP to approved", [{"action": "set_task_status", "task": "SH999_COMP", "status": "Approved"}], 1),
        ("which project has the most shots?", [{"action": "run_metric", "metric": "shot_count", "group_by": "project"}], 1),
    ],
)  # fmt: skip
def test_it_stays_out_of_what_the_first_route_does(tmp_path, words, answers, asked):
    one = site(tmp_path, *answers)
    with TestClient(one.app) as client:
        assert ask(client, words)["answer"]["looked_up"] == []
    assert len(one.asked) == asked


@pytest.mark.parametrize(
    "steps",
    [
        [{"step": "hand_over", "to": "guide"}],
        [{"step": "hand_over", "to": "not_studiohub"}],
        [{"step": "hand_over", "to": "change"}],
        [],  # the model server fails
        ["nonsense"] * 6,
    ],
)
def test_whatever_goes_wrong_the_first_answer_stands(tmp_path, steps):
    one = site(tmp_path, NO_IDEA, NO_PAGE, *steps)
    with TestClient(one.app) as client:
        answer = ask(client, "which shot isn't in any sequence?")["answer"]
    assert (answer["text"], answer["looked_up"]) == (FIRST, [])


def test_studiohub_failing_half_way_leaves_the_first_answer(tmp_path):
    one = site(tmp_path, NO_IDEA, NO_PAGE, look("shots"), say("Done.", 1))
    one.hub.answers["shots/"] = httpx.Response(500)
    with TestClient(one.app) as client:
        assert ask(client, "which shot isn't in any sequence?")["answer"]["text"] == FIRST


def test_a_fault_of_our_own_leaves_the_first_answer_and_is_logged_without_its_words(tmp_path, monkeypatch, caplog):
    async def broken(*_, **__):
        raise KeyError("SH010 secret")

    monkeypatch.setattr("studiohub_assistant.app.work_out", broken)
    one = site(tmp_path, NO_IDEA, NO_PAGE)
    with TestClient(one.app) as client:
        log.addHandler(caplog.handler)
        try:
            assert ask(client, "which shot isn't in any sequence?")["answer"]["text"] == FIRST
        finally:
            log.removeHandler(caplog.handler)
    assert '"further": "failed: KeyError"' in caplog.text and "secret" not in caplog.text


def test_the_person_hears_what_is_being_looked_up(tmp_path):
    one = site(tmp_path, NO_IDEA, NO_PAGE, look("tasks"), look("shots"), say("Done.", 1))
    with TestClient(one.app) as client:
        told = [(one.get("step"), one.get("what")) for one in lines(client, "anything odd going on")][:-1]
    assert told == [("choosing", None), ("reading", None), ("looking", "tasks"), ("looking", "shots")]


def test_a_question_back_is_passed_on(tmp_path):
    one = site(tmp_path, NO_IDEA, NO_PAGE, {"step": "ask", "question": "Late by date, or by hours?"})
    with TestClient(one.app) as client:
        answer = ask(client, "what is late")["answer"]
    assert (answer["text"], answer["answered"]) == ("Late by date, or by hours?", False)


def test_a_short_reply_goes_on_from_a_step_by_step_answer(tmp_path):
    steps = [look("shots"), say("These.", 1)]
    one = site(tmp_path, ALL_SHOTS, *steps, ALL_SHOTS, *steps, ALL_SHOTS, *steps)
    with TestClient(one.app) as client:
        first = ask(client, "shots that have no comp task")
        same = {"conversation_id": first["conversation_id"]}
        assert ask(client, "and the shots in SQ020?", **same)["answer"]["looked_up"]
        assert ask(client, "only the approved ones", **same)["answer"]["looked_up"]
    last = one.asked[-2][1]["content"]
    assert "Before: shots that have no comp task\nBefore: and the shots in SQ020?\nonly the approved ones" in last
    # What was found is not repeated to the first choice: it knows the person's words and its own actions only.
    to_the_first = [message["content"] for message in one.asked[6] if message["role"] != "system"]
    assert to_the_first[-1] == "only the approved ones" and "SH0" not in json.dumps(to_the_first)


def test_a_whole_new_question_takes_nothing_along():
    assert follows_on(["shots that have no comp task", "my tasks due today"]) == []
    assert follows_on(["my tasks", "shots that have no comp task", "and in SQ020?"]) == ["shots that have no comp task"]


def test_my_records_go_by_who_i_am_and_not_by_my_name(tmp_path):
    one = site(tmp_path, NO_IDEA, NO_PAGE, look("tasks", must("assignee", "is", "me")), say("Yours.", 1))
    mine = [
        row["code"] for row in one.hub.data["tasks"] if row["assignee_name"] == "Ana Iyer" and row["project_id"] != GOA
    ]
    other = next(row for row in one.hub.data["tasks"] if row["assignee_id"] == BO and row["project_id"] != GOA)
    other["assignee_name"] = "Ana Iyer"  # a namesake
    with TestClient(one.app) as client:
        answer = ask(client, "what's on my plate")["answer"]
    assert sorted(row["code"] for row in answer["table"]["rows"]) == sorted(mine)
    assert BO not in json.dumps(one.asked)


def test_figures_over_a_period_are_shown_as_a_table_and_a_chart(tmp_path):
    history = {
        "step": "add_up_history",
        "measure": "hours",
        "group_by": "department",
        "from_day": "2026-12-07",
        "to_day": "2026-12-13",
    }
    one = site(tmp_path, NO_IDEA, NO_PAGE, history, say("Compositing logged 61.5 hours.", 1))
    one.hub.added_up = {"total": "99.50", "groups": [{"id": "a", "label": "Compositing", "value": "61.50"}, {"id": "b", "label": "Lighting", "value": "38.00"}]}  # fmt: skip
    with TestClient(one.app) as client:
        answer = ask(client, "was comp busier last week")["answer"]
    assert answer["table"]["rows"] == [{"label": "Compositing", "value": 61.5}, {"label": "Lighting", "value": 38}]
    assert answer["table"]["columns"] == [["label", "Department", "text"], ["value", "Hours", "number"]]
    assert answer["chart"] == "bar"
    assert answer["looked_up"] == ["1. Hours in MIRAGE, 7 to 13 Dec 2026, by department"]


def test_a_single_figure_has_no_table_and_its_step_no_records(tmp_path):
    total = {"step": "add_up_history", "measure": "retakes", "group_by": "none"}
    tied = look("shots", must("code", "in_step", "1.on"))
    one = site(tmp_path, NO_IDEA, NO_PAGE, total, tied, say("There were 7 retakes.", 1))
    one.hub.added_up = {"total": 7}
    with TestClient(one.app) as client:
        answer = ask(client, "is it going badly")["answer"]
    assert (answer["text"], answer["table"]) == ("There were 7 retakes.", None)
    assert "holds figures, not records" in one.asked[-1][-1]["content"]


def test_a_sentence_that_was_left_out_is_made_from_the_rows():
    found = Found("tasks", ["code"], [{"_id": "1", "code": "A"}, {"_id": "2", "code": "B"}], total=2, place="MIRAGE")
    answer = answer_from(Outcome("answer", "", found, unproven=True))
    assert answer.text == "There are 2 tasks in MIRAGE that fit."
    assert answer_from(Outcome("answer", "", None, unproven=True)) is None
    assert answer_from(Outcome("gave_up")) is None
    hours = Found("tasks", ["code"], [], total=153, place="MIRAGE", adds="estimated_hours")
    assert answer_from(Outcome("answer", "", hours)).text == "Estimated hours in MIRAGE: 153."


def test_a_part_of_the_rows_can_be_counted_by_status(tmp_path):
    one = site(tmp_path, NO_IDEA, NO_PAGE, look("tasks"), say("3 are approved.", 1))
    for n, row in enumerate(one.hub.data["tasks"]):
        row["status"] = "Approved" if n < 3 else "Retake"
    with TestClient(one.app) as client:
        assert ask(client, "how does it look")["answer"]["text"] == "3 are approved."


def test_the_questions_answered_right_today_keep_the_quick_route():
    slower = [row["message"] for row in rows() if ties_records(row["message"])]
    assert len(slower) <= 6, slower


@pytest.mark.parametrize(
    ("words", "ties"),
    [
        ("shots in SQ030 that have no compositing task", True),
        ("open tasks on shots that are on hold", True),
        ("versions where the task is overdue", True),
        ("did comp log more hours than lighting", True),
        ("tasks on shot SH010", False),
        ("versions of task SH010_COMP", False),
        ("shots in sequence SQ010", False),
        ("my tasks due this week", False),
        ("tasks and their status", False),
    ],
)
def test_which_questions_tie_records_together(words, ties):
    assert ties_records(words) is ties


def test_who_sees_a_part_of_a_project_is_told_so(tmp_path):
    one = site(tmp_path, NO_IDEA, NO_PAGE, look("tasks"), say("You see none.", 1))
    one.hub.people["ana"]["project_memberships"] = [
        {"project_code": "MIRAGE", "status": "active", "department": "Compositing"}
    ]
    with TestClient(one.app) as client:
        answer = ask(client, "anything in lighting")["answer"]
    assert (
        answer["text"]
        == "You see none. You are shown only the Compositing department's work in MIRAGE, so there can be more."
    )
    assert "only the Compositing department's work" in one.asked[-1][1]["content"]


@pytest.mark.parametrize(
    ("me", "part"),
    [
        ({"project_memberships": [{"project_code": "A", "department": "FX"}]}, {"A": "the FX department's"}),
        ({"project_memberships": [{"project_code": "A", "department": "", "show_id": "s"}]}, {"A": "one show's"}),
        ({"project_memberships": [{"project_code": "A", "department_id": "d"}]}, {"A": "one department's"}),
        ({"project_memberships": [{"project_code": "A", "department": "FX"}, {"project_code": "A"}]}, {}),
        ({"project_memberships": [{"project_code": "A", "department": "FX"}, {"project_code": "A", "status": "invited"}]}, {"A": "the FX department's"}),
        ({"project_memberships": [{"project_code": "A", "department": "FX"}], "all_projects": True}, {}),
        ({"project_memberships": [{"project_code": "A", "department": "FX"}], "is_superuser": True}, {}),
        ({}, {}),
    ],
)  # fmt: skip
def test_which_projects_are_seen_in_part(me, part):
    assert _parts(me) == part


@pytest.mark.parametrize(
    ("step", "words"),
    [
        (look("tasks", must("due", "before", "2026-12-07")), "Tasks in MIRAGE where due before 7 Dec 2026"),
        (look("tasks", must("assignee", "empty"), group_by="type"), "Tasks in MIRAGE where assignee is empty, by type"),
        (look("shots", must("status", "is", "Retake", "On Hold"), add_up="frames"), "Shots in MIRAGE where status is Retake or On Hold, frames added up"),
        (look("people", must("name", "in_step", "1.assignee")), "People where name is among the assignees of step 1"),
    ],
)  # fmt: skip
def test_a_look_up_in_words(step, words):
    assert in_words(LookUp.model_validate(step), "MIRAGE" if step["kind"] != "people" else "") == words


FOUND = {"looked_up": ["1. Shots in MIRAGE"]}


@pytest.mark.parametrize(
    ("said", "before", "further"),
    [
        (["shots that have no comp task", "and in SQ020?"], [FOUND], True),
        (["shots that have no comp task", "and the shots in SQ020?"], [FOUND], True),
        (["my tasks", "and in SQ020?"], [{"looked_up": []}], False),
        (["my tasks", "and in SQ020?"], [{}], False),  # kept from before
        (["shots that have no comp task", "my tasks due today"], [FOUND], False),
        (["shots that have no comp task", "my tasks", "and in SQ020?"], [FOUND, {}], False),
        (["and in SQ020?"], [], False),
    ],
)
def test_an_answered_reply_goes_further_only_after_a_step_by_step_answer(said, before, further):
    assert goes_further(parse({"action": "list_shots"}), None, Answer("There are 2 shots."), said, before) is further


def test_a_page_of_the_guide_beside_a_question_is_enough():
    asks = parse({"action": "ask_person", "question": "Which task?"})
    back = Answer("Which task?", answered=False)
    assert goes_further(asks, None, back, ["give it to someone"], [])
    assert not goes_further(asks, topics()[0], back, ["give it to someone"], [])


def test_the_first_rows_are_sent_and_all_are_counted(tmp_path):
    one = site(tmp_path, NO_IDEA, NO_PAGE, look("shots"), say("All.", 1))
    shot = next(row for row in one.hub.data["shots"] if row["project_id"] == MIRAGE)
    one.hub.data["shots"] = [{**shot, "id": f"{n}", "code": f"S{n:03d}"} for n in range(60)]
    with TestClient(one.app) as client:
        table = ask(client, "what is there")["answer"]["table"]
    assert (len(table["rows"]), table["total"]) == (SHOWN, 60)


def test_hours_of_the_person_alone_are_said_to_be(tmp_path):
    one = site(
        tmp_path, NO_IDEA, NO_PAGE, {"step": "add_up_history", "measure": "hours", "group_by": "none"}, say("5.")
    )
    one.hub.added_up = {"total": "5.00", "own_only": True}
    with TestClient(one.app) as client:
        answer = ask(client, "time spent so far")["answer"]
    assert answer["looked_up"] == ["1. Hours in MIRAGE (your own only)"]
    assert "only the person's own hours" in one.asked[-1][-1]["content"]


@pytest.mark.parametrize(
    ("steps", "said"),
    [
        (["nonsense"] * 6, True),
        ([], True),  # the model server fails
        ([{"step": "hand_over", "to": "guide"}], False),
    ],
)
def test_an_answer_to_a_part_says_so_when_the_steps_bring_none(tmp_path, steps, said):
    one = site(tmp_path, ALL_SHOTS, *steps)
    with TestClient(one.app) as client:
        answer = ask(client, "shots that have no comp task")["answer"]
    assert answer["text"].endswith("I could not look further.") is said and answer["table"]


def test_the_steps_are_given_the_time_the_site_allows(tmp_path, monkeypatch):
    given = {}

    async def noted(*_, **more):
        given.update(more)
        return Outcome("gave_up")

    monkeypatch.setattr("studiohub_assistant.app.work_out", noted)
    with TestClient(site(tmp_path, NO_IDEA, NO_PAGE, look_further_seconds=60).app) as client:
        ask(client, "which shot isn't in any sequence?")
    assert given["seconds"] == 60


@pytest.mark.parametrize(
    ("words", "further"),
    [
        ("which shots have every task approved but are not approved themselves?", True),
        ("who in compositing has nothing assigned to them?", True),
        ("is Meera busier than me? compare our open tasks", True),
        ("who can approve a shot that has open tasks", False),
        ("what's the difference between a version and a task", False),
        ("what does On Hold mean for a shot and its tasks", False),
        ("why isn't my task approved when the shot is", False),
        ("approve all the shots where every task is approved", False),
        ("what is a playlist", False),
        ("which statuses are there", False),
    ],
)
def test_a_page_of_the_guide_gives_way_to_a_question_about_records_only(words, further):
    page = topics()[0]
    assert goes_further(parse({"action": "search_help", "query": "x"}), page, Answer("Page."), [words], []) is further


@pytest.mark.parametrize(
    ("words", "answer", "further"),
    [
        ("open SH0450", "I can't find SH0450 in MIRAGE.", False),
        ("approved versions on SH220", "I can't find shot SH220 in MIRAGE.", False),
        ("shots in EP102 on hold", "I can't find sequence EP102 in MIRAGE.", True),  # it is an episode
        ("shots in sequence SQ099", "I can't find sequence SQ099 in MIRAGE.", False),
        ("the asset DragonKing", "I can't find DragonKing in MIRAGE.", True),
        ("summary of NORTHWIND", "I can't find NORTHWIND.", True),
    ],
)
def test_only_a_code_that_was_searched_as_what_it_is_stays(words, answer, further):
    action = parse({"action": "list_shots"})
    assert goes_further(action, None, Answer(answer, answered=False), [words], []) is further


def test_a_code_that_is_not_there_is_not_looked_for_again(tmp_path):
    one = site(tmp_path, {"action": "list_tasks", "shot": "SH999"})
    with TestClient(one.app) as client:
        answer = ask(client, "tasks on shot SH999")["answer"]
        assert answer["text"] == "I can't find shot SH999 in MIRAGE." and not answer["looked_up"]
    (tmp_path / "two").mkdir()
    two = site(tmp_path / "two", {"action": "find_record", "kind": "asset", "name": "DragonKing"}, look("assets"), say("No such asset.", 1))  # fmt: skip
    with TestClient(two.app) as client:
        assert ask(client, "tell me about the asset DragonKing")["answer"]["text"] == "No such asset."
