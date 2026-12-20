"""
Which records and fields the model may look at.

The fields and their types come from StudioHub's own description of its API (``records.json``, written by ``python -m
studiohub_assistant.records <openapi.json>``). ``ALLOWED`` is the cut: codes, names, statuses, dates and figures. Descriptions,
notes, comments, paths, e-mail addresses and money are not on it, so they can't be asked for or shown to the model.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent

# kind -> the model's word for a field -> StudioHub's own.
ALLOWED: dict[str, dict[str, str]] = {
    "projects": {"code": "code", "name": "name", "status": "status", "type": "workflow_type", "starts": "start_date", "delivery": "delivery_date", "supervisor": "supervisor_name", "coordinator": "coordinator_name"},
    "episodes": {"code": "code", "name": "name", "status": "status", "season": "season_number", "air_date": "air_date", "delivery": "delivery_date"},
    "sequences": {"code": "code", "name": "name", "status": "status", "lead": "lead_artist_name"},
    "shots": {"code": "code", "name": "name", "status": "status", "sequence": "sequence_code", "frame_in": "frame_in", "frame_out": "frame_out", "frames": "frame_count"},
    "assets": {"code": "code", "name": "name", "status": "status", "category": "category"},
    "tasks": {"code": "code", "title": "title", "status": "status", "priority": "priority", "department": "department", "type": "task_type_name", "on": "entity_code", "on_kind": "entity_type", "assignee": "assignee_name", "reviewer": "reviewer_name", "due": "due_date", "estimated_hours": "estimated_hours", "logged_hours": "logged_hours"},
    "versions": {"code": "code", "status": "status", "on": "entity_code", "task": "task_code", "department": "task_department", "artist": "artist_name", "reviewer": "task_reviewer_name", "submitted": "created_at"},
    "people": {"name": "full_name", "department": "department_name"},
}  # fmt: skip

# Fields StudioHub gives as an id only: kind -> word -> (the id's field, the kind it names, that kind's word).
THROUGH: dict[str, dict[str, tuple[str, str, str]]] = {
    "sequences": {"episode": ("episode_id", "episodes", "code")},
    "shots": {"episode": ("episode_id", "episodes", "code")},
    "tasks": {"sequence": ("shot_id", "shots", "sequence"), "episode": ("shot_id", "shots", "episode")},
}

# Whose a record is: kind -> word -> the person's id. "Me" goes by it, since two people can share a name.
WHOSE: dict[str, dict[str, str]] = {
    "projects": {"supervisor": "supervisor_id", "coordinator": "coordinator_id"},
    "sequences": {"lead": "lead_artist_id"},
    "tasks": {"assignee": "assignee_id", "reviewer": "reviewer_id"},
    "versions": {"artist": "artist_id", "reviewer": "task_reviewer_id"},
}

# Described as text, but a figure (``"7.50"``).
FIGURES = {"logged_hours", "estimated_hours"}

ABOUT = {
    ("tasks", "on"): "the code of the shot or asset it is for",
    ("tasks", "on_kind"): "Shot or Asset",
    ("versions", "on"): "the code of the shot or asset",
}


@dataclass(frozen=True, slots=True)
class Field:
    word: str
    api: str
    type: str  # text, date, number


def cut(description: dict[str, Any]) -> dict[str, dict[str, str]]:
    """The allowed fields' types out of StudioHub's whole description. A field it no longer has stops here."""
    schemas = description["components"]["schemas"]

    def resolved(schema: dict[str, Any]) -> dict[str, Any]:
        while "$ref" in schema or "allOf" in schema:
            schema = schemas[(schema if "$ref" in schema else schema["allOf"][0])["$ref"].rsplit("/", 1)[-1]]
        return schema

    found: dict[str, dict[str, str]] = {}
    for kind, fields in ALLOWED.items():
        answer = description["paths"][f"/api/v1/{kind}/"]["get"]["responses"]["200"]["content"]["application/json"]
        row = resolved(resolved(answer["schema"])["properties"]["results"]["items"])["properties"]
        ids = [*(one[0] for one in THROUGH.get(kind, {}).values()), *WHOSE.get(kind, {}).values()]
        if missing := {*fields.values(), *ids} - row.keys():
            raise SystemExit(f"{kind}: StudioHub has no {', '.join(sorted(missing))}")
        found[kind] = {api: "number" if api in FIGURES else _type(row[api]) for api in fields.values()}
    return found


def _type(schema: dict[str, Any]) -> str:
    if schema.get("format") in {"date", "date-time"}:
        return "date"
    return "number" if schema.get("type") in {"integer", "number"} or schema.get("format") == "decimal" else "text"


@cache
def fields_of(kind: str) -> dict[str, Field]:
    types = json.loads((HERE / "records.json").read_text())[kind]
    own = {word: Field(word, api, types[api]) for word, api in ALLOWED[kind].items()}
    return own | {word: Field(word, "", "text") for word in THROUGH.get(kind, {})}


def in_words() -> str:
    lines = []
    for kind in ALLOWED:
        words = []
        for field in fields_of(kind).values():
            about = ABOUT.get((kind, field.word)) or (field.type if field.type != "text" else "")
            words.append(f"{field.word} ({about})" if about else field.word)
        lines.append(f"- {kind}: {', '.join(words)}")
    return "\n".join(lines)


if __name__ == "__main__":
    (HERE / "records.json").write_text(json.dumps(cut(json.loads(Path(sys.argv[1]).read_text())), indent=1) + "\n")
