"""
The renders waiting in a task's folder on studio storage (docs/sync CR-84, D-60).

``Project.render_folder`` is a pattern of codes under the project's review folder; filled with the task's codes it
names one folder, which is read with the folders below it (``MAX_DEPTH`` levels, ``MAX_ENTRIES`` entries) and nothing
else. What the review worker can make a copy from is kept: movies and stills (``detect.ALLOWED_EXTENSIONS``) and
numbered frames of the sequence formats (``sequence.EXTENSIONS``), grouped into one sequence per name pattern. The
newest come first (Q-84-2: modification time, a sequence's being its newest frame's), at most ``MAX_RENDERS``
(Q-84-3). Paths are relative to the review folder, as ``POST tasks/{id}/submit/`` takes them; the folder, the mount and
any server path never leave this module (Q-RP-86). No file is opened.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from django.conf import settings

from apps.core.utils.paths import PathRuleError, resolve_mount
from apps.production.transcode import detect
from apps.production.transcode import sequence as frames
from apps.production.validators import review_source
from apps.production.validators.work_folder import task_values, work_paths

#: folders below the task's folder that are read (the folder itself is level 0)
MAX_DEPTH = 3
#: directory entries read in all, files and folders
MAX_ENTRIES = 2000
#: renders answered, the newest first
MAX_RENDERS = 10

#: what the worker makes of a movie or still, by extension
KIND_OF = {
    ext: container.kind for container in detect.CONTAINERS.values() for ext in container.extensions
}
#: ``<stem><. _ -><digits>`` with the separator kept in the stem
_NUMBERED = re.compile(r"(?s)(.+[._-])([0-9]{1,8})")


@dataclass
class _Sequence:
    folder: str
    stem: str
    width: int
    extension: str
    numbers: set[int] = field(default_factory=set)
    newest: float = 0.0


def unavailable() -> dict[str, Any]:
    return {"available": False, "truncated": False, "renders": []}


def _when(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=UTC).isoformat().replace("+00:00", "Z")


def _join(*parts: str) -> str:
    return "/".join(part for part in parts if part)


def task_folder(task: Any) -> tuple[str, str] | None:
    """``(mount, path of the task's folder relative to the review folder)``, or ``None`` when it cannot be read."""
    project = task.project
    where = review_source.project_folder(project)
    pattern = (getattr(project, "render_folder", "") or "").strip()
    if not settings.REVIEW_MEDIA_ENABLED or where is None or not pattern:
        return None
    root, _folder = where
    if not review_source.root_listed(root):
        return None
    filled = work_paths().fill(pattern, task_values(task))
    if filled is None:
        return None
    return settings.PUBLISHING_STORAGE_MOUNTS[root], filled


def list_renders(task: Any) -> dict[str, Any]:
    """``{"available", "truncated", "renders"}`` for ``task`` (see the module)."""
    found = task_folder(task)
    if found is None:
        return unavailable()
    mount, filled = found
    folder = review_source.project_folder(task.project)
    assert folder is not None
    try:
        base = resolve_mount(mount, f"{folder[1]}/{filled}")
    except PathRuleError:
        return unavailable()
    real_mount = Path(os.path.realpath(mount))

    singles: list[dict[str, Any]] = []
    sequences: dict[tuple[str, str, int, str], _Sequence] = {}
    seen = 0
    truncated = False
    pending: list[tuple[Path, str, int]] = [(base, "", 0)] if base.is_dir() else []
    while pending:
        directory, relative, depth = pending.pop(0)
        try:
            with os.scandir(directory) as entries:
                listed = sorted(entries, key=lambda e: e.name)
        except OSError:
            continue
        for entry in listed:
            if seen >= MAX_ENTRIES:
                truncated = True
                break
            seen += 1
            if entry.is_dir(follow_symlinks=False):
                if depth < MAX_DEPTH:
                    pending.append((Path(entry.path), _join(relative, entry.name), depth + 1))
                else:
                    truncated = True
                continue
            if entry.is_symlink():
                target = Path(os.path.realpath(entry.path))
                if not target.is_relative_to(real_mount) or not target.is_file():
                    continue
            elif not entry.is_file(follow_symlinks=False):
                continue
            extension = detect.extension_of(entry.name)
            numbered = (
                _NUMBERED.fullmatch(entry.name[: -(len(extension) + 1)]) if extension else None
            )
            try:
                modified = entry.stat().st_mtime
            except OSError:
                continue
            if numbered and frames.format_for(extension) is not None:
                stem, digits = numbered.group(1), numbered.group(2)
                key = (relative, stem, len(digits), extension)
                run = sequences.setdefault(key, _Sequence(relative, stem, len(digits), extension))
                run.numbers.add(int(digits))
                run.newest = max(run.newest, modified)
            elif extension in KIND_OF:
                singles.append(
                    {
                        "path": _join(filled, relative, entry.name),
                        "name": entry.name,
                        "kind": KIND_OF[extension],
                        "first_frame": None,
                        "last_frame": None,
                        "frames": None,
                        "missing": None,
                        "modified": modified,
                    }
                )
        if truncated and seen >= MAX_ENTRIES:
            break

    for run in sequences.values():
        first, last = min(run.numbers), max(run.numbers)
        name = f"{run.stem}%0{run.width}d.{run.extension}"
        singles.append(
            {
                "path": _join(filled, run.folder, name),
                "name": name,
                "kind": "sequence",
                "first_frame": first,
                "last_frame": last,
                "frames": len(run.numbers),
                "missing": last - first + 1 - len(run.numbers),
                "modified": run.newest,
            }
        )
    singles.sort(key=lambda r: (-r["modified"], r["path"]))
    renders = [
        {**{k: v for k, v in r.items() if k != "modified"}, "modified_at": _when(r["modified"])}
        for r in singles[:MAX_RENDERS]
    ]
    return {"available": True, "truncated": truncated, "renders": renders}
