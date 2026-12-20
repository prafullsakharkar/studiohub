"""
A change of several steps, as one card: "make sequence SQ060 in EP102 with the same shots as SQ050".

The model looks records up (``loop``) and proposes what to do with them. It names look-ups, not records: which ones
change is what code found, and the card lists every one. What holds whatever the model writes:

- it can propose only when the person asked for a change, which is decided from the person's words alone;
- a new status, person, priority or day has to stand in those words, and a code or place it chose itself is marked;
- a code the person wrote and no step uses is sent back once, and words that found no use are said on the card;
- StudioHub's dry run checks each step that does not stand on a new record, and Confirm carries them out in order,
  stopping at the first that fails (``changes``).

``Wrong`` is told to the model, which may correct itself once. ``Unanswered`` is for the person and ends it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

from studiohub_assistant.bulk import _CATEGORIES, Proposer, _all_refused, _category, _listed, _Phrases, _type_called
from studiohub_assistant.checks import STATUS_WORDS, _person_written, mentions, plain
from studiohub_assistant.days import days_ahead
from studiohub_assistant.extras import DONT, LEAVING_OUT, UNASSIGNED, UNFINISHED
from studiohub_assistant.lookups import LONGEST, Found, Wrong
from studiohub_assistant.many import (
    _MAKING,
    _NOUNS,
    _STEP,
    _STEP_WORDS,
    FILLER,
    MOST,
    Unclear,
    _take_codes,
    full_code,
    split_code,
    words_left,
)
from studiohub_assistant.reads import Answer, Card, Plan, Row, Unanswered, many
from studiohub_assistant.studiohub import Refused
from studiohub_assistant.tools import Priority, ShotStatus, TaskStatus

MOST_CHANGES = 5
MOST_RECORDS = 100  # in all its steps: a card a person can still read
MADE = Literal["episode", "sequence", "shot", "asset", "task"]
Word = Annotated[str, Field(max_length=200)]


class Set(BaseModel):
    """One and the same change to every row of a look-up."""

    model_config = ConfigDict(extra="forbid")
    do: Literal["set"]
    rows: int
    status: ShotStatus | None = None
    person: Word | None = None
    priority: Priority | None = None
    due: date | None = None


class Make(BaseModel):
    """New records of one kind."""

    model_config = ConfigDict(extra="forbid")
    do: Literal["create"]
    kind: MADE
    codes: list[Word] = Field(default_factory=list, max_length=MOST)
    names: list[Word] = Field(default_factory=list, max_length=MOST)
    into: Word | None = None
    category: Word | None = None
    work: list[Word] = Field(default_factory=list, max_length=20)
    on: list[Word] = Field(default_factory=list, max_length=MOST)

    @field_validator("codes", "names", "work", "on")
    @classmethod
    def _filled(cls, words: list[str]) -> list[str]:
        return [word for word in words if word.strip()]  # the model writes [""] for none

    person: Word | None = None
    priority: Priority | None = None
    due: date | None = None


class Propose(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step: Literal["propose"]
    changes: list[Annotated[Set | Make, Field(discriminator="do")]] = Field(min_length=1, max_length=MOST_CHANGES)


def schema() -> dict[str, Any]:
    """``Propose`` as the model is held to it: every field written, ``null`` or an empty list for none."""
    text, words = {"type": ["string", "null"]}, {"type": "array", "items": {"type": "string"}}

    def one(**properties: Any) -> dict[str, Any]:
        return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}

    given = {"person": text, "priority": {"type": ["string", "null"], "enum": [*get_args(Priority), None]}, "due": text}
    status = {"type": ["string", "null"], "enum": [*get_args(ShotStatus), None]}
    changes = [
        one(do={"const": "set"}, rows={"type": "integer"}, status=status, **given),
        one(
            do={"const": "create"}, kind={"enum": list(get_args(MADE))}, codes=words, names=words, into=text,
            category={"type": ["string", "null"], "enum": [*_CATEGORIES, None]}, work=words, on=words, **given,
        ),
    ]  # fmt: skip
    listed = {"type": "array", "items": {"anyOf": changes}, "minItems": 1, "maxItems": MOST_CHANGES}
    return one(step={"const": "propose"}, changes=listed)


IN_WORDS = """- propose: the changes they ask for, in the order they have to happen. They see every record and confirm; \
nothing is changed before that. Each change is one of:
  - set: one new status, person, priority or due date for every row of a look-up. `rows` is the number of that step. \
