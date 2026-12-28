"""
A project's work folder on studio storage (docs/sync CR-82, D-58).

One storage root and one pattern in the publishing pattern language, codes only (``{project}``, ``{episode}``,
``{sequence}``, ``{shot}``, ``{asset}``, ``{asset_type}``, ``{task}``, ``{department}``); both blank switches it off.
Publishing owns the roots and the language, so the checks and the filling go through its provider
``publishing.work_paths`` (X-05).
"""

from __future__ import annotations

from typing import Any, Protocol, cast

from rest_framework.exceptions import ValidationError

from apps.core import providers

WORK_PATHS = "publishing.work_paths"


class WorkPaths(Protocol):
    def root_errors(self, root: str) -> list[str]: ...
    def pattern_errors(self, pattern: str) -> list[str]: ...
    def root_paths(self, root: str) -> dict[str, str] | None: ...
    def fill(self, pattern: str, values: dict[str, str | None]) -> str | None: ...
    def read(self, pattern: str, folder: str) -> dict[str, str] | None: ...


def work_paths() -> WorkPaths:
    provider = providers.get(WORK_PATHS)
    if provider is None:
        raise RuntimeError(f"The {WORK_PATHS} provider is not registered.")
    return cast(WorkPaths, provider)


def clean_work_folder(attrs: dict[str, Any], instance: Any | None = None) -> dict[str, Any]:
    """
    Check ``work_root`` and ``work_folder`` on a project write. Both blank switches it off; one needs the other.
    A root is checked when it is written, so a stored root that was retired survives other writes (its tasks then
    show no folder).
    """
    if "work_root" not in attrs and "work_folder" not in attrs:
        return attrs
    root = (attrs.get("work_root", getattr(instance, "work_root", "")) or "").strip().upper()
    pattern = (
        (attrs.get("work_folder", getattr(instance, "work_folder", "")) or "").strip().strip("/")
    )
    if not root and not pattern:
        attrs["work_root"], attrs["work_folder"] = "", ""
        return attrs
    errors: dict[str, list[str]] = {}
    if not root:
        errors["work_root"] = ["A work folder needs its storage root."]
    elif "work_root" in attrs and (root_errors := work_paths().root_errors(root)):
        errors["work_root"] = root_errors
    if not pattern:
        errors["work_folder"] = [
            "Name the folder on the root, such as {project}/{sequence}/{shot}/{department}."
        ]
    elif pattern_errors := work_paths().pattern_errors(pattern):
        errors["work_folder"] = pattern_errors
    if errors:
        raise ValidationError(errors)
    attrs["work_root"], attrs["work_folder"] = root, pattern
    return attrs


def clean_render_folder(attrs: dict[str, Any]) -> dict[str, Any]:
    """
    Check ``render_folder`` on a project write (CR-84): a pattern of codes under the review folder, blank = off.
    The same checks as the work folder's pattern; the review folder itself is checked by its own rule.
    """
    if "render_folder" not in attrs:
        return attrs
    pattern = (attrs.get("render_folder") or "").strip().strip("/")
    if pattern and (errors := work_paths().pattern_errors(pattern)):
        raise ValidationError({"render_folder": errors})
    attrs["render_folder"] = pattern
    return attrs


def task_values(task: Any) -> dict[str, str | None]:
    """The codes of ``task`` for a work folder pattern (``None`` when the task has none), as publishing fills a version's."""
    shot = getattr(task, "shot", None)
    asset = getattr(task, "asset", None)
    sequence = getattr(shot, "sequence", None) if shot else None
    if sequence is None:
        sequence = getattr(task, "sequence", None)
    episode = getattr(shot, "episode", None) if shot else None
    if episode is None and sequence is not None:
        episode = getattr(sequence, "episode", None)
    asset_type = getattr(asset, "asset_type", None) if asset else None
    return {
        "project": task.project.code,
        "episode": getattr(episode, "code", None),
        "sequence": getattr(sequence, "code", None),
        "shot": getattr(shot, "code", None),
        "asset": getattr(asset, "code", None),
        "asset_type": getattr(asset_type, "code", None),
        "task": task.code or None,
        "department": task.department or None,
    }


def join(base: str, folder: str, system: str) -> str:
    """``folder`` (relative, ``/``-separated) under a root's path on ``system``; ``""`` when the root names none."""
    if not base:
        return ""
    if system == "windows":
        return base.rstrip("/\\") + "\\" + folder.replace("/", "\\")
    return base.rstrip("/") + "/" + folder


def task_work_path(task: Any) -> dict[str, str] | None:
    """
    The task's work folder on each OS (``linux``, ``windows``, ``mac``), or ``None`` when its project has none, its
    root is gone or inactive, or a token has no value.
    """
    project = task.project
    root, pattern = (project.work_root or "").upper(), project.work_folder or ""
    if not root or not pattern:
        return None
    provider = work_paths()
    paths = provider.root_paths(root)
    folder = provider.fill(pattern, task_values(task)) if paths is not None else None
    if paths is None or folder is None:
        return None
    return {system: join(base, folder, system) for system, base in paths.items()}
