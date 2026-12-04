"""
Archiving a production record archives everything under it; a restore brings back exactly that (CR-68).

Replaces the refusal of DECISIONS D-13 for sequences and episodes. The tree under a record:

* episode  -> its sequences, and the shots of the episode or of those sequences
* sequence -> its shots, and the tasks on the sequence
* shot     -> its tasks, its versions and its asset links
* asset    -> its tasks, its versions and its links to (archived) shots
* task     -> its time logs, its versions and its notes
* version  -> its playlist entries and review items

Every archive writes one batch id, the root's own id, on the record it was asked for (the root) and
on every live row the cascade soft-deleted: a row archived on its own carries its own id, a row
archived with a parent carries the parent's. Restoring the root restores the rows of its batch and nothing else, so a
row archived on its own earlier stays archived. A row whose parent is still archived cannot be
restored ("Restore SQ010 first.").

The cascade writes with queryset ``update()``: the rows under the root keep their status and their
own guards (a published version, D-29) are not asked, because they are archived as part of the
root, not on their own.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

#: model name -> the foreign keys whose target, when archived, keeps the row from being restored.
RESTORE_PARENTS: dict[str, tuple[str, ...]] = {
    "Sequence": ("episode",),
    "Shot": ("sequence", "episode"),
    "Task": ("shot", "sequence", "asset"),
    "Version": ("task", "shot", "asset"),
    "Timelog": ("task",),
}


def cascade_models() -> dict[str, Any]:
    from apps.production.models import (
        Asset,
        Episode,
        PlaylistEntry,
        ProjectNote,
        ReviewItem,
        Sequence,
        Shot,
        ShotAsset,
        Task,
        Timelog,
        Version,
    )

    return {
        model.__name__: model
        for model in (
            Episode,
            Sequence,
            Shot,
            Asset,
            Task,
            Version,
            Timelog,
            ShotAsset,
            PlaylistEntry,
            ReviewItem,
            ProjectNote,
        )
    }


#: The models a cascade can reach, in the order the tree is walked.
CASCADE_MODELS = (
    "Episode",
    "Sequence",
    "Shot",
    "Asset",
    "Task",
    "Version",
    "Timelog",
    "ShotAsset",
    "PlaylistEntry",
    "ReviewItem",
    "ProjectNote",
)


def tree(root: Any, *, live_only: bool) -> dict[str, set[Any]]:
    """
    The ids under ``root`` per model name (``root`` itself not included).

    ``live_only`` walks the live rows (what an archive soft-deletes); otherwise archived rows are
    walked too (what a permanent delete removes).
    """
    models = cascade_models()

    def rows(name: str):
        model = models[name]
        return model.objects.all() if live_only else model.all_objects.all()

    found: dict[str, set[Any]] = defaultdict(set)
    kind = type(root).__name__

    def ids(name: str, **lookup) -> set[Any]:
        return set(rows(name).filter(**lookup).values_list("id", flat=True))

    if kind == "Episode":
        found["Sequence"] |= ids("Sequence", episode=root)
        found["Shot"] |= ids("Shot", episode=root)
        found["Shot"] |= ids("Shot", sequence_id__in=found["Sequence"])
    elif kind == "Sequence":
        found["Shot"] |= ids("Shot", sequence=root)
    if found["Sequence"] or kind == "Sequence":
        sequences = found["Sequence"] | ({root.pk} if kind == "Sequence" else set())
        found["Task"] |= ids("Task", sequence_id__in=sequences)

    shots = found["Shot"] | ({root.pk} if kind == "Shot" else set())
    if shots:
        found["Task"] |= ids("Task", shot_id__in=shots)
        found["Version"] |= ids("Version", shot_id__in=shots)
        found["ShotAsset"] |= ids("ShotAsset", shot_id__in=shots)
    if kind == "Asset":
        found["Task"] |= ids("Task", asset=root)
        found["Version"] |= ids("Version", asset=root)
        found["ShotAsset"] |= ids("ShotAsset", asset=root)

    tasks = found["Task"] | ({root.pk} if kind == "Task" else set())
    if tasks:
        found["Timelog"] |= ids("Timelog", task_id__in=tasks)
        found["Version"] |= ids("Version", task_id__in=tasks)
        found["ProjectNote"] |= ids("ProjectNote", task_id__in=tasks)

    versions = found["Version"] | ({root.pk} if kind == "Version" else set())
    if versions:
        found["PlaylistEntry"] |= ids("PlaylistEntry", version_id__in=versions)
        found["ReviewItem"] |= ids("ReviewItem", version_id__in=versions)

    found[kind].discard(root.pk)
    return {name: found[name] for name in CASCADE_MODELS if found.get(name)}


def archive_tree(root: Any, *, user: Any = None) -> uuid.UUID:
    """Soft-delete the live rows under the just-archived ``root``, all tagged with the root's id."""
    batch = root.pk
    models = cascade_models()
    now = timezone.now()
    type(root).all_objects.filter(pk=root.pk).update(archive_batch_id=batch)
    root.archive_batch_id = batch
    actor_id = getattr(user, "pk", None)
    for name, row_ids in tree(root, live_only=True).items():
        models[name].all_objects.filter(id__in=row_ids, is_deleted=False).update(
            is_deleted=True, deleted_at=now, deleted_by_id=actor_id, archive_batch_id=batch
        )
    return batch


