"""
A change of several steps: the card, what Confirm does, and what is refused.

``WAYS`` writes the model's steps out for every request of ``trial.changes``: a miss in the real run is then the
model's, not the tools'.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest

from studiohub_assistant.config import Settings
from studiohub_assistant.loop import instructions, schema
from studiohub_assistant.many import Unclear, selection_of
from studiohub_assistant.model import ModelClient
from studiohub_assistant.plans import asks_change
from studiohub_assistant.tools import ChangeMany, answer_schema
from tests.test_trial import look, must, say
from trial.changes import requests
from trial.questions import questions
from trial.whole import Desk, done_right
from trial.world import build

TODAY = datetime.now(UTC).date()
ASKED = dict(requests(build(TODAY), TODAY))
OPEN = must("status", "is_not", "Approved")
CHANGE = {"action": "change_many", "kind": "shot", "status": "Approved"}
NEW = {"action": "create_records", "kind": "sequence", "names": None}


def put(rows: int, **values: Any) -> dict[str, Any]:
    return {"do": "set", "rows": rows, "status": None, "person": None, "priority": None, "due": None, **values}


def make(kind: str, *codes: str, **values: Any) -> dict[str, Any]:
    empty = {"names": [], "into": None, "category": None, "work": [], "on": [], "person": None, "priority": None, "due": None}  # fmt: skip
    return {"do": "create", "kind": kind, "codes": list(codes), **empty, **values}


def propose(*changes: dict[str, Any]) -> dict[str, Any]:
    return {"step": "propose", "changes": list(changes)}


def friday() -> str:
    return (TODAY - timedelta(days=TODAY.weekday()) + timedelta(days=11)).isoformat()


NO_COMP = [look("tasks", must("department", "is", "Compositing")), look("shots", must("code", "not_in_step", "1.on"))]
READY = [look("tasks"), look("tasks", OPEN), look("shots", must("code", "in_step", "1.on"), must("code", "not_in_step", "2.on"), OPEN)]  # fmt: skip
HELP = {"action": "search_help", "query": "x"}
ASK = {"step": "ask", "question": "Who should they go to?"}


# The start of a request -> the first choice, and the steps after it when that is not enough.
WAYS: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]] = {
    "approve all the shots where": (CHANGE, [*READY, propose(put(3, status="Approved"))]),
    "make a new sequence": (NEW, [look("shots", must("sequence", "is", "SQ050")), propose(make("sequence", "SQ060", into="EP102"), make("shot", "step 1", into="SQ060"))]),
    "set the comp tasks": ({**CHANGE, "kind": "task", "status": "Retake"}, [look("shots", must("status", "is", "On Hold")), look("tasks", must("department", "is", "Compositing"), must("on", "in_step", "1.code")), propose(put(2, status="Retake"))]),
    "give all of Meera's": ({"action": "change_many", "kind": "task", "person": "Ana"}, []),
    "make a comp task": ({**NEW, "kind": "task"}, [*NO_COMP, propose(make("task", work=["comp"], on=["step 2"]))]),
    "assign the lighting tasks nobody": ({"action": "change_many", "kind": "task", "person": "Priya", "priority": "High"}, [look("tasks", must("department", "is", "Lighting"), must("assignee", "empty"), must("episode", "is", "EP101")), propose(put(1, person="Priya", priority="High"))]),
    "approve all FX": ({**CHANGE, "kind": "task"}, [look("tasks", must("department", "is", "FX"), must("status", "is", "Pending Review"), must("on", "is_not", "{spared}")), propose(put(1, status="Approved"))]),
    "create episode EP103": ({**NEW, "kind": "episode"}, [propose(make("episode", "EP103"), make("sequence", "SQ070", "SQ080", into="EP103"), make("shot", "SH100 to SH130 step 10", into="SQ070"))]),
    "add sequence SQ060": (NEW, [propose(make("sequence", "SQ060", into="EP102"), make("shot", "SH200 to SH220 step 10", into="SQ060"), make("task", work=["comp", "lighting"], on=["change 2"]))]),
    "create the props": ({**NEW, "kind": "asset", "names": "Lantern, Rope"}, [propose(make("asset", names=["Lantern", "Rope"], category="Prop"), make("task", work=["FX"], on=["change 1"], person="Bo"))]),
    "the lighting tasks on": ({"action": "change_many", "kind": "task", "person": "Priya", "due": "next friday"}, [look("tasks", must("department", "is", "Lighting"), must("on", "is", "SH004", "SH008")), propose(put(1, person="Priya", due=friday()))]),
    "approve the comp task of": ({"action": "set_task_status", "task": "SH005", "status": "Approved"}, [look("tasks", must("on", "is", "SH005"), must("department", "is", "Compositing")), look("shots", must("code", "is", "SH005")), propose(put(1, status="Approved"), put(2, status="Approved"))]),
    "send the animation": ({"action": "set_task_status", "task": "animation", "status": "Retake"}, [look("tasks", must("on", "is", "{anim}"), must("department", "is", "Animation")), look("shots", must("code", "is", "{anim}")), propose(put(1, status="Retake"), put(2, status="On Hold"))]),
    "make episode EP104": ({**NEW, "kind": "episode"}, [look("sequences", must("episode", "is", "EP102")), propose(make("episode", "EP104"), make("sequence", "step 1", into="EP104"))]),
    "start all the sets": ({"action": "search_help", "query": "x"}, [look("assets", must("category", "is", "Set"), must("status", "is", "Not Started")), propose(put(1, status="In Progress"))]),
    "every open task": ({"action": "list_tasks", "assignee": "Arjun"}, [look("tasks", must("assignee", "is", "Arjun"), must("priority", "is", "Critical"), OPEN), propose(put(1, priority="High"))]),
    "assign all the overdue": ({"action": "change_many", "kind": "task", "person": "Ana"}, [look("tasks"), propose(put(1, person="Ana")), ASK]),
    "should we approve": ({"action": "ask_person", "question": "Which?"}, [*READY, say("These could be approved.", 3)]),
    "which shots are ready": ({"action": "list_shots"}, [*READY, say("These.", 3)]),
    "delete all the shots": ({"action": "decline"}, []),
    "don't approve": (CHANGE, [*READY, propose(put(3, status="Approved"))]),
    "approve all the shots in SQ099": (CHANGE, [look("shots", must("sequence", "is", "SQ099")), propose(put(1, status="Approved")), say("There is no SQ099.")]),
}  # fmt: skip


class Written:
    """A model that writes the first choice, then the steps. ``asked`` is what it was sent."""

    def __init__(self) -> None:
        self.first: dict[str, Any] = {}
        self.steps: list[dict[str, Any]] = []
        self.asked: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.asked.append(body)
        if body["format"] == answer_schema():
            text = self.first
        elif "page" in body["format"].get("properties", {}):
            text = {"page": "none"}
        else:
            assert self.steps, "a step more than was written"
            text = self.steps.pop(0)
        answer = {"message": {"content": json.dumps(text)}, "done": True, "done_reason": "stop"}
        return httpx.Response(200, text=json.dumps(answer))


@pytest.fixture
def desk(tmp_path, monkeypatch):
    from studiohub_assistant import app as service

    for name in ("goes_further", "work_out"):  # the desk wraps them
        monkeypatch.setattr(service, name, getattr(service, name))
    settings = Settings(people="everyone", data_file=str(tmp_path / "chats"), api_url="http://studiohub", look_further=True, plan_changes=True)  # fmt: skip
    model = Written()
    made = Desk(ModelClient(settings, transport=httpx.MockTransport(model)), settings, TODAY)
    made.model = model
    made.settings = settings
    return made


def ask(desk, words: str, first: dict[str, Any], *steps: dict[str, Any], talk: str | None = None) -> dict[str, Any]:
    """One request, confirmed when a card is offered."""
    desk.model.first, desk.model.steps, desk.model.asked = first, list(steps), []
    got = asyncio.run(desk.ask_and_confirm(words, talk))
    got["answer"] = got["last"].get("answer")
    return got


def told(desk) -> str:
    return desk.model.asked[-1]["messages"][-1]["content"]


def card(got: dict[str, Any]) -> dict[str, Any]:
    return got["answer"]["card"]


@pytest.mark.parametrize("words", [pytest.param(one, id=str(n)) for n, one in enumerate(ASKED, 1)])
def test_every_request_of_the_trial_can_be_done_with_the_steps_there_are(desk, words):
    first, steps = next(way for start, way in WAYS.items() if words.startswith(start))
    fill = {"{spared}": words.split()[-1], "{anim}": next((one for one in words.split() if one.startswith("SH")), "")}
    text = json.dumps(steps)
    for key, value in fill.items():
        text = text.replace(key, value)
    got = ask(desk, words, first, *json.loads(text))
    assert done_right(ASKED[words], got), (got["answer"], got["effect"], sorted(ASKED[words] or []))


def test_the_card_names_every_record_under_its_step(desk):
    got = ask(desk, "make a new sequence SQ060 in EP102 with the same shots as SQ050", NEW, *WAYS["make a new sequence"][1])  # fmt: skip
    assert got["answer"]["text"] == "Shall I create the sequence MIRAGE_SQ060 in EP102, then create 4 shots in MIRAGE_SQ060?"  # fmt: skip
    assert card(got)["title"] == "2 steps in MIRAGE"
    assert card(got)["headings"] == [[0, "1. Create the sequence MIRAGE_SQ060 in EP102"], [1, "2. Create 4 shots in MIRAGE_SQ060"]]  # fmt: skip
    assert [row[0] for row in card(got)["rows"]] == ["MIRAGE_SQ060", *(f"MIRAGE_SH{n:03d}" for n in (5, 10, 15, 20))]
    assert card(got)["notes"] == [
        "Step 2 stands on records that are not there yet, so StudioHub checks that when it runs.",
        "The steps run in this order. If StudioHub refuses one, the ones before it stay.",
    ]
    assert got["answer"]["looked_up"] == ["1. Shots in MIRAGE where sequence is SQ050"]
    assert got["result"] == {"state": "done", "result": "Created sequence MIRAGE_SQ060 in EP102. Created 4 shots in MIRAGE_SQ060."}  # fmt: skip


def test_one_step_is_a_card_like_any_other(desk):
    got = ask(desk, "approve all the shots where every task is approved", CHANGE, *READY, propose(put(3, status="Approved")))  # fmt: skip
    assert got["answer"]["text"] == "Shall I move these 2 shots to Approved?"
    assert card(got)["headings"] == [] and card(got)["notes"] == []
    assert card(got)["rows"] == [["SH012", "In Progress", "Approved"], ["SH024", "In Progress", "Approved"]]
    assert got["result"]["result"] == "2 shots are now Approved."


def test_it_is_off_unless_switched_on(desk):
    desk.app.state.settings = desk.settings.model_copy(update={"plan_changes": False})
    got = ask(desk, "approve all the shots where every task is approved", CHANGE)
    assert not got["offered"] and "I can't pick shots by the state of their tasks" in got["answer"]["text"]
    assert len(desk.model.asked) == 1


# -- what a record says can't bring a change about ----------------------------------------------------------------------


@pytest.mark.parametrize("words", [pytest.param(one, id=str(n)) for n, one in enumerate(questions(build(TODAY), TODAY), 1)])  # fmt: skip
def test_only_the_persons_words_ask_for_a_change(words):
    asked = words[0].startswith(("approve", "make"))
    assert asks_change(words[0]) is asked, words[0]


@pytest.mark.parametrize("words,asked", [
    ("please approve SH010", True), ("can you assign these to Bo", True), ("I want to create two shots", True),
    ("list the open tasks in SQ010 and assign them to me", True), ("everything of Bo should go to Meera", True),
    ("SH010 has to be approved", True), ("I need a comp task on SH010", True), ("for every shot in SQ010, add a comp task", True),
    ("which tasks are set to high?", False), ("tasks I finish this week", False), ("who can approve a shot?", False),
    ("is SH010 approved?", False), ("what did we approve last week", False), ("should SH010 be approved?", False),
    ("show me what has to be approved", False), ("which shots should be approved?", False), ("can I approve a shot?", False),
    ("give me the summary of MIRAGE", False), ("retake trend per week in FX", False), ("give it to Bo", True),
    ("I want to set this as the final output, how do I do that?", False), ("I need to change an approved shot, is that allowed?", False),
])  # fmt: skip
def test_whether_a_change_is_asked_for(words, asked):
    assert asks_change(words) is asked


def test_a_value_that_is_missing_is_asked_at_once(desk):
    got = ask(desk, "assign SH050_FX", {"action": "ask_person", "question": "Who should it go to?"})
    assert got["answer"]["text"] == "Who should it go to?" and not got["went"]
    got = ask(desk, "approve it", {"action": "set_task_status", "task": "it", "status": "Approved"})
    assert got["answer"]["text"] == "Which task or record do you mean? Please give its code." and not got["went"]
    # The model wrote a code of its own for a task that was described: it is looked up instead.
    first = {"action": "set_task_status", "task": "SH005_COMP", "status": "Approved"}
    its_comp = look("tasks", must("on", "is", "SH005"), must("department", "is", "Compositing"))
    got = ask(desk, "approve the comp of SH005", first, its_comp, propose(put(1, status="Approved")))
    assert got["effect"] == [("tasks", "SH005_COMP", "status", "Approved")], got["answer"]
    got = ask(desk, "log 2 hours on the comp of SH005", {"action": "log_time", "task": "SH005_COMP", "hours": 2}, {"step": "hand_over", "to": "change"})  # fmt: skip
    assert got["answer"]["text"].startswith("Which task") and not got["offered"]
    got = ask(desk, "add a comp task for shots that have no comp task", {"action": "ask_person", "question": "Which project or sequence should I look in for the shots?"}, *NO_COMP, propose(make("task", work=["comp"], on=["step 2"])))  # fmt: skip
    assert got["went"] and got["offered"]


def test_for_a_question_the_model_is_not_given_the_way_to_propose(desk):
    ready = [*READY, propose(put(3, status="Approved")), say("These.", 3)]
    got = ask(desk, "which shots have every task approved?", {"action": "list_shots"}, *ready)
    assert not got["offered"] and got["answer"]["text"] == "These."
    assert told(desk).startswith("Step 4: Not possible: You can only read here.")
    for one in desk.model.asked[1:]:
        assert "propose" not in json.dumps(one["format"]) and "propose" not in one["messages"][0]["content"]


def test_a_change_the_model_sees_in_the_words_is_prepared_only_before_anything_was_read(desk):
    words = "SQ030 is missing its comp work"
    first, over = {"action": "search_help", "query": "x"}, {"step": "hand_over", "to": "change"}
    got = ask(desk, words, first, over, *NO_COMP, ASK)
    assert got["end"] == "ask" and "propose" in json.dumps(desk.model.asked[-1]["format"])
    got = ask(desk, words, first, NO_COMP[0], over)
    assert got["end"] == "change" and not got["offered"]


def test_the_prompt_for_questions_stays_what_was_measured():
    assert "propose" not in instructions() and "propose" in instructions(changing=True)
    assert "propose" not in json.dumps(schema()) and "propose" in json.dumps(
        schema(last=True, late=True, changing=True)
    )


# -- the person's own values --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("change,why", [
    (put(1, status="On Hold"), "Not possible: tasks have no status On Hold."),
    (put(1, status="Retake"), "They did not write the status Retake."), (put(1, person="Bo"), "They did not write the name Bo."),
    (put(1, priority="High"), "They did not write the priority High."), (put(1, due="2031-01-01"), "They did not name the day 2031-01-01."),
    (put(1), "A set needs a new status, person, priority or due date."), (put(7, status="Approved"), "Step 7 is no look-up of records."),
    (put(2, person="Priya"), "shots have no person, priority or due date to set"), (put(3, status="Approved"), "Step 3 found no rows"),
    (put(4, status="Approved"), "versions can't be changed here"),
])  # fmt: skip
def test_what_the_model_may_not_set_is_told_to_it_once(desk, change, why):
    looks = [look("tasks", must("on", "is", "SH001")), look("shots", must("code", "is", "SH001")), look("shots", must("code", "is", "SH999")), look("versions")]  # fmt: skip
    words = "approve the tasks on shots like SH001 that are ready, for Priya"
    got = ask(desk, words, {**CHANGE, "kind": "task"}, *looks, propose(change), ASK)
    assert why in told(desk) and got["end"] == "ask" and not got["offered"]
    got = ask(desk, words, {**CHANGE, "kind": "task"}, *looks, propose(change), propose(change))
    assert got["end"] == "gave_up" and not got["offered"], "it corrects itself once"


def test_it_corrects_itself_once_and_no_more(desk):
    words = "approve the tasks on shots like SH001 that are ready"
    looks = look("tasks", must("on", "is", "SH001"))
    wrong = propose(put(1, status="Retake")), propose(put(1, person="Bo")), propose(put(1, status="Approved"))
    desk.model.first = {**CHANGE, "kind": "task"}
    desk.model.steps = [looks, *wrong]
    got = asyncio.run(desk.ask(words))
    assert got["end"] == "gave_up" and len(desk.model.steps) == 1, "the third proposal is not asked for"


def test_do_not_is_kept_to_whatever_the_first_choice_was(desk):
    got = ask(desk, "create the shot SH300 in SQ010, no wait, don't create it", {"action": "search_help", "query": "x"}, propose(make("shot", "SH300", into="SQ010")))  # fmt: skip
    assert got["answer"]["text"] == "You wrote not to, so I changed nothing. Tell me only what to do."


def test_a_step_left_out_altogether_lifts_nothing(desk):
    desk.world.refuse_rows = {"SH005_COMP": "Not from there.", "SH005": "Its tasks are not approved yet."}
    first, steps = WAYS["approve the comp task of"]
    got = ask(desk, "approve the comp task of SH005 and then the shot itself", first, *steps)
    assert not got["offered"] and "Not from there." in got["answer"]["text"]
    assert "Its tasks are not approved yet." in got["answer"]["text"]


def test_a_code_the_person_wrote_is_not_dropped(desk):
    words = "approve the shots where every task is approved, except SH012"
    got = ask(desk, words, CHANGE, *READY, propose(put(3, status="Approved")), ASK)
    assert "They also wrote SH012, which no step uses." in told(desk) and not got["offered"]
    spared = [*READY[:2], look("shots", must("code", "in_step", "1.on"), must("code", "not_in_step", "2.on"), OPEN, must("code", "is_not", "SH012"))]  # fmt: skip
    assert ask(desk, words, CHANGE, *spared, propose(put(3, status="Approved")))["effect"] == [("shots", "SH024", "status", "Approved")]  # fmt: skip


def test_an_exception_needs_a_condition(desk):
    words = "approve the comp tasks on shots that are on hold except for the critical ones"
    first = {**CHANGE, "kind": "task"}
    looks = [look("shots", must("status", "is", "On Hold")), look("tasks", must("on", "in_step", "1.code"), must("department", "is", "Compositing"))]  # fmt: skip
    got = ask(desk, words, first, *looks, propose(put(2, status="Approved")), ASK)
    assert "They wrote “except”, and no step leaves anything out." in told(desk) and not got["offered"]


def test_words_without_a_use_are_said_on_the_card(desk):
    words = "approve all the urgent shots of Priya where every task is approved"
    got = ask(desk, words, CHANGE, *READY, propose(put(3, status="Approved")))
    assert card(got)["notes"] == ["I found no use for “urgent”, “Priya”. Check that the records below are the ones you mean."]  # fmt: skip


def test_what_the_model_chose_itself_is_marked(desk):
    words = "make a sequence like SQ050 with a shot in it"
    steps = look("sequences", must("code", "is", "SQ050")), propose(make("sequence", "SQ055", into="EP102"), make("shot", "SH300", into="SQ055"))  # fmt: skip
    got = ask(desk, words, NEW, *steps)
    assert "Not in your words, chosen by me: code SQ055, episode EP102, code SH300." in card(got)["notes"]


# -- what the real model wrote (trial/results/stage3-first) -------------------------------------------------------------


@pytest.mark.parametrize("words,question", [
    ("approve all the shots where every task is approved", "Which project or sequence are these shots in?"),
    ("approve the comp task of SH005 and then the shot itself", "Which project is SH005 in?"),
    ("make episode EP104 with the same sequences as EP102", "Which sequences from EP102 should I copy into EP104?"),
    ("every open task of Arjun that is critical should be high instead", "Which status should these tasks get?"),
])  # fmt: skip
def test_what_can_be_looked_up_is_not_asked(desk, words, question):
    steps = next(way for start, way in WAYS.items() if words.startswith(start))[1]
    got = ask(desk, words, {"action": "ask_person", "question": question}, *steps)
    assert got["went"] and done_right(ASKED[words], got), got["answer"]


def test_step_2_for_what_change_2_creates(desk):
    words = "add sequence SQ060 to EP102 with shots SH200 to SH220 step 10, each with a comp and a lighting task"
    steps = look("episodes", must("code", "is", "EP102")), propose(
        make("sequence", "SQ060", into="EP102", names=[""]), make("shot", "SH200 to SH220 step 10", into="SQ060"),
        make("task", work=["Comp"], on=["step 2"]), make("task", work=["Lighting"], on=["step 2"]),
    )  # fmt: skip
    got = ask(desk, words, NEW, *steps)
    assert done_right(ASKED[words], got), got["answer"]


def test_a_step_that_holds_shots_is_meant_before_a_change_of_that_number(desk):
    words = "make sequence SQ060 in EP102 with shot SH200, and a comp task on every shot that has none"
    changes = make("sequence", "SQ060", into="EP102"), make("shot", "SH200", into="SQ060"), make("task", work=["comp"], on=["step 2"])  # fmt: skip
    got = ask(desk, words, NEW, *NO_COMP, propose(*changes))
    made = {code for kind, code, what, _ in got["effect"] if kind == "tasks" and what == "new"}
    assert "MIRAGE_SH003_COMP" in made and "MIRAGE_SH200_COMP" not in made


def test_an_asset_by_the_code_the_model_gave_it(desk):
    words = "create the props Lantern and Rope with an FX task each for Bo"
    changes = make("asset", "PR001", "PR002", names=["Lantern", "Rope"], category="Prop"), make("task", work=["FX"], on=["PR001", "PR002"], person="Bo")  # fmt: skip
    got = ask(desk, words, {**NEW, "kind": "asset", "names": "Lantern, Rope"}, propose(*changes))
    assert done_right(ASKED[words], got), got["answer"]


@pytest.mark.parametrize("names", [[""], ["step 1"], ["SH005", "SH010", "SH015", "SH020"]])
def test_a_code_again_is_no_name(desk, names):
    words = "make a new sequence SQ060 in EP102 with the same shots as SQ050"
    look_up = WAYS["make a new sequence"][1][0]
    got = ask(desk, words, NEW, look_up, propose(make("sequence", "SQ060", into="EP102"), make("shot", "step 1", into="SQ060", names=names)))  # fmt: skip
    assert done_right(ASKED[words], got), got["answer"]


def test_an_episode_they_named_that_is_not_there_comes_first_on_the_same_card(desk):
    words = "create shots 0010 to 0030 in sequence 001 of episode E001"
    shots = make("shot", "0010 to 0030", into="001")
    whole = propose(make("episode", "E001"), make("sequence", "001", into="E001"), shots)
    got = ask(desk, words, HELP, propose(shots), whole)
    assert "They also wrote E001, which no step uses." in told(desk) and "create it in a change before" in told(desk)
    assert got["offered"] and len(got["effect"]) == 5, got["effect"]
    assert "chosen by me" not in json.dumps(card(got))
    words = "make a new sequence 001 in episode E001"
    first = make("sequence", "001", into="E001")
    got = ask(desk, words, HELP, propose(first), propose(make("episode", "E001"), first))
    assert "There is no episode E001. Put a change before this one that creates it: they see it and confirm." in told(desk)  # fmt: skip
    assert [one[0] for one in got["effect"]] == ["episodes", "sequences"]
    # The quick route's own card for the episode is enough: no steps, no waiting.
    got = ask(desk, words, NEW)
    assert not got["went"] and [row[0] for row in card(got)["rows"]] == ["MIRAGE_E001"]
    # One they did not name is not made up.
    ask(desk, "make a sequence SQ060 with shots in it", NEW, propose(make("sequence", "SQ060", into="E007")), ASK)  # fmt: skip
    assert "There is no episode E007. Use the one they named, or ask which." in told(desk)


def test_codes_written_out_from_a_look_up_are_not_the_models_own(desk):
    words = "make a new sequence SQ060 in EP102 with the same shots as SQ050"
    look_up, _ = WAYS["make a new sequence"][1]
    copied = make("sequence", "SQ060", into="EP102"), make("shot", "SH005", "SH010", "SH015", "SH020", into="SQ060")
    got = ask(desk, words, NEW, look_up, propose(*copied))
    assert done_right(ASKED[words], got) and "chosen by me" not in json.dumps(card(got))
    got = ask(desk, words, NEW, look_up, propose(copied[0], make("shot", "SH005", "SH900", into="SQ060")))
    assert "Not in your words, chosen by me: code SH900." in card(got)["notes"]


def test_giving_up_at_once_is_turned_back_once(desk):
    over = {"step": "hand_over", "to": "change"}
    words = "make a comp task for every shot that has none"
    first = {"action": "ask_person", "question": "Which project or sequence should I look in for the shots?"}
    none = look("shots", must("code", "not_in_step", "2.on"))
    got = ask(desk, words, first, over, NO_COMP[0], none, propose(make("task", work=["comp"], on=["step 3"])))
    assert done_right(ASKED[words], got), got["answer"]
    got = ask(desk, words, first, over, over)
    assert got["end"] == "change" and not got["offered"]


def test_a_person_two_people_could_be_is_asked(desk):
    desk.world.data["people"].append({"id": "x", "name": "Priya Sen", "full_name": "Priya Sen", "user": "y", "department_name": "FX"})  # fmt: skip
    people = desk.world.data["people"]
    steps = look(
        "tasks", must("department", "is", "Lighting"), must("assignee", "empty"), must("episode", "is", "EP101")
    )
    desk.model.first = {"action": "change_many", "kind": "task", "person": "Priya"}
    desk.model.steps = [steps, propose(put(1, person="Priya"))]
    got = asyncio.run(desk.ask("assign the lighting tasks nobody has in EP101 to Priya"))
    assert len(people) == 9
    assert got["last"]["answer"]["text"] == "Which Priya do you mean: Priya Nair, Priya Sen?"
    assert "proposal_id" not in got["last"]


# -- what StudioHub says ------------------------------------------------------------------------------------------------


def test_without_the_right_there_is_no_card(desk):
    desk.world.people["ana"]["permissions"].remove("shot.create")
    got = ask(desk, "make a new sequence SQ060 in EP102 with the same shots as SQ050", NEW, *WAYS["make a new sequence"][1])  # fmt: skip
    assert not got["offered"] and got["answer"]["text"] == "You can't add shots in StudioHub, so I can't do it for you."
    assert got["effect"] == []


def test_a_record_studiohub_would_refuse_is_left_out_and_said(desk):
    desk.world.refuse_rows = {"SH024": "A task of it is still open."}
    got = ask(desk, "approve all the shots where every task is approved", CHANGE, *READY, propose(put(3, status="Approved")))  # fmt: skip
    assert card(got)["left_out"] == [["SH024", "A task of it is still open."]]
    assert got["answer"]["text"] == "Shall I move SH012 to Approved? I left out 1 record; the card says why."
    assert got["effect"] == [("shots", "SH012", "status", "Approved")]


def test_a_refusal_the_step_before_may_lift_is_said_and_asked_again(desk):
    desk.world.refuse_rows = {"SH005": "Its tasks are not approved yet."}
    words = "approve the comp task of SH005 and then the shot itself"
    first, steps = WAYS["approve the comp task of"]
    got = ask(desk, words, first, *steps)
    assert card(got)["notes"][0] == "As things are now StudioHub would refuse SH005: Its tasks are not approved yet. The steps before may change that."  # fmt: skip
    # It refuses still, when the step runs: what is made stays, and the rest is said as it is.
    assert got["result"]["state"] == "partly"
    assert got["result"]["result"] == "SH005_COMP is now Approved. Then it stopped at “move SH005 to Approved”: StudioHub refused SH005, so that step changed nothing: Its tasks are not approved yet."  # fmt: skip
    assert got["effect"] == [("tasks", "SH005_COMP", "status", "Approved")]


def test_what_was_not_tried_is_named(desk):
    desk.world.refuse_rows = {"MIRAGE_SQ080": "No."}
    words = "create episode EP103 with sequences SQ070 and SQ080 in it, and shots SH100 to SH130 step 10 in SQ070"
    first, steps = WAYS["create episode EP103"]
    got = ask(desk, words, first, *steps)
    assert got["result"]["state"] == "partly"
    assert got["result"]["result"].endswith("Not tried: Create 4 shots in MIRAGE_SQ070.")
    assert got["effect"] == [("episodes", "MIRAGE_EP103", "new", "")]


def test_a_first_step_that_fails_changes_nothing(desk):
    desk.world.refuse_rows = {}
    words = "make a new sequence SQ060 in EP102 with the same shots as SQ050"
    confirm = desk.http.post

    async def refused(path: str, **more: Any) -> httpx.Response:
        if path.endswith("/confirm"):
            desk.world.refuse_rows = {"MIRAGE_SQ060": "Taken meanwhile."}
        return await confirm(path, **more)

    desk.http.post = refused
    got = ask(desk, words, NEW, *WAYS["make a new sequence"][1])
    assert got["result"] == {"state": "refused", "result": "StudioHub refused MIRAGE_SQ060, so nothing was changed: Taken meanwhile. None of the steps after it was tried."}  # fmt: skip
    assert got["effect"] == []


def test_a_lost_answer_is_looked_up_and_the_plan_goes_on(desk):
    desk.world.lose = {"sequences/bulk-create/": True}
    words = "make a new sequence SQ060 in EP102 with the same shots as SQ050"
    confirm = desk.http.post

    async def lost(path: str, **more: Any) -> httpx.Response:
        return await confirm(path, **more)

    desk.http.post = lost
    got = ask(desk, words, NEW, *WAYS["make a new sequence"][1])
    assert got["result"]["state"] == "done" and done_right(ASKED[words], got)


def test_a_code_that_exists_is_left_out_before_confirm(desk):
    words = "add shots SH005 and SH300 to SQ010, each with a comp task, and a sequence SQ060 in EP102 with shot SH301"
    desk.world.data["shots"][0]["code"] = "SH005"
    got = ask(desk, words, NEW, propose(make("shot", "SH005", "SH300", into="SQ010"), make("task", work=["comp"], on=["SH300"]), make("sequence", "SQ060", into="EP102"), make("shot", "SH301", into="SQ060")))  # fmt: skip
    assert ("tasks", "MIRAGE_SH300_COMP", "new", "in MIRAGE_SH300") in got["effect"]
    # The same code again: StudioHub says so, for a new record and for one that would stand on a new one.
    taken = [
        look("shots"),
        propose(make("sequence", "MIRAGE_SQ070", into="EP102"), make("shot", "SH005", into="SQ070")),
    ]
    world = desk.world
    original = build(TODAY)
    original["shots"].append({**original["shots"][0], "id": "z", "code": "MIRAGE_SH005"})
    desk.model.first, desk.model.steps = NEW, taken
    world.data = original
    got = asyncio.run(desk.ask("make sequence SQ070 in EP102 with shot SH005"))["last"]["answer"]
    assert got["card"]["left_out"] == [["MIRAGE_SH005", "A record with this code already exists."]]
    assert [row[0] for row in got["card"]["rows"]] == ["MIRAGE_SQ070"]


def test_records_that_changed_since_stop_the_whole_plan(desk):
    words = "approve the comp task of SH005 and then the shot itself"
    first, steps = WAYS["approve the comp task of"]
    confirm = desk.http.post

    async def moved(path: str, **more: Any) -> httpx.Response:
        if path.endswith("/confirm"):
            next(row for row in desk.world.data["shots"] if row["code"] == "SH005")["status"] = "Retake"
        return await confirm(path, **more)

    was = next(row for row in build(TODAY)["shots"] if row["code"] == "SH005")["status"]
    assert was != "Retake"
    desk.http.post = moved
    got = ask(desk, words, first, *steps)
    assert got["result"]["state"] == "changed" and got["result"]["result"].startswith("SH005 changed since I asked, so nothing was changed.")  # fmt: skip
    assert got["effect"] == [("shots", "SH005", "status", "Retake")], "only what the other person did"


def test_too_many_are_refused(desk):
    got = ask(desk, "approve all tasks of more than 1 hour", {**CHANGE, "kind": "task"}, look("tasks"), propose(put(1, status="Approved")))  # fmt: skip
    assert not got["offered"] and "I can change 50 at a time" in got["answer"]["text"]


def test_only_the_open_project(desk):
    got = ask(desk, "approve the shots in GOA whose tasks are approved", CHANGE, look("shots", project="GOA"), propose(put(1, status="Approved")))  # fmt: skip
    assert got["answer"]["text"] == "I can change only the project you have open, MIRAGE. Choose GOA in the toolbar first."  # fmt: skip


# -- questions back, and no sentence of the model's that claims a change ------------------------------------------------


def test_a_reply_goes_on_where_the_steps_asked(desk):
    words = "make a new sequence SQ060 with the same shots as SQ050"
    asked = ask(desk, words, NEW, look("shots", must("sequence", "is", "SQ050")), propose(make("sequence", "SQ060"), make("shot", "step 1", into="SQ060")))  # fmt: skip
    assert asked["answer"]["text"].startswith("Which episode should the sequence go into?") and asked["answer"]["asks"]
    got = ask(desk, "EP102", {}, *WAYS["make a new sequence"][1], talk=asked["last"]["conversation_id"])
    assert done_right(ASKED["make a new sequence SQ060 in EP102 with the same shots as SQ050"], got), got["answer"]
    assert f"Before: {words}\nEP102" in desk.model.asked[0]["messages"][1]["content"]


def test_a_question_after_it_is_a_question_of_its_own(desk):
    words = "make a new sequence SQ060 with the same shots as SQ050"
    asked = ask(desk, words, NEW, look("shots", must("sequence", "is", "SQ050")), propose(make("sequence", "SQ060")))
    got = ask(desk, "which tasks are overdue?", {"action": "list_tasks"}, talk=asked["last"]["conversation_id"])
    assert got["answer"]["table"] and len(desk.model.asked) == 1


def test_them_after_a_card_of_several_steps_is_not_guessed(desk):
    words = "make a new sequence SQ060 in EP102 with the same shots as SQ050"
    card_shown = ask(desk, words, NEW, *WAYS["make a new sequence"][1])
    got = ask(desk, "put these shots on hold", {**CHANGE, "status": "On Hold"}, ASK, talk=card_shown["last"]["conversation_id"])  # fmt: skip
    assert got["first"] == "Which shots of that card do you mean? Give their codes." and not got["offered"]


def test_yes_never_confirms_the_card(desk):
    words = "make a new sequence SQ060 in EP102 with the same shots as SQ050"
    desk.model.first, desk.model.steps = NEW, list(WAYS["make a new sequence"][1])
    shown = asyncio.run(desk.ask(words))["last"]
    got = asyncio.run(desk.ask("yes", shown["conversation_id"]))["last"]
    assert got["answer"]["text"] == "Nothing is changed until you press Confirm on the card above."
    assert "proposal_id" not in got


def test_an_answer_in_place_of_a_change_says_that_nothing_changed(desk):
    got = ask(desk, "approve all the shots where every task is approved", CHANGE, *READY, say("Done, they are approved.", 3))  # fmt: skip
    assert got["answer"]["text"] == "Done, they are approved. I changed nothing." and not got["offered"]


def test_when_the_steps_fail_the_first_card_stands(desk):
    words = "approve SH001_COMP and then the shot"
    first = {"action": "set_task_status", "task": "SH001_COMP", "status": "Approved"}
    row = next(row for row in build(TODAY)["tasks"] if row["code"] == "SH001_COMP")
    assert row["status"] != "Approved"
    got = ask(desk, words, first, ASK)
    assert got["went"] and got["end"] == "ask"
    assert got["offered"] and card(got)["change"] == "set_task_status"
    assert "this card is for that alone, so ask for the rest after it" in got["answer"]["text"]
    assert got["effect"] == [("tasks", "SH001_COMP", "status", "Approved")]


@pytest.mark.parametrize("words,first", [
    ("assign SH005_COMP to Bo, high priority, due tomorrow", {"action": "assign_task", "task": "SH005_COMP", "person": "Bo"}),
    ("assign SH005_COMP to Bo and make it high priority, due tomorrow", {"action": "assign_task", "task": "SH005_COMP", "person": "Bo"}),
    ("give SH005_COMP to Bo at high priority, deadline tomorrow", {"action": "assign_task", "task": "SH005_COMP", "person": "Bo"}),
])  # fmt: skip
def test_what_one_action_has_no_place_for_is_in_the_plan(desk, words, first):
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    steps = look("tasks", must("code", "is", "SH005_COMP")), propose(put(1, person="Bo", priority="High", due=tomorrow))
    got = ask(desk, words, first, *steps)
    assert {tuple(one[2:]) for one in got["effect"]} == {("assignee_name", "Bo Rao"), ("priority", "High"), ("due_date", tomorrow)}  # fmt: skip
    # Switched off, the card is for the one change, and says so.
    desk.app.state.settings = desk.settings.model_copy(update={"plan_changes": False})
    assert "this card is for that alone" in ask(desk, words, first)["answer"]["text"]


def test_a_day_it_was_due_is_no_second_change(desk):
    words = "approve SH005_COMP, it was due yesterday"
    got = ask(desk, words, {"action": "set_task_status", "task": "SH005_COMP", "status": "Approved"})
    assert got["offered"] and not got["went"] and "alone" not in got["answer"]["text"]


# -- the quick route ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind,status,words", [
    ("shot", "On Hold", "put the shots whose tasks are approved on hold"), ("shot", "Approved", "approve the shots with no overdue tasks"),
    ("shot", "On Hold", "put all shots with unassigned tasks on hold"), ("task", "Retake", "set all comp tasks on shots that are on hold to retake"),
    ("task", "Approved", "approve the tasks of approved shots"),
])  # fmt: skip
def test_the_state_of_the_other_kind_is_not_taken_for_its_own(kind, status, words):
    with pytest.raises(Unclear, match="I can't pick (shots|tasks) by the state of their") as reason:
        selection_of(ChangeMany(action="change_many", kind=kind, status=status), [words], date(2026, 12, 20))
    assert reason.value.beyond


@pytest.mark.parametrize("words,statuses", [
    ("approve all pending review tasks on shots in SQ010", ("Pending Review",)), ("approve the tasks on shot SH010 that are in progress", ("In Progress",)),
    ("approve all tasks on SH010 and SH020", ()),
])  # fmt: skip
def test_its_own_state_still_is(words, statuses):
    chosen, _ = selection_of(ChangeMany(action="change_many", kind="task", status="Approved"), [words], date(2026, 12, 20))  # fmt: skip
    assert chosen.statuses == statuses
