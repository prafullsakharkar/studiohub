"""A project's default reviewers (CR-75, CONTRACTS C-99..C-101)."""

from __future__ import annotations

from typing import Any

from rest_framework import serializers


def _person(user: Any) -> dict[str, Any] | None:
    if user is None:
        return None
    return {"id": str(user.pk), "name": user.display_name or user.email}


class DefaultReviewerRuleSerializer(serializers.Serializer):  # pyright: ignore[reportMissingTypeArgument]
    """One rule as read: its task type or its department (CR-94), both ``null`` for every other task, and its reviewer."""

    def to_representation(self, instance: Any) -> dict[str, Any]:
        task_type = instance.task_type
        return {
            "id": str(instance.pk),
            "task_type_id": str(task_type.pk) if task_type else None,
            "task_type_name": task_type.name if task_type else None,
            "department": instance.department or None,
            "reviewer": _person(instance.reviewer),
        }


class DefaultReviewersSerializer(serializers.Serializer):  # pyright: ignore[reportMissingTypeArgument]
    """
    ``{rules, supervisor, cg_supervisor}``: when no rule fits, ``cg_supervisor`` stands in for an
    asset's task (CR-94) and ``supervisor`` for the rest, each only if they may (Q-75-1).
    """

    def to_representation(self, instance: Any) -> dict[str, Any]:
        rules, supervisor, cg_supervisor = instance
        return {
            "rules": [DefaultReviewerRuleSerializer(rule).data for rule in rules],
            "supervisor": _person(supervisor),
            "cg_supervisor": _person(cg_supervisor),
        }


class DefaultReviewerRuleWriteSerializer(serializers.Serializer):  # pyright: ignore[reportMissingTypeArgument]
    task_type_id = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    # CR-94 (Q-94-2): a department's rule; with a task type it is a 400
    department = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, max_length=100
    )
    reviewer_id = serializers.UUIDField()


class DefaultReviewersWriteSerializer(serializers.Serializer):  # pyright: ignore[reportMissingTypeArgument]
    rules = DefaultReviewerRuleWriteSerializer(many=True, allow_empty=True)


class DefaultReviewersApplySerializer(serializers.Serializer):  # pyright: ignore[reportMissingTypeArgument]
    dry_run = serializers.BooleanField(default=False)


class DefaultReviewersAppliedSerializer(serializers.Serializer):  # pyright: ignore[reportMissingTypeArgument]
    def to_representation(self, instance: Any) -> dict[str, Any]:
        return {
            "dry_run": instance["dry_run"],
            "updated": instance["updated"],
            "left_empty": instance["left_empty"],
            "by_reviewer": [
                {"reviewer": _person(row["reviewer"]), "tasks": row["tasks"]}
                for row in instance["by_reviewer"]
            ],
        }
