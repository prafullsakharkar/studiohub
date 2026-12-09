"""
CR-79: approving a task closes its open notes (docs/production DECISIONS D-55, CONTRACTS C-111).

* Every way of approving a task (the Dailies decision, the version menu, ``PATCH``, bulk update and
  bulk status) closes its live Open and Addressed threads in the same transaction (Q-79-1 = A).
* Every category (Q-79-2 = A); replies, other tasks' notes and threads that only link a version are
  left alone; quietly, with no note notice.
* Reopening leaves them closed (Q-79-3 = A); a restore to Approved closes nothing.
"""

from __future__ import annotations

import uuid

import pytest
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.notifications.models import Notification
from apps.production.models import ProjectMembership, ProjectNote, Task, Version
from apps.production.services.status import StatusService
from apps.production.tests.factories import (
    ProjectFactory,
    ShotFactory,
    TaskFactory,
    VersionFactory,
)

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
URL = "/api/v1/tasks/"


@pytest.fixture
def project():
    return ProjectFactory.create(code="NOTE")


def _role(project, code):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[code])
    ProjectMembership.objects.create(user=user, project=project, status="active", role="Artist")
    return user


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


def _version(task, artist, index=1) -> Version:
    return VersionFactory.create(
        project=task.project,
        task=task,
        artist=artist,
        status="Pending Review",
        version_index=index,
        code=f"{task.code}_V{index:03d}",
    )


def _note(task, author, status="Open", **extra) -> ProjectNote:
    project = extra.pop("project", None) or task.project
    return ProjectNote.objects.create(
        project=project,
        task=task,
        author=author,
        subject="Softer edge",
        status=status,
        **extra,
    )


def _statuses(*notes):
    return tuple(
        ProjectNote._base_manager.values_list("status", flat=True).get(pk=n.pk) for n in notes
    )


def _patch(user, task, status="Approved"):
    return _api(user).patch(f"{URL}{task.pk}/", {"status": status}, format="json")


class TestEveryRouteCloses:
    @pytest.fixture
    def setup(self, project, artist, lead):
        task = _task(project, assignee=artist)
        notes = (_note(task, lead), _note(task, lead, status="Addressed"))
        return task, notes

    def test_the_dailies_decision(self, setup, artist, supervisor):
        task, notes = setup
        version = _version(task, artist)

        answer = _api(supervisor).post(
            f"/api/v1/versions/{version.pk}/decision/", {"decision": "approve"}, format="json"
        )

        assert answer.status_code == 200, answer.content
        assert _statuses(*notes) == ("Closed", "Closed")

    def test_the_version_menu(self, setup, artist, supervisor):
        task, notes = setup
        version = _version(task, artist)

        answer = _api(supervisor).patch(
            f"/api/v1/versions/{version.pk}/", {"status": "Approved"}, format="json"
        )

        assert answer.status_code == 200, answer.content
        assert _statuses(*notes) == ("Closed", "Closed")

    def test_patch(self, setup, supervisor):
        task, notes = setup

        assert _patch(supervisor, task).status_code == 200
        assert _statuses(*notes) == ("Closed", "Closed")

    def test_bulk_status(self, setup, supervisor):
        task, notes = setup
        body = {"task_ids": [str(task.pk)], "status": "Approved"}

        answer = _api(supervisor).post(f"{URL}bulk-status/", body, format="json")

        assert answer.json()["results"][0]["ok"] is True, answer.content
        assert _statuses(*notes) == ("Closed", "Closed")

    def test_bulk_update(self, setup, supervisor):
        task, notes = setup
        body = {"items": [{"id": str(task.pk), "data": {"status": "Approved"}}]}

        _api(supervisor).post(f"{URL}bulk-update/", body, format="json")

        assert Task.objects.get(pk=task.pk).status == "Approved"
        assert _statuses(*notes) == ("Closed", "Closed")


