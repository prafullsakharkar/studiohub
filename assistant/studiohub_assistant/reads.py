"""
Carrying out a read, and writing its answer.

The sentence, the figures and the table are made here from the API's reply: the model only chose the action, and
never sees a record. So no figure can be invented and no text in a record can talk to the model.
"""

from __future__ import annotations

import asyncio
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, get_args
from zoneinfo import ZoneInfo

from studiohub_assistant.checks import written
from studiohub_assistant.studiohub import PAGE, Hidden, Person, StudioHub
from studiohub_assistant.tools import (
    Action,
    AskPerson,
    Decline,
    FindRecord,
    ListShots,
    ListTasks,
    ListVersions,
    RunMetric,
    SearchHelp,
    ShotStatus,
    TaskStatus,
)

SHOWN = 25  # rows in a table; the sentence says how many there are
MOST_GROUPS = 60
MOST_PAGES = 20

Row = dict[str, Any]


@dataclass(slots=True)
class Table:
    """``columns`` are (key, heading, kind); the screen writes dates and numbers in the studio's format."""

    columns: list[tuple[str, str, str]]
    rows: list[Row]
    total: int


@dataclass(slots=True)
class Answer:
    text: str
    table: Table | None = None
    # A record's own page, and its fields as (label, value, kind).
    link: str | None = None
    fields: list[tuple[str, Any, str]] = field(default_factory=list)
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


class Reader:
    """Answers one question. ``words`` is everything the person wrote in this conversation."""

    def __init__(self, api: StudioHub, person: Person, project: Row | None, words: str, time_zone: str) -> None:
        self._api = api
        self._person = person
        self._project = project
        self._words = words
        self._today = datetime.now(ZoneInfo(time_zone)).date().isoformat()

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
                    return Answer(action.question, answered=False)
                case Decline():
                    return Answer("I can only help with StudioHub and the work tracked in it.", answered=False)
                case SearchHelp():
                    return Answer("I can't explain how things are done in StudioHub yet. I can find records, list "
                                  "tasks, shots and versions, and count them.", answered=False)  # fmt: skip
                case _:
                    return await self._not_yet(action)
        except Unanswered as reason:
            return Answer(str(reason), answered=False)
        except Hidden:
            return Answer("I can't find that, or it isn't open to you.", answered=False)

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
        if action.metric in {"hours_logged", "retake_count"}:
            what = "logged hours" if action.metric == "hours_logged" else "retakes"
            raise Unanswered(f"I can't add up {what} yet. I can count tasks, shots, versions and overdue tasks.")
        if action.group_by == "week":
            raise Unanswered("I can't show figures week by week yet.")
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
        return Answer(text, Table(columns, [{"name": name, "count": count} for name, count in ranked], len(ranked)))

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

    # -- changes, not before phase 4 ----------------------------------------------------------------------------

    async def _not_yet(self, action: Action) -> Answer:
        name = getattr(action, "task", None) or getattr(action, "record", "")
        text = "I can't change anything yet."
        for kind in ("task", "shot", "asset"):
            exact, _ = await self._look(kind, name)
            if len(exact) == 1:
                link = KINDS[kind].page + str(exact[0]["id"])
                return Answer(f"{text} You can do it on the page of {exact[0]['code']}.", link=link, answered=False)
        return Answer(text, answered=False)


_NO_PROJECT = {"project", "the project", "this project", "my project", "all", "all projects", "every project"}
_AFTER = ("assigned to", "on ", "in sequence", "waiting for")
