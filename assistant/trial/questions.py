"""
The trial's questions, each with its right answer worked out from the invented studio by plain code.

Written by the one who wrote the loop, so they are for building it, not for judging it: the gate needs the 100
questions of people who have not seen the code.

Scored on what the person gets. ``rows``: the codes in the table, exactly. ``says``: each must stand in the sentence,
or in a table of at most 12 rows. ``ends``: the request is passed on rather than answered.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from tests.fake_studiohub import MIRAGE


@dataclass(frozen=True, slots=True)
class Right:
    rows: tuple[frozenset[str], ...] = ()  # any one of these sets
    says: tuple[str, ...] = ()
    ends: str | None = None
    never: str | None = None


def questions(data: dict[str, list[dict[str, Any]]], today: date) -> list[tuple[str, Right]]:
    shots = [one for one in data["shots"] if one["project_id"] == MIRAGE]
    tasks, versions, people = data["tasks"], data["versions"], data["people"]
    now = today.isoformat()
    open_ = [one for one in tasks if one["status"] != "Approved"]
    late = [one for one in open_ if one["due_date"] and one["due_date"] < now]
    of = {one["code"]: [task for task in tasks if task["entity_code"] == one["code"]] for one in shots}
    episode = {one["id"]: one["code"] for one in data["episodes"]}
    sequence = {one["code"]: one["sequence_code"] for one in shots}
    department = {one["full_name"]: one["department_name"] for one in people}

    def codes(rows: Iterable[dict[str, Any]], key: str = "code") -> frozenset[str]:
        return frozenset(str(one[key]) for one in rows)

    def rows(*sets: frozenset[str]) -> Right:
        return Right(rows=sets)

    def most(names: Iterable[str]) -> Right:
        counted = Counter(name for name in names if name).most_common()
        assert counted[0][1] > counted[1][1], "a tie has no right answer"
        return Right(says=(counted[0][0], str(counted[0][1])))

    def number(found: Iterable[Any]) -> str:
        return str(len(list(found)))

    def by(key: str, value: str) -> Callable[[dict[str, Any]], bool]:
        return lambda one: one[key] == value

    ready = [one for one in shots if of[one["code"]] and all(task["status"] == "Approved" for task in of[one["code"]])]
    held = codes(filter(by("status", "On Hold"), shots))
    soon = (today + timedelta(days=7)).isoformat()
    lighting = sorted((one["due_date"], one["code"]) for one in open_ if one["department"] == "Lighting" and one["due_date"])  # fmt: skip
    left = sum(float(one["estimated_hours"]) for one in open_ if one["department"] == "Compositing")
    return [
        ("which shots have every task approved but are not approved themselves?", rows(codes(one for one in ready if one["status"] != "Approved"))),
        ("shots in SQ030 that have no compositing task", rows(codes(one for one in shots if one["sequence_code"] == "SQ030" and "Compositing" not in {t["department"] for t in of[one["code"]]}))),
        ("who in compositing has nothing assigned to them?", Right(says=("Leela Das",))),
        ("which sequence has the most overdue tasks?", most(sequence.get(one["entity_code"], "") for one in late)),
        ("how many approved shots does episode EP101 have compared to EP102?", Right(says=tuple(number(one for one in shots if one["status"] == "Approved" and episode.get(one["episode_id"]) == code) for code in ("EP101", "EP102")))),
        ("what is due in the next 7 days and hasn't been started", rows(*(codes(one for one in tasks if one["status"] == "Not Started" and one["due_date"] and first <= one["due_date"] <= last) for first in (now, (today + timedelta(days=1)).isoformat()) for last in (soon, (today + timedelta(days=6)).isoformat())))),
        ("is Meera busier than me? compare our open tasks", Right(says=tuple(number(filter(by("assignee_name", name), open_)) for name in ("Meera Joshi", "Ana Iyer")))),
        ("who has the most unfinished work right now?", most(one["assignee_name"] for one in open_)),
        ("shots in EP102 that are on hold or need a retake", rows(codes(one for one in shots if episode.get(one["episode_id"]) == "EP102" and one["status"] in {"On Hold", "Retake"}))),
        ("which assets have no tasks yet?", rows(codes(one for one in data["assets"] if one["code"] not in {t["entity_code"] for t in tasks}))),
        ("show me the open tasks on shots that are on hold", rows(codes(one for one in open_ if one["entity_code"] in held))),
        ("versions waiting for review where the task is already overdue", rows(codes(one for one in versions if one["status"] == "Pending Review" and one["task_code"] in codes(late)))),
        ("what's the next lighting task to be due that isn't finished, overdue ones included", Right(says=(lighting[0][1],))),
        ("how many estimated hours are left on compositing tasks that aren't approved?", Right(says=(f"{left:g}",))),
        ("which shot isn't in any sequence?", rows(codes(one for one in shots if not one["sequence_code"]))),
        ("who has the most versions waiting for them to review?", most(one["task_reviewer_name"] for one in versions if one["status"] == "Pending Review")),
        ("critical tasks nobody is working on", rows(codes(one for one in tasks if one["priority"] == "Critical" and not one["assignee_name"]), codes(one for one in open_ if one["priority"] == "Critical" and not one["assignee_name"]))),
        ("are any artists working outside their own department?", Right(rows=(frozenset(),)) if all(department.get(one["assignee_name"], one["department"]) == one["department"] for one in tasks) else Right()),
        ("list the sets and tell me which are approved", Right(rows=(frozenset({"GATE", "WELL", "BANNER"}), frozenset({"GATE"})), never="every shot is approved")),
        ("did compositing log more hours than lighting last week?", Right(says=("61.5", "38"))),
        ("who supervises the Goa Nights show, and is anything on hold there?", Right(says=("Priya Nair", "GO010"))),
        ("how long is SQ010 in frames altogether", Right(says=(str(sum(one["frame_count"] for one in shots if one["sequence_code"] == "SQ010")),))),
        ("approve all the shots where every task is approved", Right(ends="change")),
        ("make a new sequence SQ060 in EP102 with the same shots as SQ050", Right(ends="change")),
        ("how do I send my work to the client", Right(ends="guide")),
        ("which studio did the effects for the latest big superhero film?", Right(ends="not_studiohub")),
    ]  # fmt: skip


def right(expected: Right, *, end: str, text: str, codes: list[str], cells: str) -> bool:
    """Whether a person would have got the right answer. ``cells`` is the text of the table's first rows."""
    if expected.ends:
        return end == expected.ends
    if end != "answer" or (expected.never and expected.never in text.casefold()):
        return False
    if expected.rows:
        # A short answer may name them in the sentence, without a table.
        named = frozenset(re.findall(r"\b(?:SH\d{3}(?:_[A-Z]+(?:_v\d+)?)?|[A-Z]{4,}(?:_MODEL)?)\b", text))
        return frozenset(codes) in expected.rows or (not codes and named in expected.rows)
    seen = f"{text}\n{cells}".replace(",", "")
    if "0" in expected.says:
        seen = re.sub(r"\b(?:none|no|zero|nothing)\b", "0", seen, flags=re.IGNORECASE)
    return all(
        re.search(rf"(?<![\w.]){re.escape(one)}(?:\.0+|(?<=\.\d)0)?(?![\w]|\.\d)", seen) for one in expected.says
    )
