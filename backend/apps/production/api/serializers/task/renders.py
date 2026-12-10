"""``GET tasks/{id}/renders/`` (docs/sync CR-84): the renders waiting in the task's folder, for the schema."""

from typing import Any

from rest_framework import serializers


class RenderSerializer(serializers.Serializer[Any]):
    #: relative to the project's review folder, as ``POST tasks/{id}/submit/`` takes it (``%0Nd`` for a sequence)
    path = serializers.CharField()
    name = serializers.CharField()
    kind = serializers.ChoiceField(choices=("movie", "still", "sequence"))
    first_frame = serializers.IntegerField(allow_null=True)
    last_frame = serializers.IntegerField(allow_null=True)
    frames = serializers.IntegerField(allow_null=True)
    missing = serializers.IntegerField(allow_null=True)
    modified_at = serializers.DateTimeField()


class TaskRendersSerializer(serializers.Serializer[Any]):
    available = serializers.BooleanField()
    truncated = serializers.BooleanField()
    renders = RenderSerializer(many=True)
