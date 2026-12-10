"""
CR-81: without ``task.create``, ``task.update`` covers only the caller's own tasks and only their
status; archiving, restoring and assigning belong to whoever plans tasks; sending a task to Retake
needs ``version.update``, like sending its version back in Dailies (docs/production DECISIONS D-57,
CONTRACTS C-113).
"""

from __future__ import annotations

import uuid

import pytest
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import ProjectMembership, Task
from apps.production.tests.factories import ProjectFactory, TaskFactory

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
URL = "/api/v1/tasks/"
PLANNERS = ["lead-artist", "vfx-supervisor", "production-admin", "org-admin"]


@pytest.fixture
def project():
    return ProjectFactory.create(code="CREIGHTYONE")


def _role(project, code):
    """A member with exactly the codes ``init_platform`` gives the role."""
    user = UserFactory.create()
    grant_permissions(user, *ROLES[code])
    ProjectMembership.objects.create(user=user, project=project, status="active", role="Artist")
    return user


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


def _task(project, status="In Progress", **extra) -> Task:
    code = f"{project.code}_{uuid.uuid4().hex[:6].upper()}"
    return TaskFactory.create(project=project, code=code, status=status, **extra)


def _patch(user, task, **body):
    return _api(user).patch(f"{URL}{task.pk}/", body, format="json")


def _post(user, path, body=None):
    return _api(user).post(f"{URL}{path}", body or {}, format="json")


def _fresh(task) -> Task:
    return Task.all_objects.get(pk=task.pk)


def _code(response):
    return response.json()["error"]["code"]


@pytest.fixture
def artist(project):
    return _role(project, "artist")


@pytest.fixture
def other(project):
    return _role(project, "artist")


class TestOwnTasksOnly:
    def test_an_artist_moves_their_own_task(self, project, artist):
        task = _task(project, "Not Started", assignee=artist)

        for status in ("In Progress", "Pending Review", "In Progress"):
            assert _patch(artist, task, status=status).status_code == 200
        assert _fresh(task).status == "In Progress"

    def test_an_artist_takes_their_task_out_of_retake(self, project, artist):
        task = _task(project, "Retake", assignee=artist)

        assert _patch(artist, task, status="In Progress").status_code == 200
        assert _fresh(task).status == "In Progress"

    @pytest.mark.parametrize(
        "body",
        [{"status": "Not Started"}, {"due_date": "2027-01-15"}, {"title": "Mine now"}],
        ids=["status", "due-date", "title"],
    )
    def test_another_persons_task_is_refused(self, project, artist, other, body):
        task = _task(project, assignee=other, title="Comp")

        response = _patch(artist, task, **body)

        assert response.status_code == 403
        assert _code(response) == "not_your_task"
        fresh = _fresh(task)
        assert (fresh.status, fresh.title, fresh.due_date) == ("In Progress", "Comp", task.due_date)

    def test_an_unassigned_task_is_refused(self, project, artist):
        task = _task(project, assignee=None)

        response = _patch(artist, task, status="Not Started")

        assert response.status_code == 403
        assert _code(response) == "not_your_task"

    def test_taking_over_another_persons_task_is_refused(self, project, artist, other):
        task = _task(project, assignee=other)

        response = _patch(artist, task, assignee=str(artist.pk))

        assert response.status_code == 403
        assert _fresh(task).assignee_id == other.pk

    @pytest.mark.parametrize("role", PLANNERS)
    def test_planners_change_anyones_task(self, project, other, role):
        planner = _role(project, role)
        task = _task(project, assignee=other)

        assert _patch(planner, task, status="Not Started", due_date="2027-01-15").status_code == 200
        fresh = _fresh(task)
        assert (fresh.status, str(fresh.due_date)) == ("Not Started", "2027-01-15")

    def test_a_custom_role_with_update_and_create_still_changes_anyones_task(self, project, other):
        coordinator = UserFactory.create()
        grant_permissions(coordinator, "task.view", "task.update", "task.create")
        ProjectMembership.objects.create(
            user=coordinator, project=project, status="active", role="Artist"
        )
        task = _task(project, assignee=other)

        assert _patch(coordinator, task, status="Not Started").status_code == 200


class TestStatusOnly:
    @pytest.mark.parametrize(
        "body, named",
        [
            ({"due_date": "2027-01-15"}, "due_date"),
            ({"status": "Pending Review", "title": "Mine now"}, "title"),
            ({"description": "x", "priority": "High"}, "description, priority"),
        ],
        ids=["due-date", "status-and-title", "two-fields"],
    )
    def test_only_the_status_of_ones_own_task(self, project, artist, body, named):
        task = _task(project, assignee=artist, title="Anim")

        response = _patch(artist, task, **body)

        assert response.status_code == 403
        assert _code(response) == "status_only"
        assert response.json()["detail"].endswith(f"not: {named}.")
        fresh = _fresh(task)
        assert (fresh.status, fresh.title) == ("In Progress", "Anim")

    def test_put_is_refused_too(self, project, artist):
        task = _task(project, assignee=artist)

        response = _api(artist).put(
            f"{URL}{task.pk}/",
            {"code": task.code, "title": "Anim", "status": "Pending Review"},
            format="json",
        )

        assert response.status_code == 403
        assert _code(response) == "status_only"


