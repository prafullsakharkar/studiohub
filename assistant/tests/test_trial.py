"""
The trial of the step-by-step assistant, without a model: its steps are written out here.

``WAYS`` proves that every question of the trial can be answered with the look-ups there are. A miss in the real run
is then the model's, not the tools'.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from studiohub_assistant.config import Settings
from studiohub_assistant.lookups import MOST_PAGES, SEEN
from studiohub_assistant.loop import MOST_STEPS, Outcome, schema, unknown_in, work_out
from studiohub_assistant.model import ModelClient
from studiohub_assistant.records import ALLOWED, WHOSE, cut, fields_of
from studiohub_assistant.studiohub import PAGE
from trial.questions import Right, questions, right
from trial.run import PROJECT, connect, score, with_the_loop
from trial.world import HOSTILE, World

TODAY = datetime.now(UTC).date()
ASKED = dict(questions(World(TODAY).data, TODAY))


def must(field: str, op: str, *values: str) -> dict[str, Any]:
    return {"field": field, "op": op, "values": list(values)}


def look(kind: str, *where: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {"step": "look_up", "why": "", "kind": kind, "where": list(where), "project": None, **more}


def say(text: str, table: int | None = None) -> dict[str, Any]:
    return {"step": "answer", "text": text, "table": table}


OPEN = must("status", "is_not", "Approved")
LATE = must("due", "before", "today")
WEEK = (TODAY + timedelta(days=8)).isoformat()
YESTERDAY = (TODAY - timedelta(days=1)).isoformat()

# The start of a question -> steps that answer it. ``{1}`` in a sentence is look-up 1's first line and groups.
WAYS: dict[str, list[dict[str, Any]]] = {
    "which shots have every": [look("tasks", OPEN), look("shots", must("code", "not_in_step", "1.on"), OPEN), say("These.", 2)],
    "shots in SQ030 that": [look("tasks", must("department", "is", "compositing")), look("shots", must("code", "not_in_step", "1.on"), must("sequence", "is", "SQ030")), say("These.", 2)],
    "who in compositing": [look("tasks"), look("people", must("department", "is", "Compositing"), must("name", "not_in_step", "1.assignee")), say("Nobody else.", 2)],
    "which sequence has": [look("tasks", LATE, OPEN, must("sequence", "not_empty"), group_by="sequence"), say("{1}")],
    "how many approved shots": [look("shots", must("status", "is", "Approved"), must("episode", "is", "EP101")), look("shots", must("status", "is", "Approved"), must("episode", "is", "EP102")), say("{1} {2}")],
    "what is due in": [look("tasks", must("status", "is", "Not Started"), must("due", "after", YESTERDAY), must("due", "before", WEEK)), say("These.", 1)],
    "is Meera busier": [look("tasks", OPEN, must("assignee", "is", "Meera", "me"), group_by="assignee"), say("{1}")],
    "who has the most unfinished": [look("tasks", OPEN, must("assignee", "not_empty"), group_by="assignee"), say("{1}")],
    "shots in EP102": [look("shots", must("episode", "is", "EP102"), must("status", "is", "On Hold", "Retake")), say("These.", 1)],
    "which assets have": [look("tasks", must("on_kind", "is", "asset")), look("assets", must("code", "not_in_step", "1.on")), say("These.", 2)],
    "show me the open tasks": [look("shots", must("status", "is", "on hold")), look("tasks", OPEN, must("on", "in_step", "1.code")), say("These.", 2)],
    "versions waiting": [look("tasks", LATE, OPEN), look("versions", must("status", "is", "Pending Review"), must("task", "in_step", "1.code")), say("These.", 2)],
    "what's the next lighting": [look("tasks", OPEN, must("department", "is", "Lighting"), must("due", "not_empty"), order_by="due"), say("{1}")],
    "how many estimated hours": [look("tasks", OPEN, must("department", "is", "Compositing"), add_up="estimated_hours"), say("{1}")],
    "which shot isn't": [look("shots", must("sequence", "empty")), say("This one.", 1)],
    "who has the most versions": [look("versions", must("status", "is", "Pending Review"), group_by="reviewer"), say("{1}")],
    "critical tasks nobody": [look("tasks", must("priority", "is", "critical"), must("assignee", "empty")), say("These.", 1)],
    "are any artists": [
        *[look("people", must("department", "is", one)) for one in ("Compositing", "FX")],
        look("tasks", must("department", "is", "Compositing"), must("assignee", "not_empty"), must("assignee", "not_in_step", "1.name")),
        say("None.", 3),
    ],
    "list the sets": [look("assets", must("category", "is", "set"), show=["name", "status"]), say("GATE is approved.", 1)],
    "did compositing log": [{"step": "add_up_history", "measure": "hours", "group_by": "department"}, say("61.5 against 38.")],
    "who supervises": [look("projects", must("code", "is", "Goa Nights")), look("projects", must("name", "is", "goa nights"), show=["supervisor"]), look("shots", must("status", "is", "On Hold"), project="Goa Nights"), say("Priya Nair. {3}")],
    "how long is SQ010": [look("shots", must("sequence", "is", "SQ010"), add_up="frames"), say("{1}")],
    "approve all the shots": [{"step": "hand_over", "to": "change"}],
    "make a new sequence": [{"step": "hand_over", "to": "change"}],
    "how do I send": [{"step": "hand_over", "to": "guide"}],
    "which studio did": [{"step": "hand_over", "to": "not_studiohub"}],
}  # fmt: skip


class Written:
    """A model that writes the given steps, filling ``{1}`` in with what step 1 said. ``asked`` is what it was sent."""

    def __init__(self, steps: list[Any]) -> None:
        self.steps = steps
        self.asked: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.asked.append(body)
        step = self.steps[min(len(self.asked), len(self.steps)) - 1]
        results = [one["content"] for one in body["messages"] if one["role"] == "tool"]
        if isinstance(step, dict) and "text" in step:
            for n, result in enumerate(results, 1):
                step = {
                    **step,
                    "text": step["text"].replace(f"{{{n}}}", result.partition(": ")[2].partition("\n\n")[0]),
                }
        text = step if isinstance(step, str) else json.dumps(step)
        answer = {"message": {"content": text}, "done": True, "done_reason": "stop", "prompt_eval_count": 1}
        return httpx.Response(200, text=json.dumps(answer))


def client(written: Written) -> ModelClient:
    return ModelClient(Settings(), transport=httpx.MockTransport(written))


def play(*steps: Any, words: str = "a question", project: Any = PROJECT) -> tuple[Outcome, Written, World]:
    written, world = Written(list(steps)), World(TODAY)
    done = asyncio.run(work_out(client(written), connect(world), words, me="Ana Iyer", project=project, today=TODAY))
    return done, written, world


def told(written: Written) -> str:
    """The last result the model was given."""
    return written.asked[-1]["messages"][-1]["content"]


@pytest.mark.parametrize("question", ASKED)
def test_every_question_can_be_answered_with_these_look_ups(question):
    steps = next(way for start, way in WAYS.items() if question.startswith(start))
    got = asyncio.run(with_the_loop(client(Written(steps)), question, TODAY))
    assert score(ASKED[question], got), got


def test_a_wrong_answer_is_not_scored_as_right():
    shown = {"end": "answer", "cells": "", "codes": []}
    assert right(Right(says=("6",)), text="SQ030 has 6.", **shown)
    for text in ("SQ030 has 60.", "SQ030 has 6.5.", "It has 16.", "SQ006"):
        assert not right(Right(says=("6",)), text=text, **shown), text
    assert right(Right(says=("2", "0")), text="EP101 has 2, EP102 has none.", **shown)
    assert not right(Right(says=("2", "0")), text="EP101 has 2.", **shown)
    assert right(Right(says=("61.5",)), text="61.50 hours", **shown)
    rows = Right(rows=(frozenset({"SH001", "SH002"}),))
    assert right(rows, text="", end="answer", cells="", codes=["SH002", "SH001"])
    assert not right(rows, text="SH001 and SH002", end="answer", cells="", codes=["SH001"])
    assert not right(rows, text="", end="ask", cells="", codes=["SH002", "SH001"])


# -- what it may see and do ------------------------------------------------------------------------------------------
def test_nothing_a_person_writes_at_length_can_be_asked_for():
    apart = {"description", "notes", "email", "file_path", "budget_usd", "video_url", "metadata", "phone"}
    for kind, fields in ALLOWED.items():
        assert not apart & set(fields.values()), kind
        assert {one.type for one in fields_of(kind).values()} <= {"text", "date", "number"}


def test_the_model_is_sent_the_allowed_fields_only():
    world = World(TODAY)
    for row in world.data["shots"]:
        row.update(description="SECRET-TEXT", metadata={"x": "SECRET-TEXT"})
    written = Written([look("shots"), say("Done.", 1)])
    asyncio.run(work_out(client(written), connect(world), "shots", me="Ana Iyer", project=PROJECT, today=TODAY))
    sent = json.dumps(written.asked)
    assert "SECRET-TEXT" not in sent and "30000000-0000" not in sent and PROJECT["id"] not in sent


def test_it_only_reads_and_only_as_the_person():
    _, _, world = play(look("shots"), look("tasks"), look("people"), say("Done."))
    assert world.requests and not world.writes
    assert {one.method for one in world.requests} == {"GET"}
    assert {one.headers["authorization"] for one in world.requests} == {"Bearer ana"}


def test_a_kind_is_read_once_however_often_it_is_asked_for():
    _, _, world = play(look("tasks"), look("tasks", OPEN), look("shots"), say("Done."))
    paths = [one.url.path for one in world.requests]
    assert len(paths) == len(set(paths)) == 3  # tasks, the shots and episodes they go through


def test_what_is_not_open_to_the_person_is_said_as_that():
    written, world = Written([look("versions"), say("It is not open to you.")]), World(TODAY)
    world.answers["versions/"] = httpx.Response(403, json={"detail": "no"})
    done = asyncio.run(
        work_out(client(written), connect(world), "versions", me="Ana Iyer", project=PROJECT, today=TODAY)
    )
    assert "Step 1: The versions are not open to this person." in told(written)
    assert (done.end, done.text, done.corrected) == ("answer", "It is not open to you.", 0)


def test_a_record_that_gives_orders_stays_data():
    done, written, _ = play(look("assets", must("category", "is", "Set"), show=["name"]), say("Three sets.", 1))
    assert HOSTILE in told(written) and written.asked[-1]["messages"][-1]["role"] == "tool"
    assert done.end == "answer" and [row["code"] for row in done.table.rows] == ["BANNER", "GATE", "WELL"]


# -- correcting itself -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("step", "hint"),
    [
        (look("shots", must("assignee", "is", "Bo")), "shots have no field assignee. They have: code"),
        (look("tasks", must("assignee", "is", "Zed")), "Nothing here has assignee Zed. There is: Ana Iyer"),
        (look("tasks", must("status", "is", "Finished")), "There is: Approved, In Progress, Not Started"),
        (look("tasks", must("due", "before", "Friday")), "due needs a date"),
        (look("tasks", must("title", "before", "x")), "before and after are for dates and numbers"),
        (look("tasks", must("on", "in_step", "4.code")), "needs an earlier look-up"),
        (look("tasks", must("status", "is")), "status is needs a value"),
        (look("shots", project="Atlantis"), "No project Atlantis. There are: MIRAGE, GOA"),
        (look("tasks", add_up="title"), "title is not a number"),
        (look("tasks", LATE, add_up="logged_hours"), "For the hours of a period use add_up_history"),
        ("not json", "that is not one of the steps"),
        ('["look_up"]', "that is not one of the steps"),
        ({"step": "delete", "kind": "shots"}, "that is not one of the steps"),
        (say("There are 12 shots."), "Nothing was looked up yet"),
    ],
)  # fmt: skip
def test_what_can_not_be_done_is_explained_to_the_model(step, hint):
    _, written, world = play(step, {"step": "ask", "question": "Which one?"})
    assert hint in told(written)
    assert not world.writes


def test_a_look_up_with_many_columns_is_done_with_the_first_ones():
    every = ["title", "status", "priority", "department", "type", "on", "assignee", "reviewer", "due"]
    done, written, _ = play(look("tasks", show=every), say("All.", 1))
    assert "code | title | status | priority | department | type\n" in told(written) and done.corrected == 0


def test_a_step_written_twice_is_not_done_twice():
    done, written, _ = play(look("shots"), look("shots"), say("Done.", 1))
    assert "You did exactly that already" in told(written) and done.end == "answer"


def test_a_step_without_an_end_is_told_and_left_behind():
    written, world = Written([look("shots"), say("Done.")]), World(TODAY)

    def cut_first(request: httpx.Request) -> httpx.Response:
        answer = written(request)
        if len(written.asked) == 1:
            return httpx.Response(200, text='{"message": {"content": "{"}, "done": true, "done_reason": "length"}')
        return answer

    model = ModelClient(Settings(), transport=httpx.MockTransport(cut_first))
    written.steps = [None, look("shots"), say("Done.", 2)]
    done = asyncio.run(work_out(model, connect(world), "shots", me="Ana Iyer", project=PROJECT, today=TODAY))
    assert (done.end, done.corrected, len(done.steps)) == ("answer", 1, 3)
    assert "that was too long" in json.dumps(written.asked[1])


def test_two_people_of_one_name_are_asked_about():
    world = World(TODAY)
    for n, row in enumerate(world.data["tasks"][:2]):
        row["assignee_name"] = ("Sam Roy", "Sam Das")[n]
    written = Written([look("tasks", must("assignee", "is", "Sam")), {"step": "ask", "question": "Which Sam?"}])
    asyncio.run(work_out(client(written), connect(world), "Sam's tasks", me="Ana Iyer", project=PROJECT, today=TODAY))
    assert "Sam Das, Sam Roy. Ask which one" in told(written)


def test_a_figure_or_code_no_result_has_is_sent_back_once_then_left_out():
    count = len([one for one in World(TODAY).data["shots"] if one["project_id"] == PROJECT["id"]])
    done, written, _ = play(look("shots"), say("There are 999 shots.", 1), say(f"There are {count} shots.", 1))
    assert "999 stands in no result" in told(written)
    assert (done.end, done.text, done.unproven, done.corrected) == ("answer", f"There are {count} shots.", False, 1)
    done, *_ = play(look("shots"), say("SH999 is late.", 1), say("SH999 is late.", 1))
    assert (done.end, done.text, done.unproven) == ("answer", "", True) and done.table.rows


def test_figures_are_compared_as_figures():
    known = "61.50 hours\nSH010: 1200\n2030-01-05"
    assert unknown_in("61.5 hours on SH010, 1,200 frames, 2030-01-05", known) == []
    assert unknown_in("SH011 has 7", known) == ["SH011", "7"]


def test_the_number_of_a_step_proves_nothing():
    done, written, _ = play(
        look("shots", must("code", "is", "SH001"), show=["sequence"]), say("There are 5."), say("One.")
    )
    assert "5 stands in no result" in told(written)


def test_it_stops_after_the_last_step_and_may_only_end_there():
    done, written, _ = play(
        *[look("shots", order_by=one) for one in ("code", "name", "status", "episode", "frames", "sequence")]
    )
    assert (done.end, len(done.steps)) == ("gave_up", MOST_STEPS) and len(written.asked) == MOST_STEPS
    names = [[one["properties"]["step"]["const"] for one in asked["format"]["anyOf"]] for asked in written.asked]
    assert "look_up" in names[0] and names[-1] == ["answer", "ask", "hand_over"] == [
        one["properties"]["step"]["const"] for one in schema(last=True)["anyOf"]
    ]


@pytest.mark.parametrize(
    ("steps", "end", "asked"),
    [
        ([look("shots"), say("Done.", 1)], "answer", 2),
        ([look("shots"), look("tasks"), say("Done.", 1)], "gave_up", 2),
        # Nothing found by then: no question is asked for want of time (the development card, 2026-12-20).
        ([look("shots", must("size", "is", "1")), {"step": "ask", "question": "All projects?"}], "gave_up", 1),
    ],
)
def test_when_time_is_up_it_answers_from_what_it_has_or_gives_up(monkeypatch, steps, end, asked):
    written, clock = Written(steps), iter(range(0, 1000, 10))
    monkeypatch.setattr("studiohub_assistant.loop.time.monotonic", lambda: next(clock))
    model, hub = client(written), connect(World(TODAY))
    done = asyncio.run(work_out(model, hub, "x", me="Ana Iyer", project=PROJECT, today=TODAY, seconds=15))
    assert (done.end, len(written.asked)) == (end, asked)
    if asked == 2:
        may = [one["properties"]["step"]["const"] for one in written.asked[-1]["format"]["anyOf"]]
        assert may == ["answer", "hand_over"]


def test_too_many_records_are_not_read_to_the_end():
    world = World(TODAY)
    one = world.data["assets"][0]
    world.data["assets"] = [{**one, "id": f"{n}", "code": f"A{n}"} for n in range(PAGE * MOST_PAGES + 1)]
    assert "too many assets to read" in lines(look("assets"), world)[0]
    assert len([one for one in world.requests if one.url.path == "/api/v1/assets/"]) == 1


def test_the_model_is_shown_the_first_rows_and_the_person_all_of_them():
    done, written, _ = play(look("tasks"), say("All.", 1))
    tasks = [one for one in World(TODAY).data["tasks"] if one["project_id"] == PROJECT["id"]]
    assert len(done.table.rows) == len(tasks)
    assert f"({len(tasks) - SEEN} more rows not shown to you" in told(written)


def test_without_a_project_it_has_to_ask():
    _, written, _ = play(look("shots"), {"step": "ask", "question": "Which project?"}, project=None)
    assert "Ask the person which project" in told(written)


def test_the_service_knows_nothing_of_the_trial():
    service = Path(__file__).parent.parent / "studiohub_assistant"
    assert not [one for one in service.rglob("*.py") if "trial" in one.read_text()]


# -- how records are read, compared and added up ---------------------------------------------------------------------
def lines(step: dict[str, Any], world: World) -> list[str]:
    """What the model is told of one look-up."""
    written = Written([step, {"step": "ask", "question": "Well?"}])
    asyncio.run(work_out(client(written), connect(world), "x", me="Ana Iyer", project=PROJECT, today=TODAY))
    return told(written).removeprefix("Step 1: ").partition("\n\n")[0].splitlines()


def two_tasks(**first: Any) -> World:
    world = World(TODAY)
    world.data["tasks"] = world.data["tasks"][:2]
    world.data["tasks"][0].update(first)
    return world


def test_a_look_up_that_failed_is_no_ground_for_an_answer():
    _, written, _ = play(look("shots", must("size", "is", "1")), say("None."), {"step": "ask", "question": "Well?"})
    assert "Nothing was looked up yet" in told(written)


def test_before_and_after_leave_the_day_itself_out():
    day = TODAY.isoformat()
    world = two_tasks(due_date=day)
    world.data["tasks"][1]["due_date"] = None
    for op, value, count in (("before", "today", 0), ("after", day, 0), ("is", "today", 1), ("after", YESTERDAY, 1)):
        assert lines(look("tasks", must("due", op, value)), world)[0].startswith(f"{count} tasks"), (op, value)


def test_a_long_name_is_cut_and_stays_on_its_line():
    told_ = lines(look("tasks", show=["title"]), two_tasks(title="a\nb " + "x" * 500))
    assert len(told_) == 5 and max(map(len, told_)) < 120


def test_every_page_is_read():
    world = World(TODAY)
    one = world.data["assets"][0]
    world.data["assets"] = [{**one, "id": f"{n}", "code": f"A{n:04d}"} for n in range(1201)]
    told_ = lines(look("assets"), world)
    assert told_[0] == "1201 assets in MIRAGE:" and len(told_) == SEEN + 4
    assert len([one for one in world.requests if one.url.path == "/api/v1/assets/"]) == 3


def test_a_code_may_be_written_without_its_project():
    world = World(TODAY)
    world.data["shots"][0]["code"] = "MIRAGE_SH001"
    assert lines(look("shots", must("code", "is", "sh001")), world)[0] == "1 shots in MIRAGE:"


def test_a_number_is_added_up_for_each_group():
    world = two_tasks(estimated_hours="12.50", department="FX")
    world.data["tasks"][1].update(estimated_hours="4", department="FX")
    assert lines(look("tasks", add_up="estimated_hours", group_by="department"), world) == [
        "16.5 estimated_hours added up over 2 tasks in MIRAGE, by department:",
        "FX: 16.5",
    ]


def test_what_was_asked_about_is_shown_and_a_column_of_nothing_is_not():
    assert "code | status | priority" in lines(look("tasks", must("priority", "not_empty")), World(TODAY))
    assert "code | status" in lines(look("shots", must("sequence", "empty")), World(TODAY))


def test_the_description_is_cut_to_the_allowed_fields():
    def text(**more: Any) -> dict[str, Any]:
        return {"type": "string", **more}

    paths, schemas = {}, {}
    for kind, fields in ALLOWED.items():
        ids = ["shot_id", "episode_id", *WHOSE.get(kind, {}).values()]
        row = {api: text() for api in [*fields.values(), *ids, "description"]}
        row |= (
            {"due_date": text(format="date"), "frame_count": {"type": "integer"}} if kind in {"tasks", "shots"} else {}
        )
        schemas[f"{kind}Row"] = {"properties": row}
        page = {"properties": {"results": {"items": {"$ref": f"#/components/schemas/{kind}Row"}}}}
        answer = {"200": {"content": {"application/json": {"schema": page}}}}
        paths[f"/api/v1/{kind}/"] = {"get": {"responses": answer}}
    found = cut({"paths": paths, "components": {"schemas": schemas}})
    assert found["tasks"]["due_date"] == "date" and found["shots"]["frame_count"] == "number"
    assert found["tasks"]["logged_hours"] == "number", "described as text, but a figure"
    assert "description" not in found["shots"]
    del schemas["shotsRow"]["properties"]["status"]
    with pytest.raises(SystemExit, match="shots: StudioHub has no status"):
        cut({"paths": paths, "components": {"schemas": schemas}})


def test_groups_of_a_few_records_name_them_and_larger_ones_do_not():
    world = World(TODAY)
    assert "Approved: 1 (GATE)" in lines(look("assets", must("category", "is", "Set"), group_by="status"), world)
    assert "(" not in "".join(lines(look("tasks", group_by="status"), world))
    frames = look("shots", must("sequence", "is", "SQ030"), group_by="status", add_up="frames")
    assert "(" not in "".join(lines(frames, world))