class TestWhatIsClosed:
    def test_every_category_and_the_addressed_stamp_stays(self, project, artist, lead, supervisor):
        task = _task(project, assignee=artist)
        client = _note(task, lead, category="Client Note")
        director = _note(task, lead, category="Director Feedback")
        addressed = _note(task, lead, status="Addressed", addressed_by="Ana", addressed_at=None)

        assert _patch(supervisor, task).status_code == 200

        assert _statuses(client, director, addressed) == ("Closed", "Closed", "Closed")
        addressed.refresh_from_db()
        assert addressed.addressed_by == "Ana"
        assert addressed.updated_by_id == supervisor.pk  # pyright: ignore[reportAttributeAccessIssue]

    def test_what_is_left_alone(self, project, artist, lead, supervisor):
        shot = ShotFactory.create(project=project)
        task = _task(project, assignee=artist, shot=shot)
        part = _task(project, assignee=artist, shot=shot, split_from=task)
        thread = _note(task, lead)
        reply = _note(task, lead, parent=thread)
        deleted = _note(task, lead, is_deleted=True)
        closed = _note(task, lead, status="Closed")
        of_part = _note(part, lead)
        version = _version(task, artist)
        about_version = _note(None, lead, project=project, entity_type="Version")
        about_version.entity_id = str(version.pk)
        about_version.save()

        assert _patch(supervisor, task).status_code == 200

        assert _statuses(thread, reply, deleted, closed, of_part, about_version) == (
            "Closed",
            "Open",
            "Open",
            "Closed",
            "Open",
            "Open",
        )

    def test_quietly(self, project, artist, lead, supervisor, django_capture_on_commit_callbacks):
        task = _task(project, assignee=artist)
        notes = (_note(task, lead), _note(task, lead))

        with django_capture_on_commit_callbacks(execute=True):
            assert _patch(supervisor, task).status_code == 200

        assert _statuses(*notes) == ("Closed", "Closed")
        kinds = set(Notification.objects.values_list("recipient_id", "kind"))
        assert kinds == {(artist.pk, "task_status")}


class TestWhenNothingCloses:
    def test_a_refused_approval(self, project, artist, lead, supervisor):
        own = _task(project, assignee=supervisor)
        mine = _note(own, lead)
        task = _task(project, assignee=artist)
        theirs = _note(task, lead)

        assert _patch(supervisor, own).status_code == 403
        assert _patch(lead, task).status_code == 403

        assert _statuses(mine, theirs) == ("Open", "Open")

    def test_a_working_move(self, project, artist, lead):
        task = _task(project, "In Progress", assignee=artist)
        note = _note(task, lead)

        assert _patch(artist, task, "Pending Review").status_code == 200
        assert _statuses(note) == ("Open",)

    def test_a_task_already_approved(self, project, artist, lead, supervisor):
        task = _task(project, "Approved", assignee=artist)
        note = _note(task, lead)

        assert _patch(supervisor, task).status_code == 200
        StatusService.transition_status(actor=supervisor, entity=task, to_status="Approved")

        assert _statuses(note) == ("Open",)

    def test_a_restore_to_approved(self, project, artist, lead, supervisor):
        task = _task(project, "Archived", assignee=artist)
        note = _note(task, lead)

        StatusService.transition_status(
            actor=supervisor, entity=task, to_status="Approved", enforce=False
        )

        assert Task.all_objects.get(pk=task.pk).status == "Approved"
        assert _statuses(note) == ("Open",)


class TestReopening:
    def test_leaves_them_closed_and_a_new_note_counts_next_time(
        self, project, artist, lead, supervisor
    ):
        task = _task(project, assignee=artist)
        old = _note(task, lead)
        assert _patch(supervisor, task).status_code == 200

        answer = _api(supervisor).post(
            f"{URL}{task.pk}/reopen/", {"reason": "Client wants more"}, format="json"
        )

        assert answer.status_code == 200, answer.content
        assert _statuses(old) == ("Closed",)
        new = _note(task, lead)
        assert _patch(artist, task, "Pending Review").status_code == 200
        assert _patch(supervisor, task).status_code == 200
        assert _statuses(old, new) == ("Closed", "Closed")
