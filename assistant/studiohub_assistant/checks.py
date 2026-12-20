"""
Values the person did not write.

A small model fills a gap rather than ask: in the first model test one logged "1 hour" nobody mentioned, and
another gave a task to the person asking. So for every change, each value has to be found in what the person
wrote; one that is not becomes a question. This runs before a confirmation card is made, whatever the model.
"""

from __future__ import annotations

import re
from typing import Any

from studiohub_assistant.tools import (
    Action,
    AddNote,
    AssignTask,
    ChangeMany,
    CreateMany,
    LogTime,
    SetTaskStatus,
    is_write,
)

_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}  # fmt: skip
_UNIT = r"(?:h|hr|hrs|hour|hours)\b"
_ME = re.compile(r"\b(?:me|myself|my|i|i'll|i'm)\b", re.IGNORECASE)

# Words that stand for a record and name none: "approve it" gave a task called "it".
_STAND_INS = {
    "it",
    "this",
    "that",
    "these",
    "those",
    "them",
    "task",
    "shot",
    "asset",
    "this task",
    "this shot",
    "my task",
}

# What people write for each status. Longest first where one contains another.
STATUS_WORDS = {
    "Not Started": r"not[ _-]?started|to[ -]?do|reset",
    "In Progress": r"in[ _-]?progress|start(?:ed|ing)?|begin|began|working on|resume|wip",
    "Pending Review": r"pending[ _-]?review|(?:for|to|in|into|under) review|ready (?:for|to)|waiting|submit",
    "Retake": r"re-?takes?|redo|send (?:it )?back|needs? (?:a )?fix|kick(?:ed)? back|revis",
    "Approved": r"approv|sign(?:ed)?[ -]?off|final(?:ed|led|ize|ise)?\b|done|complete|finish",
    "On Hold": r"on[ _-]?hold|\bhold\b|paus(?:e|ed|ing)\b|park(?:ed)?\b",
}


# What people write for each period: a period the model chose has to be among them. "past week" may be either.
_PERIOD_WORDS = {
    "today": r"\btoday\b",
    "yesterday": r"\byesterday\b",
    "this_week": r"\b(?:this|current) week\b|\bso far this week\b",
    "last_week": r"\b(?:last|previous|past) week\b",
    "this_month": r"\b(?:this|current) month\b",
    "last_month": r"\b(?:last|previous|past) month\b",
    "last_7_days": r"\b(?:last|past) (?:7|seven) days\b|\bpast week\b",
    "last_30_days": r"\b(?:last|past) (?:30|thirty) days\b|\bpast month\b",
    "this_year": r"\b(?:this|current) year\b|\bso far this year\b",
}
_MONTHS = (
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?"
    r"|nov(?:ember)?|dec(?:ember)?"
)
# A span of time, which no period on the list may stand for. "Per week" and "weekly" are a grouping, not a span.
_A_TIME = re.compile(
    rf"\b(?:today|yesterday|tonight|ago|since|between|until|till|fortnight|quarter|sprint|q[1-4])\b"
    rf"|\b(?:this|last|past|previous|current|next|recent)\s+(?:\w+\s+){{0,2}}(?:days?|weeks?|months?|years?)\b"
    rf"|\b(?:in|during|for|of)\s+(?:{_MONTHS})\b"
    rf"|\b\d{{4}}-\d{{2}}(?:-\d{{2}})?\b|\b(?:19|20)\d{{2}}\b",
    re.IGNORECASE,
)


def period_written(period: str, text: str) -> bool:
    """Whether the person wrote this period."""
    return bool(re.search(_PERIOD_WORDS[period], text, re.IGNORECASE))


def names_a_time(text: str) -> bool:
    """Whether ``text`` names a span of time at all: then a period it does not match is not dropped in silence."""
    return bool(_A_TIME.search(text))


def plain(text: Any) -> str:
    """Lower case, words only: how names and codes are compared."""
    return " ".join(re.sub(r"[\W_]+", " ", str(text or "").casefold()).split())


def mentions(value: str, text: str) -> bool:
    """Whether ``value`` stands in ``text`` as whole words, whatever the case and punctuation."""
    wanted = plain(value)
    return bool(wanted) and f" {wanted} " in f" {plain(text)} "


