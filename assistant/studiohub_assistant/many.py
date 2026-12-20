"""
Which records a change for several is about, read from the person's own words.

The model only says that several records change, and to what. Which ones is worked out here, and every word has to be
accounted for: one that names nothing known is said back (``Selection.rest``), because a word left out would change
more records than the person meant. Nothing here asks StudioHub; ``bulk`` looks the names up.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from studiohub_assistant.checks import STATUS_WORDS, plain
from studiohub_assistant.days import days_ahead
from studiohub_assistant.extras import AMOUNT, DUE, LEAVING_OUT, STATUSES, UNASSIGNED, UNFINISHED, due_in
from studiohub_assistant.tools import ChangeMany

MOST = 50  # records in one change: a card a person can still read

_I = re.IGNORECASE
_PART = r"[A-Za-z0-9_]*\d[A-Za-z0-9_]*"
_CODE = re.compile(r"(?<![\w-])(?=[A-Za-z0-9-]*[\d_])[A-Za-z0-9]+(?:[_-][A-Za-z0-9]+)*(?![\w-])")
_RANGE = re.compile(rf"(?<![\w-])({_PART})\s*(?:\b(?:up\s+)?(?:to|through|thru|until|till)\b|–|—|-|\.\.\.?)\s*({_PART})(?![\w-])", _I)  # fmt: skip
_STEP = re.compile(
    r"[(,]?\s*(?:\b(?:in|with|at|by|using)\s+)?(?:\ban?\s+)?\b(?:steps?|stepping|increments?|intervals?)\s*(?:of|by)?\s*(\d{1,3})s?\b\s*\)?"
    r"|[(,]?\s*\b(?:in|by|every)\s+(tens|fives|twos|ones|\d{1,3})s?\b\s*\)?",
    _I,
)
_STEP_WORDS = {"tens": 10, "fives": 5, "twos": 2, "ones": 1}

# Words that change nothing about which records are meant. "One", "some" and "first" are not among them.
FILLER = frozenset(
    (
        "please can could you would will i we want need needs let lets us to the a an and or also then that which who "
        "whose is are be been being was were have has had set change move mark make put update switch turn give assign "
        "reassign hand over send bring take back get gets status state priority date dates due deadline deadlines task "
        "tasks shot shots work ones thing things from as into so now ok okay hey hi hello thanks thank kindly just "
        "project show assigned belonging belongs sequence sequences seq department dept for of in on at with by only "
        "currently still their its it them they these those there go ahead all every each both everything whole entire "
        "lower raise bump increase decrease push pull postpone extend reschedule schedule flag begin transfer pass "
        "assignee value field same following below should must go goes bulk what whatever anything"
    ).split()
)
_MINE = re.compile(r"\bmy(?:\s+own)?\b|\b(?:of\s+)?mine\b|\bassigned\s+to\s+me\b|\bI\s+(?:have|am\s+on)\b|\bI['’]m\s+on\b", _I)  # fmt: skip
_LATE = re.compile(r"\b(?:overdue|late|past\s+due|behind)\b", _I)
_PRIORITY = re.compile(r"\b(critical|high|medium|low)(?:[ -]priority)?\b", _I)
_ALL = re.compile(r"\b(?:all|every|each|everything|both)\b", _I)
_THESE = re.compile(r"\b(?:these|those|them|they)\b", _I)
_GIVEN_TO = re.compile(r"(?<!assigned )(?<!belonging )(?<!belongs )\bto\s+(?:the\s+)?([^\W\d_]{2,})", _I)


class Unclear(Exception):
    """
    What to tell the person: their words can be read in two ways, or not at all.

    ``beyond``: they may be clear enough, and only more than these rules can read (``plans`` then takes the request).
    """

    def __init__(self, text: str, *, beyond: bool = False) -> None:
        super().__init__(text)
        self.beyond = beyond


# -- codes ------------------------------------------------------------------------------------------------------------


def split_code(code: str) -> tuple[str, str, str]:
    """``SH010_COMP`` as ``("SH", "010", "_COMP")``: the last number and what stands around it."""
    found = re.fullmatch(r"(.*?)(\d+)(\D*)", code)
    return (found[1], found[2], found[3]) if found else (code, "", "")


@dataclass(frozen=True, slots=True)
class Span:
    """``SH010 to SH050``."""

    first: str
    last: str

    @property
    def numbers(self) -> tuple[int, int]:
        return int(split_code(self.first)[1]), int(split_code(self.last)[1])

    def codes(self, step: int | None) -> list[str]:
        """Every code in it. Without a step: tens when both ends are tens, as the studio numbers, else ones."""
        head, digits, tail = split_code(self.first)
        low, high = self.numbers
        if step is None:
            if (low % 10 == 0) != (high % 10 == 0) and high - low > 10:
                raise Unclear(
                    f"In which steps should I count from {self.first} to {self.last}? Say “step 10” or “step 1”."
                )
            step = 10 if low % 10 == 0 and high % 10 == 0 else 1
        if (high - low) % step:
            raise Unclear(f"Counting in steps of {step} from {self.first} does not reach {self.last}. Which codes do you mean?")  # fmt: skip
        if (count := (high - low) // step + 1) > MOST:
            raise Unclear(f"{self.first} to {self.last} is {count} codes. I can take {MOST} at a time.")
        return [f"{head}{number:0{len(digits)}d}{tail}" for number in range(low, high + 1, step)]


def _span(first: str, last: str) -> Span | None:
    """A range when both ends differ in one number only; "SH010 to 050" counts too."""
    head, digits, tail = split_code(first)
    if last.isdigit() and not first.isdigit():
        last = f"{head}{last}{tail}"
    other, more, end = split_code(last)
    same = (head.casefold(), tail.casefold()) == (other.casefold(), end.casefold())
    return Span(first, last) if same and digits and more and int(digits) < int(more) else None


def _take_codes(text: str) -> tuple[str, list[str], list[Span]]:
    """The codes and ranges in ``text``, and what is left of it."""
    spans: list[Span] = []

    def ranged(match: re.Match[str]) -> str:
        span = _span(match[1], match[2])
        if span is None:
            return match[0]
        spans.append(span)
        return " | "

    text = _RANGE.sub(ranged, text)
    codes: list[str] = []

    def single(match: re.Match[str]) -> str:
        # "5 tasks" is a number, "0010" a shot of MUS_100_001.
        if match[0].isdigit() and len(match[0]) < 3:
            return match[0]
        codes.append(match[0])
        return " | "

    return _CODE.sub(single, text), list(dict.fromkeys(codes)), spans


def words_left(text: str, filler: frozenset[str] = FILLER) -> tuple[tuple[str, ...], ...]:
    """The words that are not filler, in groups as they stand side by side: "Priya Nair" is one group."""
    groups: list[tuple[str, ...]] = []
    for run in re.split(r"[^\w\s'’&-]+|\s&\s", text):
        group: list[str] = []
        for word in re.findall(r"[\w&-]+(?:['’]\w+)?", run):
            word = re.sub(r"['’]s$", "", word)
            if word.casefold() in filler or not plain(word):
                groups.append(tuple(group))
                group = []
            else:
                group.append(word)
        groups.append(tuple(group))
    return tuple(group for group in groups if group)


# -- what changes -----------------------------------------------------------------------------------------------------


def cut_target(action: ChangeMany, text: str, today: date) -> tuple[str, date | None]:
    """
    ``text`` without the words for the new values, and the new due date.

    "Set all in progress comp tasks to approved" names two statuses: what follows "to" is the new one, and the other
    says which tasks. A new value that is still there afterwards was not taken, and is said.
    """
    if action.person:
        text = _cut_person(action.person, text)
    if action.status:
        words = STATUS_WORDS[action.status]
        if action.status == "Pending Review":
            words = (
                rf"(?:(?:ready|waiting|pending|up)[ _-]+)?(?:for[ _-]+)?(?:(?:a|my|the|their|your)\s+)?review|{words}"
            )
        text = _cut(text, rf"\b(?:to|as|into|be)\s+(?:be\s+|the\s+|status\s+)*(?:{words})\w*", rf"(?:\b|(?<=_))(?:{words})\w*")  # fmt: skip
    if action.priority:
        level = rf"{action.priority}(?:\s+priority)?\b"
        text = _cut(text, rf"\b(?:to|as|into)\s+(?:an?\s+)?(?:priority\s+)?{level}", rf"\b(?:an?\s+)?{level}", last=True)  # fmt: skip
    due = None
    if action.due:
        text, due = _cut_day(text, today)
    if re.search(rf"\b(?:to|as|into)\s+(?:{'|'.join(STATUSES.values())})", text, _I):
        raise Unclear("I can give them one new status at a time. Ask for one change, then for the next.", beyond=True)
    if re.search(r"\b(?:to|as|into)\s+(?:an?\s+)?(?:critical|high|medium|low)\b", text, _I):
        raise Unclear("I can give them one new priority at a time. Ask for one change, then for the next.", beyond=True)
    return text, due


def _cut(text: str, after_to: str, anywhere: str, *, last: bool = False) -> str:
    if found := list(re.finditer(after_to, text, _I)):
        at = found[-1]
    elif found := list(re.finditer(anywhere, text, _I)):
        at = found[-1 if last else 0]
    else:
        return text
    return f"{text[: at.start()]} | {text[at.end() :]}"


def _cut_person(person: str, text: str) -> str:
    if plain(person) in {"me", "myself"}:
        return _cut(text, r"(?<!assigned )\bto\s+(?:me|myself)\b", r"\bI['’]?ll\b|\bme\b|\bmyself\b", last=True)
    name = r"\W+".join(re.escape(word) for word in re.findall(r"\w+", person))
    return _cut(text, rf"(?<!assigned )\bto\s+{name}\b(?!['’]s)", rf"\b{name}\b(?!['’]s)", last=True)


def _cut_day(text: str, today: date) -> tuple[str, date]:
    """The new due date: the day after "to", or the only day there is."""
    # "Due this week" says which tasks, and is no single day.
    found = [(match, day) for match, day in days_ahead(text, today)]
    after = [one for one in found if re.search(r"\b(?:to|until|till)\s+(?:the\s+)?$", text[: one[0].start()], _I)]
    chosen = after if len(after) == 1 else found
    if len(chosen) == 1 and chosen[0][1] is None and (written := chosen[0][0]["numbers"]):
        raise Unclear(f"I can't be sure which day {written} is. Write the month as a word, such as 5 Jan 2027.")
    if len(chosen) != 1 or chosen[0][1] is None:
        raise Unclear("Which day should they be due? I can take tomorrow, a weekday such as Friday, or a date such as 24 Dec.")  # fmt: skip
    match, day = chosen[0]
    before = re.sub(r"\b(?:to|until|till|by|for|on|is|as)\s+(?:the\s+)?$", " ", text[: match.start()], flags=_I)
    return f"{before} | {text[match.end() :]}", day


# -- which records ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Selection:
    codes: tuple[str, ...] = ()
    spans: tuple[Span, ...] = ()
    everything: bool = False
    these: bool = False  # "these tasks": the ones listed before
    mine: bool = False
    unassigned: bool = False
    unfinished: bool = False
    overdue: bool = False
    statuses: tuple[str, ...] = ()
    priorities: tuple[str, ...] = ()
    due: tuple[date, date, str] | None = None
    rest: tuple[tuple[str, ...], ...] = ()  # departments and people, still to be looked up

    @property
    def filters(self) -> bool:
        """Whether it describes records, besides naming them by code."""
        return any((self.mine, self.unassigned, self.unfinished, self.overdue, self.statuses, self.priorities, self.due, self.rest))  # fmt: skip

    @property
    def empty(self) -> bool:
        return not (self.codes or self.spans or self.everything or self.these or self.filters)


def selection(text: str, today: date) -> Selection:
    """``text``: the request without its new values (``cut_target``)."""
    if AMOUNT.search(text):
        raise Unclear("I can't pick out records by an amount yet, such as more than 10 hours.", beyond=True)
    if LEAVING_OUT.search(UNFINISHED.sub(" ", UNASSIGNED.sub(" ", text))):
        raise Unclear("I can't leave something out of a change yet. Tell me which ones to change.", beyond=True)

    def take(pattern: re.Pattern[str]) -> list[str]:
        nonlocal text
        found = [match[0] for match in pattern.finditer(text)]
        text = pattern.sub(" | ", text)
        return found

    # "A new due date" says nothing about the records; "all new tasks" does, and is left to be asked about.
    text = re.sub(r"\bnew\s+(?=status|priority|due|date|deadline|assignee)", " ", text, flags=_I)
    text = re.sub(r"\b(?:this|the|our|my)\s+(?:project|show)\b", " ", text, flags=_I)
    text, codes, spans = _take_codes(text)
    if codes or spans:
        # "Several tasks: A, B and C". Without the codes it would not say which.
        text = re.sub(r"\b(?:multiple|several|many)\b", " ", text, flags=_I)
    due = due_in(text, today)
    if due:
        take(DUE)
    mine = bool(take(_MINE))
    unassigned, unfinished = bool(take(UNASSIGNED)), bool(take(UNFINISHED))
    statuses = tuple(name for name, words in STATUSES.items() if take(re.compile(words, _I)))
    priorities = tuple(dict.fromkeys(one.split()[0].split("-")[0].capitalize() for one in take(_PRIORITY)))
    overdue = bool(take(_LATE))
    if given := [word for word in _GIVEN_TO.findall(text) if word.casefold() not in FILLER]:
        raise Unclear(f"I can't tell what “to {given[0]}” means here. Say it as one change, such as “assign SH010_COMP and SH020_COMP to Priya”.", beyond=True)  # fmt: skip
    return Selection(
        codes=tuple(codes), spans=tuple(spans), everything=bool(_ALL.search(text)), these=bool(_THESE.search(text)),
        mine=mine, unassigned=unassigned, unfinished=unfinished, overdue=overdue, statuses=statuses,
        priorities=priorities, due=due, rest=words_left(text),
    )  # fmt: skip


# "The shots whose tasks are approved", "tasks on shots that are on hold": the state is the other kind's, and would
# be taken for that of the records to change (2026-12-20: it picked the approved shots).
_STATE = rf"(?:{'|'.join(STATUSES.values())}|{UNFINISHED.pattern}|{UNASSIGNED.pattern}|{_LATE.pattern})"
_IS = (
    r"(?:\s+(?:that|which|are|is|were|was|have|has|had|been|being|all|still|currently|only|already|now|not|no|yet))*\s+"
)


def _state_of_the_other(kind: str, text: str) -> bool:
    other = r"(?:shots?)" if kind == "task" else r"(?:tasks?|work)"
    return bool(re.search(rf"\b{other}{_IS}{_STATE}|{_STATE}\s+(?:\w+\s+)?{other}\b", text, _I))


def selection_of(action: ChangeMany, said: Sequence[str], today: date) -> tuple[Selection, date | None]:
    """
    From the newest message, and the ones before it while it does not say both what changes and for which records:
    "approved" answers "which status?", and "only the comp ones" goes on from the change before it.
    """
    last: tuple[Selection, date | None] | None = None
    unclear: Unclear | None = None
    for back in range(1, min(len(said), 4) + 1):
        text = " . ".join(said[-back:])
        try:
            rest, due = cut_target(action, text, today)
            if _state_of_the_other(action.kind, rest):
                theirs = (
                    "shots by the state of their tasks"
                    if action.kind == "shot"
                    else "tasks by the state of their shots"
                )
                raise Unclear(f"I can't pick {theirs} yet. Give the codes of the ones to change.", beyond=True)
            last = selection(rest, today), due
        except Unclear as reason:
            unclear = unclear or reason
            continue
        if says_target(action, text, today) and not last[0].empty:
            return last
    if last is None and unclear:
        raise unclear
    raise Unclear(f"Which {action.kind}s do you mean? Give their codes, or describe them, such as “all my comp tasks in SQ010”.")  # fmt: skip


def says_target(action: ChangeMany, text: str, today: date) -> bool:
    """Whether every new value stands in ``text``."""
    if action.status and not re.search(STATUS_WORDS[action.status], text, _I):
        return False
    if action.priority and not re.search(rf"\b{action.priority}\b", text, _I):
        return False
    if action.person:
        me = plain(action.person) in {"me", "myself"}
        if not (re.search(r"\bme\b|\bmyself\b|\bI['’]?ll\b", text, _I) if me else f" {plain(action.person)} " in f" {plain(text)} "):  # fmt: skip
            return False
    return not action.due or bool(days_ahead(text, today))


def several_meant(text: str) -> bool:
    """Whether a change the model took for one record is for several: two codes, a range, or "all"."""
    rest, codes, spans = _take_codes(text)
    return bool(spans) or len(codes) > 1 or bool(_ALL.search(rest))


# -- what to make -----------------------------------------------------------------------------------------------------

_PLACE = re.compile(
    rf"\b(?:in|into|inside|under|to|for|of|sequence|seq|episode|ep)\s+(?:the\s+)?(?:(?:sequence|seq|episode|ep)\s+)?({_CODE.pattern})",
    _I,
)
_MAKING = frozenset(
    (
        "please can could you would will i we want need needs let lets us to the a an and also then that is are be set "
        "make makes create creates add adds new build open start put up ok okay hey hi hello thanks thank kindly just "
        "project show in into on for of under inside at with code codes called named name names studiohub it them "
        "as bulk multiple several following below there first next yes sure continue proceed from starting beginning each every all both same numbered numbering go ahead these those them they"
    ).split()
)
_NOUNS = {
    "episode": "episode episodes ep eps",
    "sequence": "sequence sequences seq seqs",
    "shot": "shot shots",
    "asset": "asset assets",
    "task": "task tasks work",
}
_COUNT_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "twenty": 20}  # fmt: skip


# What a new record can hold and a request may not set yet: said, or "frames 1001-1100" would be a hundred codes.
_MORE_FIELDS = re.compile(
    r"\b(?:frames?|frame\s+range|handles?|fps|descriptions?|status|priority|due(?:\s+dates?)?|deadlines?|assigned|assignee|reviewer"
    r"|estimated?|hours|bid)\b",
    _I,
)


_VERB = r"(?:creat\w*|mak(?:e|ing)|add\w*|new|build|set\s+up)"
CREATE = re.compile(rf"\b{_VERB}\b", _I)
_ANY_NOUN = "|".join(sorted((word for words in _NOUNS.values() for word in words.split()), key=len, reverse=True))
_MADE = re.compile(
    rf"\b{_VERB}\s+(?:(?:me|us|an?|the|some|more|another|new|first|next|one|two|three|four|five|\d{{1,2}}|multiple|several|bulk)\s+)*"
    rf"({_ANY_NOUN})\b(?!\s+(?:{_ANY_NOUN})\b)",
    _I,
)
_CALLED = re.compile(
    r"""\b(?:called|named|titled|with\s+the\s+(?:name|title))\s+(?:["“'](?P<quoted>[^"”]+?)["”']|(?P<plain>[^,.;|]+?))"""
    r"(?=\s*(?:$|[,.;|]|\b(?:in|into|under|inside|for|on|at|with|season)\b))",
    _I,
)


