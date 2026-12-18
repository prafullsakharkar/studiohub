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

from studiohub_assistant.checks import names_a_time, period_written, written
from studiohub_assistant.days import day_written, without_day
from studiohub_assistant.guide import Topic
from studiohub_assistant.studiohub import PAGE, Hidden, Person, StudioHub
from studiohub_assistant.tools import (
    Action,
    AddNote,
    AskPerson,
    AssignTask,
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
# offered: waiting for Confirm. done, refused, changed (the record moved on first), cancelled, expired, and unknown
# (sent, and no answer came back) are where it ended.
CardState = Literal["offered", "done", "refused", "changed", "cancelled", "expired", "unknown"]


@dataclass(slots=True)
class Card:
    """A change waiting for the person's Confirm: what it does to which record, each value as it is and as it would be."""

    change: str
    title: str
    rows: list[tuple[str, Any, Any]]
    link: str
    state: CardState = "offered"
    result: str | None = None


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

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class Unanswered(Exception):
    """What to tell the person instead of an answer."""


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


def plain(text: Any) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", str(text or "").casefold()).split())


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
        # Set with an offered card: what Confirm will do.
        self.plan: Plan | None = None

    async def answer(self, action: Action) -> Answer:
        try:
            await self._named_project(action)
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
                case SetTaskStatus() | AssignTask() | LogTime() | AddNote():
                    return await self._propose(action)
                case _:
                    raise Unanswered("I can't do that yet.")
        except Unanswered as reason:
            return Answer(str(reason), answered=False)
        except Hidden:
            return Answer("I can't find that, or it isn't open to you.", answered=False)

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
                return self._record(kind, exact[0])
            if exact:
                return self._choose_one(action.name, [(kind, row) for row in exact])
            close += [(kind, row) for row in near]
        if not close:
            raise Unanswered(f"I can't find {action.name}{self._in_project(action.kind)}.")
        if len(close) == 1 and action.kind == "person":
            return self._record(*close[0])
        return self._choose_one(action.name, close)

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

    # -- lists ------------------------------------------------------------------------------------------------

    async def _tasks(self, action: ListTasks) -> Answer:
        params, said = await self._task_filters(action.status, action.department, action.assignee)
        if action.priority:
            params["priority"] = action.priority
            said.insert(0, f"{action.priority} priority")
        if action.shot:
            shot = await self._one("shot", action.shot)
            params["shot_id"] = shot["id"]
            said.append(f"on {shot['code']}")
        if action.overdue:
            rows = await self._overdue(params)
            return self._list("task", rows, len(rows), TASK_COLUMNS, ["overdue", *said])
        found = await self._api.get("tasks/", **params, ordering="priority", page_size=SHOWN)
        return self._list("task", found["results"], found["count"], TASK_COLUMNS, said)

    async def _shots(self, action: ListShots) -> Answer:
        params, said = await self._shot_filters(action.status, action.sequence)
        found = await self._api.get("shots/", **params, ordering="code", page_size=SHOWN)
        return self._list("shot", found["results"], found["count"], SHOT_COLUMNS, said)

    async def _versions(self, action: ListVersions) -> Answer:
        params, said = await self._version_filters(action.status, action.department, action.reviewer)
        if not action.shot:
            found = await self._api.get("versions/", **params, ordering="-created_at", page_size=SHOWN)
            return self._list("version", found["results"], found["count"], VERSION_COLUMNS, said)
        # The list has no filter by shot. Every version of it is found through its tasks and its own link.
        shot = await self._one("shot", action.shot)
        tasks = await self._api.get("tasks/", project_id=params["project_id"], shot_id=shot["id"], page_size=PAGE)
        asked = [{"task_id": task["id"]} for task in tasks["results"]] + [
            {"entity_type": "Shot", "entity_id": shot["id"]}
        ]
        if len(asked) > MOST_GROUPS:
            raise Unanswered(f"{shot['code']} has too many tasks for me to list its versions.")
        pages = await asyncio.gather(*(self._every("versions/", **params, **one) for one in asked))
        rows = {row["id"]: row for page in pages for row in page}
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
        if action.metric == "overdue_task_count":
            return await self._overdue_figures(action)

        kind = action.metric.removesuffix("_count")
        if action.group_by == "project":
            if action.person or action.department or action.sequence:
                raise Unanswered("I can compare projects by status only, not by person, department or sequence.")
            params, said = {"status": action.status} if action.status else {}, [action.status] if action.status else []
        else:
            params, said = await self._filters_of(kind, action)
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

    async def _overdue_figures(self, action: RunMetric) -> Answer:
        if action.sequence or action.group_by in {"sequence", "project"}:
            raise Unanswered("I can count overdue tasks per status, department or person, but not that way yet.")
        params, said = await self._task_filters(action.status, action.department, action.person)
        rows = await self._overdue(params)
        said = ["overdue", *said]
        if action.group_by == "none":
            return Answer(self._count_text(len(rows), "task", said))
        key, none = {"status": ("status", "No status"), "department": ("department", "No department"), "person": ("assignee_name", "Nobody")}[action.group_by]  # fmt: skip
        return self._figures(Counter(row.get(key) or none for row in rows), len(rows), "task", action.group_by, said)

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
            return None
        if period_written(action.period, self._words):
            start, end = dates_of(action.period, date.fromisoformat(self._today))
            return start, end, f"{PERIODS[action.period]} ({span(start, end)})"
        if names_a_time(self._words):
            raise Unanswered("I can add up figures for today, yesterday, this or last week, this or last month, "
                             "the last 7 or 30 days, or this year.")  # fmt: skip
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
        if who and self._written(who):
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
        wanted = plain(name).split()
        rows = await self._every("people/", search=name.strip(), has_user="true")
        found = {
            str(row["user"]): row.get("full_name") or row["name"]
            for row in rows
            if set(wanted) <= set(plain(row.get("full_name") or row["name"]).split()) and row.get("user")
        }
        if len(found) == 1:
            return next(iter(found.items()))
        if found:
            raise Unanswered(f"Which {name} do you mean: {', '.join(sorted(found.values())[:5])}?")
        raise Unanswered(f"I don't know anyone called {name}.")

    async def _one(self, kind: str, name: str) -> Row:
        exact, _ = await self._look(kind, name)
        if len(exact) == 1:
            return exact[0]
        if exact:
            raise Unanswered(f"There are {len(exact)} {kind}s called {name}. Please give the code.")
        raise Unanswered(f"I can't find {kind} {name}{self._in_project(kind)}.")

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
        match action:
            case SetTaskStatus():
                return await self._status_card(action)
            case AssignTask():
                return await self._assign_card(action)
            case LogTime():
                return await self._time_card(action)
            case AddNote():
                return await self._note_card(action)
        raise Unanswered("I can't do that yet.")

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
_AFTER = ("assigned to", "on ", "in sequence", "waiting for")
