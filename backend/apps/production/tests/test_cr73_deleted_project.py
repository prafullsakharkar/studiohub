"""
CR-73: the records of a deleted project leave every list and route, for administrators too, and come
back with the project; time logs stay (docs/production DECISIONS D-49, CONTRACTS C-97).
"""

from __future__ import annotations

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import Playlist, ProjectMembership, Show, Task, Workflow
from apps.production.selectors.base import ProductionBaseSelector
from apps.production.services.status import StatusService
from apps.production.tests.factories import (
    AssetFactory,
    ProjectFactory,
    ReviewFactory,
    SequenceFactory,
    ShotFactory,
    ShowFactory,
    TaskFactory,
    TimelogFactory,
    VersionFactory,
)

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
ROUTES = ("sequences", "shots", "assets", "tasks", "versions", "reviews", "playlists")


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


def _member(project, role, **membership):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[role])
    ProjectMembership.objects.create(
        user=user, project=project, **{"status": "active", "role": "Artist", **membership}
    )
    return user


@pytest.fixture
def project():
    return ProjectFactory.create(code="GONE")


@pytest.fixture
def admin(project):
    return _api(_member(project, "production-admin"))


@pytest.fixture
def records(project):
    """One live record per route, all on one task of a supervisor's own review list."""
    artist, supervisor = _member(project, "artist"), _member(project, "vfx-supervisor")
    sequence = SequenceFactory.create(project=project)
    shot = ShotFactory.create(project=project, sequence=sequence)
    task = TaskFactory.create(
        project=project, shot=shot, status="In Progress", assignee=artist, reviewer=supervisor
    )
    return {
        "artist": artist,
        "supervisor": supervisor,
        "sequences": sequence,
        "shots": shot,
        "assets": AssetFactory.create(project=project),
        "tasks": task,
        "versions": VersionFactory.create(
            project=project, task=task, artist=artist, status="Pending Review"
        ),
        "reviews": ReviewFactory.create(project=project),
        "playlists": Playlist.objects.create(project=project, name="Monday", code="GONE_MON"),
        "timelogs": TimelogFactory.create(project=project, task=task, person=artist),
    }


def _seen(api, records, routes=ROUTES):
    """Per route: is the record listed, and what its page answers."""
    found = {}
    for route in routes:
        rows = api.get(f"/api/v1/{route}/").json()["results"]
        listed = str(records[route].pk) in {row["id"] for row in rows}
        found[route] = (listed, api.get(f"/api/v1/{route}/{records[route].pk}/").status_code)
    return found


def _delete(admin, project):
    assert admin.delete(f"/api/v1/projects/{project.pk}/").status_code == 204


@pytest.mark.parametrize("who", ["artist", "supervisor", "superuser"])
def test_records_leave_with_their_project_and_come_back_with_it(project, admin, records, who):
    user = UserFactory.create(is_superuser=True) if who == "superuser" else records[who]
    api = _api(user)
    here, gone = dict.fromkeys(ROUTES, (True, 200)), dict.fromkeys(ROUTES, (False, 404))
    assert _seen(api, records) == here

    _delete(admin, project)
    assert _seen(api, records) == gone

    assert admin.post(f"/api/v1/projects/{project.pk}/restore/").status_code == 200
    assert _seen(api, records) == here


def test_a_deleted_project_is_still_listed_as_archived(project, admin):
    _delete(admin, project)

    rows = admin.get("/api/v1/projects/archived/").json()["results"]

    assert [row["id"] for row in rows] == [str(project.pk)]


