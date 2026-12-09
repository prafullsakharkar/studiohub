"""
CR-72: one decision per version (``POST versions/{id}/decision/``) that also moves the version's task
and leaves a note, and submitting work in one request (``POST tasks/{id}/submit/``); docs/production
DECISIONS D-48, CONTRACTS C-94 to C-96.
"""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, connections
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.masterdata.models import MasterTaskType
from apps.notifications.models import Notification
from apps.production.models import (
    ProjectMembership,
    ProjectNote,
    ReviewItem,
    ReviewMedia,
    StatusHistory,
    Task,
    Version,
)
from apps.production.services import review_media as media_module
from apps.production.tests.factories import (
    AssetFactory,
    ProjectFactory,
    ReviewFactory,
    ShotFactory,
    TaskFactory,
    VersionFactory,
)

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
MOV = b"\x00\x00\x00\x14ftypqt  \x00\x00\x00\x00qt  " + b"\x00" * 64


@pytest.fixture
def project():
    return ProjectFactory.create(code="DAILY")


def _user(project, *codes, **membership):
    user = UserFactory.create()
    grant_permissions(user, *codes)
    ProjectMembership.objects.create(
        user=user, project=project, **{"status": "active", "role": "Artist", **membership}
    )
    return user


def _role(project, code, **membership):
    return _user(project, *ROLES[code], **membership)


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


@pytest.fixture
def artist(project):
    return _role(project, "artist")


@pytest.fixture
def supervisor(project):
    return _role(project, "vfx-supervisor")


@pytest.fixture
def lead(project):
    return _role(project, "lead-artist")


def _task(project, status="Pending Review", **extra) -> Task:
    code = f"{project.code}_{uuid.uuid4().hex[:6].upper()}"
    return TaskFactory.create(project=project, code=code, status=status, **extra)


def _version(task, artist, status="Pending Review", index=1) -> Version:
    return VersionFactory.create(
        project=task.project,
        task=task,
        artist=artist,
        status=status,
        version_index=index,
        code=f"{task.code}_V{index:03d}",
    )


def _decide(user, version, decision, **body):
    return _api(user).post(
        f"/api/v1/versions/{version.pk}/decision/", {"decision": decision, **body}, format="json"
    )


def _status(*records):
    return tuple(
        type(r)._base_manager.values_list("status", flat=True).get(pk=r.pk) for r in records
    )


