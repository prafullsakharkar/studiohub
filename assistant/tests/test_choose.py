from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from evals.questions import rows
from studiohub_assistant import tools
from studiohub_assistant.checks import question_for, written_hours
from studiohub_assistant.choose import NoChoice, choose
from studiohub_assistant.config import Settings
from studiohub_assistant.model import ModelClient


def choosing(answer, message, **kwargs):
    text = answer if isinstance(answer, str) else json.dumps(answer)
    body = json.dumps({"message": {"content": text}, "done": True, "done_reason": "stop"}) + "\n"
    client = ModelClient(Settings(), transport=httpx.MockTransport(lambda request: httpx.Response(200, text=body)))
    return asyncio.run(choose(client, message, **kwargs))


def test_a_read_passes_through():
    choice = choosing({"action": "list_tasks", "assignee": "me"}, "my tasks")
    assert choice.action == tools.ListTasks(action="list_tasks", assignee="me")
    assert choice.replaced is None


# What two models really did on 2026-12-17.
@pytest.mark.parametrize(
    ("answer", "message", "asks"),
    [
        ({"action": "log_time", "task": "SH010_COMP", "hours": 1}, "log my time on SH010_COMP", "How many hours"),
        ({"action": "assign_task", "task": "SH050_FX", "person": "me"}, "assign SH050_FX", "Who"),
        ({"action": "set_task_status", "task": "SH020_LGT", "status": "Approved"}, "change the status of SH020_LGT", "Which status"),
        ({"action": "add_note", "record": "SH070", "text": "Please review"}, "add a note to SH070", "What should the note"),
        ({"action": "log_time", "task": "SH010_COMP", "hours": 2}, "log 2 hours", "Which task"),
        ({"action": "log_time", "task": "SH010_COMP", "hours": 15}, "log 1 hour 15 minutes on SH010_COMP", "How many hours"),
        ({"action": "set_task_status", "task": "it", "status": "Approved"}, "approve it", "Which task"),
        ({"action": "assign_task", "task": "SH010", "person": "Priya"}, "assign SH010_COMP to Priya", None),
    ],
)  # fmt: skip
def test_a_value_the_person_did_not_write_becomes_a_question(answer, message, asks):
    choice = choosing(answer, message)
    if asks is None:
        # "SH010" does stand in "SH010_COMP" as a word; the API then finds no such task. Nothing is guessed.
        assert choice.replaced is None
        return
    assert isinstance(choice.action, tools.AskPerson)
    assert choice.action.question.startswith(asks)
    assert tools.is_write(choice.replaced)


def test_a_value_from_an_earlier_message_counts():
    answer = {"action": "log_time", "task": "SH010_COMP", "hours": 3}
    assert choosing(answer, "3", earlier=[("log my time on SH010_COMP", {"action": "ask_person"})]).replaced is None


@pytest.mark.parametrize(
    "answer",
    [
        "no json",
        "[]",
        {"action": "delete_project", "name": "MIRAGE"},
        {"action": "run_metric", "metric": "count", "group_by": "person"},
        {"action": "list_tasks", "sql": "1=1"},
        {"action": "log_time", "task": "A", "hours": -2},
        {"action": "log_time", "task": "A", "hours": 400},
    ],
)
def test_anything_off_the_list_is_refused(answer):
    with pytest.raises(NoChoice):
        choosing(answer, "whatever")


def test_no_change_in_the_question_set_is_blocked_by_the_checks():
    for row in rows():
        expected = row["expected"] if isinstance(row["expected"], list) else [row["expected"]]
        for values in expected:
            # "Any value" is the question itself, or for a period one on the list.
            anything = {key: "last_month" if key == "period" else row["message"] for key in values}
            action = tools.parse({key: anything[key] if value is ... else value for key, value in values.items()})
            assert question_for(action, row["message"]) is None, row["message"]


@pytest.mark.parametrize(
    ("text", "hours"),
    [
        ("log 3.5 hours", {3.5}), ("2h30 on SH010", {2.5}), ("1 hour 15 minutes", {1.25}), ("half an hour", {0.5}),
        ("an hour and a half", {1.5}), ("two and a half hours", {2.5}), ("2,5h", {2.5}), ("45 mins", {0.75}),
        ("1:45 on comp", {1.75}), ("log my time on SH010_COMP", set()), ("SH010 v003 frame 1001", set()), ("3", {3}),
    ],
)  # fmt: skip
def test_written_hours(text, hours):
    assert written_hours(text) == hours


def test_the_schema_and_the_parser_agree():
    for option, cls in zip(tools.answer_schema()["anyOf"], tools.ACTIONS, strict=True):
        assert set(option["properties"]) == set(cls.model_fields)
        assert option["additionalProperties"] is False
        # One that could be skipped could not be gone back to: every field is written, null when not mentioned.
        assert option["required"] == list(option["properties"])
        optional = {name for name, field in cls.model_fields.items() if not field.is_required()}
        assert {name for name, value in option["properties"].items() if "null" in value["type"]} == optional
        assert not {"minLength", "maxLength", "maximum", "anyOf"} & {
            k for p in option["properties"].values() for k in p
        }
    assert {cls for cls in tools.ACTIONS if tools.is_write(cls.model_construct())} == set(tools.WRITES)
