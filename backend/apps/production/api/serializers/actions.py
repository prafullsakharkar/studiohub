"""
Request bodies of the custom actions.

Every action that reads ``request.data`` validates it with one of these, so
the OpenAPI schema shows the body and a body with keys the action does not
know is a 400 instead of being merged into stored JSON.

``Strict*`` serializers describe closed bodies: an undeclared key is rejected.
``Open*`` serializers describe the free-form blobs the frontend types define
with an index signature (publishing info, playlist entries, share settings):
declared keys are typed, other keys pass through, and keys the server owns are
set by the server only.
"""

from __future__ import annotations

from typing import Any

from rest_framework import serializers


class StrictSerializer(serializers.Serializer):  # type: ignore[type-arg]  # pyright: ignore[reportMissingTypeArgument]
    """Rejects keys the serializer does not declare."""

    def to_internal_value(self, data):
        if not hasattr(data, "keys"):
            raise serializers.ValidationError({"non_field_errors": ["Expected an object."]})
        unknown = sorted(set(data.keys()) - set(self.fields))
        if unknown:
            raise serializers.ValidationError({key: ["Unknown field."] for key in unknown})
        return super().to_internal_value(data)


class OpenSerializer(serializers.Serializer):  # type: ignore[type-arg]  # pyright: ignore[reportMissingTypeArgument]
    """Types the declared keys and passes the others through."""

    #: keys the client may not set; they are dropped from the passed-through rest
    reserved_keys: tuple[str, ...] = ()

    def to_internal_value(self, data):
        if not hasattr(data, "keys"):
            raise serializers.ValidationError({"non_field_errors": ["Expected an object."]})
        validated = super().to_internal_value(data)
        for key in data:
            if key not in self.fields and key not in self.reserved_keys:
                validated[key] = data[key]
        return validated


# -- tasks -----------------------------------------------------------------


class TaskIdsSerializer(StrictSerializer):
    task_ids = serializers.ListField(child=serializers.UUIDField(), required=False, default=list)


class BulkAssignSerializer(TaskIdsSerializer):
    assignee_id = serializers.UUIDField(required=False, allow_null=True)
    team_id = serializers.UUIDField(required=False, allow_null=True)


#: most tasks one bulk-status request may carry
BULK_STATUS_MAX_ITEMS = 100
#: entities in one ``tasks/type-status/`` request
TYPE_STATUS_MAX_IDS = 100


class BulkStatusSerializer(StrictSerializer):
    task_ids = serializers.ListField(
        child=serializers.UUIDField(), min_length=1, max_length=BULK_STATUS_MAX_ITEMS
    )
    status = serializers.CharField(max_length=30)


class TaskReopenSerializer(StrictSerializer):
    reason = serializers.CharField(max_length=500)


class ShotReopenSerializer(StrictSerializer):
    """``POST shots/{id}/reopen/`` (CR-76): why the approved shot is open again."""

    reason = serializers.CharField(max_length=500)


class TaskTypeStatusQuerySerializer(serializers.Serializer):  # type: ignore[type-arg]  # pyright: ignore[reportMissingTypeArgument]
    """The query of ``GET tasks/type-status/`` (CR-71); ``entity_ids`` is comma-separated."""

    entity_type = serializers.ChoiceField(choices=("Shot", "Asset"))
    entity_ids = serializers.ListField(
        child=serializers.UUIDField(), min_length=1, max_length=TYPE_STATUS_MAX_IDS
    )


# -- versions --------------------------------------------------------------


class VersionPublishingInfoSerializer(OpenSerializer):
    dcc_software = serializers.CharField(required=False, allow_blank=True)
    dcc_version = serializers.CharField(required=False, allow_blank=True)
    usd_stage_path = serializers.CharField(required=False, allow_blank=True)
    usd_layer_identifier = serializers.CharField(required=False, allow_blank=True)
    pyblish_status = serializers.CharField(required=False, allow_blank=True)
    is_hero_promoted = serializers.BooleanField(required=False)
    published_at = serializers.CharField(required=False, allow_blank=True)
    publisher_name = serializers.CharField(required=False, allow_blank=True)
    publisher_id = serializers.CharField(required=False, allow_blank=True)
    comment = serializers.CharField(required=False, allow_blank=True)
    reserved_keys = ("id",)