def ensure_parents_live(instance: Any) -> None:
    """400 naming the first archived parent of ``instance`` ("Restore SQ010 first.")."""
    for field in RESTORE_PARENTS.get(type(instance).__name__, ()):
        parent_id = getattr(instance, f"{field}_id", None)
        if parent_id is None:
            continue
        model = instance._meta.get_field(field).related_model
        parent = model.all_objects.filter(pk=parent_id, is_deleted=True).first()
        if parent is not None:
            label = getattr(parent, "code", "") or getattr(parent, "title", "") or str(parent.pk)
            raise ValidationError({"detail": [f"Restore {label} first."]})


def restore_tree(root: Any) -> None:
    """Restore the rows archived with the just-restored ``root``, and clear its batch id."""
    batch = getattr(root, "archive_batch_id", None)
    type(root).all_objects.filter(pk=root.pk).update(archive_batch_id=None)
    root.archive_batch_id = None
    if batch is None:
        return
    models = cascade_models()
    try:
        with transaction.atomic():
            for name in CASCADE_MODELS:
                models[name].all_objects.filter(archive_batch_id=batch).exclude(pk=root.pk).update(
                    is_deleted=False, deleted_at=None, deleted_by_id=None, archive_batch_id=None
                )
    except IntegrityError:
        raise ValidationError(
            {
                "detail": [
                    "Something archived with this record clashes with a live one (the same asset "
                    "link, review item or hero version). Archive or change the live one first."
                ]
            }
        ) from None


class ArchiveCascadeMixin:
    """
    Service hooks: an archive takes the tree under the record along, a restore brings it back.

    Put it before the service's base class (``class ShotService(ArchiveCascadeMixin, ...)``).
    """

    @classmethod
    def after_delete(cls, instance, **kwargs):
        instance = super().after_delete(instance, **kwargs)  # pyright: ignore[reportAttributeAccessIssue]
        archive_tree(instance, user=kwargs.get("user"))
        return instance

    @classmethod
    def before_restore(cls, instance, **kwargs):
        ensure_parents_live(instance)
        return super().before_restore(instance, **kwargs)  # pyright: ignore[reportAttributeAccessIssue]

    @classmethod
    def after_restore(cls, instance, **kwargs):
        instance = super().after_restore(instance, **kwargs)  # pyright: ignore[reportAttributeAccessIssue]
        restore_tree(instance)
        return instance
