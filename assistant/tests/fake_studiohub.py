"""
A StudioHub for the tests, with the real lists' behaviour where it matters (read from the backend on 2026-12-17):
pages of ``count``/``next``/``results``, no more than 500 rows, and each person sees their own projects only.

One thing is stricter on purpose: the real API ignores a filter it does not know, which gives a wrong number. Here
that fails the test.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

MIRAGE, GOA = "10000000-0000-4000-8000-000000000001", "10000000-0000-4000-8000-000000000002"
ANA, BO = "20000000-0000-4000-8000-000000000001", "20000000-0000-4000-8000-000000000002"

PAGING = {"page", "page_size", "ordering", "search"}
# ``GET analytics/query/`` (CR-104): like the real one, it refuses anything else, or a parameter empty or twice.
ADDED_UP = {"measure", "group_by", "project", "department", "person", "sequence", "start_date", "end_date"}
FILTERS = {
    "projects": {"status"},
    "sequences": {"project_id"},
    "episodes": {"project_id"},
    "assets": {"project_id"},
    "shots": {"project_id", "status", "sequence_id"},
    "tasks": {"project_id", "status", "priority", "department", "assignee_id", "shot_id"},
    "versions": {"project_id", "status", "task_department", "to_review", "task_id", "entity_type", "entity_id"},
    "departments": set(),
    "people": {"has_user"},
}


def _id(n: int) -> str:
    return f"30000000-0000-4000-8000-{n:012d}"


def _task(n: int, code: str, status: str, department: str, who: str | None, due: str | None, **more: Any) -> dict:
    names = {ANA: "Ana Iyer", BO: "Bo Rao"}
    return {"id": _id(n), "code": code, "title": f"{department} work", "project_id": MIRAGE, "status": status,
            "department": department, "assignee_id": who, "assignee_name": names.get(who, ""), "reviewer_name": "",
            "priority": "Medium", "due_date": due, "shot_id": _id(1), "logged_hours": "0.00", **more}  # fmt: skip


def data() -> dict[str, list[dict[str, Any]]]:
    return {
        "projects": [
            {"id": MIRAGE, "code": "MIRAGE", "name": "Mirage", "status": "In Progress"},
            {"id": GOA, "code": "GOA", "name": "Goa Nights", "status": "In Progress"},
        ],
        "sequences": [{"id": _id(50), "code": "SQ010", "name": "Opening", "project_id": MIRAGE, "status": "In Progress"}],
        "episodes": [],
        "assets": [{"id": _id(60), "code": "AST001", "name": "Castle Gate", "project_id": MIRAGE, "status": "Approved"}],
        "shots": [
            {"id": _id(1), "code": "SH010", "name": "Gate", "project_id": MIRAGE, "status": "Approved", "sequence_id": _id(50), "sequence_code": "SQ010"},
            {"id": _id(2), "code": "SH020", "name": "", "project_id": MIRAGE, "status": "On Hold", "sequence_id": _id(50), "sequence_code": "SQ010"},
            {"id": _id(3), "code": "SH030", "name": "", "project_id": MIRAGE, "status": "Approved", "sequence_id": None, "sequence_code": ""},
            {"id": _id(4), "code": "GO010", "name": "", "project_id": GOA, "status": "Approved", "sequence_id": None, "sequence_code": ""},
        ],
        "tasks": [
            _task(11, "SH010_COMP", "In Progress", "Compositing", ANA, "2020-01-02"),
            _task(12, "SH010_LGT", "Approved", "Lighting", BO, "2020-01-01"),
            _task(13, "SH010_FX", "Not Started", "FX", BO, "2020-01-03", priority="Critical"),
            _task(14, "SH020_COMP", "Retake", "Compositing", ANA, "2999-01-01", shot_id=_id(2)),
            _task(15, "SH020_FX", "Not Started", "FX", None, None, shot_id=_id(2)),
            _task(16, "GO010_COMP", "In Progress", "Compositing", BO, "2020-01-01", project_id=GOA, shot_id=_id(4)),
        ],
        "versions": [
            {"id": _id(21), "code": "SH010_COMP_v001", "project_id": MIRAGE, "status": "Retake", "task_id": _id(11), "task_department": "Compositing", "entity_type": "", "entity_id": "", "created_at": "2026-12-01T00:00:00Z"},
            {"id": _id(22), "code": "SH010_COMP_v002", "project_id": MIRAGE, "status": "Pending Review", "task_id": _id(11), "task_department": "Compositing", "entity_type": "", "entity_id": "", "created_at": "2026-12-02T00:00:00Z", "reviewer": ANA},
        ],
        "departments": [{"id": _id(70 + n), "name": name} for n, name in enumerate(("Compositing", "Lighting", "FX"))],
        "people": [
            {"id": _id(81), "name": "Ana Iyer", "full_name": "Ana Iyer", "user": ANA, "department_name": "Compositing"},
            {"id": _id(82), "name": "Bo Rao", "full_name": "Bo Rao", "user": BO, "department_name": "FX"},
            {"id": _id(83), "name": "Bo Sen", "full_name": "Bo Sen", "user": None, "department_name": ""},
        ],
    }  # fmt: skip


class FakeStudioHub:
    """``people``: token -> what ``auth/me`` says, with ``sees``, the projects open to them."""

    def __init__(self) -> None:
        self.data = data()
        self.people = {
            "ana": {"id": ANA, "full_name": "Ana Iyer", "email": "Ana@example.test", "permissions": ["assistant.use"], "project_memberships": [], "sees": {MIRAGE, GOA}},
            "bo": {"id": BO, "full_name": "Bo Rao", "email": "bo@example.test", "permissions": ["assistant.use"], "project_memberships": [], "sees": {MIRAGE}},
        }  # fmt: skip
        self.requests: list[httpx.Request] = []
        self.answers: dict[str, httpx.Response] = {}
        # What ``analytics/query/`` answers, over an empty answer; the tests set the figures.
        self.added_up: dict[str, Any] = {}

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert request.method == "GET", "phase 2 only reads"
        me = self.people.get(request.headers["authorization"].removeprefix("Bearer "))
        if me is None:
            return httpx.Response(401, json={"detail": "bad token"})
        path = request.url.path.removeprefix("/api/v1/")
        if path in self.answers:
            return self.answers[path]
        if path == "auth/me/":
            return httpx.Response(200, json={key: value for key, value in me.items() if key != "sees"})
        if path == "analytics/query/":
            return httpx.Response(200, json=self._added_up(request))
        kind, _, one = path.strip("/").partition("/")
        params = dict(request.url.params)
        unknown = params.keys() - FILTERS[kind] - PAGING
        assert not unknown, f"{kind}/ has no filter {unknown}"
        rows = [row for row in self.data[kind] if (row["id"] if kind == "projects" else row.get("project_id", MIRAGE)) in me["sees"]]  # fmt: skip
        if one:
            found = [row for row in rows if row["id"] == one]
            return httpx.Response(200, json=found[0]) if found else httpx.Response(404, json={"detail": "none"})
        return httpx.Response(200, json=self._page(rows, params, me["id"]))

    def _added_up(self, request: httpx.Request) -> dict[str, Any]:
        items = request.url.params.multi_items()
        params = dict(items)
        assert len(items) == len(params), "a parameter given twice"
        assert params.keys() <= ADDED_UP and "measure" in params, f"analytics/query/ has no {params.keys() - ADDED_UP}"
        assert all(value.strip() for value in params.values()), "an empty parameter is a 400"
        hours = params["measure"] == "hours"
        empty = {
            "measure": params["measure"], "group_by": params.get("group_by", "none"), "unit": "hours" if hours else "count",
            "own_only": False, "filters": {}, "time_zone": "UTC", "as_of": "2026-12-17T10:00:00Z", "since": None,
            "total": "0.00" if hours else 0, "groups": [], "more": 0, **({"pending": "0.00"} if hours else {}),
        }  # fmt: skip
        return {**empty, **self.added_up}

    @staticmethod
    def _page(rows: list[dict], params: dict[str, str], me: str) -> dict[str, Any]:
        for key, value in params.items():
            if key == "search":
                rows = [row for row in rows if any(value.casefold() in str(row.get(k, "")).casefold() for k in ("code", "name", "title"))]  # fmt: skip
            elif key == "to_review":
                rows = [row for row in rows if row.get("reviewer") == me and row["status"] == "Pending Review"]
            elif key == "has_user":
                rows = [row for row in rows if row["user"]]
            elif key not in PAGING:
                rows = [row for row in rows if str(row.get(key)).casefold() == value.casefold()]
        for term in reversed([one for one in params.get("ordering", "").split(",") if one]):
            key = term.lstrip("-")
            rows = sorted(rows, key=lambda row: (row.get(key) is None, str(row.get(key))), reverse=term.startswith("-"))
        size, page = min(int(params.get("page_size", 25)), 500), int(params.get("page", 1))
        assert re.fullmatch(r"\d+", params.get("page", "1"))
        more = len(rows) > page * size
        return {"count": len(rows), "next": "more" if more else None, "previous": None, "results": rows[(page - 1) * size : page * size]}  # fmt: skip
