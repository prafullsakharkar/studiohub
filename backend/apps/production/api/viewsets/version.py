from django.conf import settings
from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.api.pagination import StandardPagination
from apps.production.api.filtersets.version import VersionFilterSet
from apps.production.api.serializers.actions import (
    AddToPlaylistSerializer,
    PromoteVersionSerializer,
    PublishVersionSerializer,
    VersionCheckSerializer,
    VersionDecisionSerializer,
    validated,
)
from apps.production.api.serializers.review_media import (
    ReviewMediaFromStorageSerializer,
    ReviewMediaSequenceOpenSerializer,
    ReviewMediaSerializer,
    ReviewMediaUploadSerializer,
)
from apps.production.api.serializers.version.create import VersionCreateSerializer
from apps.production.api.serializers.version.detail import VersionDetailSerializer
from apps.production.api.serializers.version.list import VersionListSerializer
from apps.production.api.serializers.version.update import VersionUpdateSerializer
from apps.production.api.viewsets.base import ProductionEntityViewSet
from apps.production.api.viewsets.status_history import StatusHistoryMixin
from apps.production.constants.permissions import PlaylistPermissions, VersionPermissions
from apps.production.exceptions import ReviewMediaDisabled
from apps.production.models import Asset, Playlist, PlaylistEntry, Shot, Task
from apps.production.permissions.review_media import require_manage_review_media
from apps.production.selectors.base import ProductionBaseSelector
from apps.production.selectors.review_media import ReviewMediaSelector
from apps.production.selectors.version import VersionReadSelector
from apps.production.services.playlist import PlaylistService
from apps.production.services.review_media import ReviewMediaService
from apps.production.services.version import VersionService
from apps.production.services.version_check import VersionCheckService
from apps.production.services.version_decision import VersionDecisionService
from apps.production.validators.references import require_project_member, resolve_in_project


