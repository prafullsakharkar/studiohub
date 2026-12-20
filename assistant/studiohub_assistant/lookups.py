"""
The look-ups: StudioHub's records, read as the person, then sorted, counted and compared by code.

The model says which records and what must be true of them. It is shown how many there are, the counts and the first
rows; the person is shown the whole table.
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from studiohub_assistant.checks import plain
from studiohub_assistant.reads import day
from studiohub_assistant.records import ALLOWED, THROUGH, WHOSE, fields_of
from studiohub_assistant.studiohub import PAGE, Hidden, StudioHub

SEEN = 15  # rows and groups the model is shown
MOST_SHOWN = 5  # fields beside the code; more only costs time and room
LONGEST = 60  # letters of one value: a name is a name, not a page
MOST_PAGES = 20

_FOR_A_CHANGE = ("id", "code", "status", "assignee_id", "assignee_name", "priority", "due_date")

ME = {"me", "myself", "my", "mine"}

Kind = Literal["projects", "episodes", "sequences", "shots", "assets", "tasks", "versions", "people"]
Op = Literal["is", "is_not", "contains", "before", "after", "empty", "not_empty", "in_step", "not_in_step"]


class Wrong(Exception):
    """What the model asked for can't be done: told to the model, so that it can correct itself."""


class NotOpen(Exception):
    """StudioHub does not show it to this person: an answer like any other, not a mistake of the model's."""


