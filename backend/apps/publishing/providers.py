"""
What Publishing offers to apps that must not import it (see ``apps.core.providers``).

* ``publishing.work_paths`` (docs/sync CR-82, D-58): Production keeps a project's work folder (a storage root's
  code and a pattern) and asks Publishing, which owns the roots and the pattern language, to check it on a write and
  to turn it into a task's folder on each OS. Rendering reads a farm job's path back into codes with it (CR-111).
"""

from __future__ import annotations

from collections.abc import Mapping

from apps.core import providers
from apps.publishing.domain.paths import PathRuleError, normalize_relative_path
from apps.publishing.domain.templates import (
    CODE_TOKENS,
    SAMPLE_VALUES,
    TemplateError,
    read,
    render,
    tokens,
)

WORK_PATHS = "publishing.work_paths"
#: the operating systems a storage root names a path for, as the response names them
SYSTEMS = (("linux", "linux_path"), ("windows", "windows_path"), ("mac", "mac_path"))


class WorkPaths:
    """A project's work folder: checked on a write, filled in for a task."""

    def root_errors(self, root: str) -> list[str]:
        """Why ``root`` cannot hold work folders (empty when it can): it must be an active storage root."""
        from apps.publishing.models import StorageRoot

        if StorageRoot.objects.filter(code=root, is_active=True, is_deleted=False).exists():
            return []
        return ["Choose an active storage root."]

    def pattern_errors(self, pattern: str) -> list[str]:
        """Why ``pattern`` cannot name a work folder (empty when it can): code tokens only, a safe relative folder."""
        try:
            found = tokens(pattern)
        except TemplateError as error:
            return [str(error)]
        others = sorted({name for name in found if name not in CODE_TOKENS})
        if others:
            return [
                f"A work folder uses codes only, not {', '.join(f'{{{name}}}' for name in others)}."
            ]
        try:
            _ = normalize_relative_path(render(pattern, SAMPLE_VALUES))
        except (PathRuleError, TemplateError) as error:
            return [f"The pattern does not make a valid folder: {error}"]
        return []

    def root_paths(self, root: str) -> dict[str, str] | None:
        """The paths of active storage root ``root`` per OS (``""`` where it names none), or ``None``."""
        from apps.publishing.models import StorageRoot

        found = StorageRoot.objects.filter(code=root, is_active=True, is_deleted=False).first()
        if found is None:
            return None
        return {system: (getattr(found, field, "") or "").strip() for system, field in SYSTEMS}

    def fill(self, pattern: str, values: Mapping[str, str | None]) -> str | None:
        """``pattern`` filled with ``values`` as a relative folder, or ``None`` when a token has no value."""
        try:
            return normalize_relative_path(render(pattern, dict(values)))
        except (PathRuleError, TemplateError):
            return None

    def read(self, pattern: str, folder: str) -> dict[str, str] | None:
        """The codes ``folder`` (relative, ``/``-separated) gives ``pattern``, or ``None`` when it does not fit."""
        try:
            return read(pattern, folder)
        except TemplateError:
            return None


def register() -> None:
    providers.register(WORK_PATHS, WorkPaths())
