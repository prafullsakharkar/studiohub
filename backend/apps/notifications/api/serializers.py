"""The inbox shapes (docs/review-pipeline RP-6, C-RP-23; RP-11, C-RP-28 and C-RP-30; RP-13, C-RP-35)."""

from __future__ import annotations

from typing import Any

from rest_framework import serializers

from apps.notifications.constants import MUTABLE_KINDS, Kind
from apps.notifications.models import Notification


def _display_name(user) -> str:
    if user is None:
        return ""
    profile = getattr(user, "profile", None)
    if profile is not None and getattr(profile, "display_name", None):
        return profile.display_name
    return getattr(user, "email", "") or ""


#: what each decision of a ``dailies_notes`` row says (CR-90, C-122)
DAILIES_ITEM_KEYS = (
    "version_id",
    "version_code",
    "task_id",
    "task_code",
    "decision",
    "note",
    "frame_number",
)


class NotificationSerializer(serializers.ModelSerializer[Notification]):
    """
    One row. ``target`` and ``project`` are read from the live records of the page
    (``context["labels"]``, see ``InboxSelector.page_labels``); a row read alone reads its own.
    """

    actor = serializers.SerializerMethodField()
    project = serializers.SerializerMethodField()
    target = serializers.SerializerMethodField()
    record = serializers.SerializerMethodField()
    # The contract's key is ``data``; DRF's metaclass moves declared fields off the class, so this does
    # not hide ``Serializer.data`` at run time (the checker only sees the class body).
    data = serializers.SerializerMethodField()  # pyright: ignore[reportIncompatibleMethodOverride, reportAssignmentType]

    class Meta:
        model = Notification
        fields = (
            "id",
            "kind",
            "created_at",
            "read_at",
            "actor",
            "project",
            "target",
            "record",
            "data",
        )
        read_only_fields = fields

    def _labels(self, obj) -> dict[str, Any]:
        labels = self.context.get("labels")
        if labels is None:
            from apps.notifications.selectors.inbox import InboxSelector

            labels = InboxSelector.page_labels([obj])
        return labels

    def _target_label(self, obj) -> dict[str, Any]:
        found = self._labels(obj)["targets"].get(obj.target_type, {})
        return found.get(str(obj.target_id)) or {"code": "", "name": "", "record": None}

    def get_actor(self, obj) -> dict[str, str] | None:
        if obj.actor_id is None:
            return None
        return {"id": str(obj.actor_id), "name": _display_name(obj.actor)}

    def get_project(self, obj) -> dict[str, str]:
        found = self._labels(obj)["projects"].get(str(obj.project_id))
        return found or {"id": str(obj.project_id), "code": "", "name": ""}

    def get_target(self, obj) -> dict[str, str]:
        label = self._target_label(obj)
        return {
            "type": obj.target_type,
            "id": str(obj.target_id),
            "code": label["code"],
            "name": label["name"],
        }

    def get_record(self, obj) -> dict[str, str] | None:
        return self._target_label(obj)["record"]

    def get_data(self, obj) -> dict[str, Any]:
        stored = obj.data or {}
        if obj.kind in (
            Kind.NOTE_STATUS,
            Kind.TASK_STATUS,
            Kind.VERSION_STATUS,
            Kind.DELIVERY_STATUS,
        ):
            return {"from_status": stored.get("from_status"), "to_status": stored.get("to_status")}
        if obj.kind == Kind.REVIEW_MEDIA_FAILED:
            return {"error_code": stored.get("error_code") or ""}
        if obj.kind == Kind.REVIEW_DECISION:
            return {"to_status": stored.get("to_status")}
        if obj.kind == Kind.REVIEW_VERDICT:
            return {"verdict": stored.get("verdict")}
        if obj.kind == Kind.REVIEW_COMMENT:
            return {"version_id": stored.get("version_id")}
        # RP-13 (C-RP-35)
        if obj.kind == Kind.DELIVERY_CLIENT_ANSWER:
            return {"client_status": stored.get("client_status")}
        if obj.kind == Kind.PUBLISH_FINISHED:
            return {"status": stored.get("status")}
        if obj.kind == Kind.MILESTONE_DUE:
            return {"stage": stored.get("stage"), "due_date": stored.get("due_date")}
        # CR-88 (C-120)
        if obj.kind == Kind.TIME_APPROVED:
            return {"count": stored.get("count"), "hours": stored.get("hours")}
        # CR-90 (C-122)
        if obj.kind == Kind.DAILIES_NOTES:
            return {
                "playlist_id": stored.get("playlist_id"),
                "playlist_name": stored.get("playlist_name") or "",
                "items": [
                    {key: item.get(key) for key in DAILIES_ITEM_KEYS}
                    for item in stored.get("items") or []
                ],
            }
        return {}