class PublishVersionSerializer(OpenSerializer):
    """Publishing info, either nested under ``publishing_info`` or sent flat."""

    publishing_info = VersionPublishingInfoSerializer(required=False)

    def to_internal_value(self, data):
        if not hasattr(data, "keys"):
            raise serializers.ValidationError({"non_field_errors": ["Expected an object."]})
        nested = data.get("publishing_info")
        info = VersionPublishingInfoSerializer(data=nested if isinstance(nested, dict) else data)
        info.is_valid(raise_exception=True)
        return {"publishing_info": dict(info.validated_data)}


#: most other tasks one decision may send back
DECISION_MAX_PARTS = 20


class VersionDecisionSerializer(StrictSerializer):
    """``POST versions/{id}/decision/`` (CR-72)."""

    decision = serializers.ChoiceField(choices=("approve", "retake", "keep_going"))
    note = serializers.CharField(required=False, allow_blank=True, default="", max_length=5000)
    frame_number = serializers.IntegerField(
        required=False, allow_null=True, default=None, min_value=0, max_value=2147483647
    )
    parts = serializers.ListField(
        child=serializers.UUIDField(), required=False, default=list, max_length=DECISION_MAX_PARTS
    )
    #: CR-90: made in this playlist's Dailies session, so the artist is told once, with the session's notes
    playlist_id = serializers.UUIDField(required=False, allow_null=True, default=None)

    def validate(self, attrs):
        if attrs["decision"] == "retake" and not attrs["note"].strip():
            raise serializers.ValidationError({"note": ["Say what to fix."]})
        if attrs["decision"] != "retake" and attrs["parts"]:
            raise serializers.ValidationError({"parts": ["Only a retake sends parts back."]})
        return attrs


class VersionCheckSerializer(StrictSerializer):
    """``POST versions/{id}/check/`` (CR-86): pass checked work on for approval."""

    note = serializers.CharField(required=False, allow_blank=True, default="", max_length=5000)
    frame_number = serializers.IntegerField(
        required=False, allow_null=True, default=None, min_value=0, max_value=2147483647
    )
    # Omitted or null: the project's supervisor (Q-86-1 = A)
    reviewer_id = serializers.UUIDField(required=False, allow_null=True, default=None)


class AddToPlaylistSerializer(StrictSerializer):
    playlist_id = serializers.UUIDField(required=False, allow_null=True)
    playlist_name = serializers.CharField(required=False, allow_blank=True, max_length=255)


class RenameCodeSerializer(StrictSerializer):
    code = serializers.CharField(max_length=50)


# -- timelogs --------------------------------------------------------------


class OverrideReasonSerializer(StrictSerializer):
    """Body of an action that an override permission may carry (reason mandatory when used)."""

    override_reason = serializers.CharField(required=False, allow_blank=True, max_length=500)


class ApproveTimelogSerializer(OverrideReasonSerializer):
    pass


class AttentionQuerySerializer(StrictSerializer):
    """``GET projects/{id}/attention/`` (CR-89): the limits, each 1 to 30."""

    waiting_days = serializers.IntegerField(required=False, default=3, min_value=1, max_value=30)
    retakes = serializers.IntegerField(required=False, default=3, min_value=1, max_value=30)


#: the most logs one ``bulk-approve`` call takes (CR-88; CR-48's cap)
TIMELOG_BULK_MAX = 500


class BulkApproveTimelogsSerializer(StrictSerializer):
    """``POST timelogs/bulk-approve/`` (CR-88)."""

    ids = serializers.ListField(
        child=serializers.UUIDField(), min_length=1, max_length=TIMELOG_BULK_MAX
    )

    def validate_ids(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("Each log is listed once.")
        return value


class RejectTimelogSerializer(OverrideReasonSerializer):
    rejection_reason = serializers.CharField(max_length=2000)


class PromoteVersionSerializer(OverrideReasonSerializer):
    pass


# -- playlists -------------------------------------------------------------


class AddEntrySerializer(OpenSerializer):
    """A playlist entry; ``id`` and ``item_order`` are assigned by the server."""

    version_id = serializers.UUIDField(required=False, allow_null=True)
    reserved_keys = ("id", "item_order")


class RemoveEntrySerializer(StrictSerializer):
    entry_id = serializers.CharField()


class ReorderEntriesSerializer(StrictSerializer):
    entries = serializers.ListField(child=serializers.DictField(), required=False)


class ShareSettingsSerializer(OpenSerializer):
    is_public = serializers.BooleanField(required=False)
    allow_client_approval = serializers.BooleanField(required=False)
    require_passcode = serializers.BooleanField(required=False)
    client_id = serializers.CharField(required=False, allow_blank=True)
    expires_at = serializers.CharField(required=False, allow_blank=True, allow_null=True)


# -- reviews ---------------------------------------------------------------


class ReviewNotesSerializer(OverrideReasonSerializer):
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)


