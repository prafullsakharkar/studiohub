"""The question ``GET analytics/query/`` takes (CR-104, D-74)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers

from apps.production.api.serializers.actions import StrictSerializer
from apps.production.models import Project, Sequence
from apps.production.selectors.analytics_query import (
    GROUPS,
    MEASURES,
    MOST_WEEKS,
    WEEKS,
    AnalyticsQuery,
    AnalyticsQuerySelector,
    monday,
)

#: outside these a date is a slip of the pen, and the day after the last one must exist
FIRST_DAY, LAST_DAY = date(2000, 1, 1), date(2100, 1, 1)


class AnalyticsQuerySerializer(StrictSerializer):
    """
    Refuses what a list route would ignore: an unknown parameter, one given twice or left empty, and an id or department
    nobody knows. In a figure each of them would read as a confident wrong number.
    """

    measure = serializers.ChoiceField(choices=MEASURES)
    group_by = serializers.ChoiceField(choices=GROUPS, default="none")
    project = serializers.UUIDField(required=False)
    department = serializers.CharField(required=False, max_length=100)
    person = serializers.UUIDField(required=False)
    sequence = serializers.UUIDField(required=False)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)

    def to_internal_value(self, data):
        if hasattr(data, "getlist"):
            twice = sorted(key for key in data if len(data.getlist(key)) > 1)
            if twice:
                raise serializers.ValidationError({key: ["Give this once."] for key in twice})
            # Left to itself the field would be skipped, and the figure given without the filter.
            empty = sorted(key for key in data if not data[key].strip())
            if empty:
                raise serializers.ValidationError({key: ["This is empty."] for key in empty})
        return super().to_internal_value(data)

    def _in_reach(self, model: Any, pk: Any, what: str) -> Any:
        found = AnalyticsQuerySelector.scoped(model, self.context["request"]).filter(pk=pk).first()
        if found is None:  # the same words whether it doesn't exist or isn't theirs
            raise serializers.ValidationError(f"There is no such {what}, or you can't open it.")
        return found

    def validate_project(self, value):
        return self._in_reach(Project, value, "project")

    def validate_sequence(self, value):
        return self._in_reach(Sequence, value, "sequence")

    def validate_person(self, value):
        if not get_user_model().objects.filter(pk=value).exists():
            raise serializers.ValidationError("There is no such person.")
        return value

    def validate_department(self, value):
        if not AnalyticsQuerySelector.knows_department(self.context["request"], value):
            raise serializers.ValidationError("There is no such department.")
        return value

    def _day(self, value: date) -> date:
        if not FIRST_DAY <= value <= LAST_DAY:
            raise serializers.ValidationError(f"Give a date from {FIRST_DAY} to {LAST_DAY}.")
        return value

    validate_start_date = validate_end_date = _day

    def validate(self, attrs):
        project, sequence = attrs.get("project"), attrs.get("sequence")
        if project and sequence and sequence.project_id != project.pk:
            raise serializers.ValidationError(
                {"sequence": ["This sequence is in another project."]}
            )

        start, end = attrs.get("start_date"), attrs.get("end_date")
        if attrs["group_by"] == "week":
            end = end or max(timezone.localdate(), start or FIRST_DAY)
            start = start or monday(end) - timedelta(weeks=WEEKS - 1)
            if (monday(end) - monday(start)).days // 7 >= MOST_WEEKS:
                raise serializers.ValidationError(
                    {"start_date": [f"Ask for {MOST_WEEKS} weeks at most."]}
                )
        if start and end and start > end:
            raise serializers.ValidationError({"start_date": ["The start is after the end."]})
        attrs["start_date"], attrs["end_date"] = start, end
        return attrs

    def question(self) -> AnalyticsQuery:
        data = dict(self.validated_data)
        return AnalyticsQuery(person_id=data.pop("person", None), **data)


class AnalyticsGroupSerializer(serializers.Serializer):  # type: ignore[type-arg]  # pyright: ignore[reportMissingTypeArgument]
    id = serializers.CharField(
        allow_null=True, help_text="Null: rows without a value for the grouping."
    )
    label = serializers.CharField(allow_blank=True)  # pyright: ignore[reportAssignmentType]
    value = serializers.JSONField(help_text="A count, or hours as text with two decimals.")
    pending = serializers.CharField(
        required=False, help_text="Only for hours: waiting for approval."
    )


class AnalyticsAnswerSerializer(serializers.Serializer):  # type: ignore[type-arg]  # pyright: ignore[reportMissingTypeArgument]
    """For the OpenAPI schema: the answer is built by the selector."""

    measure = serializers.ChoiceField(choices=MEASURES)
    group_by = serializers.ChoiceField(choices=GROUPS)
    unit = serializers.ChoiceField(choices=("hours", "count"))
    own_only = serializers.BooleanField(help_text="Only the caller's own hours were added up.")
    filters = serializers.DictField()
    time_zone = serializers.CharField()
    as_of = serializers.DateTimeField()
    since = serializers.DateTimeField(
        allow_null=True, help_text="The first status change on record."
    )
    total = serializers.JSONField()
    pending = serializers.CharField(required=False)
    groups = AnalyticsGroupSerializer(many=True)
    more = serializers.IntegerField(
        help_text="Groups left out; their values still count in the total."
    )