def kind_made(text: str) -> str | None:
    """
    What is to be made, when it stands right after "create": the model can take "create episode E001" for a sequence.

    "Create shot tasks" is about tasks, and "add SH070 to episode E001" names nothing to make: both are left to it.
    """
    found = _MADE.search(text)
    return (
        next((kind for kind, words in _NOUNS.items() if found[1].casefold() in words.split()), None) if found else None
    )


def says_what(text: str) -> bool:
    """Whether a request to make something says more than "create it": a code, a number, a name."""
    rest, codes, spans = _take_codes(text)
    every = _MAKING | {word for words in _NOUNS.values() for word in words.split()}
    return bool(codes or spans or words_left(rest, every))


def cut_name(text: str) -> tuple[str, str | None]:
    """``text`` without "called Pilot", and the name. "Called E001" is its code, and stays."""
    found = _CALLED.search(text)
    if not found:
        return text, None
    name = (found["quoted"] or found["plain"]).strip()
    if found["plain"] and _CODE.fullmatch(name):
        return text, None
    return f"{text[: found.start()]} | {text[found.end() :]}", name


def cut_episode(text: str) -> tuple[str, str | None]:
    """``text`` without "in episode E001", and that code: where the sequence of new shots is."""
    found = re.search(
        rf"(?:\b(?:in|into|inside|under|of|for|from|on)\s+)?(?:the\s+)?\b(?:episode|ep)\s+({_CODE.pattern})", text, _I
    )
    return (f"{text[: found.start()]} | {text[found.end() :]}", found[1]) if found else (text, None)