def test_its_records_cannot_be_changed(project, admin, records):
    task, version = records["tasks"], records["versions"]
    _delete(admin, project)
    api = _api(records["supervisor"])

    body = {"task_ids": [str(task.pk)], "status": "Retake"}
    bulk = api.post("/api/v1/tasks/bulk-status/", body, format="json")
    decision = f"/api/v1/versions/{version.pk}/decision/"

    assert api.patch(f"/api/v1/tasks/{task.pk}/", {"title": "x"}, format="json").status_code == 404
    assert bulk.json()["results"][0]["error"] == "not_found"
    assert api.post(decision, {"decision": "approve"}, format="json").status_code == 404
    task.refresh_from_db()
    assert task.status == "In Progress"


def test_dailies_and_my_work_drop_them(project, admin, records):
    artist, supervisor = records["artist"], records["supervisor"]
    queue, mine = "/api/v1/versions/?to_review=mine", f"/api/v1/tasks/?assignee_id={artist.pk}"
    assert _api(supervisor).get(queue).json()["count"] == 1
    assert _api(artist).get(mine).json()["count"] == 1

    _delete(admin, project)

    assert _api(supervisor).get(queue).json()["count"] == 0
    assert _api(artist).get(mine).json()["count"] == 0


def test_another_projects_records_stay(admin, project, records):
    other = ProjectFactory.create(code="HERE")
    ProjectMembership.objects.create(
        user=records["artist"], project=other, status="active", role="Artist"
    )
    task = TaskFactory.create(project=other)

    _delete(admin, project)

    rows = _api(records["artist"]).get("/api/v1/tasks/").json()["results"]
    assert [row["id"] for row in rows] == [str(task.pk)]


def test_time_logs_stay_readable_with_their_history(project, admin, records):
    log = records["timelogs"]
    StatusService.transition_status(
        actor=records["artist"], entity=log, to_status="Approved", enforce=False
    )
    _delete(admin, project)
    api = _api(records["artist"])

    assert _seen(api, records, ["timelogs"]) == {"timelogs": (True, 200)}
    assert len(api.get(f"/api/v1/timelogs/{log.pk}/status-history/").json()) == 1


@pytest.mark.parametrize("narrowed", ["department", "show", "vendor"])
def test_narrowed_members_lose_them_too(project, admin, narrowed):
    show = ShowFactory.create(project=project)
    shot = ShotFactory.create(project=project, show=show)
    TaskFactory.create(project=project, shot=shot, department="Animation", vendor_id="V1")
    membership = {
        "department": {"department": "Animation"},
        "show": {"show": show},
        "vendor": {"vendor_id": "V1"},
    }[narrowed]
    api = _api(_member(project, "artist", **membership))
    assert api.get("/api/v1/tasks/").json()["count"] == 1

    _delete(admin, project)

    assert api.get("/api/v1/tasks/").json()["count"] == 0


def test_shows_go_and_a_row_without_a_project_stays(project, admin):
    root = type("Request", (), {"user": UserFactory.create(is_superuser=True)})()
    show = ShowFactory.create(project=project)
    everywhere = Workflow.objects.create(name="Studio", code="STUDIO", project=None)

    def scoped(model):
        rows = ProductionBaseSelector.scope_by_project_membership(model.objects.all(), request=root)
        return set(rows.values_list("pk", flat=True))

    assert show.pk in scoped(Show)
    _delete(admin, project)

    assert show.pk not in scoped(Show)
    assert everywhere.pk in scoped(Workflow)


def test_the_archived_items_page_still_shows_what_was_archived_in_it(project, admin, records):
    assert admin.post(f"/api/v1/tasks/{records['tasks'].pk}/archive/").status_code == 200
    _delete(admin, project)

    rows = _api(UserFactory.create(is_superuser=True)).get("/api/v1/production/archive/").json()

    assert str(records["tasks"].pk) in {row["id"] for row in rows["results"]}


def test_no_extra_query(project, records):
    request = type("Request", (), {"user": UserFactory.create(is_superuser=True)})()
    with CaptureQueriesContext(
        connection,
    ) as queries:
        list(
            ProductionBaseSelector.scope_by_project_membership(Task.objects.all(), request=request)
        )
    assert len(queries) == 1