#: what a verdict can be: a decision, or ``Pending Review`` (the default, nothing decided yet)
REVIEW_VERDICTS = ("Pending Review", "Approved", "Rejected", "Changes Requested", "Retake")


class ReviewVerdictSerializer(ReviewNotesSerializer):
    verdict = serializers.CharField(required=False, max_length=30, default="Pending Review")

    def validate_verdict(self, value):
        if value not in REVIEW_VERDICTS:
            raise serializers.ValidationError(f"Must be one of: {', '.join(REVIEW_VERDICTS)}.")
        return value


class ParticipantVerdictSerializer(ReviewVerdictSerializer):
    participant_id = serializers.CharField()
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class AnnotationSerializer(StrictSerializer):
    frame_number = serializers.IntegerField(required=False, allow_null=True)
    timecode = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    author_name = serializers.CharField(required=False, allow_blank=True)
    comment = serializers.CharField(required=False, allow_blank=True, default="")
    drawing_coordinates = serializers.JSONField(required=False, allow_null=True)
    #: a version shown in the review; absent or null: the whole review (C-RP-05)
    version_id = serializers.UUIDField(required=False, allow_null=True)


class ReviewCommentSerializer(StrictSerializer):
    frame_number = serializers.IntegerField(required=False, allow_null=True)
    timecode = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    author = serializers.CharField(required=False, allow_blank=True)
    text = serializers.CharField(required=False, allow_blank=True)
    comment = serializers.CharField(required=False, allow_blank=True)
    is_client_visible = serializers.BooleanField(required=False, default=True)
    tags = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    parent_id = serializers.UUIDField(required=False, allow_null=True)
    #: a version shown in the review; absent or null: the whole review. A reply takes its thread's (C-RP-05)
    version_id = serializers.UUIDField(required=False, allow_null=True)

    def validate(self, attrs):
        # ``text`` and ``comment`` are the same thing (the old clients said ``comment``): one of them must say something.
        if not (attrs.get("text") or attrs.get("comment") or "").strip():
            raise serializers.ValidationError({"text": ["A comment needs some text."]})
        return attrs


class ReviewNoteSerializer(StrictSerializer):
    category = serializers.CharField(required=False, default="General", max_length=50)
    author_name = serializers.CharField(required=False, allow_blank=True)
    author_role = serializers.CharField(required=False, allow_blank=True, default="")
    content = serializers.CharField(required=False, allow_blank=True, default="")
    is_pinned = serializers.BooleanField(required=False, default=False)


class ReviewParticipantAddSerializer(StrictSerializer):
    user_id = serializers.UUIDField()
    role = serializers.CharField(required=False, allow_blank=True, default="", max_length=100)


class ReviewVersionAddSerializer(StrictSerializer):
    version_id = serializers.CharField()


# -- scheduling ------------------------------------------------------------


class LinkAssetSerializer(StrictSerializer):
    """Body of ``POST /shots/{id}/assets/``: the asset (id or code) with how many and a note."""

    asset_id = serializers.CharField(max_length=100)
    quantity = serializers.IntegerField(min_value=1, max_value=100000, default=1)
    notes = serializers.CharField(allow_blank=True, default="", max_length=5000)


class AssetLinkUpdateSerializer(StrictSerializer):
    """Body of ``PATCH /shots/{id}/assets/{asset}/``."""

    quantity = serializers.IntegerField(min_value=1, max_value=100000, required=False)
    notes = serializers.CharField(allow_blank=True, required=False, max_length=5000)


def validated(serializer_class: type[serializers.Serializer], data: Any) -> dict[str, Any]:  # type: ignore[type-arg]  # pyright: ignore[reportMissingTypeArgument]
    """Validate ``data`` with ``serializer_class``; a bad body is a 400."""
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return dict(serializer.validated_data)
