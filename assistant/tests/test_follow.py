"""Short replies: which go on from the last answer, and which are for the model."""

from __future__ import annotations

import pytest

from studiohub_assistant.follow import PRESS, follow

MAKE = {"action": "create_records", "kind": "sequence", "names": "001"}
WHICH = {"text": "Which episode should the sequence go into? CHV has EP101.", "card": None}
FIRST = (
    "I can't find episode E001 in CHV. Shall I create CHV_E001 first? After Confirm, write “go on” for the sequence."
)


def card(state: str, text: str = FIRST) -> dict:
    return {"text": text, "card": {"state": state}}


@pytest.mark.parametrize(
    ("message", "action", "answer", "goes_on"),
    [
        ("EP101", MAKE, WHICH, True),
        ("001", MAKE, WHICH, True),
        ("in the first one", MAKE, WHICH, False),
        ("EP101", MAKE, {"text": "Which codes should the sequences get?", "card": None}, False),
        ("EP101", {"action": "list_tasks"}, WHICH, False),
        ("EP101", MAKE, {**WHICH, "card": {"state": "done"}}, False),
        ("go on", MAKE, card("done"), True),
        ("ok, go on please", MAKE, card("done"), True),
        ("yes", MAKE, card("done"), True),
        ("go on", MAKE, card("cancelled"), False),
        ("go on", MAKE, card("refused"), False),
        ("go on", MAKE, card("done", "Shall I create the episode CHV_E001?"), False),
        ("go on", {"action": "assign_task"}, card("done"), False),
        ("go on and delete it", MAKE, card("done"), False),
    ],
)
def test_what_a_short_reply_goes_on_from(message, action, answer, goes_on):
    found = follow(message, [("new sequence 001", action)], [answer])
    assert (found is not None and found.action == "create_records") if goes_on else found is None


@pytest.mark.parametrize("message", ["yes", "ok", "Confirm", "do it", "go ahead"])
def test_yes_confirms_nothing(message):
    given = [card("offered", "Shall I assign SH010_COMP to Bo?")]
    for _ in range(2):  # and again after the first time it was said
        answer = follow(message, [("assign it", {"action": "assign_task"})], given)
        assert (answer.text, answer.card, answer.answered) == (PRESS, None, False)
        given.append(answer.as_dict())


def test_a_first_message_follows_nothing():
    assert follow("yes", [], []) is None
