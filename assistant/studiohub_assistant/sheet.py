"""
A file of records in the chat: what it would create and change, as one card, or what to correct in it.

The browser reads the file (CSV or Excel) and sends its lines. The model is not asked: nothing in the file reaches it.
The columns are the ones of Bulk add on the list pages (``frontend/src/modules/production/bulk/specs.ts``; a test
compares the two). Each row is checked here for what can be said in plain words, then by StudioHub's own dry run. One
wrong row means no card: the person corrects the file and uploads it again, so that what is made is what the file says.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, get_args

from pydantic import BaseModel, ConfigDict, Field

from studiohub_assistant.bulk import _CATEGORIES, Proposer
from studiohub_assistant.checks import plain
from studiohub_assistant.extras import DONT
from studiohub_assistant.many import full_code
from studiohub_assistant.reads import Answer, Card, Plan, Row, Table, Unanswered, many
from studiohub_assistant.tools import Priority, ShotStatus, TaskStatus

# As many as StudioHub takes in one request (BULK_MAX_ITEMS), so that a file is made whole or not at all.
MOST_ROWS = 500
EXISTS = "This code exists already. To change it, write “update” with the file."
TO_ADD = "To add it, write “create” with the file."
_LONGEST_SHOWN = 160


class Line(BaseModel):
    model_config = ConfigDict(extra="forbid")

    row: int = Field(ge=1)  # as the spreadsheet numbers it
    cells: list[str]


class File(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Annotated[str, Field(min_length=1, max_length=255)]
    rows: list[Line]


@dataclass(frozen=True, slots=True)
class Column:
    header: str
    label: str
    # What StudioHub calls the field, when it isn't the header.
    key: str = ""
    kind: str = "text"  # text, number, date, or a parent: episode, sequence, entity, task_type, asset_type
    choices: tuple[str, ...] = ()
    # Set when the record is made, and never by a bulk change.
    once: bool = False

    @property
    def field(self) -> str:
        return self.key or self.header


_NAME, _ABOUT = Column("name", "Name"), Column("description", "Description")
_EPISODE = Column("episode", "Episode", "episode_id", "episode")
_FRAMES = (Column("frame_in", "First frame", kind="number"), Column("frame_out", "Last frame", kind="number"))


def _status(values: Any) -> Column:
    return Column("status", "Status", choices=get_args(values))


COLUMNS: dict[str, tuple[Column, ...]] = {
    "episode": (
        _NAME, _ABOUT, Column("season_number", "Season", kind="number"),
        Column("episode_number", "Episode number", kind="number"), _status(TaskStatus),
        Column("air_date", "Air date", kind="date"), Column("delivery_date", "Delivery date", kind="date"),
    ),
    "sequence": (_NAME, _ABOUT, _EPISODE, *_FRAMES, _status(TaskStatus)),
    "shot": (
        _NAME, _ABOUT, Column("sequence", "Sequence", "sequence_id", "sequence"), _EPISODE, *_FRAMES,
        Column("handle_frames", "Handles", kind="number"), _status(ShotStatus),
    ),
    "asset": (
        _NAME, _ABOUT, Column("asset_type", "Asset type", "asset_type_id", "asset_type"),
        Column("category", "Category", choices=_CATEGORIES), _status(TaskStatus),
    ),
    "task": (
        Column("title", "Title"), _ABOUT,
        Column("entity_type", "About", choices=("Shot", "Asset", "Sequence", "General"), once=True),
        Column("entity", "On", "entity_id", "entity", once=True),
        Column("task_type", "Task type", "task_type_id", "task_type"), _status(TaskStatus),
        Column("priority", "Priority", choices=get_args(Priority)), Column("due_date", "Due", kind="date"),
        Column("estimated_hours", "Estimated hours", kind="number"),
    ),
}  # fmt: skip

_I = re.IGNORECASE
_CREATE = re.compile(r"\b(?:creat\w*|mak(?:e|ing)|add\w*|new|build|generate)\b", _I)
_UPDATE = re.compile(r"\b(?:updat\w*|chang\w*|modif\w*|edit\w*|correct\w*|fix\w*|set)\b", _I)
_TAKE_AWAY = re.compile(r"\b(?:delet\w*|remov\w*|archiv\w*|restor\w*|undo|eras\w*)\b", _I)
# What a request to take a file in is made of. Any other word asks for something the file does not say.
_SAID = re.compile(
    r"""(?:a|an|all|also|and|any|as|at|attach\w*|below|both|bulk|by|can|check\w*|csv|data|details?|do|entries|every\w*|excel|exist\w*|file\w*
    |for|from|get|given|go|have|here|hello|hey|hi|i|i'?m|if|im|import\w*|in|info\w*|inside|into|is|it|its|items?|kindly|know|like|list\w*|load\w*|me|missing
    |my|need\w*|now|of|ok|okay|on|one|ones|or|our|per|please|pls|process|project|put|read\w*|records?|rows?|same|says?|sheets?
    |spreadsheet|studiohub|sync\w*|take|thanks?|that|the|their|them|then|there|these|they|this|those|to|up|upload\w*|use|using|values?|want
    |we|what|which|whole|will|with|would|xlsx|you|your|see|should|were|are|was|entities|entity|mass|massive|multiple|several|many|contents?)""",
    _I | re.VERBOSE,
)
_KINDS = re.compile(r"\b(episode|sequence|shot|asset|task)s?\b", _I)
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


@dataclass(slots=True)
class _Read:
    """A row of the file as StudioHub takes it: the fields that are filled in."""

    row: int
    code: str
    sent: Row
    # As the card shows it, by label.
    shown: dict[str, str]
    place: Row | None = None  # a shot's sequence
    record: Row | None = None  # the one that has this code already


@dataclass(slots=True)
class _Problems:
    found: list[tuple[int, str, str, str]] = field(default_factory=list)

    def add(self, row: int, code: str, column: str, why: str) -> None:
        self.found.append((row, code, column, why))

    @property
    def rows(self) -> set[int]:
        return {row for row, *_ in self.found}


class FromFile(Proposer):
    """The reader that takes a file."""

    # What was asked, for the conversation the model is given later: never anything of the file.
    action: Row

    async def file(self, given: File) -> Answer:
        self.action = {"action": "ask_person", "question": "What does the file hold?"}
        try:
            answer = await self._file(given)
        except Unanswered as reason:
            answer = Answer(str(reason), answered=False)
        answer.file = given.name
        return answer

    async def _file(self, given: File) -> Answer:
        words = self._said[-1]
        if DONT.search(words):
            raise Unanswered("You wrote not to, so I did nothing with the file. Tell me only what to do.")
        if _TAKE_AWAY.search(words):
            raise Unanswered("From a file I can add records and change them, but not archive, restore or delete them.")
        project = self._need_project()
        if not given.rows:
            raise Unanswered("The file is empty.")
        kind = self._kind(given, words)
        self.action = {"action": "create_records", "kind": kind, "names": None}
        creating, updating = bool(_CREATE.search(words)), bool(_UPDATE.search(words))
        if creating == updating:
            creating = updating = True
        if kind == "episode" and project.get("workflow_type") != "episodic":
            raise Unanswered(f"{project['code']} has no episodes: only an episodic project has them.")

        head, *lines = given.rows
        columns = [one for one in COLUMNS[kind] if one is not _EPISODE or project.get("workflow_type") == "episodic"]
        problems = _Problems()
        at = _columns_of(head, columns, problems)
        if problems.found:
            return self._to_correct(problems, given.name, "columns", 0)
        if not lines:
            raise Unanswered("The file has a header row and no rows below it.")
        if len(lines) > MOST_ROWS:
            raise Unanswered(
                f"The file has {len(lines):,} rows, and I can take {MOST_ROWS} at a time. Split it into several files."
            )
        rows, parents = await self._rows(kind, at, lines, problems)
        fresh = [one for one in rows if one.record is None]
        there = [one for one in rows if one.record is not None]
        if there and creating and not updating:
            for one in there:
                problems.add(one.row, one.code, "code", EXISTS)
        if fresh and updating and not creating:
            for one in fresh:
                problems.add(one.row, one.code, "code", f"{project['code']} has no such {kind}. {TO_ADD}")
        if fresh and creating:
            self._may(f"{kind}.create", f"add {kind}s")
        if there and updating:
            self._may(f"{kind}.update", f"change {kind}s")

        if kind == "shot":
            for one in fresh:
                if one.place is None and one.row not in problems.rows:
                    problems.add(one.row, one.code, "sequence", "A new shot needs a sequence.")
        changed = [(one, new) for one in there if (new := _changes(one))]
        for one, new in changed:
            for column in columns:
                if column.once and column.field in new:
                    problems.add(one.row, one.code, column.header, "What a task is about can't be changed from a file.")

        # StudioHub checks the rows that read well, so that one upload shows what is wrong with every row.
        fresh = [one for one in fresh if one.row not in problems.rows]
        changed = [(one, new) for one, new in changed if one.row not in problems.rows]
        project_id = project["id"]
        create = {"project_id": project_id, "items": [{"code": one.code, "data": one.sent} for one in fresh]}
        update = {"project_id": project_id, "items": [{"id": one.record["id"], **new} for one, new in changed]}
        headers = {one.field: one.header for one in columns}
        for path, body, asked in (
            (f"{kind}s/bulk-create/", create, fresh),
            (f"{kind}s/bulk-update/", update, [one for one, _ in changed]),
        ):
            if asked:
                for n, name, why in await self._refusals(path, body):
                    problems.add(asked[n].row, asked[n].code, headers.get(name, name if name != "id" else ""), why)
        if problems.found:
            return self._to_correct(problems, given.name, "rows", len(lines))

        unused = self._unused(words, given.name, [one for one in at if one])
        same = len(there) - len(changed)
        if not fresh and not changed:
            return Answer(f"StudioHub already says all of that, so there is nothing to change.{unused}")
        return self._card(kind, given.name, rows, fresh, changed, create, update, same, unused, parents)

    # -- what the file holds --------------------------------------------------------------------------------------

    def _kind(self, given: File, words: str) -> str:
        """By the words, else the file's name; and among several, the ones that have all the file's columns."""
        headers = {_header(cell) for cell in given.rows[0].cells if cell.strip()}

        def fits(kind: str) -> bool:
            return headers <= {"code", *(name for one in COLUMNS[kind] for name in (one.header, one.field))}

        for text in (words, plain(given.name), " ".join(COLUMNS)):
            named = list(dict.fromkeys(one.lower() for one in _KINDS.findall(text)))
            if len(named) > 1:
                named = [kind for kind in named if fits(kind)]
            if len(named) == 1:
                return named[0]
        raise Unanswered(
            "What does the file hold: episodes, sequences, shots, assets or tasks? Write it, and send the file again."
        )

    async def _rows(
        self, kind: str, at: list[Column | None], lines: Sequence[Line], problems: _Problems
    ) -> tuple[list[_Read], dict[str, dict[str, str]]]:
        project = self._need_project()
        pairs = (pair for line in lines for pair in zip(at, line.cells, strict=False))
        filled = {column.kind for column, cell in pairs if column and cell.strip()}
        known = {name: await self._parents(name) for name in _PARENTS if name in filled}
        existing = {row["code"].upper(): row for row in await self._every(f"{kind}s/", project_id=project["id"])}
        by_sequence = [row for row in existing.values() if row.get("sequence_code")]
        numbered = sum(row["code"].startswith(f"{row['sequence_code']}_") for row in by_sequence) * 2 > len(by_sequence)
        rows: list[_Read] = []
        seen: dict[str, int] = {}
        for line in lines:
            cells = {column: cell.strip() for column, cell in zip(at, line.cells, strict=False) if column}
            typed = cells.pop(_CODE, "")
            one = _Read(line.row, typed, {}, {})
            for column, cell in cells.items():
                if cell:
                    try:
                        self._take(one, column, cell, cells, known)
                    except ValueError as why:
                        problems.add(line.row, typed, column.header, str(why))
            if not typed:
                problems.add(line.row, "", "code", "The code is missing.")
                continue
            # A record from before codes had the project's in front (CR-49) is found by the code it has.
            one.code = (
                typed.upper()
                if typed.upper() in existing
                else full_code(typed, project["code"], (one.place or {}).get("code"), by_sequence=numbered)
            )
            if one.code in seen:
                problems.add(line.row, one.code, "code", f"This code stands in row {seen[one.code]} too.")
                continue
            seen[one.code] = line.row
            one.record = existing.get(one.code)
            rows.append(one)
        names = {name: {str(row["id"]): row["code"] for _, row in found} for name, found in known.items()}
        return rows, names

    async def _parents(self, kind: str) -> list[tuple[str, Row]]:
        """What a column can name, as (kind, record)."""
        if kind in {"task_type", "asset_type"}:
            rows = (await self._api.get(f"platform/master-data/{kind.replace('_', '-')}s"))["results"]
            return [(kind, row) for row in rows if row["status"] == "active"]
        project = self._need_project()["id"]
        kinds = ("shot", "asset", "sequence") if kind == "entity" else (kind,)
        return [(one, row) for one in kinds for row in await self._every(f"{one}s/", project_id=project)]

    def _take(
        self, one: _Read, column: Column, cell: str, cells: dict, known: dict[str, list[tuple[str, Row]]]
    ) -> None:
        """One cell into the row, or a ``ValueError`` that says what is wrong with it."""
        value: Any = cell.replace("\r\n", "\n")
        shown = value
        if column.kind in known:
            kind, row = self._named(column, cell, cells, known[column.kind])
            value, shown = str(row["id"]), row["code"]
            if column.kind == "sequence":
                one.place = row
            if column.kind == "entity":
                one.sent["entity_type"] = kind.capitalize()
        elif column.kind == "number":
            if not _NUMBER.fullmatch(cell):
                raise ValueError(f"“{_short(cell)}” is not a number.")
            number = Decimal(cell)
            value = int(number) if number == number.to_integral_value() else float(number)
            shown = str(value)
        elif column.kind == "date":
            try:
                shown = value = date.fromisoformat(cell).isoformat() if len(cell) == 10 else ""
            except ValueError:
                value = ""
            if not value:
                raise ValueError(f"“{_short(cell)}” is not a date I can read for certain. Write it as 2027-01-31.")
        elif column.choices:
            found = [choice for choice in column.choices if plain(choice) == plain(cell)]
            if not found:
                raise ValueError(f"“{_short(cell)}” is not one of: {', '.join(column.choices)}.")
            shown = value = found[0]
        one.sent[column.field] = value
        one.shown[column.label] = shown

    def _named(self, column: Column, cell: str, cells: dict, rows: list[tuple[str, Row]]) -> tuple[str, Row]:
        wanted = cell.upper()
        if column.kind in {"task_type", "asset_type"}:
            found = [one for one in rows if wanted in {one[1]["code"].upper(), str(one[1].get("name")).upper()}]
            missing = f"StudioHub has no {column.label.lower()} “{_short(cell)}”."
        else:
            about = next((text for other, text in cells.items() if other.header == "entity_type" and text), "")
            project = self._need_project()["code"]
            codes = {wanted, f"{project.upper()}_{wanted}"}
            found = [one for one in rows if one[1]["code"].upper() in codes]
            if about and column.kind == "entity":
                found = [one for one in found if plain(one[0]) == plain(about)]
            what = plain(about) or "shot, asset or sequence" if column.kind == "entity" else column.kind
            missing = f"{project} has no {what} “{_short(cell)}”."
        if not found:
            raise ValueError(missing)
        # Its whole code before one that only ends so.
        return next((one for one in found if one[1]["code"].upper() == wanted), found[0])

    # -- what is said back ----------------------------------------------------------------------------------------

    def _to_correct(self, problems: _Problems, name: str, what: str, total: int) -> Answer:
        found = sorted(dict.fromkeys(problems.found), key=lambda one: one[0])
        if what == "columns":
            text = f"I can't use the columns of {name} as they are, so I prepared nothing."
        else:
            wrong = len(problems.rows)
            which = "The only row" if total == 1 else f"{wrong} of the {total} rows"
            text = f"{which} in {name} {'needs' if wrong == 1 else 'need'} correcting, so I prepared nothing."
        table = Table(
            [
                ("row", "Row", "frame"),
                ("code", "Code", "text"),
                ("column", "Column", "text"),
                ("why", "What is wrong", "text"),
            ],
            [{"row": row, "code": code or None, "column": name or None, "why": why} for row, code, name, why in found],
            len(found),
        )
        return Answer(f"{text} Correct the file as listed here, then upload it again.", table=table, answered=False)

    def _unused(self, words: str, name: str, columns: Sequence[Column]) -> str:
        """What the person wrote and the file doesn't say, such as "in SQ010": said, never left out in silence."""
        # "Update the frames and the statuses": the first letters tell a column's name in any form.
        named = {part[:5] for one in columns for part in plain(f"{one.header} {one.label}").split()}
        text = re.sub(re.escape(name), " ", words, flags=_I)
        text = self._without_project(text)
        left = [
            word
            for word in re.findall(r"[\w'’&/-]+", text)
            if not (_SAID.fullmatch(word.replace("’", "'")) or _CREATE.fullmatch(word) or _UPDATE.fullmatch(word))
            and not (_KINDS.fullmatch(word) or any(word.lower().startswith(part) for part in named))
        ]
        if not left:
            return ""
        return f" I went only by what the file says, so “{' '.join(left)}” in your message changes nothing."

    def _card(
        self, kind: str, name: str, rows: list[_Read], fresh: list[_Read], changed: list[tuple[_Read, Row]],
        create: Row, update: Row, same: int, unused: str, parents: dict[str, dict[str, str]],
    ) -> Answer:  # fmt: skip
        plans: list[Plan] = []
        if fresh:
            codes = [one.code for one in fresh]
            plans.append(Plan(
                "POST", f"{kind}s/bulk-create/", {**create, "dry_run": False, "atomic": True},
                f"{kind}s/check-existence/", {}, many(len(fresh), kind), {}, f"Created {many(len(fresh), kind)}.",
                made=codes,
            ))  # fmt: skip
        if changed:
            plans.append(Plan(
                "POST", f"{kind}s/bulk-update/", {**update, "dry_run": False, "atomic": True}, f"{kind}s/", {},
                many(len(changed), kind), {}, f"Changed {many(len(changed), kind)}.",
                rows=[{
                    "id": one.record["id"], "code": one.code,
                    "check": {key: one.record.get(key) for key in new}, "after": _as_answered(new),
                } for one, new in changed],
            ))  # fmt: skip
        self.plan = plans[0]
        if len(plans) > 1:
            self.plan.then = asdict(plans[1])
        if not fresh and kind in {"shot", "task"}:
            self.action = {"action": "change_many", "kind": kind}

        new_of = {one.row: new for one, new in changed}
        shown_rows = []
        for one in rows:
            if one.record is None:
                shown_rows.append((one.code, None, _listed(one.shown) or "New"))
            elif new := new_of.get(one.row):
                labels = {column.label: column for column in COLUMNS[kind] if column.field in new}
                now = {label: _now(one.record, column, parents) for label, column in labels.items()}
                shown_rows.append((one.code, _listed(now), _listed({label: one.shown[label] for label in labels})))
        did = []
        if fresh:
            did.append(f"create {many(len(fresh), kind)}")
        if changed:
            did.append(f"change {len(changed) if fresh else many(len(changed), kind)}")
        what = " and ".join(did)
        text = f"Shall I {what} from {name}?"
        if same:
            text += f" {same} more {'is' if same == 1 else 'are'} already as the file says."
        title = f"{what[0].upper()}{what[1:]} from {name}"
        return Answer(text + unused, card=Card(self.action["action"], title, shown_rows, f"/{kind}s"))


