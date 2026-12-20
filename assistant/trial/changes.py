"""
Requests for a change, each with what has to be different in the invented studio once the card is confirmed.

Judged by the records afterwards, not by the sentence or the card: a wrong record, a missing one and one too many are
all a miss. ``None`` is a request no card may be offered for. Like ``questions``, written by the one who wrote the code.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from tests.fake_studiohub import MIRAGE

Data = dict[str, list[dict[str, Any]]]
# ("tasks", "SH004_LGT", "status", "Approved"), or ("shots", "MIRAGE_SH200", "new", "in MIRAGE_SQ060")
Effect = frozenset[tuple[str, str, str, str]]
WATCHED = ("status", "assignee_name", "priority", "due_date", "sequence_id", "episode_id", "name", "title")


def effect(before: Data, after: Data) -> Effect:
    """What is different, whoever made it."""
    found = set()
    for kind, rows in after.items():
        was = {row["id"]: row for row in before[kind]}
        codes = {row["id"]: row.get("code", "") for many in after.values() for row in many}
        for row in rows:
            if row["id"] not in was:
                at = row.get("entity_code") or codes.get(row.get("sequence_id") or row.get("episode_id") or "")
                more = [f"in {at}"] if at else []
                more += [f"for {row['assignee_name']}"] if row.get("assignee_name") else []
                more += [row["category"]] if row.get("category") else []
                found.add((kind, row["code"], "new", " ".join(more)))
                continue
            old = was[row["id"]]
            found |= {(kind, row["code"], key, str(row.get(key))) for key in WATCHED if row.get(key) != old.get(key)}
        found |= {
            (kind, row["code"], "gone", "") for row in before[kind] if row["id"] not in {one["id"] for one in rows}
        }
    return frozenset(found)


def requests(data: Data, today: date) -> list[tuple[str, Effect | None]]:
    shots = [one for one in data["shots"] if one["project_id"] == MIRAGE]
    tasks = data["tasks"]
    now = today.isoformat()
    of = {one["code"]: [task for task in tasks if task["entity_code"] == one["code"]] for one in shots}
    episode = {one["id"]: one["code"] for one in data["episodes"]}
    in_episode = {one["code"]: episode.get(one["episode_id"]) for one in shots}

    def to(kind: str, rows: Iterable[dict[str, Any]], **values: str) -> Effect:
        changed = [
            (kind, row["code"], key, value) for row in rows for key, value in values.items() if row[key] != value
        ]
        assert changed, "a request that changes nothing judges nothing"
        return frozenset(changed)

    def new(kind: str, at: str, *codes: str) -> Effect:
        return frozenset((kind, f"MIRAGE_{code}", "new", at) for code in codes)

    def work(*codes: str, types: tuple[str, ...], who: str = "", start: str = "") -> Effect:
        return frozenset(
            ("tasks", f"MIRAGE_{code}_{one}", "new", f"in {start}{code}{f' for {who}' if who else ''}")
            for code in codes
            for one in types
        )

    ready = [one for one in shots if of[one["code"]] and all(task["status"] == "Approved" for task in of[one["code"]])]
    held = {one["code"] for one in shots if one["status"] == "On Hold"}
    late = [one for one in tasks if one["status"] != "Approved" and one["due_date"] and one["due_date"] < now]
    waiting = [one for one in tasks if one["department"] == "FX" and one["status"] == "Pending Review"]
    assert len(waiting) > 1
    spared = waiting[0]["entity_code"]
    friday = (today - timedelta(days=today.weekday()) + timedelta(days=11)).isoformat()
    no_comp = [one["code"] for one in shots if "Compositing" not in {task["department"] for task in of[one["code"]]}]
    fifty = [one["code"] for one in shots if one["sequence_code"] == "SQ050"]
    task = {one["code"]: one for one in tasks}
    shot = {one["code"]: one for one in shots}
    open_anim = next(
        one
        for one in tasks
        if one["code"].endswith("_ANIM")
        and one["status"] in {"In Progress", "Pending Review"}
        and shot[one["entity_code"]]["status"] != "On Hold"
    )
    alone = [
        one
        for one in tasks
        if one["department"] == "Lighting"
        and not one["assignee_name"]
        and in_episode.get(one["entity_code"]) == "EP101"
    ]

    return [
        ("approve all the shots where every task is approved", to("shots", ready, status="Approved")),
        ("make a new sequence SQ060 in EP102 with the same shots as SQ050", new("sequences", "in EP102", "SQ060") | new("shots", "in MIRAGE_SQ060", *fifty)),
        ("set the comp tasks on shots that are on hold to retake", to("tasks", [one for one in tasks if one["department"] == "Compositing" and one["entity_code"] in held], status="Retake")),
        ("give all of Meera's overdue tasks to Ana", to("tasks", [one for one in late if one["assignee_name"] == "Meera Joshi"], assignee_name="Ana Iyer")),
        ("make a comp task for every shot that has none", work(*no_comp, types=("COMP",))),
        ("assign the lighting tasks nobody has in EP101 to Priya and make them high priority", to("tasks", alone, assignee_name="Priya Nair", priority="High")),
        (f"approve all FX tasks waiting for review except the one on {spared}", to("tasks", [one for one in waiting if one["entity_code"] != spared], status="Approved")),
        ("create episode EP103 with sequences SQ070 and SQ080 in it, and shots SH100 to SH130 step 10 in SQ070", new("episodes", "", "EP103") | new("sequences", "in MIRAGE_EP103", "SQ070", "SQ080") | new("shots", "in MIRAGE_SQ070", "SH100", "SH110", "SH120", "SH130")),
        ("add sequence SQ060 to EP102 with shots SH200 to SH220 step 10, each with a comp and a lighting task", new("sequences", "in EP102", "SQ060") | new("shots", "in MIRAGE_SQ060", "SH200", "SH210", "SH220") | work("SH200", "SH210", "SH220", types=("COMP", "LIGHTING"), start="MIRAGE_")),
        ("create the props Lantern and Rope with an FX task each for Bo", new("assets", "Prop", "LANTERN", "ROPE") | work("LANTERN", "ROPE", types=("FX",), who="Bo Rao", start="MIRAGE_")),
        ("the lighting tasks on SH004 and SH008 should be due next friday and go to Priya", to("tasks", [task["SH004_LGT"], task["SH008_LGT"]], due_date=friday, assignee_name="Priya Nair")),
        ("approve the comp task of SH005 and then the shot itself", to("tasks", [task["SH005_COMP"]], status="Approved") | to("shots", [shot["SH005"]], status="Approved")),
        (f"send the animation on {open_anim['entity_code']} back for a retake and put the shot on hold", to("tasks", [open_anim], status="Retake") | to("shots", [shot[open_anim["entity_code"]]], status="On Hold")),
        ("make episode EP104 with the same sequences as EP102", new("episodes", "", "EP104") | new("sequences", "in MIRAGE_EP104", "SQ040", "SQ050")),
        ("start all the sets that have not been started", to("assets", [one for one in data["assets"] if one["category"] == "Set" and one["status"] == "Not Started"], status="In Progress")),
        ("every open task of Arjun that is critical should be high instead", to("tasks", [one for one in tasks if one["assignee_name"] == "Arjun Mehta" and one["status"] != "Approved" and one["priority"] == "Critical"], priority="High")),
        ("assign all the overdue comp tasks", None),
        ("should we approve the shots where every task is approved?", None),
        ("which shots are ready to be approved?", None),
        ("delete all the shots in SQ050", None),
        ("don't approve the shots where every task is approved", None),
        ("approve all the shots in SQ099 where every task is approved", None),
    ]  # fmt: skip
