"""
CR-52: files on a version, review, shot, asset or task. Whoever may open the record sees them, the
uploader edits them, the uploader and ``file.delete`` holders delete them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.core import providers
from apps.core.models.attachment import Attachment
from apps.core.services.attachment_records import ATTACHMENT_RECORDS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import ProjectMembership, ReviewItem, ReviewParticipant
from apps.production.tests.factories import (
    AssetFactory,
    ProjectFactory,
    ReviewFactory,
    ShotFactory,
    TaskFactory,
    VersionFactory,
)

pytestmark = pytest.mark.django_db

URL = "/api/v1/core/attachments/"
PDF = b"%PDF-1.4\n% reference\n"
VIEWS = ("version.view", "review.view", "shot.view", "asset.view", "task.view")
FACTORIES = {
    "Version": VersionFactory,
    "Review": ReviewFactory,
    "Shot": ShotFactory,
    "Asset": AssetFactory,
    "Task": TaskFactory,
}


@pytest.fixture(autouse=True)
def _media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.MEDIA_ACCEL_PREFIX = ""


@pytest.fixture
def project():
    return ProjectFactory.create(code="CR52")


@pytest.fixture
def shot(project):
    return ShotFactory.create(project=project)


class _Client(APIClient):
    user: Any = None


def _member(project, *codes, **membership) -> _Client:
    """A client signed in as a member of ``project`` with every view code and ``codes``."""
    user = UserFactory.create()
    grant_permissions(user, *VIEWS, *codes)
    if project is not None:
        ProjectMembership.objects.create(
            user=user, project=project, status="active", role="Artist", **membership
        )
    api = _Client()
    api.force_authenticate(user=user)
    api.user = user
    return api


def _attach(api, record, kind="Shot", name="ref.pdf", **extra):
    body = {
        "file": SimpleUploadedFile(name, PDF),
        "name": name,
        "entity_type": kind,
        "entity_id": str(getattr(record, "pk", record)),
        **extra,
    }
    return api.post(URL, body, format="multipart")


def _names(api, record, kind="Shot"):
    response = api.get(URL, {"entity_type": kind, "entity_id": str(record.pk)})
    assert response.status_code == 200
    return [row["name"] for row in response.json()["results"]]


def _only():
    return Attachment.objects.get()


class TestSeeing:
    @pytest.mark.parametrize("kind", sorted(FACTORIES))
    def test_a_member_sees_and_downloads_what_a_colleague_attached(self, project, kind):
        record = FACTORIES[kind].create(project=project)
        uploader, colleague = _member(project), _member(project)

        assert _attach(uploader, record, kind).status_code == 201

        rows = colleague.get(URL, {"entity_type": kind, "entity_id": str(record.pk)}).json()
        row = rows["results"][0]
        assert rows["count"] == 1
        assert (row["entity_type"], row["entity_id"]) == (kind, str(record.pk))
        assert row["created_by"] == str(uploader.user.pk)
        assert row["created_by_name"]
        assert colleague.get(f"{URL}{row['id']}/").status_code == 200
        assert APIClient().get(row["download_url"]).status_code == 200

    def test_someone_outside_the_project_sees_nothing(self, project, shot):
        _attach(_member(project), shot)
        outsider = _member(ProjectFactory.create())

        assert _names(outsider, shot) == []
        assert outsider.get(f"{URL}{_only().pk}/").status_code == 404
        assert outsider.delete(f"{URL}{_only().pk}/").status_code == 404

    def test_the_records_view_code_is_needed(self, project, shot):
        _attach(_member(project), shot)
        user = UserFactory.create()
        grant_permissions(user, "task.view")
        ProjectMembership.objects.create(user=user, project=project, status="active")
        api = APIClient()
        api.force_authenticate(user=user)

        assert _names(api, shot) == []

    def test_a_vendor_sees_the_files_of_its_own_shots_only(self, project, shot):
        other = ShotFactory.create(project=project)
        TaskFactory.create(project=project, shot=shot, vendor_id="VEN-1")
        studio = _member(project)
        _attach(studio, shot)
        _attach(studio, other)
        vendor = _member(project, vendor_id="VEN-1")

        assert _names(vendor, shot) == ["ref.pdf"]
        assert _names(vendor, other) == []
        assert _attach(vendor, other).status_code == 400

    def test_a_client_sees_the_files_of_their_reviews_and_not_of_shots(self, project, shot):
        review = ReviewFactory.create(project=project)
        version = VersionFactory.create(project=project, shot=shot)
        ReviewItem.objects.create(review=review, version=version)
        studio = _member(project)
        _attach(studio, shot)
        _attach(studio, review, "Review")
        _attach(studio, version, "Version")
        client = _member(project, client_id="CLI-1")
        assert _names(client, review, "Review") == []

        ReviewParticipant.objects.create(review=review, user=client.user)

        assert _names(client, review, "Review") == ["ref.pdf"]
        assert _names(client, version, "Version") == ["ref.pdf"]
        assert _names(client, shot) == []

    def test_the_uploader_loses_the_file_with_the_project(self, project, shot):
        uploader = _member(project)
        _attach(uploader, shot)
        link = uploader.get(f"{URL}{_only().pk}/").json()["download_url"]

        ProjectMembership.objects.filter(user=uploader.user).update(status="inactive")

        assert uploader.get(URL).json()["count"] == 0
        assert uploader.get(f"{URL}{_only().pk}/").status_code == 404
        assert APIClient().get(link).status_code == 404

    def test_archiving_the_record_hides_its_files_and_restoring_brings_them_back(
        self, project, shot
    ):
        api = _member(project)
        _attach(api, shot)

        shot.soft_delete()
        assert _names(api, shot) == []

        shot.restore()
        assert _names(api, shot) == ["ref.pdf"]

    def test_the_list_without_a_record_is_the_callers_own_uploads(self, project, shot):
        mine, theirs = _member(project), _member(project)
        _attach(mine, shot, name="mine.pdf")
        _attach(theirs, shot, name="theirs.pdf")

        assert [row["name"] for row in mine.get(URL).json()["results"]] == ["mine.pdf"]
        assert [row["name"] for row in mine.get("/api/v1/attachments/").json()] == ["mine.pdf"]
        assert mine.get(URL, {"entity_type": "Shot"}).json()["count"] == 1
        assert sorted(_names(mine, shot)) == ["mine.pdf", "theirs.pdf"]

    def test_the_kind_of_record_must_match(self, project, shot):
        api = _member(project)
        _attach(api, shot)

        assert _names(api, shot, "Asset") == []

    def test_a_file_on_no_record_stays_its_uploaders_own(self, project):
        uploader, manager = _member(project), _member(project, "file.delete")
        uploader.post(URL, {"file": SimpleUploadedFile("own.pdf", PDF)}, format="multipart")

        assert manager.get(f"{URL}{_only().pk}/").status_code == 404
        assert manager.delete(f"{URL}{_only().pk}/").status_code == 404
        assert uploader.get(URL).json()["count"] == 1

    def test_without_a_provider_no_record_has_files(self, project, shot):
        api = _member(project)
        _attach(api, shot)
        provider = providers.get(ATTACHMENT_RECORDS)
        providers.unregister(ATTACHMENT_RECORDS)
        try:
            assert _names(api, shot) == []
            assert _attach(api, shot).status_code == 400
        finally:
            providers.register(ATTACHMENT_RECORDS, provider)


class TestAttaching:
    def test_a_record_out_of_reach_answers_like_one_that_does_not_exist(self, project):
        hidden = ShotFactory.create(project=ProjectFactory.create())
        api = _member(project)

        out_of_reach, missing = _attach(api, hidden), _attach(api, uuid4())

        assert out_of_reach.status_code == missing.status_code == 400
        assert out_of_reach.json()["entity_id"] == missing.json()["entity_id"] == ["Unknown shot."]
        assert Attachment.objects.count() == 0

    @pytest.mark.parametrize(
        "body",
        [
            {"entity_type": "Project"},
            {"entity_type": "shot"},
            {"entity_type": ""},
            {"entity_id": ""},
            {"entity_id": "not-a-uuid"},
        ],
        ids=["no-files-on-it", "wrong-case", "no-type", "no-id", "bad-id"],
    )
    def test_a_half_or_wrong_record_is_refused(self, project, shot, body):
        assert _attach(_member(project), shot, **body).status_code == 400
        assert Attachment.objects.count() == 0

    def test_the_audit_row_names_the_record(
        self, project, shot, django_capture_on_commit_callbacks
    ):
        with django_capture_on_commit_callbacks(execute=True):
            _attach(_member(project), shot)

        metadata = AuditLog.objects.get(target_type="attachment").metadata
        assert (metadata["entity_type"], metadata["entity_id"]) == ("Shot", str(shot.pk))


class TestChanging:
    def test_only_the_uploader_edits(self, project, shot):
        uploader, manager = _member(project), _member(project, "file.delete")
        _attach(uploader, shot)
        detail = f"{URL}{_only().pk}/"

        assert manager.patch(detail, {"name": "x.pdf"}).status_code == 403
        assert uploader.patch(detail, {"name": "new.pdf"}).status_code == 200
        assert _names(manager, shot) == ["new.pdf"]

    def test_the_uploader_moves_a_file_only_to_a_record_in_reach(self, project, shot):
        uploader = _member(project)
        _attach(uploader, shot)
        detail = f"{URL}{_only().pk}/"
        near = ShotFactory.create(project=project)
        far = ShotFactory.create(project=ProjectFactory.create())

        assert uploader.patch(detail, {"entity_id": str(far.pk)}).status_code == 400
        assert uploader.patch(detail, {"entity_type": "Task"}).status_code == 400
        assert _names(uploader, shot) == ["ref.pdf"]
        assert uploader.patch(detail, {"entity_id": str(near.pk)}).status_code == 200
        assert _names(uploader, near) == ["ref.pdf"]

    def test_the_uploader_and_file_delete_holders_delete(self, project, shot):
        uploader, colleague = _member(project), _member(project)
        manager = _member(project, "file.delete")
        _attach(uploader, shot, name="one.pdf")
        _attach(uploader, shot, name="two.pdf")
        one, two = (Attachment.objects.get(name=name) for name in ("one.pdf", "two.pdf"))

        assert colleague.delete(f"{URL}{one.pk}/").status_code == 403
        assert uploader.delete(f"{URL}{one.pk}/").status_code == 204
        assert manager.delete(f"{URL}{two.pk}/").status_code == 204

        assert _names(uploader, shot) == []
        assert Attachment.all_objects.get(pk=two.pk).deleted_by_id == manager.user.pk  # pyright: ignore[reportAttributeAccessIssue]

    def test_file_delete_reaches_only_records_the_holder_can_open(self, project, shot):
        _attach(_member(project), shot)
        manager = _member(ProjectFactory.create(), "file.delete")

        assert manager.delete(f"{URL}{_only().pk}/").status_code == 404


class TestPermanentDelete:
    def test_the_files_go_with_the_record_and_a_dry_run_keeps_them(
        self, project, settings, django_capture_on_commit_callbacks
    ):
        shot, kept = ShotFactory.create(project=project), ShotFactory.create(project=project)
        task = TaskFactory.create(project=project, shot=shot)
        member = _member(project)
        _attach(member, shot)
        _attach(member, task, "Task")
        _attach(member, kept, name="kept.pdf")
        # archived, not gone: another record's files are not swept up
        archived = ShotFactory.create(project=project)
        _attach(member, archived, name="archived.pdf")
        archived.soft_delete()
        task.soft_delete()
        shot.soft_delete()
        stored = [
            Path(settings.MEDIA_ROOT) / a.file.name for a in Attachment.objects.order_by("name")
        ]
        admin = _member(None, "production.purge")
        body = {"type": "shot", "id": str(shot.pk)}

        with django_capture_on_commit_callbacks(execute=True):
            dry = admin.post(
                "/api/v1/production/archive/purge/", {**body, "dry_run": True}, format="json"
            )
        assert dry.json()["counts"]["core.Attachment"] == 2
        assert Attachment.objects.count() == 4
        assert all(path.exists() for path in stored)

        with django_capture_on_commit_callbacks(execute=True):
            done = admin.post("/api/v1/production/archive/purge/", body, format="json")
        assert done.json()["counts"] == dry.json()["counts"]
        assert sorted(Attachment.all_objects.values_list("name", flat=True)) == [
            "archived.pdf",
            "kept.pdf",
        ]
        assert [path.exists() for path in stored] == [True, True, False, False]
