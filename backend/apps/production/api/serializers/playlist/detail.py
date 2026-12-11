from rest_framework import serializers

from .base import PlaylistSerializer


class PlaylistDetailSerializer(PlaylistSerializer):
    #: CR-90: decisions of this playlist's Dailies session whose notes are not sent yet
    notes_waiting = serializers.SerializerMethodField()

    class Meta(PlaylistSerializer.Meta):
        fields = (*PlaylistSerializer.Meta.fields, "notes_waiting")

    def get_notes_waiting(self, obj) -> int:
        from apps.production.services.session_notes import SessionNotesService

        return SessionNotesService.waiting(obj)
