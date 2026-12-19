"""
Short replies that go on from the last answer: "EP101" to "which episode?", "go on" after a first step, "yes" to a card.

Code answers these, from what was asked and shown last. The model is not asked, and "yes" never confirms a card: only
its button does, because the button is bound to that one card.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from studiohub_assistant.reads import Answer
from studiohub_assistant.tools import Action, parse

_GO_ON = re.compile(
    r"\s*(?:(?:ok|okay|yes|yep|yeah|sure|now|please|and|then)[\s,]+)*"
    r"(?:go\s+(?:on|ahead)|continue|proceed|next|do\s+it|carry\s+on|yes|yep|yeah|y|ok|okay|sure|confirm(?:ed)?)"
    r"(?:[\s,]+(?:please|now|then))*\s*[.!]*\s*",
    re.IGNORECASE,
)
_A_CODE = re.compile(r"\s*(?=[\w-]*\d)[A-Za-z0-9]+(?:[_-][A-Za-z0-9]+)*\s*\.?\s*")
PRESS = "Nothing is changed until you press Confirm on the card above."
_WHICH_PLACE = re.compile(r"Which (?:episode|sequence) should the ")


def follow(
    message: str, earlier: Sequence[tuple[str, dict[str, Any]]], given: Sequence[dict[str, Any]]
) -> Action | Answer | None:
    """What a short reply means, or ``None``: then the model is asked, as for any other message."""
    if not earlier or not given:
        return None
    _, last = earlier[-1]
    # "Yes" was answered with a word about the card: the card is still the one before it.
    answer = next((one for one in reversed(given) if one.get("text") != PRESS), given[-1])
    card = answer.get("card") or {}
    making = last.get("action") == "create_records"
    if making and not card and _A_CODE.fullmatch(message) and _WHICH_PLACE.match(str(answer.get("text") or "")):
        return parse(last)
    if not _GO_ON.fullmatch(message):
        return None
    if card.get("state") == "offered":
        return Answer(PRESS, answered=False)
    if making and card.get("state") == "done" and "write “go on”" in str(answer.get("text") or ""):
        return parse(last)
    return None
