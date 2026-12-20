"""
A StudioHub for the tests, with the real lists' behaviour where it matters (read from the backend on 2026-12-17):
pages of ``count``/``next``/``results``, no more than 500 rows, and each person sees their own projects only.

One thing is stricter on purpose: the real API ignores a filter it does not know, which gives a wrong number. Here
that fails the test.

Changes (phase 4): a task's ``PATCH`` (status, assignee), ``POST timelogs/`` and a project note, each kept in
``writes``. Bulk updates and creates as ``apps/production/api/viewsets/bulk.py`` answers them: a dry run writes nothing,
and an atomic batch with a row in ``refuse_rows`` (code -> message) writes nothing either. ``refuse`` answers a change with StudioHub's refusal, and ``lose`` drops the answer to one, made or not.
"""

from __future__ import annotations

import itertools
import json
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
    "sequences": {"project_id", "episode_id"},
    "episodes": {"project_id"},
    "assets": {"project_id"},
    "shots": {"project_id", "status", "sequence_id"},
    "tasks": {"project_id", "status", "priority", "department", "assignee_id", "shot_id", "entity_id"},
    "versions": {"project_id", "status", "task_department", "to_review", "task_id", "entity_type", "entity_id"},
    "departments": set(),
    "people": {"has_user"},
}


def _id(n: int) -> str:
    return f"30000000-0000-4000-8000-{n:012d}"


BULK = re.compile(r"(tasks|shots|assets|sequences|episodes)/(bulk-update|bulk-create|check-existence)/")
TYPES = {"comp": "Compositing", "lighting": "Lighting", "fx": "FX", "roto": "Roto"}
NAMES = {ANA: "Ana Iyer", BO: "Bo Rao"}
NOTES = re.compile(r"/api/organizations/projects/([0-9a-f-]{36})/notes/")