class TestDecision:
    @pytest.mark.parametrize(
        ("decision", "outcome"),
        [("approve", "Approved"), ("retake", "Retake"), ("keep_going", "In Progress")],
    )
    def test_moves_the_version_and_its_task(self, project, artist, supervisor, decision, outcome):
        task = _task(project, assignee=artist)
        version = _version(task, artist)

        answer = _decide(supervisor, version, decision, note="Look at the feet")

        assert answer.status_code == 200, answer.content
        assert _status(version, task) == (outcome, outcome)
        body = answer.json()
        assert body["version"]["status"] == outcome
        assert body["tasks"] == [
            {"id": str(task.pk), "code": task.code, "status": outcome, "moved": True}
        ]
        assert len(body["note_ids"]) == 1

    @pytest.mark.parametrize("decision", ["approve", "keep_going"])
    def test_only_a_retake_needs_a_note(self, project, artist, supervisor, decision):
        version = _version(_task(project, assignee=artist), artist)

        for note in ("", "   "):
            refused = _decide(supervisor, version, "retake", note=note)
            assert refused.status_code == 400
            assert "note" in refused.json()
        assert _status(version) == ("Pending Review",)

        assert _decide(supervisor, version, decision).json()["note_ids"] == []
        assert not ProjectNote.objects.exists()

    @pytest.mark.parametrize("status", ["Not Started", "In Progress", "Retake", "Approved"])
    def test_only_a_submitted_version_is_decided_on(self, project, artist, supervisor, status):
        task = _task(project, assignee=artist)
        version = _version(task, artist, status=status)

        answer = _decide(supervisor, version, "retake", note="x")

        assert answer.status_code == 409
        assert _status(version, task) == (status, "Pending Review")

    def test_a_lead_sends_back_but_does_not_approve(self, project, artist, lead):
        task = _task(project, assignee=artist)
        version = _version(task, artist)

        assert _decide(lead, version, "approve").status_code == 403
        assert _status(version, task) == ("Pending Review", "Pending Review")
        assert _decide(lead, version, "retake", note="Feet").status_code == 200
        assert _status(version, task) == ("Retake", "Retake")

    def test_an_artist_decides_nothing(self, project, artist):
        version = _version(_task(project, assignee=artist), artist)

        assert _decide(artist, version, "keep_going").status_code == 403

    def test_sending_back_needs_task_update_and_a_note_needs_note_create(self, project, artist):
        version = _version(_task(project, assignee=artist), artist)
        viewer = ("version.view", "version.update")

        assert _decide(_user(project, *viewer), version, "keep_going").status_code == 403
        silent = _user(project, *viewer, "task.update")
        assert _decide(silent, version, "retake", note="x").status_code == 403
        assert _status(version) == ("Pending Review",)
        assert _decide(silent, version, "keep_going").status_code == 200

    def test_nobody_approves_their_own_work(self, project, artist, supervisor):
        """Neither the version's artist nor, through another version, one who worked on the task."""
        own = _version(_task(project, assignee=artist), supervisor)
        task = _task(project, assignee=artist)
        _version(task, supervisor, status="Retake", index=1)
        shared = _version(task, artist, index=2)

        assert _decide(supervisor, own, "approve").status_code == 403
        assert _decide(supervisor, shared, "approve").status_code == 403
        assert _status(own, shared, task) == ("Pending Review",) * 3

    def test_approving_does_not_wait_for_the_projects_switch(self, project, artist, supervisor):
        project.approve_task_on_version_approval = False
        project.save()
        task = _task(project, "In Progress", assignee=artist)

        _decide(supervisor, _version(task, artist), "approve")

        assert _status(task) == ("Approved",)

    def test_without_a_task_only_the_version_moves(self, project, artist, supervisor, lead):
        shot = ShotFactory.create(project=project)
        one, two = (
            VersionFactory.create(
                project=project, shot=shot, artist=artist, status="Pending Review", version_index=i
            )
            for i in (1, 2)
        )

        assert _decide(supervisor, one, "retake", note="Feet").json()["tasks"] == []
        assert (
            _decide(lead, two, "approve").status_code == 200
        )  # no task: version.publish is enough
        assert ProjectNote.objects.get().task_id is None

    def test_a_version_out_of_reach_is_not_found(self, project, artist):
        outsider = _role(ProjectFactory.create(code="ELSE"), "vfx-supervisor")

        answer = _decide(outsider, _version(_task(project), artist), "keep_going")

        assert answer.status_code == 404

    def test_a_task_out_of_reach_refuses_the_decision(self, project, artist):
        """A review shows a vendor member the studio's version next to their own, not its task."""
        vendor = str(uuid.uuid4())
        member = _role(project, "lead-artist", vendor_id=vendor)
        theirs = _version(_task(project, vendor_id=vendor, assignee=member), member)
        task = _task(project, assignee=artist)
        version = _version(task, artist)
        review = ReviewFactory.create(project=project)
        for shown in (theirs, version):
            ReviewItem.objects.create(review=review, version=shown)

        answer = _decide(member, version, "keep_going")

        assert answer.status_code == 403
        assert task.code not in answer.content.decode()
        assert _status(version, task) == ("Pending Review", "Pending Review")


