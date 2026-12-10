"""
CR-71: ``task.approve`` approves a task and reopens an approved one, nobody approves a task they
worked on, the approval roll-up follows ``task.approve``, a restore keeps the status, and
``GET tasks/type-status/`` gives one status per task type (docs/production DECISIONS D-47,
CONTRACTS C-89 to C-93).
"""

from __future__ import annotations

import uuid

import pytest
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.masterdata.models import MasterTaskType
from apps.notifications.models import Notification
from apps.production.models import ProjectMembership, StatusHistory, Task
from apps.production.selectors.task import combined_status
from apps.production.tests.factories import (
    AssetFactory,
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
    return ProjectFactory.create(code="CRSONE")


def _user(project, *codes):
    user = UserFactory.create()
    grant_permissions(user, *codes)
    ProjectMembership.objects.create(user=user, project=project, status="active", role="Artist")
    return user


def _role(project, code):
    """A member with exactly the codes ``init_platform`` gives the role."""
    return _user(project, *ROLES[code])


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


def _task(project, status="Pending Review", **extra) -> Task:
    code = f"{project.code}_{uuid.uuid4().hex[:6].upper()}"
    return TaskFactory.create(project=project, code=code, status=status, **extra)


def _patch(user, task, status="Approved", **extra):
    return _api(user).patch(f"{URL}{task.pk}/", {"status": status, **extra}, format="json")


def _bulk_status(user, task, status="Approved"):
    body = {"task_ids": [str(task.pk)], "status": status}
    return _api(user).post(f"{URL}bulk-status/", body, format="json")


def _status(task):
    return Task.all_objects.values_list("status", flat=True).get(pk=task.pk)


class TestApproving:
    @pytest.mark.parametrize("role", ["artist", "lead-artist"])
    def test_artists_and_leads_cannot_approve(self, project, role):
        task = _task(project)
        user = _role(project, role)

        assert _patch(user, task).status_code == 403
        bulk = _bulk_status(user, task)
        assert bulk.status_code == 207
        assert bulk.json()["results"][0]["error"] == "not_permitted"
        assert _status(task) == "Pending Review"

    @pytest.mark.parametrize("role", ["vfx-supervisor", "production-admin"])
    def test_supervisors_and_production_admins_can(self, project, role):
        one, two = _task(project), _task(project)
        user = _role(project, role)

        assert _patch(user, one).status_code == 200
        assert _bulk_status(user, two).status_code == 200
        assert (_status(one), _status(two)) == ("Approved", "Approved")

    def test_bulk_update_cannot_approve_without_the_code(self, project):
        task = _task(project)
        body = {"items": [{"id": str(task.pk), "data": {"status": "Approved"}}]}

        _api(_role(project, "lead-artist")).post(f"{URL}bulk-update/", body, format="json")
        assert _status(task) == "Pending Review"

        _api(_role(project, "vfx-supervisor")).post(f"{URL}bulk-update/", body, format="json")
        assert _status(task) == "Approved"

    def test_a_task_cannot_be_created_approved_without_the_code(self, project):
        item = {"title": "Comp", "code": f"{project.code}_COMP", "status": "Approved"}
        lead = _api(_role(project, "lead-artist"))

        single = lead.post(URL, {**item, "project_id": str(project.pk)}, format="json")
        lead.post(
            f"{URL}bulk-create/", {"project_id": str(project.pk), "items": [item]}, format="json"
        )

        assert single.status_code == 403
        assert not Task.all_objects.filter(project=project).exists()

    def test_the_working_moves_still_need_only_update(self, project):
        artist = _role(project, "artist")
        task = _task(project, "Not Started", assignee=artist)

        for status in ("In Progress", "Pending Review", "In Progress"):
            assert _patch(artist, task, status).status_code == 200
        # Sending a task back is a review decision since CR-81 (``version.update``).
        assert _patch(artist, task, "Retake").status_code == 403


class TestSeparation:
    def test_the_assignee_cannot_approve(self, project):
        supervisor = _role(project, "vfx-supervisor")
        task = _task(project, assignee=supervisor)

        answer = _patch(supervisor, task)

        assert answer.status_code == 403
        assert answer.json()["error"]["code"] == "separation_of_duties"
        assert _bulk_status(supervisor, task).json()["results"][0]["error"] == "not_permitted"
        assert _status(task) == "Pending Review"

    def test_a_former_assignee_cannot_approve(self, project):
        supervisor, artist = _role(project, "vfx-supervisor"), _role(project, "artist")
        task = _task(project, assignee=supervisor)
        handed = _api(supervisor).patch(
            f"{URL}{task.pk}/", {"assignee": str(artist.pk)}, format="json"
        )
        assert handed.status_code == 200

        assert _patch(supervisor, task).status_code == 403

    @pytest.mark.parametrize("archived", [False, True])
    def test_the_artist_of_a_version_cannot_approve(self, project, archived):
        supervisor = _role(project, "vfx-supervisor")
        shot = ShotFactory.create(project=project, code=f"{project.code}_SH")
        task = _task(project, shot=shot)
        VersionFactory.create(
            project=project, shot=shot, task=task, artist=supervisor, is_deleted=archived
        )

        assert _patch(supervisor, task).status_code == 403

    def test_whoever_created_the_task_can_approve(self, project):
        supervisor = _role(project, "vfx-supervisor")

        assert _patch(supervisor, _task(project, created_by=supervisor)).status_code == 200


class TestRollup:
    @pytest.mark.parametrize(
        ("role", "expected"), [("vfx-supervisor", "Approved"), ("lead-artist", "Pending Review")]
    )
    def test_it_follows_task_approve(
        self, project, role, expected, django_capture_on_commit_callbacks
    ):
        project.approve_task_on_version_approval = True
        project.save()
        shot = ShotFactory.create(project=project, code=f"{project.code}_SH")
        task = _task(project, shot=shot)
        version = VersionFactory.create(
            project=project, shot=shot, task=task, status="Pending Review", version_index=1
        )
        # An older version: on the task's newest, the menu is the Dailies decision (CR-76), and a
        # lead's approval is refused there (test_cr76_status_sync.py).
        VersionFactory.create(
            project=project, shot=shot, task=task, status="In Progress", version_index=2
        )

        with django_capture_on_commit_callbacks(execute=True):
            answer = _api(_role(project, role)).patch(
                f"/api/v1/versions/{version.pk}/", {"status": "Approved"}, format="json"
            )

        assert answer.status_code == 200
        version.refresh_from_db()
        assert version.status == "Approved"
        assert _status(task) == expected


class TestReopen:
    def _reopen(self, user, task, body):
        return _api(user).post(f"{URL}{task.pk}/reopen/", body, format="json")

    def test_it_goes_to_retake_with_the_reason_and_tells_the_assignee(
        self, project, django_capture_on_commit_callbacks
    ):
        supervisor, artist = _role(project, "vfx-supervisor"), _role(project, "artist")
        shot = ShotFactory.create(project=project, code=f"{project.code}_SH")
        task = _task(project, "Approved", assignee=artist, shot=shot)
        version = VersionFactory.create(project=project, shot=shot, task=task, status="Approved")

        with django_capture_on_commit_callbacks(execute=True):
            answer = self._reopen(supervisor, task, {"reason": " Client: the landing is soft "})

        assert answer.status_code == 200
        assert answer.json()["status"] == "Retake"
        row = StatusHistory.objects.get(entity_id=task.pk)
        assert (row.from_status, row.to_status, row.reason, row.actor_id) == (
            "Approved",
            "Retake",
            "Client: the landing is soft",
            supervisor.pk,
        )
        version.refresh_from_db()
        assert version.status == "Approved"
        assert Notification.objects.filter(recipient=artist, kind="task_status").count() == 1

    @pytest.mark.parametrize("body", [{}, {"reason": "  "}, {"reason": "x", "status": "Approved"}])
    def test_the_reason_is_required_and_nothing_else_is_taken(self, project, body):
        task = _task(project, "Approved")

        assert self._reopen(_role(project, "vfx-supervisor"), task, body).status_code == 400
        assert _status(task) == "Approved"

    @pytest.mark.parametrize("role", ["artist", "lead-artist"])
    def test_it_needs_task_approve(self, project, role):
        task = _task(project, "Approved")

        assert self._reopen(_role(project, role), task, {"reason": "x"}).status_code == 403
        assert _status(task) == "Approved"

    @pytest.mark.parametrize("status", ["Not Started", "In Progress", "Pending Review", "Retake"])
    def test_only_an_approved_task(self, project, status):
        task = _task(project, status)

        answer = self._reopen(_role(project, "vfx-supervisor"), task, {"reason": "x"})

        assert answer.status_code == 400
        assert _status(task) == status

    def test_a_task_of_another_project_is_not_found(self, project):
        task = _task(ProjectFactory.create(code="CRSTWO"), "Approved")

        answer = self._reopen(_role(project, "vfx-supervisor"), task, {"reason": "x"})

        assert answer.status_code == 404

    def test_an_edit_still_cannot_leave_approved(self, project):
        task = _task(project, "Approved")

        assert _patch(_role(project, "vfx-supervisor"), task, "Retake").status_code == 400


@pytest.mark.parametrize("status", ["Approved", "Retake", "Not Started"])
def test_archive_and_restore_keep_the_status(project, status):
    task = _task(project, status)
    # Archiving and restoring belong to whoever plans tasks (CR-81).
    lead = _api(_role(project, "lead-artist"))

    assert lead.post(f"{URL}{task.pk}/archive/").status_code == 200
    assert _status(task) == "Archived"
    restored = lead.post(f"{URL}{task.pk}/restore/")

    assert restored.json()["status"] == status
    assert _status(task) == status


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (["Approved", "Pending Review", "Retake"], "Retake"),
        (["Approved", "Approved"], "Approved"),
        (["Approved", "Pending Review"], "Pending Review"),
        (["Pending Review"], "Pending Review"),
        (["Not Started", "Not Started"], "Not Started"),
        (["Approved", "Not Started"], "In Progress"),
        (["Pending Review", "Not Started"], "In Progress"),
        (["In Progress"], "In Progress"),
    ],
)
def test_combined_status(statuses, expected):
    assert combined_status(statuses) == expected


