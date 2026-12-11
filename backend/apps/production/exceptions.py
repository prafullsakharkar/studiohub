"""Production domain errors (mapped to HTTP by the core exception handler)."""

from __future__ import annotations

from apps.core.api.exceptions.api import (
    ConflictException,
    PermissionDeniedException,
    ValidationException,
)


class InvalidTransition(ValidationException):
    """The status is unknown for the entity or may not follow the current one (400)."""

    default_detail = "Invalid status transition."
    default_code = "invalid_transition"


class TransitionNotPermitted(PermissionDeniedException):
    """The caller lacks the permission the transition needs (403)."""

    default_detail = "You may not make this status change."
    default_code = "transition_not_permitted"


class SeparationOfDuties(PermissionDeniedException):
    """The caller produced the work they are asked to approve (403)."""

    default_detail = "You cannot approve work you produced."
    default_code = "separation_of_duties"


class NotYourTask(PermissionDeniedException):
    """Without ``task.create``, ``task.update`` covers only tasks assigned to the caller (403, CR-81)."""

    default_detail: str = "You may change only tasks assigned to you."
    default_code: str = "not_your_task"


class StatusOnly(PermissionDeniedException):
    """Without ``task.create``, only the status of one's own task may change (403, CR-81)."""

    default_detail: str = "You may change only the status of your task."
    default_code: str = "status_only"


class PlanningOnly(PermissionDeniedException):
    """Archiving, restoring and assigning tasks belong to whoever plans them, ``task.create`` (403, CR-81)."""

    default_detail: str = "Only someone who plans tasks may archive, restore or assign them."
    default_code: str = "planning_only"


class StatusConflict(ConflictException):
    """The record already has the requested status; someone else got there first (409)."""

    default_detail = "The record already has this status."
    default_code = "status_conflict"


class ReviewMediaDisabled(ConflictException):
    """Review media is switched off on this deployment (409, review-pipeline RP-5)."""

    default_detail = "Review media uploads are not switched on for this studio."
    default_code = "review_media_disabled"


class ReviewMediaBusy(ConflictException):
    """The version already has an upload being processed (409, review-pipeline RP-5)."""

    default_detail = "This version already has an upload being processed. Wait for it to finish."
    default_code = "review_media_busy"


class OwnWork(PermissionDeniedException):
    """Nobody passes on work they made or are assigned (403, CR-86, D-47)."""

    default_detail: str = "You cannot pass on your own work."
    default_code: str = "own_work"


class AlreadyChecked(ConflictException):
    """The version was already passed on for approval (409, CR-86)."""

    default_detail: str = "This version was already passed on."
    default_code: str = "already_checked"


class NoApprover(ValidationException):
    """Nobody who may approve the task can receive it (400, CR-86)."""

    default_detail: str = "Nobody who may approve this task can receive it."
    default_code: str = "no_approver"


class TasksOpen(ConflictException):
    """A shot is approved only once its live tasks are (409, CR-87)."""

    default_detail: str = "Approve the shot's tasks first."
    default_code: str = "tasks_open"
