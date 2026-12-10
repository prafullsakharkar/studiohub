"""
What the panel does with StudioHub, without Qt: the same routes My Work and Submit for review use.

A token needs ``task.view`` (the lists, a task and its work folder), ``task.update`` (starting a task) and
``version.create`` with ``task.update`` (the renders and submitting). Who the artist is comes from
``identity/users/me/``: the browser's ``auth/me`` takes a signed-in session only.
"""

from __future__ import annotations

import os
import subprocess
import sys

from studiohub_panel.api import ApiError, Client

#: My Work's sections, by task status (``modules/production/work/MyWorkPage.tsx``).
SECTIONS = (
    ("fix", "Fix first", "Retake"),
    ("working", "Working on", "In Progress"),
    ("next", "Up next", "Not Started"),
    ("waiting", "Waiting for review", "Pending Review"),
)
PAGE_SIZE = 50
#: A task in one of these may be submitted (``SubmissionService``'s working statuses).
SUBMITTABLE = ("Not Started", "In Progress", "Retake")


def me(client: Client) -> dict:
    return client.get("/api/v1/identity/users/me/")


def my_work(client: Client, user_id: str, search: str = "") -> list:
    """``[{"key", "title", "status", "tasks", "more"}]``, each section by due date, at most ``PAGE_SIZE`` tasks."""
    sections = []
    for key, title, status in SECTIONS:
        params = {"assignee_id": user_id, "status": status, "ordering": "due_date", "page_size": PAGE_SIZE}
        if search.strip():
            params["search"] = search.strip()
        page = client.get("/api/v1/tasks/", params)
        tasks = page.get("results", []) if isinstance(page, dict) else list(page or [])
        count = page.get("count", len(tasks)) if isinstance(page, dict) else len(tasks)
        sections.append({"key": key, "title": title, "status": status, "tasks": tasks, "more": max(0, count - len(tasks))})
    return sections


def task(client: Client, task_id: str) -> dict:
    """The task with its ``work_path`` (``{"linux", "windows", "mac"}`` or ``None``)."""
    return client.get(f"/api/v1/tasks/{task_id}/")


def os_key(platform: str | None = None) -> str:
    platform = platform or sys.platform
    if platform.startswith("win"):
        return "windows"
    if platform == "darwin":
        return "mac"
    return "linux"


def work_folder(detail: dict, platform: str | None = None) -> str:
    """This computer's path to the task's work folder; ``""`` when the project names none for it."""
    paths = detail.get("work_path") or {}
    return paths.get(os_key(platform)) or ""


def start(client: Client, task_id: str) -> dict:
    """Not Started to In Progress; the server allows it on the caller's own task only (CR-81)."""
    return client.patch(f"/api/v1/tasks/{task_id}/", {"status": "In Progress"})


def renders(client: Client, task_id: str) -> dict:
    """``{"available", "truncated", "renders": [{"path", "name", "kind", "first_frame", "last_frame", …}]}``, newest first."""
    return client.get(f"/api/v1/tasks/{task_id}/renders/")


def submit(client: Client, task_id: str, render: dict, notes: str = "") -> dict:
    """
    The render (a ``renders`` row) as a new version, the task to Pending Review. 202 with the version, whose review copy
    is made afterwards; a sequence sends its frame range.
    """
    body: dict = {"path": render["path"]}
    if render.get("first_frame") is not None and render.get("last_frame") is not None:
        body["first_frame"] = render["first_frame"]
        body["last_frame"] = render["last_frame"]
    if notes.strip():
        body["notes"] = notes.strip()
    return client.post(f"/api/v1/tasks/{task_id}/submit/", body)


def render_label(render: dict) -> str:
    """``comp_v002.%04d.exr (1001-1048, 48 frames, 2 missing)`` or ``comp_v001.mov``."""
    label = render.get("name") or render.get("path", "")
    if render.get("first_frame") is not None and render.get("last_frame") is not None:
        extra = "{}-{}".format(render["first_frame"], render["last_frame"])
        if render.get("frames"):
            extra += ", {} frames".format(render["frames"])
        if render.get("missing"):
            extra += ", {} missing".format(render["missing"])
        label += " (" + extra + ")"
    return label


def open_folder(path: str, platform: str | None = None) -> None:
    """Open the folder in the file browser; an :class:`ApiError` when this computer cannot see it."""
    if not path or not os.path.isdir(path):
        raise ApiError(0, "folder_missing", "{} cannot be found from this computer.".format(path or "The work folder"))
    key = os_key(platform)
    if key == "windows":
        # a folder the server named, opened by the OS, never run
        os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606
    elif key == "mac":
        subprocess.Popen(["open", path])  # noqa: S603, S607
    else:
        subprocess.Popen(["xdg-open", path])  # noqa: S603, S607


def error_text(error: Exception) -> str:
    if isinstance(error, ApiError):
        if error.code == "not_your_task":
            return "This task is not yours."
        if error.code == "credential_scope_not_applicable" or error.status == 403:
            return error.message + " The token may lack a permission: make one with the Token for the DCC panel button."
        return error.message
    return str(error)


def describe(row: dict) -> str:
    """A task's line: ``DCC_SH0010_COMP · Comp · DCC_SH0010 · due 2026-12-12``."""
    parts = [row.get("code", ""), row.get("title", "")]
    if row.get("entity_code"):
        parts.append(row["entity_code"])
    if row.get("due_date"):
        parts.append("due " + str(row["due_date"]))
    return " · ".join(p for p in parts if p)
