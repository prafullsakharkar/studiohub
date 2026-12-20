"""
What the person wrote that the chosen action has no field for.

The model picks from a short list of actions. "My tasks due this week" became "my tasks", "hours on SH010" the whole
project's hours, and nobody was told (2026-12-18). So the person's own words are read once more: what StudioHub can
answer is added to the action (``Extras``), and for the rest ``refusal`` says what can't be done. A question is never
answered with a part of it left out in silence.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from studiohub_assistant.checks import mentions, names_a_time, plain
from studiohub_assistant.tools import (
    Action,
    AddNote,
    AssignTask,
    ListShots,
    ListTasks,
    ListVersions,
    LogTime,
    RunMetric,
    SetTaskStatus,
    is_write,
)

_I = re.IGNORECASE
# A message with one of these stands alone; "only comp" or "and Priya's?" goes on from the one before it.
_KIND = re.compile(r"\b(?:tasks?|shots?|versions?|hours?|retakes?|work|overdue|late|due)\b", _I)

_WHEN = r"(today|tomorrow|this week|next week)"
DUE = re.compile(
    rf"\b(?:due|deadlines?)\b(?:\s+(?:by|for|in|on|within))?\s+(?:the\s+)?{_WHEN}\b"
    rf"(?:\s*(?:,|&|\bor\b|\band\b)\s*(?:due\s+)?{_WHEN}\b)?"
    rf"|\b{_WHEN}(?:['’]s)?\s+(?:due|deadlines?)\b",
    _I,
)
_ANOTHER_DAY = re.compile(r"\b(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|weekend)\b", _I)
_DUE_AT_ALL = re.compile(r"\bdue\b(?!\s+dates?\b)|\bdeadlines?\b", _I)
_A_DAY = re.compile(
    r"\b(?:today|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day|weekend|before|after|until|end|month|year|\d{1,2})\b",
    _I,
)
_NOT = r"(?:\bnot|n['’]t|\b(?:is|are|was|were|has|have)nt)"
UNASSIGNED = re.compile(
    rf"\bunassigned\b|{_NOT}\s+(?:yet\s+)?(?:been\s+)?assigned\b(?!\s+to\s+(?!any(?:one|body)\b))"
    r"|\b(?:nobody|no[ -]?one)\b|\b(?:no|without\s+an?)\s+(?:assignee|artist)\b",
    _I,
)
_NOBODY = {"nobody", "noone", "no one", "none", "unassigned", "not assigned"}
_DONE = r"(?:approved|finali[sz]ed|finished|completed?|done|signed[ -]?off)"
UNFINISHED = re.compile(
    rf"{_NOT}\s+(?:yet\s+|been\s+|fully\s+)*{_DONE}\b|\b(?:un|non-?)approved\b|\bunfinished\b|\bincomplete\b"
    r"|\bstill\s+(?:has|have|needs?|got)\s+to\b|\boutstanding\b|\bremaining\b|\bstill\s+open\b|\bopen\s+(?=tasks?\b|shots?\b|versions?\b|work\b)"
    r"|\bleft\b(?![ -]*(?:hand|side|eye|arm|leg|over)\b)",
    _I,
)
STATUSES = {
    "Not Started": r"\bnot[ -]started\b",
    "In Progress": r"\bin[ -]progress\b",
    "Pending Review": r"\bpending(?:[ -]review)?\b|\bwaiting for review\b",
    "Retake": r"\bin retake\b|\bretakes?\b",
    "Approved": r"\bapproved\b",
    "On Hold": r"\bon[ -]hold\b",
}
_PRIORITY = re.compile(r"\b(critical|high|medium|low)\b", _I)
# Letters and digits together, such as SH010, SEQ010 or SH010_COMP.
_CODE = re.compile(r"(?<![\w-])[A-Za-z]{2,}[A-Za-z_-]*\d[\w-]*")


def thread_of(said: Sequence[str]) -> list[str]:
    """The newest message first, and those it goes on from."""
    thread = []
    for text in reversed(said):
        thread.append(text)
        if _KIND.search(text):
            break
    return thread


@dataclass(frozen=True, slots=True)
class Extras:
    """What code adds to a list or a count. Each is empty when the person wrote nothing of the kind."""

    due: tuple[date, date, str] | None = None
    unassigned: bool = False
    unfinished: bool = False
    statuses: tuple[str, ...] = ()  # two or more: the action holds one
    priorities: tuple[str, ...] = ()
    codes: tuple[str, ...] = ()


def extras_of(said: Sequence[str], today: date) -> Extras:
    thread = thread_of(said)

    def nearest[T](read: Callable[[str], T]) -> T:
        # "And SH020?" takes the place of the SH010 before it.
        found = read(thread[0])
        for text in thread[1:]:
            found = found or read(text)
        return found

    return Extras(
        due=nearest(lambda text: due_in(text, today)),
        unassigned=nearest(lambda text: bool(UNASSIGNED.search(text))),
        unfinished=nearest(lambda text: bool(UNFINISHED.search(text))),
        statuses=nearest(_statuses),
        priorities=nearest(priorities_in),
        codes=nearest(codes_in),
    )


def due_in(text: str, today: date) -> tuple[date, date, str] | None:
    found = DUE.search(text)
    if not found:
        return None
    monday = today - timedelta(days=today.weekday())
    starts = {
        "today": (today, 1),
        "tomorrow": (today + timedelta(days=1), 1),
        "this week": (monday, 7),
        "next week": (monday + timedelta(days=7), 7),
    }
    words = [one.casefold() for one in found.groups() if one]
    spans = sorted((starts[one][0], starts[one][0] + timedelta(days=starts[one][1] - 1)) for one in words)
    if spans[-1][0] > spans[0][1] + timedelta(days=1):
        return None  # "today or next week" leaves days out between them: ``refusal`` says it
    return spans[0][0], max(last for _, last in spans), " or ".join(words)


def _statuses(text: str) -> tuple[str, ...]:
    rest = UNFINISHED.sub(" ", text)
    found = tuple(name for name, words in STATUSES.items() if re.search(words, rest, _I))
    return found if len(found) > 1 else ()


def priorities_in(text: str) -> tuple[str, ...]:
    """ "High" alone can be anything; with "priority" or beside "critical" it is a priority."""
    found = {one.capitalize() for one in _PRIORITY.findall(text)}
    sure = "Critical" in found or re.search(r"\bpriorit(?:y|ies)\b", text, _I)
    return tuple(one for one in ("Critical", "High", "Medium", "Low") if one in found) if sure else ()


def codes_in(text: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(_CODE.findall(text)))


def says_status(status: str, text: str) -> bool:
    """Whether the status itself is asked for: "not approved" does not ask for Approved, nor for Not Started."""
    return bool(re.search(STATUSES[status], UNFINISHED.sub(" ", text), _I))


def is_nobody(name: str | None) -> bool:
    return plain(name or "") in _NOBODY


def left_over(codes: Sequence[str], action: Action, *known: str | None) -> list[str]:
    """The codes that stand in no field of the action, and are not ``known`` (the project's own)."""
    values = [value for key, value in action.model_dump().items() if key != "action" and isinstance(value, str)]
    return [code for code in codes if not any(mentions(code, value) for value in [*values, *(k or "" for k in known)])]


# -- what can't be answered -------------------------------------------------------------------------------------------

# How a figure can be split, and the words for ways it can't.
_SPLITS = {
    "person": "people person persons artist artists user users member members",
    "department": "department departments dept depts",
    "sequence": "sequence sequences seq",
    "project": "project projects show shows",
    "status": "status statuses",
    "week": "week weeks",
}
_NO_SPLITS = set(
    re.findall(
        r"\w+",
        "shot shots task tasks asset assets version versions episode episodes day days month months quarter year "
        "priority priorities reviewer reviewers supervisor supervisors client clients vendor vendors team teams "
        "office offices type",
    )
)
_SPLIT_OF = {word: split for split, words in _SPLITS.items() for word in words.split()}
_PERIOD = re.compile(r"\b(today|yesterday|(?:this|last|previous|past)\s+(?:week|month|year))\b", _I)
_SPLIT = re.compile(
    r"\b(?:per|by|each|every)\s+(?:each\s+|every\s+)?(\w+)(?:(?:\s+and|\s*,|\s*&)\s+(?:per\s+|by\s+)?(\w+))?", _I
)
LEAVING_OUT = re.compile(
    r"\b(?:except|excluding|exclude|apart from|aside from|other than|but not|besides)\b"
    rf"|{_NOT}\s+(?:yet\s+)?(?:in|on|assigned to|from)\s+\w+",
    _I,
)
AMOUNT = re.compile(
    r"\b(?:more|less|fewer|greater|longer|higher|lower) than\b|\bat (?:least|most) \d|\b(?:over|under|above|below) \d",
    _I,
)
_SOMEBODYS_SHOTS = re.compile(
    r"\bmy\b(?!\s+(?:project|show|sequence|episode|department|dept|team)\b)|\bmine\b|\bassigned\b|\b(?:for|by) me\b"
    r"|\bI['’]?m\b|\bam I\b|\w['’]s\s+(?:\w+\s+)?shots?\b",
    _I,
)
_REVIEW = re.compile(r"\breview|\bapprov|\bcheck|\bwaiting\b", _I)
_LISTS = (ListTasks, ListShots, ListVersions)


def kind_of(action: Action) -> str | None:
    """The records a list or a count is about; ``None`` for a figure StudioHub adds up, and for everything else."""
    match action:
        case ListTasks() | RunMetric(metric="task_count" | "overdue_task_count"):
            return "task"
        case ListShots() | RunMetric(metric="shot_count"):
            return "shot"
        case ListVersions() | RunMetric(metric="version_count"):
            return "version"
    return None


_ON_ITS_PAGE = re.compile(r"\b(notes|comments|feedback|files|references|plates|history)\b", _I)


def on_its_page(text: str) -> str:
    """ "Notes on SH010" opens SH010. What it says when it can't show the part that was asked for."""
    found = _ON_ITS_PAGE.search(text)
    return f" I can't show {found[1].casefold()} here: open its page for them." if found else ""


def by_artist(said: Sequence[str]) -> bool:
    """ "Versions by Priya" are the ones Priya made. Only a word for reviewing makes Priya the reviewer."""
    return not any(_REVIEW.search(text) for text in thread_of(said))


def refusal(action: Action, said: Sequence[str], extras: Extras) -> str | None:
    """What to tell the person when a part of the question would be left out, or ``None``."""
    if not isinstance(action, (*_LISTS, RunMetric)):
        return None
    text, kind = said[-1], kind_of(action)
    if AMOUNT.search(text):
        return "I can't pick out records by an amount yet, such as more than 10 hours."
    if LEAVING_OUT.search(UNFINISHED.sub(" ", UNASSIGNED.sub(" ", text))):
        return "I can't leave something out of a list or a figure yet. Ask for what should be in it."
    if isinstance(action, RunMetric) and (reason := _figure_refusal(text)):
        return reason
    if kind == "shot" and _SOMEBODYS_SHOTS.search(text):
        return "I can't pick out shots by person yet. Ask for the person's tasks, such as \"my tasks in progress\"."
    if kind != "task" and extras.priorities:
        return "I can pick out only tasks by priority."
    if kind != "task" and extras.unassigned:
        return "I can pick out only tasks that are assigned to nobody."
    if kind is None and extras.unfinished:
        return "I can't add that up by status. I can count the tasks or shots that are not approved."
    return _time_refusal(action, kind, text, extras)


def _figure_refusal(text: str) -> str | None:
    if re.search(r"\baverage\b|\bavg\b", text, _I):
        return "I can't work out averages yet. I can give the total, split by department, person, sequence or week."
    if re.search(r"\bpercent(?:age)?\b|\d\s*%|\bratio\b", text, _I):
        return 'I can\'t work out percentages yet. I can count by status, such as "shots by status".'
    if len({" ".join(one.casefold().split()) for one in _PERIOD.findall(text)}) > 1:
        return "I can add up one period at a time. Ask for one, then for the other, or for the figure split by week."
    asked = [word.casefold() for found in _SPLIT.findall(text) for word in found if word]
    if re.search(r"\b(?:daily|monthly)\b", text, _I):
        asked.append("day" if re.search(r"\bdaily\b", text, _I) else "month")
    if other := [word for word in asked if word in _NO_SPLITS]:
        return f"I can split figures by department, person, sequence, project, status or week, but not by {other[0]}."
    splits = list(dict.fromkeys(_SPLIT_OF[word] for word in asked if word in _SPLIT_OF))
    if len(splits) > 1:
        return f"I can split a figure one way at a time: by {splits[0]}, or by {splits[1]}."
    return None


def _time_refusal(action: Action, kind: str | None, text: str, extras: Extras) -> str | None:
    if kind is None:
        # A figure over a period: the period itself is checked where it is used.
        return None
    due = "I can list the tasks due today, tomorrow, this week or next week, and the overdue ones."
    if _DUE_AT_ALL.search(text):
        if kind != "task":
            return f"I can't pick out {kind}s by a due date. {due}"
        rest = DUE.sub(" ", text)
        if (
            names_a_time(rest)
            or _ANOTHER_DAY.search(rest)
            or (not extras.due and (_A_DAY.search(rest) or rest != text))
        ):
            return due
        return None
    # A person can be called April.
    for name in ("assignee", "person", "reviewer"):
        if value := getattr(action, name, None):
            text = re.sub(re.escape(value), " ", text, flags=_I)
    if names_a_time(re.sub(r"\b(?:today|tonight)\b", " ", text, flags=_I)) and not getattr(action, "period", None):
        added_up = "Over a period I can add up hours, retakes, completed tasks and submitted versions."
        return f"I can show {kind}s as they are now, not for a time. {due if kind == 'task' else added_up}"
    return None


# -- changes ----------------------------------------------------------------------------------------------------------

DONT = re.compile(r"\b(?:do\s+not|don['’]?t|never|should\s*n['’]?t|must\s*n['’]?t)\b(?!\s+forget)", _I)
_TAKE_AWAY = re.compile(r"\b(?:remove|delete|subtract|deduct|undo|minus)\b", _I)
_AND_THEN = re.compile(
    r"\b(?:and|then|also)\s+(?:also\s+|then\s+)?"
    r"(?:set|mark|move|change|start|log|add|assign|reassign|give|approve|send|put|make"
    # "Approve SH010_COMP and then the shot".
    r"|the\s+(?:shot|asset|sequence|episode|task)s?)\b",
    _I,
)
# "Assign it to Bo, due friday": a day it was due already is no wish.
_A_DAY_TOO = re.compile(r"(?<!\bwas )(?<!\bis )(?<!\bare )\bdue\b|\bdeadline\b", _I)
_NOT_A_NAME = {"me", "myself", "the", "a", "an", "my", "this", "that", "today", "yesterday", "review", "it", "now"}
_FOR_SOMEBODY = re.compile(
    r"\b(?:for|on behalf of|as)\s+([^\W\d_]{2,})(?!\w|['’]s\s+(?!time|hours|timesheet))"
    r"|\b([^\W\d_]{2,})\s+(?:has\s+)?(?:worked|spent|did|logged)\b"
    r"|\b([^\W\d_]{2,})['’]s\s+(?:time|hours|timesheet)\b",
    _I,
)


def _of_the_change(action: Action, said: Sequence[str]) -> str:
    """What was written from the last naming of the record on, without the note itself."""
    record = getattr(action, "record", None) or getattr(action, "task", "")
    texts = []
    for text in reversed(said):
        texts.append(text)
        if mentions(record, text):
            break
    words = " ".join(reversed(texts))
    if isinstance(action, AddNote):
        at = words.casefold().find(action.text.casefold())
        words = words[:at] if at >= 0 else re.split(r":|\bsaying\b|\bthat\b", words, maxsplit=1)[0]
    return words


def change_refusal(action: Action, said: Sequence[str]) -> str | None:
    """A change the person's words speak against. Confirm would still stand between, but the card would be wrong."""
    words = _of_the_change(action, said)
    if DONT.search(words):
        return "You wrote not to, so I changed nothing. Tell me only what to do."
    if isinstance(action, LogTime | AddNote) and _TAKE_AWAY.search(words):
        return "I can only add time and notes, not remove or correct them. You can do that on the record's own page."
    return None


def other_person(action: Action, said: Sequence[str]) -> list[str]:
    """Words that may be the name of somebody else the time or the note is for: the caller looks them up."""
    if not isinstance(action, LogTime | AddNote):
        return []
    found = [word for one in _FOR_SOMEBODY.findall(_of_the_change(action, said)) for word in one if word]
    return [word for word in dict.fromkeys(found) if word.casefold() not in _NOT_A_NAME][:4]


def only_a_part(action: Action, said: Sequence[str], project: str | None) -> bool:
    """Whether the person asked for more than the one change the card makes."""
    if not is_write(action):
        return False
    words = _of_the_change(action, said)
    if left_over(codes_in(words), action, project):
        return True
    if isinstance(action, AddNote):
        return False
    if isinstance(action, LogTime) and action.note:
        words = re.sub(re.escape(action.note), " ", words, flags=_I)
    if isinstance(action, SetTaskStatus | AssignTask) and (priorities_in(words) or _A_DAY_TOO.search(words)):
        return True
    return bool(_AND_THEN.search(words))


def beside(name: str, text: str) -> list[str]:
    """Words joined to ``name`` by "and", "or" or a comma: perhaps a second person or department."""
    theirs = plain(name).split()

    def its(word: str) -> bool:
        # The model writes "Compositing" where the person wrote "comp".
        word = plain(word)
        return any(one == word or (len(word) > 2 and one.startswith(word)) for one in theirs)

    pairs = re.findall(r"(?=\b(\w+)\s*(?:,|&|/|\band\b|\bor\b)\s*(\w+)\b)", text, _I)
    found = [b if its(a) else a for a, b in pairs if its(a) != its(b)]
    return [word for word in dict.fromkeys(found) if len(word) > 1 and word.casefold() not in _NOT_A_NAME][:3]
