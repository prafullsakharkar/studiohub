"""
Which project and task a farm job belongs to, read from its paths (docs/sync CR-111, Q-111-1).

Two rules, in this order; the first that names one task wins, else the first that names a project:

1. ``work_folder``: the scene file lies under the project's work root and fits its work-folder pattern (CR-82);
2. ``render_folder``: the output folder lies under the project's review folder and fits its render-folder pattern
   (CR-84).

A rule reads the codes the path gives the pattern's tokens (Publishing's ``publishing.work_paths``, which owns the
roots and the pattern language) and looks the live task up by them, case ignored. Codes that fit no task, or fit
more than one, leave the task empty: nothing is guessed. A path is compared with each operating system's path of the
root, Windows and Mac paths with case ignored and either slash, as the farm's submitter wrote it.

Built once per sync (``RenderJobLinker()``), so the projects and roots are read once.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.db.models import Q

from apps.production.models import Project, Task
from apps.production.validators.work_folder import work_paths
from apps.rendering.constants.status import LinkRule

#: the tokens that pick out the work a task is about; without one of them a path names no task
_ENTITY_TOKENS = ("task", "shot", "asset", "sequence")


@dataclass(frozen=True)
class Link:
    project_id: Any
    task_id: Any | None
    rule: str


@dataclass(frozen=True)
class _Rule:
    project_id: Any
    kind: str
    system: str
    base: str
    pattern: str


def _normalized(path: str, system: str) -> str:
    """``path`` with ``/`` separators and no trailing one, case folded where the system ignores it."""
    flat = path.strip().replace("\\", "/").rstrip("/")
    return flat if system == "linux" else flat.casefold()


def relative_to(path: str, base: str, system: str) -> str | None:
    """The part of ``path`` below ``base`` (``/``-separated, its own case), or ``None`` when it is not below it."""
    flat = path.strip().replace("\\", "/")
    compared = _normalized(flat, system)
    root = _normalized(base, system)
    if not root or not compared.startswith(root + "/"):
        return None
    return flat[len(root) + 1 :].strip("/") or None


def _find_task(project_id: Any, values: dict[str, str]) -> Any | None:
    """The one live task of the project that the codes name, or ``None`` (none, or more than one)."""
    if not any(values.get(token) for token in _ENTITY_TOKENS):
        return None
    tasks = Task.objects.filter(project_id=project_id, is_deleted=False)
    if code := values.get("task"):
        tasks = tasks.filter(code__iexact=code)
    if shot := values.get("shot"):
        tasks = tasks.filter(shot__code__iexact=shot)
    if asset := values.get("asset"):
        tasks = tasks.filter(asset__code__iexact=asset)
    if asset_type := values.get("asset_type"):
        tasks = tasks.filter(asset__asset_type__code__iexact=asset_type)
    if sequence := values.get("sequence"):
        tasks = tasks.filter(
            Q(sequence__code__iexact=sequence) | Q(shot__sequence__code__iexact=sequence)
        )
    if episode := values.get("episode"):
        tasks = tasks.filter(
            Q(shot__episode__code__iexact=episode)
            | Q(shot__sequence__episode__code__iexact=episode)
            | Q(sequence__episode__code__iexact=episode)
        )
    if department := values.get("department"):
        tasks = tasks.filter(department__iexact=department)
    found = list(tasks.values_list("id", flat=True).distinct()[:2])
    return found[0] if len(found) == 1 else None


class RenderJobLinker:
    def __init__(self) -> None:
        self._paths = work_paths()
        self._rules: list[_Rule] = []
        projects = (
            Project.objects.filter(is_deleted=False)
            .only(
                "id",
                "code",
                "work_root",
                "work_folder",
                "review_source_root",
                "review_source_folder",
                "render_folder",
            )
            .order_by("code", "id")
        )
        for project in projects:
            self._add(project.id, LinkRule.WORK_FOLDER, project.work_root, "", project.work_folder)
            self._add(
                project.id,
                LinkRule.RENDER_FOLDER,
                project.review_source_root,
                project.review_source_folder,
                project.render_folder,
            )
        # Every project's work-folder rule is tried before any render-folder rule (stable: project order is kept).
        self._rules.sort(key=lambda rule: rule.kind != LinkRule.WORK_FOLDER)

    def _add(self, project_id: Any, kind: str, root: str, folder: str, pattern: str) -> None:
        root, pattern = (root or "").strip().upper(), (pattern or "").strip().strip("/")
        if not root or not pattern:
            return
        paths = self._paths.root_paths(root)
        if paths is None:
            return
        folder = (folder or "").strip().strip("/\\")
        for system, base in paths.items():
            if base:
                self._rules.append(
                    _Rule(
                        project_id,
                        kind,
                        system,
                        f"{base.rstrip('/')}/{folder}" if folder else base,
                        pattern,
                    )
                )

    def link(self, *, scene_file: str, output_folder: str) -> Link | None:
        """The job's project and task (see the module), or ``None`` when no rule fits."""
        project_only: Link | None = None
        for rule in self._rules:
            path = scene_file if rule.kind == LinkRule.WORK_FOLDER else output_folder
            if not path:
                continue
            below = relative_to(path, rule.base, rule.system)
            if below is None:
                continue
            values = self._paths.read(rule.pattern, below)
            if values is None:
                continue
            if (task_id := _find_task(rule.project_id, values)) is not None:
                return Link(rule.project_id, task_id, rule.kind)
            project_only = project_only or Link(rule.project_id, None, rule.kind)
        return project_only