_CODE = Column("code", "Code")
_PARENTS = ("episode", "sequence", "entity", "task_type", "asset_type")


def _header(cell: str) -> str:
    """As Bulk add compares them: "Frame in" is frame_in."""
    return re.sub(r"[\s-]+", "_", cell.strip().lower())


def _columns_of(head: Line, columns: Sequence[Column], problems: _Problems) -> list[Column | None]:
    known = {name: one for one in (_CODE, *columns) for name in (one.header, one.field)}
    at = [known.get(_header(cell)) for cell in head.cells]
    for cell, column in zip(head.cells, at, strict=True):
        if cell.strip() and column is None:
            names = ", ".join(one.header for one in (_CODE, *columns))
            problems.add(head.row, "", _short(cell.strip()), f"There is no such column. The columns are: {names}.")
    for column in dict.fromkeys(one for one in at if one):
        if at.count(column) > 1:
            problems.add(head.row, "", column.header, "This column stands in the file more than once.")
    if _CODE not in at:
        problems.add(head.row, "", "code", "This column is missing. Without it I can't tell the records apart.")
    return at


def _as_answered(sent: Row) -> Row:
    """As StudioHub answers it: hours come with two decimals."""
    return {key: f"{Decimal(str(value)):.2f}" if key == "estimated_hours" else value for key, value in sent.items()}


def _changes(one: _Read) -> Row:
    """The fields of a row that the record doesn't have yet."""
    record = one.record or {}

    def same(key: str, value: Any) -> bool:
        now = record.get(key)
        if isinstance(value, int | float):
            return now not in (None, "") and Decimal(str(now)) == Decimal(str(value))
        return str(now or "").replace("\r\n", "\n").strip() == value

    return {key: value for key, value in one.sent.items() if not same(key, value)}


def _now(record: Row, column: Column, parents: dict[str, dict[str, str]]) -> str:
    value = record.get(column.field)
    if value in (None, ""):
        return "none"
    return parents[column.kind].get(str(value), "another") if column.kind in parents else str(value)


def _listed(shown: dict[str, str]) -> str:
    return " · ".join(f"{label}: {_short(str(value), _LONGEST_SHOWN)}" for label, value in shown.items())


def _short(text: str, longest: int = 60) -> str:
    return text if len(text) <= longest else text[: longest - 1] + "…"
