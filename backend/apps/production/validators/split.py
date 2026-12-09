"""
CR-78 (D-54): the rules for a part of a split task and the task it was split from.

A part names its main task in ``split_from``. One level only: a part has no parts, and a task with
parts cannot become a part. The two share their project, their shot, asset or sequence, and their
task type (or both have none). Which tasks the caller may name is decided by the caller of these
helpers (the single routes' narrowing); a task they cannot open is an unknown task.
"""

from __future__ import annotations

from typing import Any

from rest_framework.exceptions import ValidationError

FIELD = "split_from"
NOT_ITSELF = "A task cannot be a part of itself."
MAIN_IS_PART = "That task is a part of another task. Name the task it was split from."
HAS_PARTS = "This task has parts, so it cannot be a part of another task."
MAIN_ARCHIVED = "That task is archived."
MISMATCH = (
    "A part must be in the same project, on the same shot, asset or sequence, "
    "and of the same task type as the task it was split from."
)
PARTS_KEEP_PLACE = "This task has parts: it keeps its shot, asset or sequence and its task type."


def place_of(task: Any) -> tuple[Any, Any, Any]:
    """What a task is about, as ``(shot_id, asset_id, sequence_id)``."""
    return (task.shot_id, task.asset_id, task.sequence_id)


def require_split_main(
    *,
    main: Any,
    task_id: Any,
    project_id: Any,
    place: tuple[Any, Any, Any],
    task_type_id: Any,
    has_parts: bool,
) -> None:
    """
    ``main`` may be the task the written one was split from: raise a 400 on ``split_from`` otherwise.

    ``task_id`` is the written task (None on create); ``place`` and ``task_type_id`` are what it will
    have once written; ``has_parts`` whether it has live parts.
    """
    if task_id is not None and main.pk == task_id:
        raise ValidationError({FIELD: [NOT_ITSELF]})
    if main.is_deleted:
        raise ValidationError({FIELD: [MAIN_ARCHIVED]})
    if main.split_from_id is not None:
        raise ValidationError({FIELD: [MAIN_IS_PART]})
    if has_parts:
        raise ValidationError({FIELD: [HAS_PARTS]})
    if (
        main.project_id != project_id
        or place_of(main) != place
        or main.task_type_id != task_type_id
    ):
        raise ValidationError({FIELD: [MISMATCH]})