class UnreadCountSerializer(serializers.Serializer[Any]):
    count = serializers.IntegerField()


class ReadAllSerializer(serializers.Serializer[Any]):
    before = serializers.DateTimeField(required=False, allow_null=True)


class ReadAllResultSerializer(serializers.Serializer[Any]):
    updated = serializers.IntegerField()


class PreferencesSerializer(serializers.Serializer[Any]):
    """What the caller muted, and every kind that can be muted (C-RP-30)."""

    muted_kinds = serializers.ListField(child=serializers.ChoiceField(choices=MUTABLE_KINDS))
    mutable_kinds = serializers.ListField(child=serializers.ChoiceField(choices=MUTABLE_KINDS))
    #: CR-85: the morning e-mail on working days; off by default
    daily_summary = serializers.BooleanField()


class PreferencesWriteSerializer(serializers.Serializer[Any]):
    """The kinds to mute, the daily summary, or both; what is left out stays. The service refuses an unknown kind or
    one that cannot be muted."""

    muted_kinds = serializers.ListField(
        child=serializers.CharField(max_length=32), max_length=50, required=False
    )
    daily_summary = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(
                {"detail": ["Send muted_kinds, daily_summary or both."]}
            )
        return attrs


class SummaryQuerySerializer(serializers.Serializer[Any]):
    """CR-95: the summary of one project (My Work's, the toolbar's); left out or empty, of every project."""

    #: an empty ``?project=`` is read as left out (the field is not required), as a list filter reads it
    project = serializers.UUIDField(required=False)


class SummaryCameBackSerializer(serializers.Serializer[Any]):
    type = serializers.ChoiceField(choices=("task", "version"))
    id = serializers.UUIDField()
    code = serializers.CharField()
    project_code = serializers.CharField()
    status = serializers.CharField()
    at = serializers.DateTimeField()


class SummaryDueSerializer(serializers.Serializer[Any]):
    id = serializers.UUIDField()
    code = serializers.CharField()
    project_code = serializers.CharField()
    due_date = serializers.DateField()
    status = serializers.CharField()


class SummaryTeamTaskSerializer(SummaryDueSerializer):
    assignee_id = serializers.UUIDField()
    assignee_name = serializers.CharField(allow_blank=True)


class SummaryTeamSerializer(serializers.Serializer[Any]):
    total = serializers.IntegerField()
    results = SummaryTeamTaskSerializer(many=True)


class SummaryReviewWaitingSerializer(serializers.Serializer[Any]):
    oldest_since = serializers.DateTimeField(allow_null=True)
    over_days = serializers.IntegerField()


class SummarySerializer(serializers.Serializer[Any]):
    """CR-85: what the daily summary says, for the caller, now; CR-91: the team's late tasks and the queue's age."""

    date = serializers.DateField()
    came_back = SummaryCameBackSerializer(many=True)
    notes = serializers.IntegerField()
    due = SummaryDueSerializer(many=True)
    to_review = serializers.IntegerField()
    team_overdue = SummaryTeamSerializer()
    review_waiting = SummaryReviewWaitingSerializer()