_NUMBER = r"\d+(?:[.,]\d+)?"
_MINUTE = r"(?:m|min|mins|minute|minutes)\b"
# Each phrase is read once and taken out, the longest forms first: "1 hour 15 minutes" is 1.25, not also 15.
_TIMES = (
    (rf"(\d+)\s*{_UNIT}\s*(?:and\s*)?(\d+)\s*{_MINUTE}", lambda m: int(m[1]) + int(m[2]) / 60),
    (r"\b(\d+)h(\d{2})\b", lambda m: int(m[1]) + int(m[2]) / 60),
    (r"\b(\d{1,2}):(\d{2})\b", lambda m: int(m[1]) + int(m[2]) / 60),
    (rf"\b({'|'.join(_WORDS)})\s+and\s+a\s+half\s+{_UNIT}", lambda m: _WORDS[m[1]] + 0.5),
    (rf"\b({'|'.join(_WORDS)})\s+{_UNIT}\s+and\s+a\s+half\b", lambda m: _WORDS[m[1]] + 0.5),
    (rf"\bhalf\s+(?:an?\s+)?{_UNIT}", lambda m: 0.5),
    (rf"(?<![\w.,])({_NUMBER})\s*{_UNIT}", lambda m: float(m[1].replace(",", "."))),
    (rf"(?<![\w.,])({_NUMBER})\s*{_MINUTE}", lambda m: float(m[1].replace(",", ".")) / 60),
    (rf"\b({'|'.join(_WORDS)})\s+{_UNIT}", lambda m: float(_WORDS[m[1]])),
    # Without a unit, only "log 3 on ..." or a message that is the number alone (the answer to "how many hours?").
    (rf"\blog(?:ged)?\s+({_NUMBER})(?=\s|$)", lambda m: float(m[1].replace(",", "."))),
    (rf"^\s*({_NUMBER})\s*$", lambda m: float(m[1].replace(",", "."))),
)


def written_hours(text: str) -> set[float]:
    """Every length of time written in ``text``, in hours."""
    rest = text.casefold()
    found: set[float] = set()
    for pattern, hours in _TIMES:
        for match in re.finditer(pattern, rest, re.MULTILINE):
            found.add(hours(match))
        rest = re.sub(pattern, " ", rest, flags=re.MULTILINE)
    return found


def _person_written(person: str, text: str) -> bool:
    if person.casefold() in {"me", "myself"}:
        return bool(_ME.search(text))
    return mentions(person, text)


def written(value: str, text: str) -> bool:
    """
    Whether the person named this filter: for a read, where the model may write a name out in full.

    "comp" counts for Compositing and "Priya" for Priya Nair; a department nobody mentioned does not.
    """
    if _person_written(value, text):
        return True
    theirs = plain(text).split()
    return any(
        word == one or (len(one) > 2 and word.startswith(one)) or (len(word) > 2 and one.startswith(word))
        for word in plain(value).split()
        for one in theirs
    )


WHICH_RECORD = "Which task or record do you mean? Please give its code."


def question_for(action: Action, text: str) -> str | None:
    """
    The question to ask instead of proposing ``action``, or ``None`` when the person wrote every value.

    ``text`` is what the person wrote in this conversation, never the model's own words or a record's text.
    """
    if not is_write(action):
        return None
    if isinstance(action, ChangeMany):
        return _question_for_many(action, text)
    if isinstance(action, CreateMany):
        return None  # The codes and names are read from the person's own words (``many``), and asked for there.
    record = action.record if isinstance(action, AddNote) else getattr(action, "task", "")
    if plain(record) in _STAND_INS or not mentions(record, text):
        return WHICH_RECORD
    match action:
        case LogTime() if not any(abs(action.hours - hours) < 0.01 for hours in written_hours(text)):
            return f"How many hours should I log on {action.task}?"
        case AssignTask() if not _person_written(action.person, text):
            return f"Who should {action.task} be assigned to?"
        case SetTaskStatus() if not re.search(STATUS_WORDS[action.status], text, re.IGNORECASE):
            return f"Which status should {action.task} get?"
        case AddNote() if not _note_written(action.text, text):
            return f"What should the note on {action.record} say?"
    return None


def _question_for_many(action: ChangeMany, text: str) -> str | None:
    if not (action.status or action.person or action.priority or action.due):
        return f"What should change on these {action.kind}s? I can set the {_CHANGES[action.kind]}."
    if action.status and not re.search(STATUS_WORDS[action.status], text, re.IGNORECASE):
        return f"Which status should these {action.kind}s get?"
    if action.person and not _person_written(action.person, text):
        return "Who should these tasks be assigned to?"
    if action.priority and not mentions(action.priority, text):
        return "Which priority should these tasks get: critical, high, medium or low?"
    return None


_CHANGES = {"task": "status, the person they are assigned to, the priority or the due date", "shot": "status"}


def _note_written(note: str, text: str) -> bool:
    """The model may tidy a note, not write one: most of its words have to be the person's."""
    words = plain(note).split()
    theirs = set(plain(text).split())
    return bool(words) and sum(word in theirs for word in words) / len(words) >= 0.6