Only tasks have a person, a priority and a due date.
  - create: new records of one kind. `codes` are codes or ranges as they wrote them ("SQ060", "SH010 to SH050 step \
10"), or "step 2" for the same codes as the rows of step 2. `names` are the names of assets. `into` is the code of the \
episode of a sequence, or of the sequence of a shot: one that exists, or one created in a change before it. \
`category` is for assets. For tasks leave `codes` empty: `work` is the kinds of task, and `on` the shots or assets \
they are for, as codes, "step 2" for the rows of step 2, or "change 1" for what change 1 creates."""

RULES = """- Propose only what they asked for, and all of it. Use only values they wrote: a status, a person, a \
priority, a day. If one is missing, ask. Write null or an empty list for the rest.
- New records alone need no look-up: propose them at once. A code is enough for one, and assets need only a name: \
never ask for names, seasons or other dates. Days are written like 2030-01-31.
- Look up the records to change first, so that the rows of that step are exactly those: conditions they gave, \
exceptions too ("except SH010" is code is_not SH010).
- What they call approving is status Approved, sending back is Retake, starting is In Progress, sending for review is \
Pending Review.
- If nothing fits what they describe, say so in an answer. Never say that something was changed or created."""

IS_FOR_PROPOSE = """New records, and a new status, person, priority or due date, are what propose is for: look up what \
you need, then propose. Hand over only for hours, notes, renaming or deleting."""


@dataclass(slots=True)
class _Part:
    """One step of the plan, and what the card says of it."""

    title: str  # "move these 3 shots to Approved"
    plan: Plan
    rows: list[tuple[str, Any, Any]]
    kind: str
    left_out: list[tuple[str, str]] = field(default_factory=list)
    waits: bool = False  # stands on a record that is not there yet


# Words that say nothing about which records or what changes, besides those of ``many``.
_PLAIN = (
    FILLER
    | _MAKING
    | {word for words in _NOUNS.values() for word in words.split()}
    | set(
        "episode episodes one two three four five step steps exactly already themselves itself yet any other others such "
        "than more most less where were when while until after before since because if not no none nothing except but without has "
        "having had do does did done copy copies like match matching called named name names code codes record records "
        "please people person somebody someone new old create make kind kinds type types category my me mine i list show "
        "find see look check tell count which what who how many much is there up out off down again too still ready instead".split()
    )
)
_LATE = re.compile(r"\b(?:overdue|late|behind|past)\b", re.IGNORECASE)


class Planner(Proposer):
    """
    Turns what the model proposes into a card and the plan behind it.

    ``asked``: the messages the request is in, the newest last. ``said`` (all the person wrote) is where values may
    come from; only what is in ``asked`` has to be used.
    """

    asked: Sequence[str] = ()
    _told = False

    async def offer(
        self, changes: Sequence[Set | Make], found: dict[int, Found], steps: list[dict[str, Any]]
    ) -> Answer:
        self._found = found
        self._new: dict[str, tuple[str, str]] = {}  # each new code in plain words: its kind, and the code
        self._made: dict[int, list[tuple[str, str]]] = {}  # what each change creates
        self._called: dict[str, str] = {}  # a code the model gave a new asset -> the one it gets from its name
        self._mine: list[str] = []  # what the person did not write
        self._doubts: list[str] = []
        self._is_set = False
        if DONT.search(self.asked[-1] if self.asked else self._said[-1]):
            raise Unanswered("You wrote not to, so I changed nothing. Tell me only what to do.")
        project = self._need_project()
        self._account_for(changes, steps)
        parts: list[_Part] = []
        refused: list[tuple[str, str]] = []
        for number, change in enumerate(changes, 1):
            part = await (self._set(change) if isinstance(change, Set) else self._make(number, change))
            refused += part.left_out
            if part.rows:
                parts.append(part)
        if not parts:
            raise Unanswered(_all_refused(refused))
        if (total := sum(len(part.rows) for part in parts)) > MOST_RECORDS:
            raise Unanswered(f"That is {total} records, and I can take {MOST_RECORDS} in one go. Ask for it in parts.")
        return self._card(parts, refused, project)

    def _card(self, parts: list[_Part], refused: list[tuple[str, str]], project: Row) -> Answer:
        several = len(parts) > 1
        if several:
            self.plan = Plan("", "", {}, "", {}, "", {}, "", steps=[asdict(part.plan) for part in parts])
        else:
            self.plan = parts[0].plan
        notes = list(self._doubts)
        if self._mine:
            notes.append(f"Not in your words, chosen by me: {', '.join(dict.fromkeys(self._mine))}.")
        if several:
            late = [str(n) for n, part in enumerate(parts, 1) if part.waits]
            if late:
                what = f"Step {late[0]} stands" if len(late) == 1 else f"Steps {_listed(late)} stand"
                notes.append(f"{what} on records that are not there yet, so StudioHub checks that when it runs.")
            notes.append("The steps run in this order. If StudioHub refuses one, the ones before it stay.")
        rows: list[tuple[str, Any, Any]] = []
        headings = []
        for n, part in enumerate(parts, 1):
            headings += [(len(rows), f"{n}. {_capital(part.title)}")] if several else []
            rows += part.rows
        title = f"{len(parts)} steps in {project['code']}" if several else _capital(parts[0].title)
        card = Card("plan", title, rows, f"/{parts[0].kind}s", left_out=refused, headings=headings, notes=notes)
        text = f"Shall I {', then '.join(part.title for part in parts)}?"
        if refused:
            text += f" I left out {many(len(refused), 'record')}; the card says why."
        return Answer(text, card=card)

    # -- what the person wrote ------------------------------------------------------------------------------------

    def _account_for(self, changes: Sequence[Set | Make], steps: list[dict[str, Any]]) -> None:
        """Every code the person wrote is used by a step, and an exception by a condition; other words are said."""
        text = " . ".join(self.asked)
        written = [
            *(value for one in steps for key, value in one.items() if key not in {"step", "why", "changes"}),
            *(one.model_dump(mode="json", exclude_none=True) for one in changes),
        ]
        used = f" {plain(json.dumps(written, default=str))} "
        rest, codes, spans = _take_codes(text)
        codes = [*codes, *(end for one in spans for end in (one.first, one.last))]
        project = {plain(self._need_project().get(key)) for key in ("code", "name")}
        unused = [one for one in codes if plain(one) not in project and not self._is_used(one, used)]
        ops = set(re.findall(r'"op": "(\w+)"', json.dumps(steps)))
        left = LEAVING_OUT.search(UNFINISHED.sub(" ", UNASSIGNED.sub(" ", text)))
        excepted = bool(left) and not ops & {"is_not", "not_in_step", "empty", "not_empty"}
        if (unused or excepted) and not self._told:
            self._told = True
            if unused:
                raise Wrong(
                    f"They also wrote {', '.join(unused)}, which no step uses. Use it, or ask what it is for. If it is an episode or sequence that does not exist yet, create it in a change before the others."
                )
            raise Wrong(f"They wrote “{left[0]}”, and no step leaves anything out. Look up the rows again.")  # type: ignore[index]
        theirs = [word for group in words_left(rest, _PLAIN) for word in group]
        unused += [word for word in theirs if plain(word) not in project and not self._word_used(word, used, changes)]
        if unused:
            named = ", ".join(f"“{one[:LONGEST]}”" for one in dict.fromkeys(unused))
            self._doubts.append(f"I found no use for {named}. Check that the records below are the ones you mean.")

    @staticmethod
    def _is_used(code: str, used: str) -> bool:
        if f" {plain(code)} " in used or f" {plain(code)} ".replace(" ", "") in used.split():
            return True
        # "SH010 to 050" is written out as "SH010 to SH050", and 050 among codes means SH050.
        return code.isdigit() and bool(re.search(rf"[a-z]{re.escape(code)} ", used))

    def _word_used(self, word: str, used: str, changes: Sequence[Set | Make]) -> bool:
        one = plain(word)
        if any(
            theirs == part or (min(len(theirs), len(part)) > 2 and (theirs.startswith(part) or part.startswith(theirs)))
            for part in one.split()
            for theirs in used.split()
        ):
            return True
        statuses = [status for status, words in STATUS_WORDS.items() if re.search(words, one)]
        if any(f" {plain(status)} " in used for status in statuses) or (statuses and " status " in used):
            return True
        if _LATE.fullmatch(one) or days_ahead(" . ".join(self.asked), self._day) and _IN_A_DAY.fullmatch(one):
            return " due " in used
        if UNASSIGNED.fullmatch(one):
            return " empty " in used
        return False

    def _in_words(self, change: Set | Make) -> None:
        """A new value the person did not write is not set, whoever thought of it."""
        words = self._words
        if isinstance(change, Set) and change.status and not re.search(STATUS_WORDS[change.status], words, re.I):
            raise Wrong(f"They did not write the status {change.status}. Ask which status they want.")
        if change.person and not _person_written(change.person, words):
            raise Wrong(f"They did not write the name {change.person}. Write it as they did, or ask who.")
        if change.priority and not mentions(change.priority, words):
            raise Wrong(f"They did not write the priority {change.priority}. Leave it null, or ask.")
        if change.due and change.due not in [one for _, one in days_ahead(words, self._day)]:
            raise Wrong(f"They did not name the day {change.due}. Leave it null, or ask which day.")

    # -- changing what there is -----------------------------------------------------------------------------------

    def _rows_of(self, step: int) -> Found:
        found = self._found.get(step)
        if found is None or not found.columns:
            raise Wrong(
                f"Step {step} is no look-up of records. Look the records up, then give the number of that step."
            )
        if not found.rows:
            raise Wrong(f"Step {step} found no rows, so there is nothing to do with them. Look again, or say so.")
        code = self._need_project()["code"]
        if found.place and found.place != code:
            raise Unanswered(f"I can change only the project you have open, {code}. Choose {found.place} in the toolbar first.")  # fmt: skip
        return found

    async def _set(self, change: Set) -> _Part:
        found = self._rows_of(change.rows)
        kind = found.kind.removesuffix("s")
        if kind not in get_args(MADE):
            raise Wrong(f"{found.kind} can't be changed here, only episodes, sequences, shots, assets and tasks.")
        self._may(f"{kind}.update", f"change {kind}s")
        if not (change.status or change.person or change.priority or change.due):
            raise Wrong("A set needs a new status, person, priority or due date.")
        if kind != "task" and (change.person or change.priority or change.due):
            raise Wrong(f"{found.kind} have no person, priority or due date to set: their tasks have. Look up the tasks.")  # fmt: skip
        if change.status and kind != "shot" and change.status not in get_args(TaskStatus):
            raise Wrong(f"{found.kind} have no status {change.status}.")
        self._in_words(change)
        new, sent, shown = await self._new_values(change.status, change.person, change.priority, change.due)
        rows = [row["_raw"] for row in found.rows if any(row["_raw"].get(key) != value for key, value in new.items())]
        if not rows:
            same = len(found.rows)
            whom = found.rows[0]["_raw"]["code"] if same == 1 else f"All {same} {kind}s"
            raise Unanswered(f"{whom} {'is' if same == 1 else 'are'} already set that way: {_listed(shown.values())}.")
        if len(rows) > MOST:
            raise Unanswered(f"That is {len(rows):,} {kind}s, and I can change {MOST} at a time. Narrow it down, such as by sequence, department or person.")  # fmt: skip
        path = f"{kind}s/bulk-update/"
        project = self._need_project()["id"]
        refused = await self._dry_run(path, {"project_id": project, "items": [{"id": row["id"], **sent} for row in rows]})  # fmt: skip
        left_out: list[tuple[str, str]] = []
        if refused and self._is_set:
            # The step before may be what is missing: a shot can be approved once its tasks are.
            codes = ", ".join(rows[n]["code"] for n in list(refused)[:5])
            why = next(iter(refused.values()))
            self._doubts.append(f"As things are now StudioHub would refuse {codes}: {why} The steps before may change that.")  # fmt: skip
        else:
            left_out = [(rows[n]["code"], why) for n, why in refused.items()]
            rows = [row for n, row in enumerate(rows) if n not in refused]
        self._is_set |= bool(rows)  # a step that is left out altogether lifts nothing
        which = rows[0]["code"] if len(rows) == 1 else f"these {len(rows)} {kind}s"
        them = _Phrases(which, "it" if len(rows) == 1 else "them")
        title = " and ".join(them.ask(key, shown[key]) for key in new)
        number = rows[0]["code"] if len(rows) == 1 else many(len(rows), kind)
        done = f"{_capital(number)} {'is' if len(rows) == 1 else 'are'} now {_listed(shown.values())}."
        plan = Plan(
            "POST", path, {"project_id": project, "items": [{"id": row["id"], **sent} for row in rows], "dry_run": False, "atomic": True},
            "", {}, number, new, done, title=title,
            rows=[{"path": f"{kind}s/{row['id']}/", "code": row["code"], "check": {key: row.get(key) for key in new}} for row in rows],
        )  # fmt: skip
        after = _listed(shown.values())
        return _Part(title, plan, [(row["code"], self._values_now(row, new), after) for row in rows], kind, left_out)

    # -- making what there is not --------------------------------------------------------------------------------

    async def _make(self, number: int, change: Make) -> _Part:
        kind = change.kind
        self._may(f"{kind}.create", f"add {kind}s")
        if kind != "task" and (change.work or change.on or change.person or change.priority or change.due):
            raise Wrong(f"A new {kind} has no work, on, person, priority or due date: its tasks have.")
        if kind != "asset" and change.category:
            raise Wrong(f"A new {kind} has no category. Leave it null.")
        self._in_words(change)
        where = ""
        if kind == "task":
            items = await self._tasks_on(change)
        elif kind == "asset":
            items = await self._assets_called(change)
        else:
            items, where = await self._coded(change)
        items = list({code: (code, *rest) for code, *rest in items}.values())
        if len(items) > MOST:
            raise Unanswered(f"That is {len(items)} {kind}s, and I can make {MOST} at a time.")
        left_out = [(code, why) for code, _, _, why in items if why]
        items = [one for one in items if not one[3]]
        project, path = self._need_project()["id"], f"{kind}s/bulk-create/"
        waits = any(isinstance(value, dict) for _, data, _, _ in items for value in data.values())
        if items:
            refused = await (self._taken(kind, items) if waits else self._refused(path, project, items))
            left_out += [(items[n][0], why) for n, why in refused.items()]
            items = [one for n, one in enumerate(items) if n not in refused]
        made = [code for code, _, _, _ in items]
        self._new |= {plain(code): (kind, code) for code in made}
        self._made[number] = [(kind, code) for code in made]
        what = f"the {kind} {made[0]}" if len(made) == 1 else many(len(made), kind)
        title = f"create {what}{where}"
        plan = Plan(
            "POST", path, {"project_id": project, "items": [{"code": code, "data": data} for code, data, _, _ in items], "dry_run": False, "atomic": True},
            f"{kind}s/check-existence/", {}, many(len(made), kind), {}, f"Created {what.removeprefix('the ')}{where}.", made=made, title=title,
        )  # fmt: skip
        return _Part(title, plan, [(code, None, about) for code, _, about, _ in items], kind, left_out, waits)

    async def _refused(self, path: str, project: str, items: list[tuple[str, Row, str, str]]) -> dict[int, str]:
        return await self._dry_run(path, {"project_id": project, "items": [{"code": code, "data": data} for code, data, _, _ in items]})  # fmt: skip

    async def _taken(self, kind: str, items: list[tuple[str, Row, str, str]]) -> dict[int, str]:
        """What can be checked of records that stand on new ones: whether their codes are free."""
        body = {"project_id": self._need_project()["id"], "codes": [code for code, _, _, _ in items]}
        found = await self._api.check(f"{kind}s/check-existence/", body)
        if isinstance(found, Refused):
            raise Unanswered(f"StudioHub would refuse this: {found.message}")
        return {
            n: one.get("message") or "A record with this code already exists."
            for n, one in enumerate(found["items"])
            if one["state"] != "NEW"
        }

    async def _place(self, kind: str, into: str | None, codes: int) -> tuple[str, Any] | None:
        """The code and id of the episode or sequence new records go into. The id of a new one is ``{"$new": code}``."""
        parent = {"sequence": "episode", "shot": "sequence"}.get(kind)
        them = kind if codes == 1 else f"{kind}s"
        if parent is None or (parent == "episode" and not self._episodic):
            if into and plain(into) not in {plain(self._need_project().get(key)) for key in ("code", "name")}:
                raise Wrong(f"{kind.capitalize()}s of this project stand in the project itself. Leave into null.")
            return None
        if not into:
            if parent == "episode":
                raise Unanswered(await self._which_episode(them))
            raise Unanswered(f"Which sequence should the {them} go into?{await self._some('sequence')}")
        wanted = plain(into)
        for one, (is_a, code) in self._new.items():
            if is_a == parent and (one == wanted or one.endswith(f" {wanted}")):
                return code, {"$new": code}
        found = await self._put_in(parent, into)
        if found is None:
            if not mentions(into, self._words):
                raise Wrong(f"There is no {parent} {into}. Use the one they named, or ask which.")
            more = ", and its episode too if that does not exist" if parent == "sequence" and self._episodic else ""
            raise Wrong(f"There is no {parent} {into}. Put a change before this one that creates it{more}: they see it and confirm.")  # fmt: skip
        if not mentions(into, self._words):
            self._mine.append(f"{parent} {found['code']}")
        return found["code"], found["id"]

    async def _coded(self, change: Make) -> tuple[list[tuple[str, Row, str, str]], str]:
        """Episodes, sequences and shots."""
        kind, project = change.kind, self._need_project()["code"]
        if kind == "episode" and not self._episodic:
            raise Unanswered(f"{project} has no episodes: only an episodic project has them.")
        codes = self._codes(kind, change.codes)
        place = await self._place(kind, change.into, len(codes))
        inside = False
        if kind == "shot" and place:
            there = {"id": place[1], "code": place[0]} if isinstance(place[1], str) else None
            inside = await self._numbered_in_sequences(there, codes)
        elif kind == "sequence" and place:
            inside = await self._numbered_in_episodes(codes)
        data: Row = {("sequence_id" if kind == "shot" else "episode_id"): place[1]} if place else {}
        where = f" in {place[0]}" if place else ""
        # "step 1" again, or the code as its own name, is no name.
        same = {plain(word) for word in (*codes, *change.codes)}
        names = [] if all(plain(name) in same for name in change.names) else [*change.names]
        if names and len(names) != len(codes):
            raise Wrong(f"There are {len(codes)} codes and {len(names)} names. Give one name for each code, or none.")
        self._mine += [f"name {name}" for name in names if not mentions(name, self._words)]
        label = kind.capitalize()
        items = [
            (
                full_code(code, project, place[0] if place else None, by_sequence=inside),
                {**data, **({"name": names[n]} if names else {})},
                f"{f'{names[n]}, {kind}' if names else label}{where}",
                "",
            )
            for n, code in enumerate(codes)
        ]
        return items, where

    def _codes(self, kind: str, written: Sequence[str]) -> list[str]:
        codes: list[str] = []
        # Copied from a look-up one by one, in place of "step 1".
        seen = {
            plain(word)
            for one in self._found.values()
            for row in one.rows
            for word in (row["code"], self._local(kind, row))
            if one.kind == f"{kind}s"
        }
        for one in written:
            if step := re.fullmatch(r"\s*step\s*(\d+)\s*", one, re.I):
                found = self._rows_of(int(step[1]))
                if found.kind != f"{kind}s":
                    raise Wrong(
                        f"Step {step[1]} holds {found.kind}, not {kind}s. Their codes are no codes for {kind}s."
                    )
                codes += [self._local(kind, row) for row in found.rows]
                continue
            by = None
            text = one
            if at := _STEP.search(one):
                by = int(at[1]) if at[1] else _STEP_WORDS.get(at[2].casefold()) or int(at[2])
                text = one[: at.start()] + one[at.end() :]
            rest, single, spans = _take_codes(text)
            if words_left(rest, _MAKING) or not (single or spans):
                raise Wrong(f"“{one[:LONGEST]}” is no code and no range such as “SH010 to SH050 step 10”.")
            try:
                codes += [*single, *(code for span in spans for code in span.codes(by or (1 if kind == "episode" else None)))]  # fmt: skip
            except Unclear as reason:
                raise Unanswered(str(reason)) from None
            ends = [*single, *(end for span in spans for end in (span.first, span.last))]
            self._mine += [f"code {code}" for code in ends if not self._wrote(code) and plain(code) not in seen]
        if not codes:
            raise Wrong(
                f"Which codes should the new {kind}s get? Take them from what they wrote or from a step, or ask."
            )
        return list(dict.fromkeys(code.strip().upper() for code in codes))

    def _wrote(self, code: str) -> bool:
        # "SH010 to 050" names SH050.
        return mentions(code, self._words) or mentions(split_code(code)[1], self._words)

    def _local(self, kind: str, row: Row) -> str:
        """The code without the project's and the parent's before it: 0010 of MUS_100_001_0010."""
        start = f"{self._need_project()['code'].upper()}_"
        code = str(row["code"]).upper().removeprefix(start)
        parent = str(row.get("sequence" if kind == "shot" else "episode") or "").upper().removeprefix(start)
        return code.removeprefix(f"{parent}_") if parent else code

    async def _assets_called(self, change: Make) -> list[tuple[str, Row, str, str]]:
        names = [" ".join(name.split()) for name in (change.names or change.codes) if plain(name)]
        if not names:
            raise Wrong("What should the assets be called? Take the names from what they wrote, or ask.")
        if change.into:
            raise Wrong("Assets stand in the project itself. Leave into null.")
        category = _category(change.category or "")
        if category is None:
            raise Wrong(f"New assets need a category: {', '.join(_CATEGORIES)}. Take it from what they wrote, or ask.")
        self._mine += [f"name {name}" for name in names if not mentions(name, self._words)]
        if not any(mentions(word, self._words) for word in (category, f"{category}s")):
            self._mine.append(f"category {category}")
        items = await self._asset_items(names, category)
        if len(change.codes) == len(change.names) == len(items):
            self._called |= {plain(code): one[0] for code, one in zip(change.codes, items, strict=True)}
        return items

    async def _tasks_on(self, change: Make) -> list[tuple[str, Row, str, str]]:
        if change.codes or change.names or change.into:
            raise Wrong(
                "For tasks leave codes, names and into empty: work is the kinds of task, and on what they are for."
            )
        catalog = await self._kinds_of_task()
        types = []
        for word in change.work:
            if (one := _type_called(word, catalog)) is None:
                raise Wrong(f"There is no kind of task {word[:LONGEST]}. There are: {', '.join(row['name'] for row in catalog[:25])}.")  # fmt: skip
            if not any(mentions(name, self._words) or self._starts(name) for name in (word, one["name"], one["code"])):
                self._mine.append(f"{one['name']} tasks")
            types.append(one)
        if not types:
            raise Wrong("Which kinds of task? Take them from what they wrote, or ask.")
        about = [one for text in change.on for one in await self._targets(text)]
        if not about:
            raise Wrong("What are the tasks for? Give codes, a step or a change in on.")
        if len(about) * len(types) > 4 * MOST:
            raise Unanswered(f"That is {len(about) * len(types):,} tasks, and I can make {MOST} at a time.")
        _, sent, shown = await self._new_values(None, change.person, change.priority, change.due)
        about = list({row["code"]: (kind, row) for kind, row in about}.values())
        items = await self._task_items(about, list({row["id"]: row for row in types}.values()))
        extra = f" · {_listed(shown.values())}" if shown else ""
        return [(code, {**data, **sent}, about_it + extra, why) for code, data, about_it, why in items]

    def _starts(self, name: str) -> bool:
        """ "Comp" for Compositing."""
        return any(len(word) > 2 and plain(name).startswith(word) for word in plain(self._words).split())

    def _created(self, change: int) -> list[tuple[str, str]]:
        return [one for one in self._made.get(change, []) if one[0] in {"shot", "asset"}]

    async def _targets(self, text: str) -> list[tuple[str, Row]]:
        """The shots and assets one entry of ``on`` names."""
        step = re.fullmatch(r"\s*step\s*(\d+)\s*", text, re.I)
        looked = self._found.get(int(step[1])) if step else None
        if step and not (looked and looked.kind in {"shots", "assets"}) and self._created(int(step[1])):
            text, step = f"change {step[1]}", None  # "step 2" for what change 2 creates: step 2 is no such look-up
        if step:
            found = self._rows_of(int(step[1]))
            if found.kind not in {"shots", "assets"}:
                raise Wrong(f"Step {step[1]} holds {found.kind}. Tasks are made on shots or assets: look those up.")
            return [(found.kind.removesuffix("s"), {"id": row["_id"], "code": row["code"]}) for row in found.rows]
        if change := re.fullmatch(r"\s*change\s*(\d+)\s*", text, re.I):
            new = self._created(int(change[1]))
            if not new:
                raise Wrong(f"Change {change[1]} creates no shots or assets before this one.")
            return [(kind, {"id": {"$new": code}, "code": code}) for kind, code in new]
        wanted = plain(self._called.get(plain(text), text))
        for one, (kind, code) in self._new.items():
            if kind in {"shot", "asset"} and (one == wanted or one.endswith(f" {wanted}")):
                return [(kind, {"id": {"$new": code}, "code": code})]
        try:
            kind, row = await self._exact(("shot", "asset"), text)
        except Unanswered as reason:
            raise Wrong(str(reason)) from None
        if not self._wrote(text):
            self._mine.append(f"{kind} {row['code']}")
        return [(kind, {"id": row["id"], "code": row["code"]})]


_IN_A_DAY = re.compile(
    r"(?:today|tomorrow|(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?|weeks?|days?|\d+(?:st|nd|rd|th)?"
    r"|jan\w*|feb\w*|mar\w*|apr\w*|may|june?|july?|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*)",
    re.IGNORECASE,
)


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


# -- whether a change is asked for --------------------------------------------------------------------------------------

_DO = (
    r"(?:approve|assign|reassign|re-?assign|set|move|mark|change|update|create|make|add|give(?!\s+(?:me|us)\b)|put|push|postpone|extend|bump|raise|lower"
    r"|reopen|start|finish|complete|close|copy|duplicate|send|hand|switch|turn|build|generate|prepare|split|hold|pause|clear)"
)
_POLITE = (
    r"(?:please|pls|kindly|ok|okay|hi|hey|hello|now|also|so|then|and|just|go\s+ahead(?:\s+and)?|(?:can|could|would|will)\s+you"
    r"|(?:can|could)\s+we|(?:i|we)(?:['’]d)?\s+(?:want|need|would\s+like|like)(?:\s+you)?\s+to|let['’]?s|let\s+us|you\s+(?:can|should|must))"
)
_ASKS_CHANGE = re.compile(
    rf"^\s*(?:{_POLITE}[\s,]+)*(?:bulk\s+)?{_DO}\b"
    rf"|(?:[,;.:]|\b(?:and|then))\s+(?:{_POLITE}[\s,]+)*{_DO}\b"
    r"|\b(?:should|must|needs?\s+to|ha(?:s|ve)\s+to)\s+(?:all\s+)?(?:be|go|get|move)\b"
    r"|^\s*(?:i|we)\s+(?:need|want)\s+(?:an?|new|\d+|some|the)\b",
    re.IGNORECASE,
)
ONLY_ASKS = re.compile(r"^\s*(?:should|must|do|does|did|is|are|has|have|who|why|when|where|which|what|how|show|list|find|count)\b(?!.*\band\s+(?:then\s+)?" + _DO + r"\b)", re.I)  # fmt: skip


_HOW = re.compile(r"\b(?:how|where)\s+(?:do|can|should|to)\b|\ballowed\b", re.IGNORECASE)


def asks_change(text: str) -> bool:
    """Whether the person asks for a change, by their words: "approve ...", "... and assign them to me"."""
    return bool(_ASKS_CHANGE.search(text)) and not ONLY_ASKS.search(text) and not _HOW.search(text)
