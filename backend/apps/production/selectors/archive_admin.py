"""
The Archived items page: archived production records of every project (CR-68).

Platform admins only (``production.purge``); no project membership is consulted.
"""

from __future__ import annotations

from typing import Any

#: page type -> model name, in the order the page lists them when no type is asked for.
ARCHIVE_TYPES: dict[str, str] = {
    "project": "Project",
    "episode": "Episode",
    "sequence": "Sequence",
    "shot": "Shot",
    "asset": "Asset",
    "task": "Task",
}


def archive_model(kind: str) -> Any:
    from django.apps import apps

    return apps.get_model("production", ARCHIVE_TYPES[kind])


def _label(row: Any) -> str:
    return getattr(row, "name", None) or getattr(row, "title", None) or ""


class ArchiveAdminSelector:
    @staticmethod
    def get_row(kind: str, row_id: Any) -> Any:
        """An archived or live row of ``kind`` by id, or None."""
        from django.core.exceptions import ValidationError as DjangoValidationError

        try:
            return archive_model(kind).all_objects.filter(pk=row_id).first()
        except (ValueError, TypeError, DjangoValidationError):
            return None

    @classmethod
    def rows(
        cls,
        *,
        kind: str | None = None,
        project_id: str | None = None,
        search: str | None = None,
        archived_with: str = "self",
    ) -> list[dict[str, Any]]:
        """
        Archived rows, newest first. ``archived_with="self"`` keeps the rows archived on their own
        (their batch is their own id, or they were archived before CR-68); ``"any"`` adds the rows a
        parent's archive took along.
        """
        from django.db.models import F, Q

        kinds = [kind] if kind else list(ARCHIVE_TYPES)
        found: list[dict[str, Any]] = []
        for name in kinds:
            model = archive_model(name)
            qs = model.all_objects.filter(is_deleted=True).select_related("deleted_by")
            if name == "project":
                if project_id:
                    qs = qs.filter(pk=project_id)
            else:
                qs = qs.select_related("project")
                if project_id:
                    qs = qs.filter(project_id=project_id)
                if archived_with == "self":
                    qs = qs.filter(Q(archive_batch_id__isnull=True) | Q(archive_batch_id=F("id")))
            if search:
                text = "title" if name == "task" else "name"
                qs = qs.filter(Q(code__icontains=search) | Q(**{f"{text}__icontains": search}))
            for row in qs:
                project = row if name == "project" else row.project
                batch = getattr(row, "archive_batch_id", None)
                deleted_by = row.deleted_by
                found.append(
                    {
                        "type": name,
                        "id": row.pk,
                        "code": row.code,
                        "name": _label(row),
                        "project_id": project.pk if project else None,
                        "project_code": project.code if project else "",
                        "project_name": project.name if project else "",
                        "deleted_at": row.deleted_at,
                        "deleted_by_name": deleted_by.display_name if deleted_by else "",
                        "batch": batch if batch and batch != row.pk else None,
                    }
                )
        cls._name_roots(found)
        found.sort(key=lambda r: (r["deleted_at"] is not None, r["deleted_at"]), reverse=True)
        return found

    @staticmethod
    def _name_roots(found: list[dict[str, Any]]) -> None:
        """``archived_with``: the record whose archive took each row along (null for a root)."""
        batches = {row["batch"] for row in found if row["batch"]}
        roots: dict[Any, dict[str, Any]] = {}
        for name in ARCHIVE_TYPES:
            if name == "project" or not batches:
                continue
            for root_id, code in (
                archive_model(name).all_objects.filter(id__in=batches).values_list("id", "code")
            ):
                roots[root_id] = {"type": name, "id": root_id, "code": code}
        for row in found:
            batch = row.pop("batch")
            row["archived_with"] = roots.get(batch) if batch else None
