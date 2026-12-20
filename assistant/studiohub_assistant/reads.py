"""
Carrying out a read, and writing its answer.

The sentence, the figures and the table are made here from the API's reply: the model only chose the action, and
never sees a record. So no figure can be invented and no text in a record can talk to the model.
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, get_args
from zoneinfo import ZoneInfo

from studiohub_assistant.checks import names_a_time, period_written, plain, written
from studiohub_assistant.days import day_written, without_day
from studiohub_assistant.extras import (
    Extras,
    beside,
    by_artist,
    change_refusal,
    extras_of,
    is_nobody,
    kind_of,
    left_over,
    on_its_page,
    only_a_part,
    other_person,
    refusal,
    says_status,
)
from studiohub_assistant.guide import Topic
from studiohub_assistant.studiohub import PAGE, Hidden, Person, StudioHub, StudioHubError
from studiohub_assistant.tools import (
    Action,
    AddNote,
    AskPerson,
    AssignTask,
    ChangeMany,
    CreateMany,
    Decline,
    FindRecord,
    ListShots,
    ListTasks,
    ListVersions,
    LogTime,
    RunMetric,
    SearchHelp,
    SetTaskStatus,
    ShotStatus,
    TaskStatus,
)

SHOWN = 25  # rows in a table; the sentence says how many there are
MOST_GROUPS = 60
MOST_PAGES = 20
# Bars beyond these would be too thin to read in the panel; the table still has them all.
MOST_BARS = 15

# What ``GET analytics/query/`` adds up (CR-104), for each figure that needs it.
ADDED_UP = {
    "hours_logged": "hours",
    "retake_count": "retakes",
    "completed_task_count": "completed_tasks",
    "submitted_version_count": "submitted_versions",
}
PERIODS = {
    "today": "today",
    "yesterday": "yesterday",
    "this_week": "this week",
    "last_week": "last week",
    "this_month": "this month",
    "last_month": "last month",
    "last_7_days": "in the last 7 days",
    "last_30_days": "in the last 30 days",
    "this_year": "this year",
}

Row = dict[str, Any]


@dataclass(slots=True)
class Table:
    """``columns`` are (key, heading, kind); the screen writes dates and numbers in the studio's format."""

    columns: list[tuple[str, str, str]]
    rows: list[Row]
    total: int


Chart = Literal["bar", "line"]
# offered: waiting for Confirm. done, partly (from a file: the new records made, the changes to the others not),
# refused, changed (the record moved on first), cancelled, expired, and unknown (sent, and no answer came back) are
# where it ended.
CardState = Literal["offered", "done", "partly", "refused", "changed", "cancelled", "expired", "unknown"]


@dataclass(slots=True)
class Card:
    """A change waiting for the person's Confirm: what it does to which record, each value as it is and as it would be."""

    change: str
    title: str
    rows: list[tuple[str, Any, Any]]
    link: str
    state: CardState = "offered"
    result: str | None = None
    # With several records, a row is a record. The ones Confirm leaves as they are, and why.
    left_out: list[tuple[str, str]] = field(default_factory=list)
    # With several steps: the row each starts at, and what it does.
    headings: list[tuple[int, str]] = field(default_factory=list)
    # What the person should look at before they confirm: values they did not write, words that found no use.
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Plan:
    """
    What Confirm does: one call to StudioHub, as the person, and what the record has to say first.

    Kept by the service, never shown to the model and never sent to the browser.
    """

    method: str
    path: str
    body: dict[str, Any]
    # The record read again just before writing; each of these fields must still hold the value the card showed.
    check_path: str
    check: dict[str, Any]
    record: str
    # What the record says once it is done: read back when the answer to the call is lost.
    after: dict[str, Any]
    done: str
    # With several records: each one's ``path``, ``code`` and ``check``, in place of the three above.
    rows: list[dict[str, Any]] = field(default_factory=list)
    # With new ones: their codes, and where StudioHub says which codes exist.
    made: list[str] = field(default_factory=list)
    # A second plan, as a dict, carried out after this one: a file can both add records and change others.
    then: dict[str, Any] | None = None
    # Several plans, as dicts, in place of all the above: one after the other, until one fails (``plans``). ``title``
    # names each of them. A new record a later one stands on is written as {"$new": its code}.
    steps: list[dict[str, Any]] = field(default_factory=list)
    title: str = ""


@dataclass(slots=True)
class Answer:
    text: str
    table: Table | None = None
    # A record's own page, and its fields as (label, value, kind).
    link: str | None = None
    fields: list[tuple[str, Any, str]] = field(default_factory=list)
    # The table drawn: its first column along one axis, its second as the figures. Only with a table.
    chart: Chart | None = None
    # A page of the user guide: its paragraphs, steps and points, with the names on screen between ``**``.
    guide: list[tuple[str, list[str]]] = field(default_factory=list)
    # The page's title when the page is only beside the answer, which is a question.
    guide_title: str | None = None
    # What the link opens, when it is not a record's own page.
    link_name: str | None = None
    # A change to confirm, with the values it changes.
    card: Card | None = None
    # False when the request could not be answered: not found, not understood, not possible yet.
    answered: bool = True
    # The name of the file that came with the question, to be shown beside it.
    file: str | None = None
    # What was looked up, step by step and in words, when one action was not enough (``further``).
    looked_up: list[str] = field(default_factory=list)
    # The step-by-step route asked something back while preparing a change: a short reply goes on from it there.
    asks: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class Unanswered(Exception):
    """
    What to tell the person instead of an answer.

    ``beyond``: the request is more than one action can hold, not refused: worth the step-by-step route (``plans``).
    ``missing``: the name that was not found among the kinds looked in (``Reader.worth_more``).
    """

    def __init__(self, text: str, *, beyond: bool = False, missing: str | None = None) -> None:
        super().__init__(text)
        self.beyond = beyond
        self.missing = missing


@dataclass(frozen=True, slots=True)
class Kind:
    path: str
    page: str
    label: str
    fields: tuple[tuple[str, str, str], ...]
    names: tuple[str, ...] = ("code", "name")