class TestTypeStatus:
    @pytest.fixture
    def types(self):
        return [
            MasterTaskType.objects.create(code=f"cr71-{name}", name=name, status="active")
            for name in ("Animation", "Lighting")
        ]

    def _get(self, user, entity_type, *ids):
        query = {"entity_type": entity_type, "entity_ids": ",".join(str(pk) for pk in ids)}
        return _api(user).get(f"{URL}type-status/", query)

    @pytest.mark.parametrize("kind", ["Shot", "Asset"])
    def test_one_status_per_type(self, project, types, kind):
        factory = ShotFactory if kind == "Shot" else AssetFactory
        link = kind.lower()
        one = factory.create(project=project, code=f"{project.code}_A")
        empty = factory.create(project=project, code=f"{project.code}_B")
        animation, lighting = types
        _task(project, "Approved", task_type=animation, **{link: one})
        _task(project, "Retake", task_type=animation, **{link: one})
        _task(project, "Not Started", task_type=lighting, **{link: one})
        _task(project, "Retake", task_type=lighting, is_deleted=True, **{link: one})
        _task(project, "In Progress", task_type=None, **{link: one})

        answer = self._get(_role(project, "artist"), kind, empty.pk, one.pk, one.pk)

        assert answer.status_code == 200
        (row,) = answer.json()["results"]
        assert row["entity_id"] == str(one.pk)
        assert [
            (t["task_type_id"], t["task_type_name"], t["status"], t["total"], t["approved"])
            for t in row["types"]
        ] == [
            (str(animation.pk), "Animation", "Retake", 2, 1),
            (str(lighting.pk), "Lighting", "Not Started", 1, 0),
            (None, None, "In Progress", 1, 0),
        ]

    def test_another_projects_shot_has_no_row(self, project, types):
        other = ProjectFactory.create(code="CRSTWO")
        shot = ShotFactory.create(project=other, code="CRSTWO_A")
        _task(other, shot=shot, task_type=types[0])

        assert self._get(_role(project, "vfx-supervisor"), "Shot", shot.pk).json() == {
            "results": []
        }

    def test_a_vendor_member_sees_only_their_tasks(self, project, types):
        vendor = str(uuid.uuid4())
        user = UserFactory.create()
        grant_permissions(user, "task.view")
        ProjectMembership.objects.create(
            user=user, project=project, status="active", role="Vendor", vendor_id=vendor
        )
        shot = ShotFactory.create(project=project, code=f"{project.code}_A")
        _task(project, "Approved", shot=shot, task_type=types[0], vendor_id=vendor)
        _task(project, "Retake", shot=shot, task_type=types[0])

        (row,) = self._get(user, "Shot", shot.pk).json()["results"]

        assert [(t["status"], t["total"]) for t in row["types"]] == [("Approved", 1)]

    def test_bad_queries(self, project):
        user = _role(project, "artist")

        assert self._get(user, "Shot").status_code == 400
        assert self._get(user, "Sequence", uuid.uuid4()).status_code == 400
        assert self._get(user, "Shot", "nope").status_code == 400
        assert self._get(user, "Shot", *[uuid.uuid4() for _ in range(100)]).status_code == 200
        assert self._get(user, "Shot", *[uuid.uuid4() for _ in range(101)]).status_code == 400

    def test_it_needs_task_view(self, project):
        assert self._get(_user(project, "shot.view"), "Shot", uuid.uuid4()).status_code == 403

    def test_the_query_count_does_not_grow(self, project, types, django_assert_max_num_queries):
        shots = [ShotFactory.create(project=project, code=f"{project.code}_{n}") for n in range(6)]
        for shot in shots:
            for task_type in types:
                _task(project, shot=shot, task_type=task_type)
        user = _role(project, "artist")
        self._get(user, "Shot", shots[0].pk)  # warm the permission cache

        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as single:
            self._get(user, "Shot", shots[0].pk)
        with django_assert_max_num_queries(len(single)):
            answer = self._get(user, "Shot", *[shot.pk for shot in shots])
        assert len(answer.json()["results"]) == 6