@dataclass(frozen=True, slots=True)
class Making:
    codes: tuple[str, ...]  # single ones, as written; which is the sequence they go into is looked up
    places: tuple[str, ...]  # those of them written as a place: "in SQ010"
    spans: tuple[Span, ...]
    count: int | None
    step: int | None
    shots_of: bool  # "for all shots in SQ010"
    these: bool  # "for these shots"
    rest: tuple[tuple[str, ...], ...]


def making(kind: str, text: str) -> Making:
    """``text``: the request, without the names of assets."""
    if found := _MORE_FIELDS.search(text):
        raise Unclear(
            f"I can make {kind}s with a code and their place only, so leave out the {found[0].casefold()}. You can fill in the rest on their pages.",
            beyond=True,
        )
    step = None
    if found := _STEP.search(text):
        step = int(found[1]) if found[1] else _STEP_WORDS.get(found[2].casefold()) or int(found[2])
        text = f"{text[: found.start()]} | {text[found.end() :]}"
    _, _, spans = _take_codes(text)
    # "Sequence SQ030" is what to make when sequences are made, and where when shots are.
    words = {"sequence": "|episode|ep)", "episode": ")"}.get(kind, "|sequence|seq|episode|ep)")
    by_word = _PLACE.pattern.replace("|sequence|seq|episode|ep)", words, 1)
    places = re.findall(by_word, _RANGE.sub(lambda m: " | " if _span(m[1], m[2]) else m[0], text), _I)
    text, codes, _ = _take_codes(text)
    shots_of = kind == "task" and bool(
        re.search(r"\b(?:all|every|each|the)\b[^|]*?\bshots?\s+(?:in|of|from)\b", text, _I)
    )
    filler = _MAKING | set(_NOUNS[kind].split())
    if kind == "task":
        filler |= set("shot shots asset assets sequence sequences seq".split())
    elif kind in {"shot", "sequence"}:
        # Where they go: the sequence of a shot, the episode of a sequence.
        filler |= set("sequence seq episode ep".split())
    count, groups = None, []
    for group in words_left(text, filler):
        kept = []
        for word in group:
            number = int(word) if word.isdigit() else _COUNT_WORDS.get(word.casefold())
            if number and count is None and kind != "task":
                count = number
            elif word != "|":
                kept.append(word)
        if kept:
            groups.append(tuple(kept))
    return Making(
        tuple(codes), tuple(places), tuple(spans), count, step, shots_of, bool(_THESE.search(text)), tuple(groups)
    )


def names_in(names: str) -> list[str]:
    """ "Dragon, Sword and Castle Gate" as three names."""
    parts = re.split(r"\s*(?:[,;\n]|\band\b|&)\s*", names, flags=_I)
    return [name for part in parts if (name := part.strip(" .\"'“”")) and plain(name)]


def full_code(typed: str, project: str, sequence: str | None, *, by_sequence: bool) -> str:
    """
    The whole code of a new record: StudioHub's start with the project's (CR-49), and where the shots of a project
    are numbered inside their sequence (``MUS_100_001_0010``), with the sequence's. The same for the sequences of an
    episode, which then stands in ``sequence``.
    """
    code, start = typed.strip().upper(), f"{project.upper()}_"
    if code.startswith(start):
        return code
    if sequence:
        local = sequence.upper().removeprefix(start)
        within = f"{start}{local}"  # one from before CR-49 has no project in front
        if code.startswith(f"{local}_"):
            return f"{start}{code}"
        if by_sequence:
            return f"{within}_{code}"
    return f"{start}{code}"