class Must(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str
    op: Op
    values: list[str] = Field(default_factory=list, max_length=12)


class LookUp(BaseModel):
    """Read records of one kind. Every condition in `where` must be true."""

    model_config = ConfigDict(extra="forbid")
    step: Literal["look_up"]
    why: str = ""
    kind: Kind
    project: str | None = None
    where: list[Must] = Field(default_factory=list, max_length=8)
    group_by: str | None = None
    add_up: str | None = None
    show: list[str] = Field(default_factory=list)
    order_by: str | None = None
    descending: bool = False


@dataclass(slots=True)
class Found:
    """
    One step's result. ``facts`` is what the model was shown of it, without the words around it, and ``said`` what
    was looked up, in words for the person.

    Figures over a period are groups without rows: their ``kind`` is what was added up.
    """

    kind: str
    columns: list[str]
    rows: list[dict[str, Any]]  # every one that fits, under the model's words for the fields
    groups: list[tuple[str, Any]] = field(default_factory=list)
    group_by: str | None = None
    total: Any = 0
    facts: str = ""
    said: str = ""
    place: str = ""
    adds: str | None = None  # the field added up, when not the records are counted

    def to_model(self) -> str:
        return self.facts


class LookUps:
    """All look-ups of one question. A kind is read once, however many steps ask for it."""

    def __init__(
        self, api: StudioHub, me: str, project: dict[str, Any] | None, today: date, *, my_id: str = ""
    ) -> None:
        self._api = api
        self._me = me
        self._my_id = my_id
        self._project = project
        self._today = today
        self._read: dict[tuple[str, str | None], list[dict[str, Any]]] = {}
        self.found: dict[int, Found] = {}

    async def run(self, step: int, ask: LookUp) -> Found:
        fields = fields_of(ask.kind)
        for word in [*(one.field for one in ask.where), ask.group_by, ask.add_up, ask.order_by, *ask.show]:
            if word is not None and word not in fields:
                raise Wrong(f"{ask.kind} have no field {word}. They have: {', '.join(fields)}.")
        if ask.add_up == "logged_hours" and any(fields[one.field].type == "date" for one in ask.where):
            # The first run's one wrong figure: last week's hours, added up over the tasks due last week.
            raise Wrong(
                "due is when a task must be ready, not when hours were logged, and logged_hours is of all time. "
                "For the hours of a period use add_up_history."
            )
        project = await self._project_for(ask)
        rows, notes = await self._rows(ask.kind, project), []
        tests = []
        for one in ask.where:
            test, note = self._test(ask.kind, one, rows)
            tests.append(test)
            notes += [note] if note else []
        fit = [row for row in rows if all(test(row) for test in tests)]
        order = ask.order_by or "code"
        if order in fields:
            fit.sort(key=lambda row: (row[order] in (None, ""), _comparable(row[order])), reverse=ask.descending)
            if ask.descending:  # nothing written stays at the end
                fit.sort(key=lambda row: row[order] in (None, ""))
        first = "name" if ask.kind == "people" else "code"
        asked = [one.field for one in ask.where if one.op != "empty"]
        columns = list(dict.fromkeys([first, *(ask.show[:MOST_SHOWN] or ["status"] * ("status" in fields)), *asked]))
        found = Found(ask.kind, columns, fit, group_by=ask.group_by, total=len(fit), adds=ask.add_up)
        found.place = project["code"] if project else ""
        found.said = in_words(ask, found.place)
        self._count(found, ask)
        self._write(found, ask, notes, project)
        self.found[step] = found
        return found

    # -- reading ---------------------------------------------------------------------------------------------------
    async def _project_for(self, ask: LookUp) -> dict[str, Any] | None:
        if ask.kind in {"projects", "people"}:
            return None
        if ask.project is None or plain(ask.project) in {"this", "this project"}:
            if self._project is None:
                raise Wrong("No project is chosen. Ask the person which project.")
            return self._project
        every = await self._rows("projects", None)
        named = [row for row in every if plain(ask.project) in {plain(row["code"]), plain(row["name"])}]
        if not named:
            raise Wrong(f"No project {ask.project}. There are: {', '.join(row['code'] for row in every[:SEEN])}.")
        return {"id": named[0]["_id"], "code": named[0]["code"]}

    async def _rows(self, kind: str, project: dict[str, Any] | None) -> list[dict[str, Any]]:
        key = (kind, project["id"] if project else None)
        if key not in self._read:
            params = {"project_id": project["id"]} if project else {"has_user": "true"} if kind == "people" else {}

            async def page(number: int) -> dict[str, Any]:
                return await self._api.get(f"{kind}/", **params, page=number, page_size=PAGE)

            try:
                first = await page(1)
                pages = -(-int(first["count"]) // PAGE)
                if pages > MOST_PAGES:
                    raise Wrong(f"There are too many {kind} to read. Ask the person to narrow it down.")
                rest = await asyncio.gather(*(page(number) for number in range(2, pages + 1)))
            except Hidden:
                raise NotOpen(f"The {kind} are not open to this person.") from None
            # A record added meanwhile moves the others on, so one can come twice.
            raw = list({str(row["id"]): row for got in [first, *rest] for row in got["results"]}.values())
            rows = [self._row(kind, one) for one in raw]
            for word, (by, other, their) in THROUGH.get(kind, {}).items():
                theirs = {row["_id"]: row[their] for row in await self._rows(other, project)}
                for row, one in zip(rows, raw, strict=True):
                    row[word] = theirs.get(str(one.get(by)), "")
            self._read[key] = rows
        return self._read[key]

    @staticmethod
    def _row(kind: str, raw: dict[str, Any]) -> dict[str, Any]:
        # ``_raw``: what a change needs of it, as StudioHub wrote it. Like every word with a "_", never shown to the model.
        row: dict[str, Any] = {"_id": str(raw["id"]), "_raw": {key: raw.get(key) for key in _FOR_A_CHANGE}}
        row["_whose"] = {word: str(raw.get(api) or "") for word, api in WHOSE.get(kind, {}).items()}
        for one in fields_of(kind).values():
            value = raw.get(one.api) if one.api else None
            if value in (None, ""):
                row[one.word] = None if one.type != "text" else ""
            elif one.type == "date":
                row[one.word] = str(value)[:10]
            elif one.type == "number":
                number = Decimal(str(value))
                row[one.word] = int(number) if number == number.to_integral_value() else float(number)
            else:
                row[one.word] = " ".join(str(value).split())[:LONGEST]
        return row

    # -- conditions ------------------------------------------------------------------------------------------------
    def _test(self, kind: str, must: Must, rows: list[dict[str, Any]]) -> tuple[Callable[[dict], bool], str]:
        word, type_ = must.field, fields_of(kind)[must.field].type
        if must.op in {"empty", "not_empty"}:
            wanted = must.op == "empty"
            return lambda row: (row[word] in (None, "")) is wanted, ""
        if not must.values:
            raise Wrong(f"{word} {must.op} needs a value.")
        if must.op in {"in_step", "not_in_step"}:
            theirs = self._of_step(must.values[0])
            wanted = must.op == "in_step"
            return lambda row: (plain(str(row[word] or "")) in theirs) is wanted, ""
        if must.op in {"before", "after"}:
            if type_ == "text":
                raise Wrong(f"{word} is text: before and after are for dates and numbers.")
            limit = self._limit(must.values[0], type_, word)
            if must.op == "before":
                return lambda row: row[word] is not None and _comparable(row[word]) < limit, ""
            return lambda row: row[word] is not None and _comparable(row[word]) > limit, ""
        if must.op == "contains":
            parts = [plain(value) for value in must.values]
            return lambda row: any(part in plain(str(row[word] or "")) for part in parts), ""
        accepted: set[Any] = set()
        notes = []
        mine = False
        present = list(dict.fromkeys(row[word] for row in rows if row[word] not in (None, "")))
        for value in must.values:
            if self._my_id and word in WHOSE.get(kind, {}) and plain(value) in ME:
                mine = True
                continue
            same = self._same(value, present, type_, word)
            accepted |= same
            if not same:
                some = ", ".join(str(one) for one in sorted(present, key=_comparable)[:SEEN])
                notes.append(f"Nothing here has {word} {value[:LONGEST]}. There is: {some or 'nothing'}.")
        wanted = must.op == "is"
        return (
            lambda row: (row[word] in accepted or (mine and row["_whose"][word] == self._my_id)) is wanted,
            " ".join(notes),
        )

    def _same(self, value: str, present: list[Any], type_: str, word: str) -> set[Any]:
        """The values in StudioHub a written one means: the whole of it, the end of a code, or a person's first name."""
        if type_ != "text":
            limit = self._limit(value, type_, word)
            return {one for one in present if _comparable(one) == limit}
        if plain(value) in ME:
            value = self._me
        wanted = plain(value)
        if exact := {one for one in present if plain(one) == wanted}:
            return exact
        if word in {"code", "on", "task", "sequence", "episode"}:
            return {one for one in present if one.casefold().endswith("_" + value.strip().casefold())}
        if word in {"assignee", "reviewer", "artist", "name", "lead", "supervisor", "coordinator"}:
            named = {one for one in present if set(wanted.split()) <= set(plain(one).split())}
            if len(named) > 1 and word != "name":
                raise Wrong(f"More than one person is called {value}: {', '.join(sorted(named))}. Ask which one.")
            return named
        return set()

    def _limit(self, value: str, type_: str, word: str) -> Any:
        try:
            if type_ == "number":
                return float(Decimal(value.strip()))
            return self._today.isoformat() if plain(value) == "today" else date.fromisoformat(value.strip()).isoformat()
        except (ValueError, InvalidOperation):
            raise Wrong(f"{word} needs a {'number' if type_ == 'number' else 'date like 2030-01-31'}.") from None

    def _of_step(self, value: str) -> set[str]:
        named = re.fullmatch(r"(\d+)\.(\w+)", value.strip())
        found = self.found.get(int(named[1])) if named else None
        if not named or found is None:
            raise Wrong('in_step needs an earlier look-up and its field, such as "1.on".')
        if found.kind not in ALLOWED:
            raise Wrong(f"Step {named[1]} holds figures, not records. Use a look-up's step.")
        if named[2] not in fields_of(found.kind):
            raise Wrong(f"Step {named[1]} has no field {named[2]}. It has: {', '.join(fields_of(found.kind))}.")
        return {plain(str(row[named[2]])) for row in found.rows if row[named[2]] not in (None, "")}

    # -- what comes out --------------------------------------------------------------------------------------------
    @staticmethod
    def _count(found: Found, ask: LookUp) -> None:
        if ask.add_up and fields_of(ask.kind)[ask.add_up].type != "number":
            raise Wrong(f"{ask.add_up} is not a number, so it can't be added up.")

        def worth(row: dict[str, Any]) -> Any:
            return Decimal(str(row[ask.add_up] or 0)) if ask.add_up else 1

        total = sum((worth(row) for row in found.rows), start=Decimal(0))
        found.total = _tidy(total)
        if ask.group_by:
            groups: Counter[str] = Counter()
            for row in found.rows:
                groups[str(row[ask.group_by] or "none")] += worth(row)
            found.groups = [(name, _tidy(value)) for name, value in sorted(groups.items(), key=lambda g: (-g[1], g[0]))]

    @staticmethod
    def _write(found: Found, ask: LookUp, notes: list[str], project: dict[str, Any] | None) -> None:
        place = f" in {project['code']}" if project else ""
        what = f"{ask.add_up} added up over {len(found.rows)} {ask.kind}" if ask.add_up else ask.kind
        lines = [f"{found.total} {what}{place}"]
        if found.groups:
            lines[0] += f", by {ask.group_by}:"
            # Few enough to name: "which of them are approved?" can be answered from the counts.
            few = not ask.add_up and len(found.rows) <= SEEN
            code = found.columns[0]
            for name, value in found.groups[:SEEN]:
                of = [str(row[code]) for row in found.rows if str(row[ask.group_by] or "none") == name] if few else []
                lines.append(f"{name}: {value}" + (f" ({', '.join(of)})" if of else ""))
            if (more := len(found.groups) - SEEN) > 0:
                lines.append(f"({more} more groups not shown)")
        elif found.rows:
            lines[0] += ":"
            lines.append(" | ".join(found.columns))
            lines += [" | ".join(str(row[c] if row[c] is not None else "") for c in found.columns) for row in found.rows[:SEEN]]  # fmt: skip
            if (more := len(found.rows) - SEEN) > 0:
                lines.append(f"({more} more rows not shown to you)")
            states = Counter(str(row["status"] or "none") for row in found.rows if "status" in row)
            if len(found.rows) > 1 and states:
                # So that "three of them are approved" can be said: the model may not count by itself.
                lines.append("By status: " + ", ".join(f"{name} {count}" for name, count in states.most_common()))
        found.facts = "\n".join([*lines, *notes])


OPS = {"is": "is", "is_not": "is not", "contains": "contains", "before": "before", "after": "after"}


def in_words(ask: LookUp, place: str) -> str:
    """What was looked up, for the person: they can see which conditions stood behind the answer, and which did not."""

    def condition(one: Must) -> str:
        word = heading(one.field).lower()
        if one.op in {"empty", "not_empty"}:
            return f"{word} is {'empty' if one.op == 'empty' else 'filled in'}"
        if one.op in {"in_step", "not_in_step"}:
            step, _, theirs = one.values[0].partition(".")
            return f"{word} is {'' if one.op == 'in_step' else 'not '}among the {SEVERAL.get(theirs) or heading(theirs).lower() + 's'} of step {step}"
        return f"{word} {OPS[one.op]} {' or '.join(in_days(value[:LONGEST]) for value in one.values)}"

    text = ask.kind.capitalize() + (f" in {place}" if place else "")
    if ask.where:
        text += " where " + " and ".join(condition(one) for one in ask.where)
    if ask.add_up:
        text += f", {heading(ask.add_up).lower()} added up"
    return text + (f", by {heading(ask.group_by).lower()}" if ask.group_by else "")


SEVERAL = {"on": "shots and assets", "status": "statuses", "priority": "priorities", "category": "categories"}


def in_days(value: str) -> str:
    """``2026-12-07`` as 7 Dec 2026; anything else as it is."""
    try:
        return day(date.fromisoformat(value))
    except ValueError:
        return value


HEADINGS = {"on": "For", "on_kind": "Kind", "due": "Due", "frame_in": "First frame", "frame_out": "Last frame"}


def heading(word: str) -> str:
    return HEADINGS.get(word) or word.replace("_", " ").capitalize()


def _comparable(value: Any) -> Any:
    return float(value) if isinstance(value, int | float | Decimal) else str(value or "").casefold()


def _tidy(value: Any) -> int | float:
    return int(value) if value == int(value) else round(float(value), 2)