def _task(n: int, code: str, status: str, department: str, who: str | None, due: str | None, **more: Any) -> dict:
    task = {"id": _id(n), "code": code, "title": f"{department} work", "project_id": MIRAGE, "status": status,
            "department": department, "assignee_id": who, "assignee_name": NAMES.get(who, ""), "reviewer_name": "",
            "priority": "Medium", "due_date": due, "shot_id": _id(1), "logged_hours": "0.00", **more}  # fmt: skip
    return {"entity_type": "Shot", "entity_id": task["shot_id"], **task}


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
            {"id": _id(21), "code": "SH010_COMP_v001", "project_id": MIRAGE, "status": "Retake", "task_id": _id(11), "task_department": "Compositing", "entity_type": "", "entity_id": "", "created_at": "2026-12-01T00:00:00Z", "artist_id": BO, "artist_name": "Bo Rao"},
            {"id": _id(22), "code": "SH010_COMP_v002", "project_id": MIRAGE, "status": "Pending Review", "task_id": _id(11), "task_department": "Compositing", "entity_type": "", "entity_id": "", "created_at": "2026-12-02T00:00:00Z", "reviewer": ANA, "artist_id": ANA, "artist_name": "Ana Iyer"},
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
            "ana": {"id": ANA, "full_name": "Ana Iyer", "email": "Ana@example.test", "permissions": ["assistant.use", "task.update", "timelog.create", "note.create"], "project_memberships": [], "sees": {MIRAGE, GOA}},
            "bo": {"id": BO, "full_name": "Bo Rao", "email": "bo@example.test", "permissions": ["assistant.use"], "project_memberships": [], "sees": {MIRAGE}},
        }  # fmt: skip
        self.requests: list[httpx.Request] = []
        self.new_ids = itertools.count(1)
        self.answers: dict[str, httpx.Response] = {}
        # What ``analytics/query/`` answers, over an empty answer; the tests set the figures.
        self.added_up: dict[str, Any] = {}
        # Changes: each one made, StudioHub's refusal by path, and paths whose answer never comes back.
        self.writes: list[tuple[str, str, dict[str, Any]]] = []
        self.refuse: dict[str, httpx.Response] = {}
        self.refuse_rows: dict[str, str] = {}
        self.refuse_field: str | None = None
        self.lose: dict[str, bool] = {}  # path -> whether the change is made before the answer is lost

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        me = self.people.get(request.headers["authorization"].removeprefix("Bearer "))
        if me is None:
            return httpx.Response(401, json={"detail": "bad token"})
        if request.method != "GET":
            return self._change(request, me)
        path = request.url.path.removeprefix("/api/v1/")
        if path in self.answers:
            return self.answers[path]
        if path == "auth/me/":
            return httpx.Response(200, json={key: value for key, value in me.items() if key != "sees"})
        if path == "platform/master-data/task-types":
            return httpx.Response(200, json=[{"id": _id(400 + n), "code": code, "name": name, "status": "active"} for n, (code, name) in enumerate(TYPES.items())])  # fmt: skip
        if path == "platform/master-data/asset-types":
            return httpx.Response(200, json=[{"id": _id(450), "code": "prop", "name": "Prop", "status": "active"}])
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

    def _change(self, request: httpx.Request, me: dict[str, Any]) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v1/")
        body = json.loads(request.content)
        if path in self.refuse:
            return self.refuse[path]
        if path in self.lose and not self.lose[path]:
            raise httpx.ReadTimeout("lost", request=request)
        if bulk := BULK.fullmatch(path):
            answer = self._bulk(*bulk.groups(), body, me)
            if answer.get("committed"):
                self.writes.append((request.method, request.url.path, body))
                if path in self.lose:
                    raise httpx.ReadTimeout("lost after the change", request=request)
            return httpx.Response(200, json=answer)
        task = re.fullmatch(r"tasks/([0-9a-f-]{36})/", path)
        if request.method == "PATCH" and task:
            found = [row for row in self.data["tasks"] if row["id"] == task[1] and row["project_id"] in me["sees"]]
            if not found:
                return httpx.Response(404, json={"detail": "none"})
            assert body.keys() <= {"status", "assignee"}, f"tasks/ is not changed through {body.keys()}"
            if "assignee" in body:
                found[0].update(assignee_id=body["assignee"], assignee_name=self._name(body["assignee"]))
            found[0].update({key: value for key, value in body.items() if key == "status"})
            made = found[0]
        elif request.method == "POST" and path == "timelogs/":
            assert body.keys() <= {"task_id", "duration_hours", "date", "notes"}
            made = {"id": _id(900 + len(self.writes)), "person_id": me["id"], "status": "Submitted", **body}
        elif request.method == "POST" and NOTES.fullmatch(request.url.path):
            assert NOTES.fullmatch(request.url.path)[1] in me["sees"]
            assert body.keys() <= {"subject", "body", "category", "task_id", "links"} and body["subject"]
            made = {"id": _id(950 + len(self.writes)), **body}
        else:
            raise AssertionError(f"no change {request.method} {request.url.path}")
        self.writes.append((request.method, request.url.path, body))
        if path in self.lose:
            raise httpx.ReadTimeout("lost after the change", request=request)
        return httpx.Response(200 if request.method == "PATCH" else 201, json=made)

    def _bulk(self, kind: str, what: str, body: dict[str, Any], me: dict[str, Any]) -> dict[str, Any]:
        assert body["project_id"] in me["sees"]
        rows = [row for row in self.data[kind] if row["project_id"] == body["project_id"]]
        codes = {row["code"].upper(): row for row in rows}
        if what == "check-existence":
            return {
                "items": [{"code": code, "state": "EXISTS" if code in codes else "NEW"} for code in body["codes"]],
                "results": [{"index": n, "id": codes.get(code, {}).get("id")} for n, code in enumerate(body["codes"])],
            }
        assert body.keys() == {"project_id", "items", "dry_run", "atomic"} and 0 < len(body["items"]) <= 500
        project = next(row["code"] for row in self.data["projects"] if row["id"] == body["project_id"])
        results, changes = [], []
        for index, item in enumerate(body["items"]):
            if what == "bulk-update":
                assert item.keys() <= (
                    {
                        "id",
                        "status",
                        "name",
                        "title",
                        "description",
                        "assignee",
                        "priority",
                        "due_date",
                        "estimated_hours",
                        "sequence_id",
                        "episode_id",
                        "task_type_id",
                        "frame_in",
                        "frame_out",
                        "handle_frames",
                        "air_date",
                        "season_number",
                    }
                )
                row = next((row for row in rows if row["id"] == item["id"]), None)
                code, error = (row["code"], None) if row else (None, "Not found.")
                new = {key: value for key, value in item.items() if key not in {"id", "assignee"}}
                if "estimated_hours" in new:
                    new["estimated_hours"] = f"{new['estimated_hours']:.2f}"  # as StudioHub answers it
                changes.append((row, new))
                if row and "assignee" in item:
                    changes.append(
                        (row, {"assignee_id": item["assignee"], "assignee_name": self._name(item["assignee"])})
                    )
            else:
                assert item.keys() == {"code", "data"}
                code, error = item["code"], None
                if code in codes:
                    error = "A record with this code already exists."
                elif not code.startswith(f"{project}_"):
                    error = f"The code must start with {project}_."
                new_id = f"{next(self.new_ids):08d}-0000-4000-8000-000000000000"
                changes.append((None, {"id": new_id, "code": code, "project_id": body["project_id"], "status": "Not Started", **item["data"]}))  # fmt: skip
            error = self.refuse_rows.get(code, error)
            results.append({"index": index, "id": None, "code": code, "success": error is None, "error": error})
        errors = [
            {"row": row["index"], "field": self.refuse_field, "message": row["error"]}
            for row in results
            if row["error"]
        ]
        committed = not body["dry_run"] and not (body["atomic"] and errors)
        for row, values in changes if committed else []:
            row.update(values) if row else self.data[kind].append(self._whole(kind, values))
        if committed and what == "bulk-create":
            for row, (_, values) in zip(results, changes, strict=True):
                row["id"] = values["id"]  # only a batch that was written says the new ids
        return {
            "results": results, "errors": errors, "successful": len(results) - len(errors), "failed": len(errors),
            "dry_run": body["dry_run"], "atomic": body["atomic"], "committed": committed,
        }  # fmt: skip

    def _whole(self, kind: str, values: dict[str, Any]) -> dict[str, Any]:
        """A new record as the lists answer it: with the codes of what it stands on, which has to exist."""

        def of(other: str, one: str) -> dict[str, Any]:
            return next(row for row in self.data[other] if row["id"] == one)

        if kind == "shots" and (sequence := values.get("sequence_id")):
            return {"sequence_code": of("sequences", sequence)["code"], "episode_id": of("sequences", sequence).get("episode_id"), **values}  # fmt: skip
        if kind == "sequences" and (episode := values.get("episode_id")):
            of("episodes", episode)
        if kind == "tasks":
            about = of("shots" if values["entity_type"] == "Shot" else "assets", values["entity_id"])
            who = values.pop("assignee", None)
            return {"entity_code": about["code"], "shot_id": about["id"] if values["entity_type"] == "Shot" else None, "department": "", "assignee_id": who, "assignee_name": self._name(who), "priority": "Medium", "due_date": None, **values}  # fmt: skip
        return values

    def _name(self, who: str | None) -> str:
        return next((row["full_name"] for row in self.data["people"] if row["user"] == who), "") if who else ""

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
