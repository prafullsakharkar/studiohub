"""
Beyond one action: when the step-by-step route (``loop``) takes over, and what its result looks like to the person.

Today's route always answers first and is quicker. The steps are taken when it had no answer, or when the question ties
two kinds of record together ("shots that have no comp task") or compares, because the one action would then leave a
part of it out. Whatever goes wrong there, the first answer stands. Switched on with ``ASSISTANT_LOOK_FURTHER``.

With ``ASSISTANT_PLAN_CHANGES`` also for a change the one action can't hold: it then ends in a card (``plans``).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from types import MappingProxyType
from typing import Any

from studiohub_assistant.choose import REMEMBERED
from studiohub_assistant.extras import codes_in, priorities_in, thread_of
from studiohub_assistant.guide import Topic
from studiohub_assistant.lookups import Found, heading
from studiohub_assistant.loop import Outcome
from studiohub_assistant.plans import ONLY_ASKS
from studiohub_assistant.reads import SHOWN, Answer, Table, chart_for
from studiohub_assistant.records import fields_of
from studiohub_assistant.tools import Action, AskPerson, Decline, RunMetric, SearchHelp, is_write

_KINDS = r"(?:project|episode|sequence|shot|asset|task|version)"
# "Shot SH010" is one shot, whatever else is asked about; it ties nothing together.
_NAMED = re.compile(rf"\b{_KINDS}s?\s+(?=[\w-]*\d)[\w-]+", re.IGNORECASE)
_KIND = re.compile(rf"\b({_KINDS})(?:s|['’]s)?\b", re.IGNORECASE)
_TIES = re.compile(r"\b(?:that|which|whose|where|with|without|have|has|having|on|of|for|and|but|no|every|all)\b", re.I)
_AND = re.compile(r"\s*(?:and|or|also|but|only|just|same|what\s+about|how\s+about)\b", re.IGNORECASE)
_NOT = re.compile(r"\b(?:not|no|none|nothing|nobody|never|without)\b|n['’]t\b", re.IGNORECASE)
_COMPARES = re.compile(r"\b(?:compare[ds]?|comparison|versus|vs|than|as\s+(?:many|much)\s+as|both)\b", re.IGNORECASE)
_HOW_TO = re.compile(r"\s*(?:please\s+)?(?:how\s+(?:do|can|to)|where\s+(?:do|can)|can\s+i|what\s+does)\b", re.I)
# Asks for records, not for how something works or who is allowed to do it: the guide's page is then beside the point.
_ASKS_RECORDS = re.compile(
    rf"\s*(?:please\s+)?(?:who|whose|which|what|how\s+(?:many|much)|is|are|has|have|did|does|any|list|show|find|compare|{_KINDS}s?)\b",
    re.IGNORECASE,
)
_OF_THE_SOFTWARE = re.compile(r"\b(?:can|can['’]t|may|allowed|should|must|mean|means|difference|used\s+for)\b", re.I)
# "I can't find SH450 in MIRAGE.": every list was searched for that code already, and one step finds no more.
_NO_SUCH_CODE = re.compile(r"I can['’]t find (?:(\w+) )?(?=[\w-]*\d)[\w-]+ in ")


def _no_such_code(answer: Answer, said: str) -> bool:
    found = _NO_SUCH_CODE.match(answer.text)
    if not found:
        return False
    # "Shots in EP102" can be chosen as a sequence EP102: what it is was then not said, and is worth a look.
    return found[1] not in {"sequence", "episode"} or found[1] in said.casefold()


# What a question back is about: a record, which the steps can find, or a value, which only the person knows.
_WHICH_RECORD = re.compile(rf"\s*(?:which|what)\s+(?:[\w-]+\s+){{0,3}}?(?:{_KINDS}s?|record)\b", re.IGNORECASE)


def _can_look_up(asked: str, said: str) -> bool:
    """
    Whether a question back about a change asks for what its words hold already: "Which project is SH005 in?".

    "Which status?" and "Who should it go to?" are asked at once, and so is "Which task?" after a bare "approve it".
    """
    if asked.startswith("Which status") and priorities_in(said):
        return True  # "... that is critical should be high instead" is no status
    return bool(_WHICH_RECORD.match(asked)) and (ties_records(said) or bool(codes_in(said)))


def _beside_the_page(text: str) -> bool:
    """Whether the question is about records although the guide has a page on its subject."""
    if _OF_THE_SOFTWARE.search(text) or not _ASKS_RECORDS.match(text):
        return False
    return ties_records(text) or bool(_NOT.search(text))


def ties_records(text: str) -> bool:
    """Whether one list with its few filters can't hold what was asked: two kinds of record, or a comparison."""
    if _COMPARES.search(text):
        return True
    found = list(_KIND.finditer(_NAMED.sub(" ", text)))
    plain = _NAMED.sub(" ", text)
    return any(
        one[1].casefold() != two[1].casefold() and _TIES.search(plain[one.end() : two.start()])
        for one, two in zip(found, found[1:], strict=False)
    )