KINDS = {
    "project": Kind("projects/", "/projects/", "Project", (("status", "Status", "text"), ("type", "Type", "text"), ("supervisor_name", "VFX supervisor", "text"), ("coordinator_name", "Coordinator", "text"), ("total_shots", "Shots", "number"), ("approved_shots", "Approved shots", "number"), ("start_date", "Starts", "date"), ("delivery_date", "Delivery", "date"))),
    "episode": Kind("episodes/", "/episodes/", "Episode", (("status", "Status", "text"), ("air_date", "Air date", "date"), ("delivery_date", "Delivery", "date"))),
    "sequence": Kind("sequences/", "/sequences/", "Sequence", (("status", "Status", "text"), ("shots_count", "Shots", "number"), ("lead_artist_name", "Lead artist", "text"))),
    "shot": Kind("shots/", "/shots/", "Shot", (("status", "Status", "text"), ("sequence_code", "Sequence", "text"), ("assigned_artist_name", "Artist", "text"), ("current_version", "Current version", "text"), ("frame_in", "First frame", "frame"), ("frame_out", "Last frame", "frame"))),
    "asset": Kind("assets/", "/assets/", "Asset", (("status", "Status", "text"), ("category", "Category", "text"), ("assigned_artist_name", "Artist", "text"), ("version", "Version", "text"))),
    "task": Kind("tasks/", "/tasks/", "Task", (("status", "Status", "text"), ("assignee_name", "Assigned to", "text"), ("reviewer_name", "Reviewer", "text"), ("department", "Department", "text"), ("priority", "Priority", "text"), ("due_date", "Due", "date"), ("logged_hours", "Hours logged", "number"), ("estimated_hours", "Hours estimated", "number")), ("code", "title")),
    "version": Kind("versions/", "/versions/", "Version", (("status", "Status", "text"), ("artist_name", "Artist", "text"), ("task_code", "Task", "text"), ("task_reviewer_name", "Reviewer", "text"), ("checked_by_name", "Checked by", "text"), ("created_at", "Made", "datetime")), ("code",)),
    "person": Kind("people/", "/people/", "Person", (("department_name", "Department", "text"), ("team_name", "Team", "text"), ("seniority", "Level", "text"), ("availability_status", "Availability", "text")), ("name", "full_name")),
}  # fmt: skip

TASK_COLUMNS = [("code", "Task", "link"), ("status", "Status", "text"), ("assignee_name", "Assigned to", "text"), ("department", "Department", "text"), ("priority", "Priority", "text"), ("due_date", "Due", "date")]  # fmt: skip
SHOT_COLUMNS = [("code", "Shot", "link"), ("status", "Status", "text"), ("sequence_code", "Sequence", "text"), ("current_version", "Current version", "text")]  # fmt: skip
VERSION_COLUMNS = [("code", "Version", "link"), ("status", "Status", "text"), ("artist_name", "Artist", "text"), ("task_code", "Task", "text"), ("created_at", "Made", "datetime")]  # fmt: skip


def many(number: int, one: str, more: str | None = None) -> str:
    return f"{number:,} {one if number == 1 else more or one + 's'}"


def _row(kind: str, record: Row, columns: list[tuple[str, str, str]]) -> Row:
    return {"link": KINDS[kind].page + str(record["id"]), **{key: record.get(key) for key, _, _ in columns}}


def dates_of(period: str, today: date) -> tuple[date, date]:
    """The first and last day of a period, both included. Weeks start on Monday, as on the dashboard."""
    monday = today - timedelta(days=today.weekday())
    first_of_month = today.replace(day=1)
    last_month_ends = first_of_month - timedelta(days=1)
    return {
        "today": (today, today),
        "yesterday": (today - timedelta(days=1), today - timedelta(days=1)),
        "this_week": (monday, today),
        "last_week": (monday - timedelta(weeks=1), monday - timedelta(days=1)),
        "this_month": (first_of_month, today),
        "last_month": (last_month_ends.replace(day=1), last_month_ends),
        "last_7_days": (today - timedelta(days=6), today),
        "last_30_days": (today - timedelta(days=29), today),
        "this_year": (today.replace(month=1, day=1), today),
    }[period]


def day(value: date) -> str:
    return f"{value.day} {value:%b %Y}"


def span(start: date, end: date) -> str:
    """The days in words, such as "8 to 14 Dec 2026": the sentence says which days were added up."""
    if start == end:
        return day(start)
    if start.year != end.year:
        return f"{day(start)} to {day(end)}"
    first = f"{start.day}" if start.month == end.month else f"{start.day} {start:%b}"
    return f"{first} to {day(end)}"


def hours(value: Decimal) -> str:
    text = f"{value:,.2f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def chart_for(rows: list[Row], group_by: str) -> Chart | None:
    if len(rows) < 2:
        return None
    if group_by == "week":
        return "line"
    return "bar" if len(rows) <= MOST_BARS else None