class TestNewestVersion:
    def test_an_older_version_changes_itself_alone(self, project, artist, supervisor):
        task = _task(project, assignee=artist)
        old, new = _version(task, artist, index=1), _version(task, artist, index=2)

        answer = _decide(supervisor, old, "retake", note="x")

        assert answer.json()["tasks"][0]["moved"] is False
        assert _status(old, new, task) == ("Retake", "Pending Review", "Pending Review")

    def test_an_older_version_can_be_approved(self, project, artist, supervisor):
        task = _task(project, assignee=artist)
        old = _version(task, artist, index=1)
        _version(task, artist, index=2)

        _decide(supervisor, old, "approve")

        assert _status(old, task) == ("Approved", "Approved")

    @pytest.mark.parametrize("decision", ["retake", "keep_going"])
    def test_an_approved_task_is_left_alone(self, project, artist, supervisor, decision):
        task = _task(project, "Approved", assignee=artist)

        answer = _decide(supervisor, _version(task, artist), decision, note="x")

        assert answer.json()["tasks"][0]["moved"] is False
        assert _status(task) == ("Approved",)


class TestNote:
    def test_is_an_open_note_on_the_version_naming_the_task(self, project, artist, supervisor):
        task = _task(project, assignee=artist)
        version = _version(task, artist)

        _decide(supervisor, version, "retake", note="More weight", frame_number=1042)

        note = ProjectNote.objects.get()
        assert (note.body, note.frame_number, note.status) == ("More weight", 1042, "Open")
        assert (note.task, note.author, note.category) == (task, supervisor, "Supervisor Note")
        assert (note.entity_type, note.entity_id) == ("Version", str(version.pk))

    def test_is_the_reason_in_the_tasks_history_never_the_versions(
        self, project, artist, supervisor
    ):
        """Client members read a version's history; a department's artist reads no project notes."""
        task = _task(project, assignee=artist)
        version = _version(task, artist)

        _decide(supervisor, version, "retake", note="More weight")

        reasons = dict(StatusHistory.objects.values_list("entity_type", "reason"))
        assert reasons == {"Task": "More weight", "Version": ""}


class TestParts:
    @pytest.fixture
    def animation(self):
        return MasterTaskType.objects.create(code="cr72-anim", name="Animation", status="active")

    def _split(self, project, artist, animation, **link):
        main = _task(project, assignee=artist, task_type=animation, **link)
        other = _role(project, "artist")
        part = _task(project, "Approved", assignee=other, task_type=animation, **link)
        return main, part, _version(main, artist)

    @pytest.mark.parametrize("record", [ShotFactory, AssetFactory], ids=["shot", "asset"])
    def test_go_back_with_the_main_task(self, project, artist, supervisor, animation, record):
        link = {"shot" if record is ShotFactory else "asset": record.create(project=project)}
        main, part, version = self._split(project, artist, animation, **link)

        answer = _decide(supervisor, version, "retake", note="The dragon", parts=[str(part.pk)])

        assert answer.status_code == 200, answer.content
        assert _status(version, main, part) == ("Retake", "Retake", "Retake")
        assert set(ProjectNote.objects.values_list("task_id", "body")) == {
            (main.pk, "The dragon"),
            (part.pk, "The dragon"),
        }

    def test_an_approved_part_needs_task_approve(self, project, artist, lead, animation):
        main, part, version = self._split(
            project, artist, animation, shot=ShotFactory.create(project=project)
        )

        assert _decide(lead, version, "retake", note="x", parts=[str(part.pk)]).status_code == 403
        assert _status(version, main, part) == ("Pending Review", "Pending Review", "Approved")
        assert not ProjectNote.objects.exists()

        Task.objects.filter(pk=part.pk).update(status="In Progress")
        assert _decide(lead, version, "retake", note="x", parts=[str(part.pk)]).status_code == 200
        assert _status(part) == ("Retake",)

    def test_a_task_that_does_not_belong_refuses_everything(
        self, project, artist, supervisor, animation
    ):
        shot = ShotFactory.create(project=project)
        main, part, version = self._split(project, artist, animation, shot=shot)
        elsewhere = ProjectFactory.create(code="ELSE")
        strangers = [
            _task(project, shot=shot),  # another type
            _task(project, shot=ShotFactory.create(project=project), task_type=animation),
            _task(elsewhere, task_type=animation),
            main,
        ]

        for pk in [*(t.pk for t in strangers), uuid.uuid4()]:
            answer = _decide(supervisor, version, "retake", note="x", parts=[str(part.pk), str(pk)])
            assert answer.status_code == 400
            assert "parts" in answer.json()
        assert _status(version, main, part) == ("Pending Review", "Pending Review", "Approved")

    def test_a_vendor_member_cannot_send_back_the_studios_part(self, project, artist, animation):
        vendor = str(uuid.uuid4())
        member = _role(project, "lead-artist", vendor_id=vendor)
        link = {"shot": ShotFactory.create(project=project), "task_type": animation}
        version = _version(_task(project, vendor_id=vendor, **link), artist)
        part = _task(project, "In Progress", **link)

        answer = _decide(member, version, "retake", note="x", parts=[str(part.pk)])

        assert answer.status_code == 400
        assert _status(version, part) == ("Pending Review", "In Progress")

    def test_tasks_of_no_record_have_no_parts(self, project, artist, supervisor, animation):
        _main, part, version = self._split(project, artist, animation)

        assert (
            _decide(supervisor, version, "retake", note="x", parts=[str(part.pk)]).status_code
            == 400
        )

    def test_only_with_a_retake_of_the_newest_version(self, project, artist, supervisor, animation):
        main, part, version = self._split(
            project, artist, animation, shot=ShotFactory.create(project=project)
        )
        parts = [str(part.pk)]

        assert _decide(supervisor, version, "keep_going", parts=parts).status_code == 400
        _version(main, artist, index=2)
        assert _decide(supervisor, version, "retake", note="x", parts=parts).status_code == 400
        assert _status(version, part) == ("Pending Review", "Approved")


