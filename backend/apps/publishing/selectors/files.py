"""
Read side of the published file registry.

``PublishedFileSelector.get_queryset`` is what the API reads, narrowed to the caller's projects.
``files_for_versions`` / ``deliverable_files`` are the interface other apps (Deliveries) read
files through (delivery-pipeline CONTRACTS X-04): plain values, no model instances.
``dependencies`` and ``loader`` are the review-pipeline RP-4 reads (C-RP-16, C-RP-17).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from django.db.models import Count, Exists, IntegerField, OuterRef, Q, QuerySet, Subquery, Value
from django.db.models.functions import Coalesce

from apps.core.selectors.base import BaseSelector
from apps.production.constants import workflow as production_workflow
from apps.production.selectors.base import ProductionBaseSelector
from apps.production.selectors.version import VersionSelector
from apps.publishing.models import PublishedFile, PublishedFileDependency, StorageRoot


@dataclass(frozen=True)
class FileSnapshot:
    file_id: UUID
    version_id: UUID
    project_id: UUID
    storage_root_code: str
    relative_path: str
    role: str
    file_type_code: str
    size_bytes: int
    sha256: str
    frame_start: int | None
    frame_end: int | None
    status: str
    #: declared / verified / mismatch / missing (docs/publishing/CONTRACTS.md DOM-PUB-04)
    checksum_state: str = "declared"


def _snapshot(file: PublishedFile) -> FileSnapshot:
    return FileSnapshot(
        file_id=file.pk,
        version_id=file.version_id,  # pyright: ignore[reportAttributeAccessIssue]
        project_id=file.project_id,  # pyright: ignore[reportAttributeAccessIssue]
        storage_root_code=file.storage_root.code,
        relative_path=file.relative_path,
        role=file.role,
        file_type_code=file.file_type.code if file.file_type else "",
        size_bytes=file.size_bytes,
        sha256=file.sha256,
        frame_start=file.frame_start,
        frame_end=file.frame_end,
        status=file.status,
        checksum_state=file.checksum_state,
    )


class PublishedFileSelector(BaseSelector):
    model = PublishedFile

    #: query parameters the list accepts
    _FILTERS = ("version_id", "project_id", "status", "role")

    @staticmethod
    def with_link_counts(qs: QuerySet[PublishedFile]) -> QuerySet[PublishedFile]:
        """Annotate ``upstream_total`` and ``downstream_total`` (C-RP-16) without joining rows."""

        def count(side: str) -> Coalesce:
            rows = (
                PublishedFileDependency.objects.filter(**{side: OuterRef("pk")})
                .order_by()
                .values(side)
                .annotate(total=Count("id"))
                .values("total")
            )
            return Coalesce(Subquery(rows, output_field=IntegerField()), Value(0))

        return qs.annotate(
            upstream_total=count("downstream"),
            downstream_total=count("upstream"),
        )

    @classmethod
    def get_queryset(cls, *, request=None, view=None) -> QuerySet[PublishedFile]:
        qs = cls.with_link_counts(
            ProductionBaseSelector.without_deleted_projects(  # CR-74
                PublishedFile.objects.select_related("storage_root", "file_type", "version")
            )
        )
        visible = ProductionBaseSelector.visible_project_ids(request) if request else []
        if visible is not None:  # None: platform admin, nothing narrows
            qs = qs.filter(project_id__in=visible)
        params = getattr(request, "query_params", None)
        if params is not None:
            for name in cls._FILTERS:
                value = params.get(name)
                if value:
                    try:
                        qs = qs.filter(**{name: UUID(value) if name.endswith("_id") else value})
                    except ValueError:
                        return qs.none()
            root = params.get("storage_root")
            if root:
                qs = qs.filter(storage_root__code__iexact=root)
            if str(params.get("latest", "")).lower() in {"1", "true", "yes"}:
                qs = cls.only_latest(qs)
        return qs

    @classmethod
    def only_latest(cls, qs: QuerySet[PublishedFile]) -> QuerySet[PublishedFile]:
        """
        The newest Registered file of each version and role.

        "Latest" is derived, never stored, so it cannot go stale: a deprecated or revoked file
        stops being latest and the one registered before it takes its place. Ties on the
        registration time break on the id so exactly one file wins.
        """
        newer = PublishedFile.objects.filter(
            version_id=OuterRef("version_id"),
            role=OuterRef("role"),
            status=PublishedFile.Status.REGISTERED,
        ).filter(
            Q(created_at__gt=OuterRef("created_at"))
            | Q(created_at=OuterRef("created_at"), pk__gt=OuterRef("pk"))
        )
        return qs.filter(status=PublishedFile.Status.REGISTERED).exclude(Exists(newer))

    @staticmethod
    def dependencies(file: PublishedFile) -> dict[str, list[PublishedFile]]:
        """
        The direct upstream and downstream files of ``file`` (C-RP-16).

        Every link joins two files of one project (Q-RP-20), so whoever may read ``file`` may read
        both lists. The project filter is kept as a guard.
        """
        base = PublishedFile.objects.filter(project_id=file.project_id).select_related(  # pyright: ignore[reportAttributeAccessIssue]
            "storage_root", "file_type", "version"
        )
        return {
            "upstream": list(
                base.filter(downstream_links__downstream=file).order_by("relative_path", "pk")
            ),
            "downstream": list(
                base.filter(upstream_links__upstream=file).order_by("relative_path", "pk")
            ),
        }

    #: what ``loader`` can pick (Q-RP-21 = B)
    LOADER_CHOICES = ("latest", "approved", "hero")

    @classmethod
    def loader(
        cls,
        *,
        kind: str,
        entity_id: Any,
        role: str,
        which: str,
        file_type: str = "",
    ) -> list[PublishedFile]:
        """
        One file per stream, file type and role for a shot, asset or task (C-RP-17).

        ``kind`` is ``shot``, ``asset`` or ``task``; the caller has checked that the entity exists
        and that the caller may read its project. A stream is the versions of one task, or of the
        entity for versions with no task; their ``version_index`` is unique within it, so the highest
        wins. Only live, published versions count (``approved``: whose status is Approved; ``hero``:
        the hero version). The file is the newest Registered one of its version, type and role.
        """
        if kind not in {"shot", "asset", "task"}:
            raise ValueError(f"Unknown entity kind: {kind}")
        versions = VersionSelector.get_queryset().filter(
            is_published=True, **{f"{kind}_id": entity_id}
        )
        if which == "approved":
            versions = versions.filter(status=production_workflow.APPROVED)
        elif which == "hero":
            versions = versions.filter(is_hero=True)
        versions = versions.values("pk")

        files = PublishedFile.objects.filter(
            version__in=versions, role=role, status=PublishedFile.Status.REGISTERED
        )
        if file_type:
            files = files.filter(file_type__code__iexact=file_type)
        rows = cls.with_link_counts(files).select_related(
            "storage_root", "file_type", "version", "version__task"
        )

        best: dict[tuple[Any, Any, str], PublishedFile] = {}
        for row in rows:
            version = row.version
            key = (version.task_id, row.file_type_id, row.role)  # pyright: ignore[reportAttributeAccessIssue]
            rank = (version.version_index, row.created_at, str(row.pk))
            held = best.get(key)
            if held is None or rank > (held.version.version_index, held.created_at, str(held.pk)):
                best[key] = row
        return sorted(
            best.values(),
            key=lambda row: (
                row.version.task.code if row.version.task else "",
                row.file_type.code if row.file_type else "",
                row.role,
            ),
        )

    @classmethod
    def latest_for_versions(
        cls, version_ids: Iterable[UUID]
    ) -> dict[tuple[UUID, str], FileSnapshot]:
        """``{(version id, role): snapshot}`` of the latest Registered file of each, for other apps."""
        rows = cls.only_latest(
            PublishedFile.objects.filter(version_id__in=list(version_ids))
        ).select_related("storage_root", "file_type")
        return {(file.version_id, file.role): _snapshot(file) for file in rows}  # pyright: ignore[reportAttributeAccessIssue]

    @classmethod
    def files_for_versions(cls, version_ids: Iterable[UUID]) -> dict[UUID, list[FileSnapshot]]:
        rows = PublishedFile.objects.filter(version_id__in=list(version_ids)).select_related(
            "storage_root", "file_type"
        )
        return cls._group(rows)

    @classmethod
    def deliverable_files(cls, version_ids: Iterable[UUID]) -> dict[UUID, list[FileSnapshot]]:
        """Registered files of published, live versions whose checksum is not known to be wrong."""
        rows = (
            PublishedFile.objects.filter(
                version_id__in=list(version_ids),
                status=PublishedFile.Status.REGISTERED,
                version__is_published=True,
                version__is_deleted=False,
            )
            .exclude(
                checksum_state__in=[
                    PublishedFile.ChecksumState.MISMATCH,
                    PublishedFile.ChecksumState.MISSING,
                ]
            )
            .select_related("storage_root", "file_type")
        )
        return cls._group(rows)

    @classmethod
    def revoked_file_ids(cls, file_ids: Iterable[UUID]) -> set[UUID]:
        """Which of ``file_ids`` are Revoked now (Deliveries asks about the files it recorded)."""
        return set(
            PublishedFile.objects.filter(
                pk__in=list(file_ids), status=PublishedFile.Status.REVOKED
            ).values_list("pk", flat=True)
        )

    @staticmethod
    def _group(rows: Iterable[PublishedFile]) -> dict[UUID, list[FileSnapshot]]:
        grouped: dict[UUID, list[FileSnapshot]] = {}
        for file in rows:
            grouped.setdefault(file.version_id, []).append(_snapshot(file))  # pyright: ignore[reportAttributeAccessIssue]
        return grouped


class StorageRootSelector(BaseSelector):
    model = StorageRoot

    @classmethod
    def get_queryset(cls, *, request=None, view=None) -> QuerySet[StorageRoot]:
        return StorageRoot.objects.all()


__all__: list[Any] = ["FileSnapshot", "PublishedFileSelector", "StorageRootSelector"]