class Reader:
    """Answers one question. ``said`` is what the person wrote in this conversation, the newest last."""

    def __init__(
        self,
        api: StudioHub,
        person: Person,
        project: Row | None,
        said: Sequence[str],
        time_zone: str,
        page: Topic | None = None,
        before: Sequence[Row] = (),
    ) -> None:
        self._api = api
        self._person = person
        self._project = project
        self._said = said
        self._words = "\n".join(said)
        self._zone = ZoneInfo(time_zone)
        self._today = datetime.now(self._zone).date().isoformat()
        # The guide's page for a "how do I" question (``guide.pick``).
        self._page = page
        # The answers given in this conversation, the newest last: what "these tasks" can be.
        self._given = before
        # What the person wrote beside the action (``extras``), the shot or sequence among it, and whose versions.
        self._extra = Extras()
        self._at: tuple[str, Row] | None = None
        self._artist: str | None = None
        # Set with an offered card: what Confirm will do.
        self.plan: Plan | None = None
        # Set when the request holds more than the answer does (``Unanswered.beyond``), or than the card offers.
        self.beyond = False
        self._missing: str | None = None

    async def answer(self, action: Action) -> Answer:
        try:
            await self._named_project(action)
            await self._complete(action)
            match action:
                case FindRecord():
                    return await self._find(action)
                case ListTasks():
                    return await self._tasks(action)
                case ListShots():
                    return await self._shots(action)
                case ListVersions():
                    return await self._versions(action)
                case RunMetric():
                    return await self._metric(action)
                case AskPerson():
                    return self._ask(action)
                case Decline():
                    return Answer("I can only help with StudioHub and the work tracked in it.", answered=False)
                case SearchHelp():
                    return self._help()
                case SetTaskStatus() | AssignTask() | LogTime() | AddNote() | ChangeMany() | CreateMany():
                    return await self._propose(action)
                case _:
                    raise Unanswered("I can't do that yet.")
        except Unanswered as reason:
            self.beyond, self._missing = reason.beyond, reason.missing
            return Answer(str(reason), answered=False)
        except Hidden:
            return Answer("I can't find that, or it isn't open to you.", answered=False)

    async def worth_more(self) -> bool:
        """
        Whether a change this one action did not bring about, or only in part, may come about step by step.

        Also when a name was not found because it is no code ("the animation on SH010"), or is the code of another
        kind ("the lighting tasks in EP101"). A code that is nowhere stays "I can't find it", at once.
        """
        if self.beyond or not self._missing or not self._project:
            return self.beyond
        if not re.search(r"\d", self._missing):
            return True
        kinds = ("episode", "sequence", "shot", "asset", "task")
        try:
            found = await asyncio.gather(*(self._look(kind, self._missing) for kind in kinds))
        except StudioHubError:
            return False  # the answer there is stands
        return any(exact for exact, _ in found)

    # -- the user guide ------------------------------------------------------------------------------------------

    def _help(self) -> Answer:
        page = self._page
        if page is None:
            return Answer("The user guide has nothing on that yet. Your lead or coordinator may know.", answered=False)
        blocks = list(page.blocks)
        if all(self._person.may(code) for code in page.needs):
            return Answer(page.title, guide=blocks, link=page.link, link_name=page.link_name)
        # Still explained: the person may be asking for somebody else, or about to ask for the right.
        missing = "Your roles don't include this, so you may not see these buttons. An administrator can change that."
        return Answer(page.title, guide=[("text", [missing]), *blocks])

    def _ask(self, action: AskPerson) -> Answer:
        if self._page is None:
            return Answer(action.question, answered=False)
        page = self._help()
        return replace(page, text=action.question, guide_title=page.text, answered=False)

    # -- one record --------------------------------------------------------------------------------------------

    async def _find(self, action: FindRecord) -> Answer:
        # The model can take a task's code for a shot's: the code itself decides, so the other kinds are tried too.
        others = [kind for kind in ("task", "shot", "version", "asset", "sequence", "episode") if kind != action.kind]
        kinds = [action.kind] if action.kind in {"person", "project"} else [action.kind, *others]
        close: list[tuple[str, Row]] = []
        for kind in kinds:
            exact, near = await self._look(kind, action.name)
            if len(exact) == 1:
                if (
                    action.kind == "version"
                    and kind in {"shot", "task"}
                    and re.search(r"\bversion", self._said[-1], re.I)
                ):
                    # "The latest version of SH010": its versions, not the shot.
                    return await self._newest_versions(kind, exact[0])
                answer = self._record(kind, exact[0])
                answer.text += on_its_page(self._said[-1].replace(action.name, " ") if self._said else "")
                return answer
            if exact:
                return self._choose_one(action.name, [(kind, row) for row in exact])
            close += [(kind, row) for row in near]
        if not close:
            raise Unanswered(f"I can't find {action.name}{self._in_project(action.kind)}.")
        if len(close) == 1 and action.kind == "person":
            return self._record(*close[0])
        return self._choose_one(action.name, close)

    async def _newest_versions(self, kind: str, record: Row) -> Answer:
        self._at = (kind, record)
        answer = await self._versions(ListVersions(action="list_versions"))
        if answer.table:
            newest = answer.table.rows[0]
            answer.text += f" The newest is {newest['code']}, {newest['status']}."
        return answer

    async def _look(self, kind: str, name: str) -> tuple[list[Row], list[Row]]:
        """The records called exactly ``name``, and (when there are few) the ones that contain it."""
        spec = KINDS[kind]
        params: dict[str, Any] = {"search": name.strip(), "page_size": PAGE}
        if kind not in {"project", "person"}:
            params["project_id"] = self._need_project()["id"]
        try:
            found = await self._api.get(spec.path, **params)
            words = plain(name).split()
            if not found["count"] and len(words) > 1:
                # "castle_gate" for Castle Gate: the search takes the text as it is, so ask for its longest word.
                found = await self._api.get(spec.path, **{**params, "search": max(words, key=len)})
        except Hidden:
            return [], []
        rows = found["results"]
        exact = [row for row in rows if plain(name) in {plain(row.get(key)) for key in spec.names}]
        if not exact and self._project and kind not in {"project", "person"}:
            # StudioHub's codes start with the project's (CR-49), and people leave it out: SH010 for MIRAGE_SH010.
            whole = plain(f"{self._project['code']} {name}")
            exact = [row for row in rows if plain(row.get("code")) == whole]
        near = [row for row in rows if any(plain(name) in plain(row.get(key)) for key in spec.names)]
        return exact, near if found["count"] <= 10 else []

    def _record(self, kind: str, record: Row) -> Answer:
        spec = KINDS[kind]
        name = record.get("code") or record.get("full_name") or record.get("name")
        about = record.get("title") or (record.get("name") if record.get("code") else None)
        text = f"{spec.label} {name}" + (f" ({about})" if about and plain(about) != plain(name) else "")
        if kind == "task":
            who = record.get("assignee_name")
            text += f" is {record['status']}, {f'assigned to {who}' if who else 'assigned to nobody'}."
            late = record.get("due_date") and record["due_date"] < self._today and record["status"] != "Approved"
            text += " It is overdue." if late else "" if record.get("due_date") else " It has no due date."
        elif kind == "person":
            text = f"{name}{f' is in {record["department_name"]}' if record.get('department_name') else ''}."
        else:
            text += f" is {record['status']}." if record.get("status") else "."
        fields = [(label, record.get(key), how) for key, label, how in spec.fields if record.get(key) not in (None, "")]
        return Answer(text, link=spec.page + str(record["id"]), fields=fields)

    def _choose_one(self, name: str, found: list[tuple[str, Row]]) -> Answer:
        columns = [("name", "Name", "link"), ("kind", "Kind", "text"), ("status", "Status", "text")]
        rows = [
            {
                "link": KINDS[kind].page + str(row["id"]),
                "name": row.get("code") or row.get("full_name") or row.get("name"),
                "kind": KINDS[kind].label,
                "status": row.get("status") if kind != "person" else row.get("department_name"),
            }
            for kind, row in found[:SHOWN]
        ]
        return Answer(f"I found {len(found)} that match {name}.", Table(columns, rows, len(found)))

    # -- the parts of the question the action has no field for (``extras``) ---------------------------------------

    async def _complete(self, action: Action) -> None:
        """Adds to the action what the person wrote and the model left out, or says what can't be done."""
        kind = kind_of(action)
        if not self._said or not isinstance(action, (ListTasks, ListShots, ListVersions, RunMetric)):
            return
        newest = self._said[-1]
        extra = extras_of(self._said, date.fromisoformat(self._today))
        if reason := refusal(action, self._said, extra):
            raise Unanswered(reason)
        if action.status and says_status(action.status, newest):
            # "And the approved ones?" after "tasks that are not approved" is a new status, not both.
            now = extras_of([newest], date.fromisoformat(self._today))
            extra = replace(extra, unfinished=now.unfinished, statuses=now.statuses)
        if extra.statuses or (extra.unfinished and not (action.status and says_status(action.status, newest))):
            action.status = None
        field = "assignee" if isinstance(action, ListTasks) else "person" if isinstance(action, RunMetric) else ""
        if extra.unassigned and field:
            if is_nobody(getattr(action, field)):
                setattr(action, field, None)
            elif getattr(action, field) and self._written(getattr(action, field)):
                extra = replace(extra, unassigned=False)
        if extra.due and not re.search(r"\b(?:overdue|late|behind)\b", newest, re.IGNORECASE):
            if isinstance(action, ListTasks):
                action.overdue = None
            elif isinstance(action, RunMetric) and kind == "task":
                action.metric, action.period = "task_count", None
        await self._one_at_a_time(action, newest)
        self._extra = extra
        await self._place_codes(action, kind)

    async def _one_at_a_time(self, action: Action, text: str) -> None:
        department = getattr(action, "department", None)
        if department and (others := beside(department, text)):
            names = await self._departments()
            for word in others:
                if len(word) > 1 and any(plain(name).startswith(plain(word)) for name in names):
                    raise Unanswered(f"I can look at one department at a time: {department}, or {word}.")
        for key in ("assignee", "person", "reviewer"):
            name = getattr(action, key, None)
            for word in beside(name, text) if name else []:
                if await self._people(word):
                    raise Unanswered(f"I can look at one person at a time: {name}, or {word}.")

    async def _place_codes(self, action: Action, kind: str | None) -> None:
        """A shot or a sequence the person named and the action has not: put in its place, or said."""
        project = self._project or {}
        left = left_over(self._extra.codes, action, project.get("code"), project.get("name"))
        if not left:
            return
        if len(left) > 1 or getattr(action, "shot", None) or getattr(action, "sequence", None):
            raise Unanswered("I can look at one shot or sequence at a time. Ask for one, then for the next.")
        code = left[0]
        for place in ("sequence", "shot"):
            exact, _ = await self._look(place, code)
            if len(exact) == 1:
                break
        else:
            raise Unanswered(
                f"I can't use {code} here. I can look at one shot or one sequence{self._in_project('shot')}."
            )
        self._extra = replace(self._extra, codes=())
        row = exact[0]
        match kind, place:
            case ("task", _):
                self._at = (place, row)
            case ("shot", "sequence") | (None, "sequence"):
                action.sequence = row["code"]  # type: ignore[attr-defined]
            case ("version", "shot"):
                self._at = (place, row)
            case (None, _):
                raise Unanswered("I can't add that up for one shot, only for a sequence, a department, a person or "
                                 "the whole project.")  # fmt: skip
            case _:
                raise Unanswered(f"I can't look at {kind}s by {place} yet.")

    async def _more(self, kind: str, params: Row, said: list[str]) -> list[Callable[[Row], bool]]:
        """Adds what StudioHub can filter by to ``params``; what it can't is a test for each row."""
        extra = self._extra
        keep: list[Callable[[Row], bool]] = []
        if kind == "task" and len(extra.priorities) == 1:
            params["priority"] = extra.priorities[0]
        if kind == "task" and extra.priorities:
            said.insert(0, f"{' or '.join(extra.priorities)} priority")
        if len(extra.priorities) > 1:
            keep.append(lambda row: row["priority"] in extra.priorities)
        if extra.statuses:
            said.insert(0, " or ".join(extra.statuses))
            keep.append(lambda row: row["status"] in extra.statuses)
        if extra.unfinished:
            said.insert(0, "unapproved")
            keep.append(lambda row: row["status"] != "Approved")
        if extra.unassigned:
            said.insert(0, "unassigned")
            keep.append(lambda row: not row["assignee_id"])
        if self._at and self._at[0] == "shot":
            params["shot_id"] = self._at[1]["id"]
            said.append(f"on {self._at[1]['code']}")
        elif self._at:
            sequence = self._at[1]
            shots = {row["id"] for row in await self._every("shots/", project_id=params["project_id"], sequence_id=sequence["id"])}  # fmt: skip
            said.append(f"in sequence {sequence['code']}")
            keep.append(lambda row: row.get("shot_id") in shots or row.get("sequence_id") == sequence["id"])
        if self._artist:
            keep.append(lambda row: str(row.get("artist_id")) == self._artist)
        if extra.due:
            first, last, when = extra.due[0].isoformat(), extra.due[1].isoformat(), extra.due[2]
            said.append(f"due {when} ({span(*extra.due[:2])})")
            keep.append(lambda row: first <= (row["due_date"] or "") <= last)
        return keep

    async def _picked(self, kind: str, params: Row, said: list[str], *, overdue: bool = False) -> list[Row] | None:
        """The rows, when StudioHub has no filter for what was asked; ``None`` when its filters say it all."""
        keep = await self._more(kind, params, said)
        if overdue:
            said.insert(0, "overdue")
            rows = await self._overdue(params)
        elif keep:
            last = self._extra.due[1].isoformat() if self._extra.due else None
            rows = await self._every(
                KINDS[kind].path,
                until=(lambda row: (row["due_date"] or "9999") > last) if last else None,
                ordering={"task": "due_date,code", "shot": "code"}.get(kind, "-created_at"),
                **params,
            )
        else:
            return None
        return [row for row in rows if all(wanted(row) for wanted in keep)]

    # -- lists ------------------------------------------------------------------------------------------------

    async def _tasks(self, action: ListTasks) -> Answer:
        params, said = await self._task_filters(action.status, action.department, action.assignee)
        if action.priority and not self._extra.priorities:
            params["priority"] = action.priority
            said.insert(0, f"{action.priority} priority")
        if action.shot:
            shot = await self._one("shot", action.shot)
            params["shot_id"] = shot["id"]
            said.append(f"on {shot['code']}")
        rows = await self._picked("task", params, said, overdue=bool(action.overdue))
        if rows is not None:
            return self._list("task", rows, len(rows), TASK_COLUMNS, said)
        found = await self._api.get("tasks/", **params, ordering="priority", page_size=SHOWN)
        return self._list("task", found["results"], found["count"], TASK_COLUMNS, said)

    async def _shots(self, action: ListShots) -> Answer:
        params, said = await self._shot_filters(action.status, action.sequence)
        rows = await self._picked("shot", params, said)
        if rows is not None:
            return self._list("shot", rows, len(rows), SHOT_COLUMNS, said)
        found = await self._api.get("shots/", **params, ordering="code", page_size=SHOWN)
        return self._list("shot", found["results"], found["count"], SHOT_COLUMNS, said)

    async def _versions(self, action: ListVersions) -> Answer:
        at, self._at = self._at, None
        if at and at[0] == "shot" and not action.shot:
            action.shot = at[1]["code"]
        params, said = await self._version_filters(action.status, action.department, action.reviewer)
        if at and at[0] == "task":
            params["task_id"] = at[1]["id"]
            said.append(f"of {at[1]['code']}")
        if not action.shot:
            rows = await self._picked("version", params, said)
            if rows is not None:
                return self._list("version", rows, len(rows), VERSION_COLUMNS, said)
            found = await self._api.get("versions/", **params, ordering="-created_at", page_size=SHOWN)
            return self._list("version", found["results"], found["count"], VERSION_COLUMNS, said)
        # The list has no filter by shot. Every version of it is found through its tasks and its own link.
        shot = await self._one("shot", action.shot)
        tasks = await self._api.get("tasks/", project_id=params["project_id"], shot_id=shot["id"], page_size=PAGE)
        keep = await self._more("version", params, said)
        asked = [{"task_id": task["id"]} for task in tasks["results"]] + [
            {"entity_type": "Shot", "entity_id": shot["id"]}
        ]
        if len(asked) > MOST_GROUPS:
            raise Unanswered(f"{shot['code']} has too many tasks for me to list its versions.")
        pages = await asyncio.gather(*(self._every("versions/", **params, **one) for one in asked))
        rows = {row["id"]: row for page in pages for row in page if all(wanted(row) for wanted in keep)}
        newest = sorted(rows.values(), key=lambda row: row["created_at"], reverse=True)
        return self._list("version", newest, len(newest), VERSION_COLUMNS, [*said, f"on {shot['code']}"])

    def _list(self, kind: str, rows: list[Row], total: int, columns: list, said: list[str]) -> Answer:
        what = " ".join([*self._before(said), many(total, kind).split(" ", 1)[1], *self._after(said)])
        place = f" in {self._need_project()['code']}"
        if not total:
            return Answer(f"There are no {' '.join([*self._before(said), kind + 's', *self._after(said)])}{place}.")
        first = f" Here are the first {SHOWN}." if total > SHOWN else ""
        verb = "is" if total == 1 else "are"
        return Answer(
            f"There {verb} {total:,} {what}{place}.{first}",
            Table(columns, [_row(kind, row, columns) for row in rows[:SHOWN]], total),
        )

    # -- counts -----------------------------------------------------------------------------------------------

    async def _metric(self, action: RunMetric) -> Answer:
        period = self._period(action)
        measure = ADDED_UP.get(action.metric)
        if measure is None and action.metric == "version_count" and not action.status:
            # "Versions last week" or "versions per week": the versions made then, not their status now.
            measure = "submitted_versions" if period or action.group_by == "week" else None
        if measure:
            return await self._added_up(action, measure, period)
        if period:
            raise Unanswered("I count tasks, shots and versions as they are now. Over a period I can add up hours, "
                             "retakes, completed tasks and submitted versions.")  # fmt: skip
        if action.group_by == "week":
            raise Unanswered("Week by week I can show hours, retakes, completed tasks and submitted versions.")
        overdue = action.metric == "overdue_task_count"
        if overdue and (action.sequence or action.group_by in {"sequence", "project"}):
            raise Unanswered("I can count overdue tasks per status, department or person, but not that way yet.")

        kind = "task" if overdue else action.metric.removesuffix("_count")
        if kind == "version" and self._at:
            return await self._versions(
                ListVersions(action="list_versions", status=action.status, reviewer=action.person,  # type: ignore[arg-type]
                             department=action.department, project=None)
            )  # fmt: skip
        if action.group_by == "project":
            if action.person or action.department or action.sequence or self._extra != Extras():
                raise Unanswered("I can compare projects by status only, not by person, department or sequence.")
            params, said = {"status": action.status} if action.status else {}, [action.status] if action.status else []
        else:
            params, said = await self._filters_of(kind, action)
            rows = await self._picked(kind, params, said, overdue=overdue)
            if rows is not None:
                return self._figures_of_rows(rows, kind, action.group_by, said)
        path = KINDS[kind].path
        if action.group_by == "none":
            total = await self._api.count(path, **params)
            return Answer(self._count_text(total, kind, said))

        groups = await self._groups(kind, action.group_by)
        if len(groups) > MOST_GROUPS:
            raise Unanswered(f"That is {len(groups)} {action.group_by}s, more than I can count at once.")
        counts = await asyncio.gather(*(self._api.count(path, **{**params, **asked}) for _, asked in groups))
        figures = Counter({name: count for (name, _), count in zip(groups, counts, strict=True) if count})
        if action.group_by == "project":
            total = sum(figures.values())
        else:
            total = await self._api.count(path, **params)
            if (rest := total - sum(figures.values())) > 0:
                figures["No " + action.group_by if action.group_by != "status" else "Another status"] = rest
        return self._figures(figures, total, kind, action.group_by, said)

    async def _groups(self, kind: str, group_by: str) -> list[tuple[str, Row]]:
        match group_by, kind:
            case "status", _:
                return [
                    (status, {"status": status}) for status in get_args(ShotStatus if kind == "shot" else TaskStatus)
                ]
            case "department", "task":
                return [(name, {"department": name}) for name in await self._departments()]
            case "department", "version":
                return [(name, {"task_department": name}) for name in await self._departments()]
            case "sequence", "shot":
                rows = await self._every("sequences/", project_id=self._need_project()["id"])
                return [(row["code"], {"sequence_id": row["id"]}) for row in rows]
            case "project", _:
                return [(row["code"], {"project_id": row["id"]}) for row in await self._every("projects/")]
        raise Unanswered(f"I can't count {kind}s per {group_by} yet.")

    def _figures_of_rows(self, rows: list[Row], kind: str, group_by: str, said: list[str]) -> Answer:
        if group_by == "none":
            return Answer(self._count_text(len(rows), kind, said))
        columns = {
            ("task", "status"): "status", ("shot", "status"): "status", ("version", "status"): "status",
            ("task", "department"): "department", ("version", "department"): "task_department",
            ("task", "person"): "assignee_name", ("version", "person"): "artist_name",
            ("shot", "sequence"): "sequence_code",
        }  # fmt: skip
        key = columns.get((kind, group_by))
        if key is None:
            raise Unanswered(f"I can't count {kind}s per {group_by} yet.")
        none = "Nobody" if group_by == "person" else f"No {group_by}"
        return self._figures(Counter(row.get(key) or none for row in rows), len(rows), kind, group_by, said)

    def _count_text(self, total: int, kind: str, said: list[str], place: str | None = None) -> str:
        noun = kind if total == 1 else f"{kind}s"
        place = f" in {self._need_project()['code']}" if place is None else place
        words = " ".join([*self._before(said), noun, *self._after(said)])
        return f"There {'is' if total == 1 else 'are'} {total:,} {words}{place}."

    def _figures(self, figures: Counter[str], total: int, kind: str, group_by: str, said: list[str]) -> Answer:
        place = " in the projects open to you" if group_by == "project" else None
        text = self._count_text(total, kind, said, place)
        if not total:
            return Answer(text)
        ranked = sorted(figures.items(), key=lambda item: (-item[1], item[0]))
        top = [name for name, count in ranked if count == ranked[0][1]]
        if len(ranked) > 1 and len(top) == 1:
            text += f" {top[0]} has the most: {ranked[0][1]:,}."
        heading = {"person": "Person"}.get(group_by, group_by.capitalize())
        columns = [("name", heading, "text"), ("count", f"{kind.capitalize()}s", "number")]
        rows = [{"name": name, "count": count} for name, count in ranked]
        return Answer(text, Table(columns, rows, len(ranked)), chart=chart_for(rows, group_by))

    # -- figures StudioHub adds up (CR-104) ---------------------------------------------------------------------

    def _period(self, action: RunMetric) -> tuple[date, date, str] | None:
        """
        The period's days and its words. One the person did not write is left out, as a filter is, unless they
        named another span of time: then the figure would be for a time they did not ask about, so it is said.
        """
        if action.period is None:
            # A time the model left out: the figure would be for all time.
            if names_a_time(self._said[-1] if self._said else "") and action.metric in ADDED_UP:
                raise Unanswered(_WHICH_PERIODS)
            return None
        if period_written(action.period, self._words):
            start, end = dates_of(action.period, date.fromisoformat(self._today))
            return start, end, f"{PERIODS[action.period]} ({span(start, end)})"
        if names_a_time(self._words):
            raise Unanswered(_WHICH_PERIODS)
        return None

    async def _added_up(self, action: RunMetric, measure: str, period: tuple[date, date, str] | None) -> Answer:
        noun = {"hours": "hours", "retakes": "retakes", "completed_tasks": "completed tasks",
                "submitted_versions": "submitted versions"}[measure]  # fmt: skip
        if action.status or action.group_by == "status":
            raise Unanswered(f"I can't add up {noun} by status.")
        params: Row = {"measure": measure, "group_by": action.group_by}
        if action.group_by != "project":
            params["project"] = self._need_project()["id"]
        department = person = sequence = None
        if action.department and self._written(action.department):
            department = params["department"] = await self._department(action.department)
        if action.person and self._written(action.person):
            params["person"], person = await self._who(action.person)
        if action.sequence and self._written(action.sequence):
            found = await self._one("sequence", action.sequence)
            params["sequence"], sequence = found["id"], found["code"]
        if period:
            params["start_date"], params["end_date"] = period[0].isoformat(), period[1].isoformat()
        try:
            found = await self._api.get("analytics/query/", **params)
        except Hidden:
            if measure == "hours" and person and person != "you":
                raise Unanswered("You can see only your own logged hours, not another person's.") from None
            raise Unanswered(f"The {noun} aren't open to you.") from None

        is_hours = measure == "hours"
        mine = person == "you" or (is_hours and bool(found.get("own_only")) and person is None)
        words = {
            "hours": ["Your approved hours" if mine else f"{person}'s approved hours" if person else "Approved hours"],
            "retakes": ["Retakes", *([f"on tasks assigned to {person}"] if person else [])],
            "completed_tasks": ["Completed tasks", *([f"assigned to {person}"] if person else [])],
            "submitted_versions": ["Versions submitted", *([f"by {person}"] if person else [])],
        }[measure]
        if department:
            words.insert(1, f"in {department}")
        if sequence:
            words.append(f"in sequence {sequence}")
        words.append(
            "in the projects open to you" if action.group_by == "project" else f"in {self._need_project()['code']}"
        )
        when = period[2] if period else "all time"

        def figure(value: Any) -> str:
            return hours(Decimal(value)) if is_hours else f"{int(value):,}"

        text = f"{' '.join(words)}, {when}: {figure(found['total'])}."
        if is_hours and Decimal(found.get("pending") or 0):
            text += f" Another {figure(found['pending'])} are waiting for approval."
        if is_hours and found.get("own_only") and person is None:
            text += " You can see only your own hours."

        if measure in {"retakes", "completed_tasks"}:
            since = found.get("since")
            first = datetime.fromisoformat(since).astimezone(self._zone).date() if since else None
            if first and (period is None or period[0] < first):
                text += f" The status history starts on {day(first)}."
        groups = found.get("groups") or []
        if action.group_by == "none":
            return Answer(text)

        empty = {"department": "No department", "person": "Nobody", "sequence": "No sequence", "project": "No project"}
        rows = []
        for group in groups:
            name = group["id"] if action.group_by == "week" else group.get("label") or empty[action.group_by]
            value = float(Decimal(group["value"])) if is_hours else int(group["value"])
            row = {"name": name, "value": value}
            if is_hours:
                row["pending"] = float(Decimal(group.get("pending") or 0))
            rows.append(row)
        if action.group_by == "week":
            if measure == "completed_tasks" and sum(row["value"] for row in rows) > int(found["total"]):
                text += " A task finished again in another week counts in both weeks."
        elif len(rows) > 1 and rows[0]["value"] > 0 and rows[0]["value"] != rows[1]["value"]:
            text += f" {rows[0]['name']} has the most: {figure(groups[0]['value'])}."
        if found.get("more"):
            text += f" The table shows the first {len(rows)} of {len(rows) + found['more']}."

        heading = {
            "week": "Week of",
            "person": "Assigned to" if measure in {"retakes", "completed_tasks"} else "Person",
        }.get(action.group_by, action.group_by.capitalize())
        columns = [("name", heading, "date" if action.group_by == "week" else "text"),
                   ("value", "Approved hours" if is_hours else noun.capitalize(), "number")]  # fmt: skip
        if is_hours:
            columns.append(("pending", "Waiting for approval", "number"))
        return Answer(
            text, Table(columns, rows, len(rows) + int(found.get("more") or 0)), chart=chart_for(rows, action.group_by)
        )

    # -- filters, each looked up before it is used ------------------------------------------------------------

    async def _filters_of(self, kind: str, action: RunMetric) -> tuple[Row, list[str]]:
        if action.sequence and kind != "shot":
            raise Unanswered(f"I can't count {kind}s by sequence yet.")
        if kind == "task":
            return await self._task_filters(action.status, action.department, action.person)
        if kind == "version":
            return await self._version_filters(action.status, action.department, action.person)
        if action.department or action.person:
            raise Unanswered(
                "Shots can be counted by status or sequence. For a department or a person, ask about tasks."
            )
        return await self._shot_filters(action.status, action.sequence)

    async def _task_filters(self, status: str | None, department: str | None, who: str | None) -> tuple[Row, list[str]]:
        params: Row = {"project_id": self._need_project()["id"]}
        said = self._status(params, status, get_args(TaskStatus), "task")
        if department and self._written(department):
            params["department"] = await self._department(department)
            said.insert(0, params["department"])
        if who and self._written(who):
            params["assignee_id"], name = await self._who(who)
            said.append(f"assigned to {name}")
        return params, said

    async def _shot_filters(self, status: str | None, sequence: str | None) -> tuple[Row, list[str]]:
        params: Row = {"project_id": self._need_project()["id"]}
        said = self._status(params, status, get_args(ShotStatus), "shot")
        if sequence and self._written(sequence):
            found = await self._one("sequence", sequence)
            params["sequence_id"] = found["id"]
            said.append(f"in sequence {found['code']}")
        return params, said

    async def _version_filters(self, status: str | None, department: str | None, who: str | None) -> tuple[Row, list[str]]:  # fmt: skip
        params: Row = {"project_id": self._need_project()["id"]}
        if who and self._written(who) and by_artist(self._said):
            self._artist, name = await self._who(who)
            said = [*self._status(params, status, get_args(TaskStatus), "version"), f"by {name}"]
        elif who and self._written(who):
            if plain(who) not in {"me", "myself"}:
                raise Unanswered("I can only list the versions waiting for your own review, not another person's.")
            if status not in {None, "Pending Review"}:
                raise Unanswered("By reviewer, I can only list the versions that are Pending Review.")
            params["to_review"] = "mine"
            said = ["waiting for your review"]
        else:
            said = self._status(params, status, get_args(TaskStatus), "version")
        if department and self._written(department):
            params["task_department"] = await self._department(department)
            said.insert(0, params["task_department"])
        return params, said

    def _status(self, params: Row, status: str | None, known: tuple[str, ...], kind: str) -> list[str]:
        if status is None:
            return []
        if status not in known:
            raise Unanswered(f"A {kind} has no status {status}.")
        params["status"] = status
        return [status]

    def _written(self, value: str) -> bool:
        """Whether the person named it. A filter the model added on its own is left out: it would change the figure."""
        return written(value, self._words)

    async def _department(self, name: str) -> str:
        names = await self._departments()
        wanted = plain(name)
        exact = [one for one in names if plain(one) == wanted]
        starts = [one for one in names if plain(one).startswith(wanted)] if len(wanted) > 2 else []
        found = exact or starts
        if len(found) == 1:
            return found[0]
        if found:
            raise Unanswered(f"Which department do you mean: {', '.join(found[:5])}?")
        raise Unanswered(f"I don't know a department called {name}.")

    async def _is_department(self, action: Action, name: str) -> bool:
        if getattr(action, "department", name) is not None:  # no such filter, or one is chosen already
            return False
        return plain(name) in {plain(one) for one in await self._departments()}

    async def _departments(self) -> list[str]:
        return list(dict.fromkeys(row["name"] for row in await self._every("departments/")))

    async def _who(self, name: str) -> tuple[str, str]:
        if plain(name) in {"me", "myself"}:
            return self._person.id, "you"
        found = await self._people(name)
        if len(found) == 1:
            return next(iter(found.items()))
        if found:
            raise Unanswered(f"Which {name} do you mean: {', '.join(sorted(found.values())[:5])}?")
        raise Unanswered(f"I don't know anyone called {name}.")

    async def _people(self, name: str) -> dict[str, str]:
        """The accounts whose name has every word of ``name``: each one's id and full name."""
        wanted = set(plain(name).split())
        rows = await self._every("people/", search=name.strip(), has_user="true")
        return {
            str(row["user"]): row.get("full_name") or row["name"]
            for row in rows
            if wanted <= set(plain(row.get("full_name") or row["name"]).split()) and row.get("user")
        }

    async def _one(self, kind: str, name: str) -> Row:
        exact, _ = await self._look(kind, name)
        if len(exact) == 1:
            return exact[0]
        if exact:
            raise Unanswered(f"There are {len(exact)} {kind}s called {name}. Please give the code.")
        raise Unanswered(f"I can't find {kind} {name}{self._in_project(kind)}.", missing=name)

    # -- reading --------------------------------------------------------------------------------------------------

    async def _every(self, path: str, *, until: Callable[[Row], bool] | None = None, **params: Any) -> list[Row]:
        rows: list[Row] = []
        for page in range(1, MOST_PAGES + 1):
            found = await self._api.get(path, **params, page=page, page_size=PAGE)
            rows += found["results"]
            if not found.get("next") or (until and any(until(row) for row in found["results"])):
                return rows
        raise Unanswered("That is more than I can read at once. Please narrow it down.")

    async def _overdue(self, params: Row) -> list[Row]:
        """Past their due date and not approved, the longest overdue first. The list has no filter for it."""
        rows = await self._every(
            "tasks/", **params, ordering="due_date,code", until=lambda row: (row["due_date"] or "") >= self._today
        )
        return [
            row for row in rows if row["due_date"] and row["due_date"] < self._today and row["status"] != "Approved"
        ]

    async def _named_project(self, action: Action) -> None:
        """The project the person names takes the toolbar's place. One they can't see is said, never replaced by the toolbar's."""
        name = getattr(action, "project", None)
        if not name or plain(name) in _NO_PROJECT or not self._written(name):
            return
        if self._project and plain(name) in {plain(self._project.get("code")), plain(self._project.get("name"))}:
            return
        exact, near = await self._look("project", name)
        # "Late in FX": the model took a department for a project. An exact department beats a project that only resembles it.
        if not exact and await self._is_department(action, name):
            action.project, action.department = None, name  # type: ignore[attr-defined]
            return
        found = exact or near
        if not found:
            # The action is kept as what the next message follows on from, and this project must not follow with it.
            action.project = None  # type: ignore[attr-defined]
            raise Unanswered(f"I can't find a project called {name}.")
        if len(found) > 1:
            raise Unanswered(f"Which project do you mean: {', '.join(row['code'] for row in found[:5])}?")
        self._project = found[0]

    def _need_project(self) -> Row:
        if self._project is None:
            raise Unanswered("Choose a project in the toolbar first.")
        return self._project

    def _in_project(self, kind: str) -> str:
        return "" if kind in {"project", "person"} or self._project is None else f" in {self._project['code']}"

    @staticmethod
    def _before(said: list[str]) -> list[str]:
        return [one for one in said if not one.startswith(_AFTER)]

    @staticmethod
    def _after(said: list[str]) -> list[str]:
        return [one for one in said if one.startswith(_AFTER)]

    # -- changes, made only after the person's Confirm --------------------------------------------------------

    async def _propose(self, action: Action) -> Answer:
        """A card for the change, and the plan Confirm carries out. Nothing is written here."""
        if reason := change_refusal(action, self._said):
            raise Unanswered(reason)
        for word in other_person(action, self._said):
            people = await self._people(word)
            if people and self._person.id not in people:
                name = next(iter(people.values())) if len(people) == 1 else word
                raise Unanswered(
                    f"I can log only your own time, not {name}'s." if isinstance(action, LogTime)
                    else f"I can't address a note to {name}. Ask me to add it without the name, and everyone on the record can read it."
                )  # fmt: skip
        match action:
            case SetTaskStatus():
                answer = await self._status_card(action)
            case AssignTask():
                answer = await self._assign_card(action)
            case LogTime():
                answer = await self._time_card(action)
            case AddNote():
                answer = await self._note_card(action)
            case _:
                raise Unanswered("I can't do that yet.")
        if answer.card and only_a_part(action, self._said, (self._project or {}).get("code")):
            answer.text += " I make one change at a time: this card is for that alone, so ask for the rest after it."
            self.beyond = not isinstance(action, LogTime | AddNote)  # time and notes are no part of a plan
        return answer

    def _may(self, code: str, doing: str) -> None:
        # Only to leave out what the person clearly can't do: StudioHub decides again when the change is sent.
        if not self._person.may(code):
            raise Unanswered(f"You can't {doing} in StudioHub, so I can't do it for you.")

    async def _task_for(self, code: str) -> tuple[Row, str]:
        task = await self._one("task", code)
        return task, KINDS["task"].page + str(task["id"])

    async def _status_card(self, action: SetTaskStatus) -> Answer:
        self._may("task.update", "change tasks")
        task, link = await self._task_for(action.task)
        if task["status"] == action.status:
            return Answer(f"{task['code']} is already {action.status}.", link=link, answered=False)
        self.plan = Plan(
            "PATCH", f"tasks/{task['id']}/", {"status": action.status}, f"tasks/{task['id']}/",
            {"status": task["status"]}, task["code"], {"status": action.status}, f"{task['code']} is now {action.status}.",
        )  # fmt: skip
        card = Card(
            action.action, f"Change the status of {task['code']}", [("Status", task["status"], action.status)], link
        )
        return Answer(f"Shall I move {task['code']} from {task['status']} to {action.status}?", link=link, card=card)

    async def _assign_card(self, action: AssignTask) -> Answer:
        self._may("task.update", "assign tasks")
        task, link = await self._task_for(action.task)
        user, name = await self._who(action.person)
        name = (self._person.name or "you") if name == "you" else name
        if task.get("assignee_id") == user:
            return Answer(f"{task['code']} is already assigned to {name}.", link=link, answered=False)
        now = task.get("assignee_name") or "Nobody"
        self.plan = Plan(
            "PATCH", f"tasks/{task['id']}/", {"assignee": user}, f"tasks/{task['id']}/",
            {"assignee_id": task.get("assignee_id")}, task["code"], {"assignee_id": user},
            f"{task['code']} is now assigned to {name}.",
        )  # fmt: skip
        card = Card(action.action, f"Assign {task['code']}", [("Assigned to", now, name)], link)
        return Answer(f"Shall I assign {task['code']} to {name}?", link=link, card=card)

    async def _time_card(self, action: LogTime) -> Answer:
        self._may("timelog.create", "log time")
        task, link = await self._task_for(action.task)
        amount = hours(Decimal(str(action.hours)).quantize(Decimal("0.01")))
        unit = "hour" if amount == "1" else "hours"
        today = date.fromisoformat(self._today)
        worked = day_written(action.task, self._said, today)
        if worked is None:
            raise Unanswered(
                f"Which day should I log {amount} {unit} on {task['code']} for? I can take today, yesterday, "
                "a weekday or a date such as 12 Dec, but no day to come."
            )
        when = day(worked) if worked == today else f"{worked:%a} {day(worked)}"
        body = {"task_id": task["id"], "duration_hours": f"{action.hours:.2f}", "date": worked.isoformat()}
        rows: list[tuple[str, Any, Any]] = [("Hours", None, amount), ("Date", None, when)]
        if note := without_day(action.note, today):
            body["notes"] = note
            rows.append(("Note", None, note))
        self.plan = Plan(
            "POST", "timelogs/", body, f"tasks/{task['id']}/", {}, task["code"], {},
            f"Logged {amount} {unit} on {task['code']} for {when}.",
        )  # fmt: skip
        card = Card(action.action, f"Log time on {task['code']}", rows, link)
        return Answer(
            f"Shall I log {amount} {unit} on {task['code']} for {'today' if worked == today else when}?",
            link=link,
            card=card,
        )

    async def _note_card(self, action: AddNote) -> Answer:
        self._may("note.create", "add notes")
        project = self._need_project()
        for kind in ("task", "shot", "asset"):
            exact, _ = await self._look(kind, action.record)
            if len(exact) == 1:
                break
        else:
            raise Unanswered(f"I can't find a task, shot or asset called {action.record}{self._in_project('task')}.")
        record = exact[0]
        link = KINDS[kind].page + str(record["id"])
        first = action.text.strip().splitlines()[0].strip()
        subject = first if len(first) <= 120 else first[:119] + "…"
        body: dict[str, Any] = {"subject": subject, "body": "" if action.text.strip() == subject else action.text.strip(), "category": "General"}  # fmt: skip
        if kind == "task":
            body["task_id"] = record["id"]
            if record.get("entity_type") in {"Shot", "Asset"} and record.get("entity_id"):
                body["links"] = [{"entity_type": record["entity_type"], "entity_id": record["entity_id"]}]
        else:
            body["links"] = [{"entity_type": KINDS[kind].label, "entity_id": record["id"]}]
        self.plan = Plan(
            "POST", f"/api/organizations/projects/{project['id']}/notes/", body, KINDS[kind].path + str(record["id"]) + "/",
            {}, record["code"], {}, f"Added the note to {record['code']}.",
        )  # fmt: skip
        card = Card(action.action, f"Add a note to {record['code']}", [("Note", None, action.text.strip())], link)
        return Answer(f"Shall I add this note to {record['code']}?", link=link, card=card)


_NO_PROJECT = {"project", "the project", "this project", "my project", "all", "all projects", "every project"}
_AFTER = ("assigned to", "on ", "in sequence", "waiting for", "due ", "by ", "of ")
_WHICH_PERIODS = "I can add up figures for today, yesterday, this or last week, this or last month, the last 7 or 30 days, or this year."