class VersionViewSet(StatusHistoryMixin, ProductionEntityViewSet):  # pyright: ignore[reportMissingTypeArgument]
    selector_class = VersionReadSelector
    service_class = VersionService
    pagination_class = StandardPagination
    filterset_class = VersionFilterSet
    serializer_map = {
        "list": VersionListSerializer,
        "retrieve": VersionDetailSerializer,
        "create": VersionCreateSerializer,
        "update": VersionUpdateSerializer,
        "partial_update": VersionUpdateSerializer,
    }

    permission_map = {
        "list": (VersionPermissions.VIEW,),
        "retrieve": (VersionPermissions.VIEW,),
        "status_history": (VersionPermissions.VIEW,),
        "create": (VersionPermissions.CREATE,),
        "update": (VersionPermissions.UPDATE,),
        "partial_update": (VersionPermissions.UPDATE,),
        "destroy": (VersionPermissions.DELETE,),
        "publish": (VersionPermissions.PUBLISH,),
        "unpublish": (VersionPermissions.PUBLISH,),
        "archive": (VersionPermissions.UPDATE,),
        "promote": (VersionPermissions.PUBLISH,),
        # CR-72: approving also needs version.publish and task.approve (the service checks)
        "decision": (VersionPermissions.UPDATE,),
        # CR-86: who may decide may pass checked work on (the service checks the rest)
        "check": (VersionPermissions.UPDATE,),
        "add_to_playlist": (VersionPermissions.UPDATE, PlaylistPermissions.UPDATE),
        "archived": (VersionPermissions.VIEW,),
        "restore": (VersionPermissions.UPDATE,),
        "review_media": (VersionPermissions.VIEW,),
        # C-RP-26: reach decides the 404; require_manage_review_media the 403
        "upload_review_media": (VersionPermissions.VIEW,),
        "open_review_sequence": (VersionPermissions.VIEW,),
        # RP-18 (C-RP-48): as an upload
        "review_media_from_storage": (VersionPermissions.VIEW,),
    }

    search_fields = ("code", "version_number", "entity_code")
    ordering_fields = ("code", "created_at", "version_number")

    #: what a published version may still change (the rest needs it unpublished first)
    EDITABLE_WHEN_PUBLISHED = frozenset({"notes", "tags"})

    def validate_references(self, project, data, instance=None):
        """
        Shot, asset, task and artist must belong to the version's own project; the shot or asset must
        agree with the task's; the entity text, if sent, must agree with the shot or asset (D-29).
        """
        from rest_framework.exceptions import ValidationError

        if project is None:
            return
        for field, model in (("shot", Shot), ("asset", Asset), ("task", Task)):
            if data.get(field) is not None:
                resolve_in_project(model, project, data[field], field=field)
        require_project_member(project, data.get("artist"), field="artist", label="artist")

        shot = data.get("shot", getattr(instance, "shot", None))
        asset = data.get("asset", getattr(instance, "asset", None))
        task = data.get("task", getattr(instance, "task", None))
        shot, asset = VersionService.entity_of(shot=shot, asset=asset, task=task)
        entity = shot or asset
        if entity is not None:
            derived = {
                "entity_type": type(entity).__name__,
                "entity_id": str(entity.pk),
                "entity_code": entity.code,
                "entity_name": getattr(entity, "name", "") or "",
            }
            for key, expected in derived.items():
                given = str(data.get(key) or "").strip()
                if given and given.lower() != expected.lower():
                    raise ValidationError({key: ["Derived from the version's shot or asset."]})

    def perform_update(self, serializer):
        instance = serializer.instance
        if instance.is_published:
            from rest_framework.exceptions import ValidationError

            changed = sorted(
                key
                for key, value in serializer.validated_data.items()
                if key not in self.EDITABLE_WHEN_PUBLISHED and value != getattr(instance, key, None)
            )
            if changed:
                raise ValidationError(
                    {
                        "detail": [
                            "A published version cannot be changed except its notes and tags. "
                            "Unpublish it first."
                        ],
                        "fields": changed,
                    }
                )
        super().perform_update(serializer)

    def _apply_update(self, instance, data, *, allow_override=True):
        """
        A status change from the menu on a task's newest version waiting for review is the Dailies
        decision (CR-76, Q-76-3 = A, D-52): the task moves with it and approving needs
        ``task.approve``. Every other update is unchanged. ``allow_override`` is False only for a bulk
        item, which keeps moving the version alone.
        """
        decision = (
            VersionDecisionService.menu_decision(instance, data.get("status"))
            if allow_override
            else None
        )
        if decision is None:
            return super()._apply_update(instance, data, allow_override=allow_override)
        rest = {key: value for key, value in data.items() if key != "status"}
        with transaction.atomic():
            result = VersionDecisionService.decide(
                actor=self.request.user,
                version=instance,
                decision=decision,
                can=self.can,
                reachable=ProductionBaseSelector.scope_by_project_membership(
                    Task.objects.all(), request=self.request
                ),
            )
            return self.service_class.update(result.version, user=self.request.user, **rest)

    @extend_schema(request=PublishVersionSerializer)
    @action(detail=True, methods=["post"], url_path="publish")
    def publish(self, request, *args, **kwargs):
        """Publish an approved version; records who and when."""
        instance = self.get_object()
        info = validated(PublishVersionSerializer, request.data)["publishing_info"]
        instance = VersionService.publish_version(actor=request.user, version=instance, info=info)
        return Response(
            VersionDetailSerializer(instance, context=self.get_serializer_context()).data
        )

    @action(detail=True, methods=["post"], url_path="unpublish")
    def unpublish(self, request, *args, **kwargs):
        instance = self.get_object()
        instance = VersionService.unpublish_version(actor=request.user, version=instance)
        return Response(
            VersionDetailSerializer(instance, context=self.get_serializer_context()).data
        )

    @extend_schema(request=PromoteVersionSerializer)
    @action(detail=True, methods=["post"], url_path="promote")
    def promote(self, request, *args, **kwargs):
        instance = self.get_object()
        body = validated(PromoteVersionSerializer, request.data)
        VersionService.promote_version(
            actor=request.user,
            version=instance,
            **self.status_kwargs(body.get("override_reason")),
        )
        return Response(
            VersionDetailSerializer(instance, context=self.get_serializer_context()).data
        )

    @extend_schema(request=VersionDecisionSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path="decision")
    def decision(self, request, *args, **kwargs):
        """Approve, retake or keep going: the version, its task and the note in one step (CR-72)."""
        body = validated(VersionDecisionSerializer, request.data)
        tasks = ProductionBaseSelector.scope_by_project_membership(
            Task.objects.all(), request=request
        )
        version = self.get_object()
        result = VersionDecisionService.decide(
            actor=request.user,
            version=version,
            decision=body["decision"],
            can=self.can,
            reachable=tasks,
            note=body["note"],
            frame_number=body["frame_number"],
            part_ids=body["parts"],
            playlist=self._session_playlist(body["playlist_id"], version),
        )
        version = self.get_queryset().get(pk=result.version.pk)
        return Response(
            {
                "version": VersionDetailSerializer(
                    version, context=self.get_serializer_context()
                ).data,
                "tasks": [
                    {
                        "id": str(row.task.pk),
                        "code": row.task.code,
                        "status": row.task.status,
                        "moved": row.moved,
                    }
                    for row in result.tasks
                ],
                "note_ids": [str(note.pk) for note in result.notes],
            }
        )

    def _session_playlist(self, playlist_id, version):
        """CR-90: the playlist a decision is made in, one the caller may open that lists ``version``; or ``None``."""
        if not playlist_id:
            return None
        from rest_framework.exceptions import ValidationError

        playlist = (
            ProductionBaseSelector.scope_by_project_membership(Playlist.objects.all(), request=self.request)
            .filter(pk=playlist_id)
            .first()
        )
        if playlist is None:
            raise ValidationError({"playlist_id": ["Unknown playlist."]})
        if not PlaylistEntry.objects.filter(playlist=playlist, version=version, is_deleted=False).exists():
            raise ValidationError({"playlist_id": ["This playlist does not list the version."]})
        return playlist

    @extend_schema(request=VersionCheckSerializer, responses=VersionDetailSerializer)
    @action(detail=True, methods=["post"], url_path="check")
    def check(self, request, *args, **kwargs):
        """Pass checked work on for approval: recorded on the version, the task to the approver (CR-86)."""
        body = validated(VersionCheckSerializer, request.data)
        tasks = ProductionBaseSelector.scope_by_project_membership(
            Task.objects.all(), request=request
        )
        version, _task, _note = VersionCheckService.check(
            actor=request.user,
            version=self.get_object(),
            can=self.can,
            reachable=tasks,
            note=body["note"],
            frame_number=body["frame_number"],
            reviewer_id=body["reviewer_id"],
        )
        version = self.get_queryset().get(pk=version.pk)
        return Response(VersionDetailSerializer(version, context=self.get_serializer_context()).data)

    @extend_schema(request=AddToPlaylistSerializer)
    @action(detail=True, methods=["post"], url_path="add-to-playlist")
    def add_to_playlist(self, request, *args, **kwargs):
        instance = self.get_object()
        body = validated(AddToPlaylistSerializer, request.data)
        playlist_id = body.get("playlist_id")
        # The playlist must belong to the version's project; a playlist of another
        # project fails like an unknown id. Nothing is written when it does.
        playlist = (
            resolve_in_project(Playlist, instance.project, playlist_id, field="playlist_id", label="playlist")
            if playlist_id
            else None
        )
        # The playlist entry is the only record (C-RP-02); the version's ``playlists`` JSON is no longer written.
        if playlist is not None:
            PlaylistService.add_entry(user=request.user, playlist=playlist, version_ref=instance.id)
        return Response(
            VersionDetailSerializer(instance, context=self.get_serializer_context()).data
        )

    # ------------------------------------------------------------------ review media (C-RP-19)

    @extend_schema(responses=ReviewMediaSerializer(many=True))
    @action(detail=True, methods=["get"], url_path="review-media", pagination_class=None)
    def review_media(self, request, *args, **kwargs):
        """Every review media row of the version, newest first."""
        version = self.get_object()
        rows = ReviewMediaSelector.for_version(version)
        return Response(ReviewMediaSerializer(rows, many=True, context={"request": request}).data)

    @extend_schema(
        request={"multipart/form-data": ReviewMediaUploadSerializer},
        responses={202: ReviewMediaSerializer},
    )
    @review_media.mapping.post
    def upload_review_media(self, request, *args, **kwargs):
        """Upload a review movie or still; the media worker processes it (202)."""
        version = self.get_object()
        require_manage_review_media(request, version)  # C-RP-26
        if not settings.REVIEW_MEDIA_ENABLED:
            raise ReviewMediaDisabled()  # before the body is read
        body = ReviewMediaUploadSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        row = ReviewMediaService.upload(
            actor=request.user,
            version=version,
            upload=body.validated_data["file"],
            color_space=body.validated_data.get("color_space", ""),
        )
        data = ReviewMediaSerializer(row, context={"request": request}).data
        return Response(data, status=status.HTTP_202_ACCEPTED)

    @extend_schema(
        request=ReviewMediaSequenceOpenSerializer,
        responses={201: ReviewMediaSerializer},
    )
    @action(detail=True, methods=["post"], url_path="review-media/sequence")
    def open_review_sequence(self, request, *args, **kwargs):
        """Open an image sequence upload; its frames follow in parts (C-RP-31, 201)."""
        version = self.get_object()
        require_manage_review_media(request, version)  # C-RP-26
        if not settings.REVIEW_MEDIA_ENABLED:
            raise ReviewMediaDisabled()
        body = ReviewMediaSequenceOpenSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        row = ReviewMediaService.open_sequence(
            actor=request.user, version=version, **body.validated_data
        )
        data = ReviewMediaSerializer(row, context={"request": request}).data
        return Response(data, status=status.HTTP_201_CREATED)

    @extend_schema(
        request=ReviewMediaFromStorageSerializer,
        responses={202: ReviewMediaSerializer},
    )
    @action(detail=True, methods=["post"], url_path="review-media/from-storage")
    def review_media_from_storage(self, request, *args, **kwargs):
        """Make the review copy from a render in the project's review folder (RP-18, C-RP-48, 202)."""
        version = self.get_object()
        require_manage_review_media(request, version)  # C-RP-26
        if not settings.REVIEW_MEDIA_ENABLED:
            raise ReviewMediaDisabled()
        body = ReviewMediaFromStorageSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        row = ReviewMediaService.open_from_path(
            actor=request.user, version=version, **body.validated_data
        )
        data = ReviewMediaSerializer(row, context={"request": request}).data
        return Response(data, status=status.HTTP_202_ACCEPTED)
