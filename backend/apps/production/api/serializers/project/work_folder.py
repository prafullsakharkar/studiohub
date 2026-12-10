"""A project's work folder on studio storage (docs/sync CR-82, D-58)."""

from __future__ import annotations

from typing import Any

from apps.production.validators.work_folder import clean_render_folder, clean_work_folder


# A comment, not a docstring: drf-spectacular takes a serializer's description from the first docstring in its MRO.
# The root must be an active storage root and the pattern a folder of codes (publishing.work_paths); the render
# folder (CR-84) is a pattern of codes too.
class ProjectWorkFolderMixin:
    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)  # pyright: ignore[reportAttributeAccessIssue]
        return clean_render_folder(clean_work_folder(attrs, getattr(self, "instance", None)))