class TestPlanningOnly:
    def test_an_artist_cannot_archive_even_their_own_task(self, project, artist):
        task = _task(project, assignee=artist)

        response = _post(artist, f"{task.pk}/archive/")

        assert response.status_code == 403
        assert _code(response) == "planning_only"
        assert not _fresh(task).is_deleted

    def test_an_artist_cannot_restore(self, project, artist):
        task = _task(project, assignee=artist)
        task.delete()

        response = _post(artist, f"{task.pk}/restore/")

        assert response.status_code == 403
        assert _code(response) == "planning_only"
        assert _fresh(task).is_deleted

    @pytest.mark.parametrize(
        "path, body",
        [
            ("bulk-archive/", lambda t: {"ids": [str(t.pk)]}),
            ("bulk-restore/", lambda t: {"ids": [str(t.pk)]}),
            ("bulk-assign/", lambda t: {"task_ids": [str(t.pk)], "assignee_id": None}),
        ],
        ids=["bulk-archive", "bulk-restore", "bulk-assign"],
    )
    def test_bulk_planning_routes_are_refused_whole(self, project, artist, path, body):
        task = _task(project, assignee=artist)

        response = _post(artist, path, body(task))

        assert response.status_code == 403
        assert _code(response) == "planning_only"
        fresh = _fresh(task)
        assert (fresh.is_deleted, fresh.assignee_id) == (False, artist.pk)

    def test_a_lead_archives_restores_and_assigns(self, project, artist, other):
        lead = _role(project, "lead-artist")
        task = _task(project, assignee=other)

        assert (
            _post(
                lead, "bulk-assign/", {"task_ids": [str(task.pk)], "assignee_id": str(artist.pk)}
            ).status_code
            == 200
        )
        assert _fresh(task).assignee_id == artist.pk
        assert _post(lead, f"{task.pk}/archive/").status_code == 200
        assert _post(lead, f"{task.pk}/restore/").status_code == 200
        assert not _fresh(task).is_deleted


class TestBulk:
    def test_bulk_status_moves_ones_own_and_refuses_the_rest(self, project, artist, other):
        mine = _task(project, assignee=artist)
        theirs = _task(project, assignee=other)

        response = _post(
            artist,
            "bulk-status/",
            {"task_ids": [str(mine.pk), str(theirs.pk)], "status": "Pending Review"},
        )

        assert response.status_code == 207
        assert [(row["id"], row["ok"], row["error"]) for row in response.json()["results"]] == [
            (str(mine.pk), True, None),
            (str(theirs.pk), False, "not_permitted"),
        ]
        assert (_fresh(mine).status, _fresh(theirs).status) == ("Pending Review", "In Progress")

    def test_bulk_update_refuses_another_persons_row_and_other_fields(self, project, artist, other):
        mine = _task(project, assignee=artist)
        theirs = _task(project, assignee=other)
        body = {
            "ids": [str(mine.pk), str(theirs.pk)],
            "changes": {"status": "Pending Review"},
            "dry_run": False,
            "atomic": False,
        }

        response = _post(artist, "bulk-update/", body)

        assert response.status_code == 200
        assert [(e["row"], e["message"]) for e in response.json()["errors"]] == [
            (1, "You may change only tasks assigned to you.")
        ]
        assert (_fresh(mine).status, _fresh(theirs).status) == ("Pending Review", "In Progress")

        dated = {
            "ids": [str(mine.pk)],
            "changes": {"due_date": "2027-01-15"},
            "dry_run": False,
            "atomic": False,
        }
        response = _post(artist, "bulk-update/", dated)
        assert [e["message"] for e in response.json()["errors"]] == [
            "You may change only the status of your task, not: due_date."
        ]
        assert _fresh(mine).due_date == mine.due_date


class TestRetakeNeedsVersionUpdate:
    def test_an_artist_cannot_send_their_own_task_back(self, project, artist):
        task = _task(project, assignee=artist)

        response = _patch(artist, task, status="Retake")

        assert response.status_code == 403
        assert _code(response) == "transition_not_permitted"
        assert "requires version.update" in response.json()["detail"]
        bulk = _post(artist, "bulk-status/", {"task_ids": [str(task.pk)], "status": "Retake"})
        assert bulk.json()["results"][0]["error"] == "not_permitted"
        assert _fresh(task).status == "In Progress"

    def test_task_create_alone_does_not_send_back(self, project, other):
        planner = UserFactory.create()
        grant_permissions(planner, "task.view", "task.update", "task.create")
        ProjectMembership.objects.create(
            user=planner, project=project, status="active", role="Artist"
        )
        task = _task(project, "Pending Review", assignee=other)

        assert _patch(planner, task, status="Retake").status_code == 403
        assert _fresh(task).status == "Pending Review"

    @pytest.mark.parametrize("role", PLANNERS)
    def test_leads_supervisors_and_admins_send_back(self, project, other, role):
        reviewer = _role(project, role)
        task = _task(project, "Pending Review", assignee=other)

        assert _patch(reviewer, task, status="Retake").status_code == 200
        assert _fresh(task).status == "Retake"

    def test_creating_a_task_straight_in_retake_needs_version_update(self, project):
        planner = UserFactory.create()
        grant_permissions(planner, "task.view", "task.update", "task.create")
        ProjectMembership.objects.create(
            user=planner, project=project, status="active", role="Artist"
        )
        body = {
            "project": str(project.pk),
            "code": f"{project.code}_NEW",
            "title": "New",
            "status": "Retake",
            "entity_type": "General",
        }

        response = _api(planner).post(URL, body, format="json")

        assert response.status_code == 403
        assert not Task.all_objects.filter(code=f"{project.code}_NEW").exists()
