"""
Which project and task a farm job belongs to (docs/sync CR-111, Q-111-1 as amended 2026-12-30).

Three rules, in this order; the first that names one task wins, else the first that names a project:

1. ``farm_shot``: the farm's own project, sequence, shot and step (Muster's Shot field ``gro/100/0230/Lighting``, or
   the job's name). The project is the live one with that code; the shot is its one live shot whose code is the
   shot, or ``<PROJECT>_<sequence>_<shot>``, or whose name is the shot, in the sequence whose code is the sequence,
   or ``<PROJECT>_<sequence>``, or whose name is it; the task is that shot's one live task whose department, task
   type code or task type name is the step. Case is ignored throughout;
2. ``work_folder``: the scene file lies under the project's work root and fits its work-folder pattern (CR-82);
3. ``render_folder``: the output folder lies under the project's review folder and fits its render-folder pattern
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

from apps.production.models import Project, Shot, Task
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


def _find_shot(project_id: Any, project_code: str, sequence: str, shot: str) -> Any | None:
    """The one live shot of the project the farm's sequence and shot name, or ``None``."""
    named = Q(code__iexact=shot) | Q(name__iexact=shot)
    if sequence:
        named |= Q(code__iexact=f"{project_code}_{sequence}_{shot}")
    shots = Shot.objects.filter(named, project_id=project_id, is_deleted=False)
    if sequence:
        shots = shots.filter(
            Q(sequence__code__iexact=sequence)
            | Q(sequence__code__iexact=f"{project_code}_{sequence}")
            | Q(sequence__name__iexact=sequence)
        )
    found = list(shots.values_list("id", flat=True).distinct()[:2])
    return found[0] if len(found) == 1 else None


def _find_step_task(shot_id: Any, step: str) -> Any | None:
    """The one live task of the shot whose department, task type code or task type name is ``step``."""
    tasks = Task.objects.filter(shot_id=shot_id, is_deleted=False).filter(
        Q(department__iexact=step)
        | Q(task_type__code__iexact=step)
        | Q(task_type__name__iexact=step)
    )
    found = list(tasks.values_list("id", flat=True).distinct()[:2])
    return found[0] if len(found) == 1 else None


class RenderJobLinker:
    def __init__(self) -> None:
        self._paths = work_paths()
        self._rules: list[_Rule] = []
        #: live projects by upper-case code: (id, code)
        self._projects: dict[str, tuple[Any, str]] = {}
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
            self._projects.setdefault(project.code.upper(), (project.id, project.code))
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

    def _by_farm_shot(self, project: str, sequence: str, shot: str, step: str) -> Link | None:
        found = self._projects.get((project or "").strip().upper())
        if found is None:
            return None
        project_id, project_code = found
        sequence, shot, step = (sequence or "").strip(), (shot or "").strip(), (step or "").strip()
        task_id = None
        if (
            shot
            and step
            and (shot_id := _find_shot(project_id, project_code, sequence, shot)) is not None
        ):
            task_id = _find_step_task(shot_id, step)
        return Link(project_id, task_id, LinkRule.FARM_SHOT)

    def link(
        self,
        *,
        scene_file: str,
        output_folder: str,
        farm_project: str = "",
        farm_sequence: str = "",
        farm_shot: str = "",
        farm_department: str = "",
    ) -> Link | None:
        """The job's project and task (see the module), or ``None`` when no rule fits."""
        project_only = self._by_farm_shot(farm_project, farm_sequence, farm_shot, farm_department)
        if project_only is not None and project_only.task_id is not None:
            return project_only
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