class TestNotices:
    def test_one_per_person(self, project, artist, supervisor, django_capture_on_commit_callbacks):
        shot = ShotFactory.create(project=project)
        other = _role(project, "artist")
        main, part = (
            _task(project, assignee=artist, shot=shot),
            _task(project, assignee=other, shot=shot),
        )
        version = _version(main, artist)

        with django_capture_on_commit_callbacks(execute=True):
            assert (
                _decide(supervisor, version, "retake", note="x", parts=[str(part.pk)]).status_code
                == 200
            )

        told = set(Notification.objects.values_list("recipient_id", "kind", "target_id"))
        assert {(r, k, str(t)) for r, k, t in told} == {
            (artist.pk, "version_status", str(version.pk)),
            (other.pk, "task_status", str(part.pk)),
        }
        assert Notification.objects.count() == 2


# ---------------------------------------------------------------------------------- submit


@pytest.fixture
def media(settings, tmp_path, monkeypatch):
    settings.MEDIA_ROOT = tmp_path
    settings.REVIEW_MEDIA_ENABLED = True
    queued: list[str] = []
    monkeypatch.setattr(media_module, "enqueue", lambda pk: queued.append(str(pk)))
    return queued


def _submit(user, task, name="clip.mov", content=MOV, **body):
    return _api(user).post(
        f"/api/v1/tasks/{task.pk}/submit/",
        {"file": SimpleUploadedFile(name, content), **body},
        format="multipart",
    )