def goes_further(
    action: Action, page: Topic | None, answer: Answer, said: Sequence[str], before: Sequence[dict[str, Any]],
    *, beyond: bool = False, wants: bool = False,
) -> bool:  # fmt: skip
    """
    Whether to look things up step by step, after ``answer`` came from the one ``action``.

    For a change only when it is ``beyond`` the one action, which it never is with ``plans`` switched off: its words
    name more than the action holds, or the card is for a part. A change refused for good stays refused. ``wants``:
    their words ask for a change (``plans.asks_change``), which an action that only reads can't be the whole of.

    Never for what the first choice found to be off the subject, nor for a code that is not there, nor when the guide
    has a page, unless records are asked for ("which shots have every task approved?").
    ``before`` holds the answers already given in the conversation.
    """
    if is_write(action):
        return beyond
    if answer.card or isinstance(action, Decline):
        return False
    if wants and isinstance(action, AskPerson):
        return _can_look_up(answer.text, said[-1])  # whatever page the guide has beside it
    if page:
        return _beside_the_page(said[-1])
    if isinstance(action, SearchHelp) and _HOW_TO.match(said[-1]):
        return False
    if wants:
        return True
    if not answer.answered:
        return not _no_such_code(answer, said[-1])
    grouped = isinstance(action, RunMetric) and action.group_by != "none"
    if ties_records(said[-1]) and not (grouped and not _NOT.search(said[-1])):
        # "Which project has the most shots?" ties two kinds together too, but that is what a group is.
        return True
    # "And in SQ020?" after such an answer: the one action would drop what that answer was about.
    return bool(before and before[-1].get("looked_up")) and _continues(said)


def _continues(said: Sequence[str]) -> bool:
    return len(said) > 1 and (len(thread_of(said)) > 1 or bool(_AND.match(said[-1])))


def follows_on(said: Sequence[str]) -> list[str]:
    """The messages the newest one goes on from, the oldest first."""
    if not _continues(said):
        return []
    # From "and in SQ020?" back to the question it started with.
    start = len(said) - 1
    while start and _continues(said[: start + 1]):
        start -= 1
    return list(said[max(start, len(said) - 1 - REMEMBERED) : -1])


_PAGES = {"people": "/people/"}
_FRAMES = {"frame_in", "frame_out"}


def unsettled(said: Sequence[str], given: Sequence[dict[str, Any]]) -> list[str]:
    """The messages a change goes on from: those before the newest whose answer was a question, the oldest first."""
    start = len(said) - 1
    for answer in reversed(given):
        asked = not answer.get("answered", True) and "?" in str(answer.get("text"))
        if not start or not asked or len(said) - 1 - start >= REMEMBERED:
            break
        start -= 1
    return list(said[start:-1])


_LONGEST_REPLY = 8  # words; more than that is a request of its own


def goes_on(said: Sequence[str], given: Sequence[dict[str, Any]]) -> bool:
    """Whether the message answers what the steps asked while preparing a change: "EP102", "the ones in lighting"."""
    if not (given and given[-1].get("asks")) or len(said[-1].split()) > _LONGEST_REPLY:
        return False
    return not ONLY_ASKS.search(said[-1]) and not said[-1].rstrip().endswith("?")  # that is a question of its own


def answer_from(done: Outcome, sees_part: Mapping[str, str] = MappingProxyType({})) -> Answer | None:
    """
    The answer for the person, or None when the first answer stands.

    ``sees_part``: of which projects StudioHub shows them a part only. What isn't there may be there for others, so
    the answer says it.
    """
    if done.end == "proposed" and done.offer:
        done.offer.looked_up = done.looked_up
        return done.offer
    if done.end == "refused":
        return Answer(done.text, answered=False, looked_up=done.looked_up, asks="?" in done.text)
    if done.end == "ask":
        return Answer(done.text, answered=False, looked_up=done.looked_up, asks=done.changing)
    if done.end != "answer" or not (done.text or done.table):
        return None
    table = chart = None
    if done.table and (done.table.groups or done.table.columns):  # a single figure has neither
        table = _groups(done.table) if done.table.groups else _rows(done.table)
        chart = chart_for(table.rows, done.table.group_by or "") if done.table.groups else None
    # A sentence that could not be proven was left out: this one is made here, from the rows themselves.
    text = done.text or _counted(done.table)  # type: ignore[arg-type]
    if done.changing:
        # Said by code, whatever the model wrote: no sentence of its own makes a change.
        text += " I changed nothing."
    for place in done.places:
        if whose := sees_part.get(place):
            text += f" You are shown only {whose} work in {place}, so there can be more."
    return Answer(text, table if table and table.rows else None, chart=chart, looked_up=done.looked_up)


def first_stands(answer: Answer, end: str = "failed") -> Answer:
    """
    The first route's answer, when the steps brought none.

    If it did answer, it was looked past because it may hold only a part of the question: that is said, unless the
    steps found that nothing had to be looked up at all.
    """
    if answer.answered and end in {"failed", "gave_up", "answer"}:
        return replace(answer, text=f"{answer.text} This may not cover all of your question: I could not look further.")
    return answer


def _counted(found: Found) -> str:
    place = f" in {found.place}" if found.place else ""
    if found.adds:
        return f"{heading(found.adds)}{place}: {found.total:,}."
    one = found.kind.removesuffix("s") if found.kind != "people" else "person"
    if found.total == 1:
        return f"There is 1 {one}{place} that fits."
    return f"There are {found.total:,} {found.kind}{place} that fit." if found.total else f"No {one}{place} fits."


def _rows(found: Found) -> Table:
    types = {word: one.type for word, one in fields_of(found.kind).items()}
    columns = [
        (word, heading(word), "link" if n == 0 else "frame" if word in _FRAMES else types[word])
        for n, word in enumerate(found.columns)
    ]
    page = _PAGES.get(found.kind, f"/{found.kind}/")
    rows = [{"link": page + row["_id"], **{word: row[word] for word in found.columns}} for row in found.rows[:SHOWN]]
    return Table(columns, rows, len(found.rows))


def _groups(found: Found) -> Table:
    figure = heading(found.adds) if found.adds else found.kind.capitalize()
    columns = [("label", heading(found.group_by or "group"), "text"), ("value", figure, "number")]
    rows = [{"label": name.capitalize() if name == "none" else name, "value": value} for name, value in found.groups]
    return Table(columns, rows, len(rows))
