# pyright: reportAttributeAccessIssue=false
"""
CR-90: one summary per Dailies session (``playlist_id`` on ``POST versions/{id}/decision/``,
``POST playlists/{id}/send-notes/``, the ``production.send_session_notes`` job); docs/production DECISIONS D-66,
CONTRACTS C-122.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.masterdata.models import MasterTaskType
from apps.notifications.constants import MUTABLE_KINDS, Kind
from apps.notifications.models import Notification
from apps.production.models import PlaylistEntry, ProjectMembership, SessionDecision, Task, Version
from apps.production.services.session_notes import SessionNotesService
from apps.production.tests.factories import (
    PlaylistFactory,
    ProjectFactory,
    ShotFactory,
    TaskFactory,
    VersionFactory,
)

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}


def _user(project, role, **membership):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[role])
    ProjectMembership.objects.create(
        user=user, project=project, **{"status": "active", "role": "Artist", **membership}
    )
    return user


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


@pytest.fixture
def project():
    return ProjectFactory.create(code="SES")


@pytest.fixture
def supervisor(project):
    return _user(project, "vfx-supervisor")


@pytest.fixture
def ana(project):
    return _user(project, "artist")


@pytest.fixture
def playlist(project):
    return PlaylistFactory.create(project=project, name="Thursday")


def _version(project, artist, playlist=None, **task_extra) -> Version:
    task = TaskFactory.create(
        project=project,
        code=f"SES_{uuid.uuid4().hex[:6].upper()}",
        status="Pending Review",
        assignee=artist,
        **task_extra,
    )
    version = VersionFactory.create(
        project=project,
        task=task,
        artist=artist,
        status="Pending Review",
        version_index=1,
        code=f"{task.code}_V001",
    )
    if playlist is not None:
        PlaylistEntry.objects.create(
            playlist=playlist,
            version=version,
            position=PlaylistEntry.objects.filter(playlist=playlist).count() + 1,
        )
    return version


def _decide(user, version, decision, playlist=None, **body):
    if playlist is not None:
        body["playlist_id"] = str(playlist.pk)
    return _api(user).post(
        f"/api/v1/versions/{version.pk}/decision/", {"decision": decision, **body}, format="json"
    )


def _send(user, playlist):
    return _api(user).post(f"/api/v1/playlists/{playlist.pk}/send-notes/", {}, format="json")


def _rows(user=None):
    rows = (
        Notification.objects.all() if user is None else Notification.objects.filter(recipient=user)
    )
    return list(rows.order_by("created_at"))


@pytest.fixture
def committed(django_capture_on_commit_callbacks):
    def run(fn, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return fn(*args, **kwargs)

    return run


class TestHeld:
    def test_a_decision_in_a_session_moves_the_work_and_tells_nobody_yet(
        self, project, supervisor, ana, playlist, committed
    ):
        version = _version(project, ana, playlist)

        answer = committed(
            _decide, supervisor, version, "retake", playlist, note="Heavier", frame_number=1012
        )

        assert answer.status_code == 200, answer.content
        assert Version.objects.get(pk=version.pk).status == "Retake"
        assert Task.objects.get(pk=version.task_id).status == "Retake"
        assert _rows(ana) == []
        held = SessionDecision.objects.get()
        assert (held.decision, held.note, held.frame_number, held.sent_at) == (
            "retake",
            "Heavier",
            1012,
            None,
        )
        assert (
            _api(supervisor).get(f"/api/v1/playlists/{playlist.pk}/").json()["notes_waiting"] == 1
        )

    def test_without_a_playlist_nothing_changes(self, project, supervisor, ana, committed):
        version = _version(project, ana)
        committed(_decide, supervisor, version, "approve")
        assert [row.kind for row in _rows(ana)] == [Kind.VERSION_STATUS]
        assert not SessionDecision.objects.exists()

    def test_a_playlist_that_does_not_list_the_version_is_400(
        self, project, supervisor, ana, playlist
    ):
        version = _version(project, ana)
        answer = _decide(supervisor, version, "approve", playlist)
        assert answer.status_code == 400
        assert "This playlist does not list the version." in str(answer.json())
        assert Version.objects.get(pk=version.pk).status == "Pending Review"

    def test_a_playlist_out_of_reach_is_400(self, project, supervisor, ana):
        elsewhere = PlaylistFactory.create(project=ProjectFactory.create(code="OTH"))
        version = _version(project, ana)
        PlaylistEntry.objects.create(playlist=elsewhere, version=version, position=1)
        assert _decide(supervisor, version, "approve", elsewhere).status_code == 400

    def test_a_removed_entry_does_not_count(self, project, supervisor, ana, playlist):
        version = _version(project, ana, playlist)
        PlaylistEntry.objects.filter(version=version).update(is_deleted=True)
        assert _decide(supervisor, version, "approve", playlist).status_code == 400


class TestSend:
    def test_one_row_per_artist_with_every_decision_note_and_frame(
        self, project, supervisor, ana, playlist, committed
    ):
        anim = _version(project, ana, playlist)
        layout = _version(project, ana, playlist)
        fx = _version(project, ana, playlist)
        ben = _user(project, "artist")
        bens = _version(project, ben, playlist)
        committed(
            _decide, supervisor, anim, "retake", playlist, note="Heavier landing", frame_number=1012
        )
        committed(_decide, supervisor, layout, "approve", playlist)
        committed(_decide, supervisor, fx, "keep_going", playlist, note="More dust")
        committed(_decide, supervisor, bens, "approve", playlist)

        answer = committed(_send, supervisor, playlist)

        assert answer.status_code == 200, answer.content
        assert answer.json() == {"decisions": 4, "people": 2}
        [row] = _rows(ana)
        assert row.kind == Kind.DAILIES_NOTES
        assert str(row.actor_id) == str(supervisor.pk)
        assert row.data["playlist_name"] == "Thursday"
        assert [
            (i["version_code"], i["decision"], i["note"], i["frame_number"])
            for i in row.data["items"]
        ] == [
            (anim.code, "retake", "Heavier landing", 1012),
            (layout.code, "approve", "", None),
            (fx.code, "keep_going", "More dust", None),
        ]
        assert str(row.target_id) == str(fx.task_id)
        assert [i["version_code"] for i in _rows(ben)[0].data["items"]] == [bens.code]
        assert (
            _api(supervisor).get(f"/api/v1/playlists/{playlist.pk}/").json()["notes_waiting"] == 0
        )
        # the inbox route gives the same (C-122)
        [listed] = _api(ana).get("/api/v1/notifications/").json()["results"]
        assert listed["data"]["playlist_name"] == "Thursday"
        assert listed["data"]["playlist_id"] == str(playlist.pk)
        assert listed["data"]["items"] == row.data["items"]

    def test_sending_twice_sends_nothing_new(self, project, supervisor, ana, playlist, committed):
        committed(_decide, supervisor, _version(project, ana, playlist), "approve", playlist)
        committed(_send, supervisor, playlist)
        again = committed(_send, supervisor, playlist)
        assert again.json() == {"decisions": 0, "people": 0}
        assert len(_rows(ana)) == 1

    def test_the_artist_and_a_different_assignee_are_each_told_once(
        self, project, supervisor, ana, playlist, committed
    ):
        other = _user(project, "artist")
        version = _version(project, ana, playlist)
        Task.objects.filter(pk=version.task_id).update(assignee=other)
        committed(_decide, supervisor, version, "approve", playlist)
        committed(_send, supervisor, playlist)
        assert {row.recipient_id for row in _rows()} == {ana.pk, other.pk}

    def test_parts_sent_back_are_listed_for_their_assignee(
        self, project, supervisor, ana, playlist, committed
    ):
        animation = MasterTaskType.objects.create(
            code="cr90-anim", name="Animation", status="active"
        )
        shot = ShotFactory.create(project=project)
        version = _version(project, ana, playlist, task_type=animation, shot=shot)
        ben = _user(project, "artist")
        part = TaskFactory.create(
            project=project,
            code="SES_PART",
            status="In Progress",
            assignee=ben,
            task_type=animation,
            shot=shot,
        )

        committed(
            _decide,
            supervisor,
            version,
            "retake",
            playlist,
            note="The dragon",
            parts=[str(part.pk)],
        )
        assert _rows(ben) == []  # held too
        committed(_send, supervisor, playlist)

        [row] = _rows(ben)
        assert [(i["task_code"], i["decision"], i["note"]) for i in row.data["items"]] == [
            ("SES_PART", "retake", "The dragon")
        ]

    def test_the_row_cannot_be_muted(self, project, supervisor, ana, playlist, committed):
        assert Kind.DAILIES_NOTES not in MUTABLE_KINDS
        assert (
            _api(ana)
            .put(
                "/api/v1/notifications/preferences/",
                {"muted_kinds": [Kind.DAILIES_NOTES]},
                format="json",
            )
            .status_code
            == 400
        )

    def test_who_may_send(self, project, ana, playlist, committed):
        def reviewer():
            user = UserFactory.create()
            grant_permissions(user, *[c for c in ROLES["vfx-supervisor"] if c != "playlist.update"])
            ProjectMembership.objects.create(
                user=user, project=project, status="active", role="Supervisor"
            )
            return user

        decided, onlooker = reviewer(), reviewer()
        committed(_decide, decided, _version(project, ana, playlist), "approve", playlist)

        assert _send(ana, playlist).status_code == 403  # no version.update
        assert (
            _send(onlooker, playlist).status_code == 403
        )  # neither decided nor may update the playlist
        assert committed(_send, decided, playlist).json() == {"decisions": 1, "people": 1}
        assert _send(_user(project, "lead-artist"), playlist).status_code == 200  # playlist.update

    def test_a_person_told_only_of_what_they_may_open(
        self, project, supervisor, ana, playlist, committed
    ):
        version = _version(project, ana, playlist)
        committed(_decide, supervisor, version, "approve", playlist)
        Task.all_objects.filter(pk=version.task_id).update(is_deleted=True)
        Version.all_objects.filter(pk=version.pk).update(is_deleted=True)
        committed(_send, supervisor, playlist)
        assert _rows(ana) == []

    def test_a_decision_they_may_no_longer_open_is_left_out_of_the_row(
        self, project, supervisor, ana, playlist, committed
    ):
        hidden = _version(project, ana, playlist)
        shown = _version(project, ana, playlist)
        committed(_decide, supervisor, hidden, "approve", playlist)
        committed(_decide, supervisor, shown, "keep_going", playlist, note="More dust")
        Task.all_objects.filter(pk=hidden.task_id).update(is_deleted=True)
        Version.all_objects.filter(pk=hidden.pk).update(is_deleted=True)
        committed(_send, supervisor, playlist)
        [row] = _rows(ana)
        assert [i["version_code"] for i in row.data["items"]] == [shown.code]

    def test_a_frame_without_a_note_is_not_kept(
        self, project, supervisor, ana, playlist, committed
    ):
        version = _version(project, ana, playlist)
        committed(_decide, supervisor, version, "approve", playlist, frame_number=1001)
        committed(_send, supervisor, playlist)
        [row] = _rows(ana)
        assert row.data["items"][0]["frame_number"] is None

    def test_with_its_task_deleted_the_row_points_at_the_version(
        self, project, supervisor, ana, playlist, committed
    ):
        version = _version(project, ana, playlist)
        committed(_decide, supervisor, version, "approve", playlist)
        Task.all_objects.filter(pk=version.task_id).update(is_deleted=True)
        committed(_send, supervisor, playlist)
        [row] = _rows(ana)
        assert (row.target_type, str(row.target_id)) == ("version", str(version.pk))
        assert row.data["items"][0]["task_id"] is None


class TestIdle:
    def test_sessions_idle_for_an_hour_go_out_and_only_those(
        self, project, supervisor, ana, playlist, committed
    ):
        quiet = PlaylistFactory.create(project=project, name="Monday")
        committed(_decide, supervisor, _version(project, ana, quiet), "approve", quiet)
        committed(_decide, supervisor, _version(project, ana, playlist), "approve", playlist)
        SessionDecision.objects.filter(playlist=quiet).update(
            decided_at=timezone.now() - timedelta(minutes=61)
        )

        assert committed(SessionNotesService.send_idle) == 1

        assert [row.data["playlist_name"] for row in _rows(ana)] == ["Monday"]
        assert SessionDecision.objects.filter(playlist=playlist, sent_at__isnull=True).count() == 1

    def test_a_deleted_playlist_still_sends(self, project, supervisor, ana, playlist, committed):
        committed(_decide, supervisor, _version(project, ana, playlist), "approve", playlist)
        SessionDecision.objects.update(decided_at=timezone.now() - timedelta(hours=2))
        type(playlist).all_objects.filter(pk=playlist.pk).update(is_deleted=True)
        assert committed(SessionNotesService.send_idle) == 1
        assert len(_rows(ana)) == 1

    def test_the_job_is_on_the_beat(self, settings):
        assert (
            settings.CELERY_BEAT_SCHEDULE["production-send-session-notes"]["task"]
            == "production.send_session_notes"
        )