class TestSubmit:
    @pytest.mark.parametrize("status", ["Not Started", "In Progress", "Retake", "Pending Review"])
    def test_makes_the_version_and_moves_the_task(
        self, project, artist, media, status, django_capture_on_commit_callbacks
    ):
        shot = ShotFactory.create(project=project)
        task = _task(project, status, assignee=artist, shot=shot)

        with django_capture_on_commit_callbacks(execute=True):
            answer = _submit(artist, task, notes="Softer")

        assert answer.status_code == 202, answer.content
        version = Version.objects.get()
        assert (version.task, version.shot, version.artist) == (task, shot, artist)
        assert (version.status, version.notes, version.version_number) == (
            "Pending Review",
            "Softer",
            "v001",
        )
        assert _status(task) == ("Pending Review",)
        assert answer.json()["id"] == str(version.pk)
        assert answer.json()["review_media_job"]["status"] == "queued"
        assert media == [str(ReviewMedia.objects.get().pk)]

    def _nothing_left(self, task, settings):
        assert not Version.all_objects.exists()
        assert not ReviewMedia.objects.exists()
        assert _status(task) == ("In Progress",)
        assert not [p for p in settings.MEDIA_ROOT.rglob("*") if p.is_file()]

    @pytest.mark.parametrize(
        ("name", "content"),
        [("scene.ma", MOV), ("clip.mov", b""), ("clip.mov", b"not a movie at all" * 9)],
        ids=["kind", "empty", "content"],
    )
    def test_a_refused_file_leaves_nothing(self, project, artist, media, settings, name, content):
        task = _task(project, "In Progress", assignee=artist)

        answer = _submit(artist, task, name, content)

        assert answer.status_code == 400
        assert "file" in answer.json()
        self._nothing_left(task, settings)

    def test_a_write_that_breaks_off_leaves_nothing(self, project, artist, media, settings):
        task = _task(project, "In Progress", assignee=artist)
        api = _api(artist)
        api.raise_request_exception = False

        with mock.patch.object(
            media_module.ReviewMediaService, "_store", side_effect=OSError("disk full")
        ):
            answer = api.post(
                f"/api/v1/tasks/{task.pk}/submit/",
                {"file": SimpleUploadedFile("clip.mov", MOV)},
                format="multipart",
            )

        assert answer.status_code == 500
        self._nothing_left(task, settings)

    def test_switched_off(self, project, artist, media, settings):
        settings.REVIEW_MEDIA_ENABLED = False
        task = _task(project, "In Progress", assignee=artist)

        answer = _submit(artist, task)

        assert answer.status_code == 409
        self._nothing_left(task, settings)

    def test_only_the_assignee_with_both_codes(self, project, artist, supervisor, media, settings):
        task = _task(project, "In Progress", assignee=artist)
        for codes in (("task.view", "task.update"), ("task.view", "version.create")):
            short = _user(project, *codes)
            assert _submit(short, _task(project, assignee=short)).status_code == 403

        assert _submit(supervisor, task).status_code == 403
        self._nothing_left(task, settings)

    def test_an_approved_task_takes_no_new_work(self, project, artist, media):
        task = _task(project, "Approved", assignee=artist)

        answer = _submit(artist, task)

        assert answer.status_code == 400
        assert "takes no new work" in answer.content.decode()
        assert not Version.objects.exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif(connection.vendor != "postgresql", reason="needs row locks (PostgreSQL)")
class TestTogether:
    def _race(self, *requests):
        barrier = threading.Barrier(len(requests))

        def run(request):
            try:
                barrier.wait(timeout=10)
                return request().status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(requests)) as pool:
            return sorted(pool.map(run, requests))

    def test_two_decisions_at_once_give_one(self):
        project = ProjectFactory.create(code="DAILY")
        artist, one, two = (
            _role(project, code) for code in ("artist", "vfx-supervisor", "vfx-supervisor")
        )
        for _ in range(6):
            task = _task(project, assignee=artist)
            version = _version(task, artist)

            codes = self._race(
                lambda v=version: _decide(one, v, "approve"),
                lambda v=version: _decide(two, v, "retake", note="x"),
            )

            assert codes == [200, 409]
            assert len(set(_status(version, task))) == 1

    def test_two_submits_at_once_are_numbered_apart(self, media):
        project = ProjectFactory.create(code="DAILY")
        artist = _role(project, "artist")
        task = _task(project, assignee=artist)

        assert self._race(*[lambda: _submit(artist, task)] * 3) == [202, 202, 202]
        numbers = Version.objects.filter(task=task).values_list("version_number", flat=True)
        assert sorted(numbers) == ["v001", "v002", "v003"]
