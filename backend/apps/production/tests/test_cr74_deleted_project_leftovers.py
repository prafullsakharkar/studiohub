"""
CR-74: a deleted project's deliveries, milestones, publish jobs, published files, project templates and
calendar events leave every list and route, for administrators too, and come back with the project;
the audit log keeps them (docs/production DECISIONS D-50, CONTRACTS C-98).
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.core.providers import get
from apps.deliveries.tests.helpers import make_package
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.masterdata.models import MasterFileType
from apps.notifications.models import Notification
from apps.production.models import ProjectMembership
from apps.production.models.task_template import TaskTemplate
from apps.production.providers import AUDIT_SCOPE
from apps.production.selectors.base import ProductionBaseSelector
from apps.production.tests.factories import ProjectFactory
from apps.publishing.models import PublishItem, PublishPathTemplate
from apps.publishing.tests.helpers import published_version, registration, storage_root
from apps.scheduling.models import CalendarEvent, Milestone
from apps.scheduling.selectors.scope import ViewerScope

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
FILES = "/api/v1/publishing/files/"
#: each record type: its list route, and its detail route given the record
ROUTES = {
    "delivery": "/api/v1/deliveries/",
    "milestone": "/api/v1/scheduling/milestones/",
    "job": "/api/v1/publishing/",
    "file": FILES,
    "path template": "/api/v1/publishing/path-templates/",
    "task template": "/api/v1/task-templates/",
    "event": "/api/v1/scheduling/events/",
}


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


def _member(project, role):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[role])
    ProjectMembership.objects.create(user=user, project=project, status="active", role="Artist")
    return user


@pytest.fixture
def project():
    return ProjectFactory.create(code="GONE")


@pytest.fixture
def superuser():
    return UserFactory.create(is_superuser=True, is_staff=True)


@pytest.fixture
def people(project, superuser):
    return {
        "production-admin": _member(project, "production-admin"),
        "vfx-supervisor": _member(project, "vfx-supervisor"),
        "superuser": superuser,
    }


def _event(project, creator, visibility="Team", title="Spotting"):
    return CalendarEvent.objects.create(
        title=title,
        project=project,
        visibility=visibility,
        created_by=creator,
        start_time="2026-09-01T10:00:00Z",
        end_time="2026-09-01T11:00:00Z",
    )


@pytest.fixture
def records(project, superuser):
    """One record of each type on ``project``; the file is registered through the route."""
    root = storage_root()
    version = published_version(project)
    response = _api(superuser).post(FILES, registration(version, root), format="json")
    assert response.status_code == 201, response.content
    file_type = MasterFileType.objects.create(code="CR74ABC", name="Alembic", extension=".abc")
    return {
        "delivery": make_package(project),
        "milestone": Milestone.objects.create(
            project=project, name="M", due_date=date(2026, 12, 1)
        ),
        "job": PublishItem.objects.create(
            project=project,
            name="J",
            code="J-1",
            entity_type="Shot",
            entity_id="1",
            entity_code="S",
            entity_name="S",
            dcc_tool="Maya",
            source_file="a",
        ),  # fmt: skip
        "file": SimpleNamespace(pk=response.json()["id"]),
        "path template": PublishPathTemplate.objects.create(
            project=project, file_type=file_type, storage_root=root, pattern="x/{name}.abc"
        ),
        "task template": TaskTemplate.objects.create(project=project, name="T"),
        "event": _event(project, superuser),
        "_version": version,
        "_root": root,
    }


def _ids(api, route):
    body = api.get(route, {"page_size": 100}).json()
    rows = body["results"] if isinstance(body, dict) and "results" in body else body
    return {str(row["id"]) for row in rows}


def _seen(api, records):
    """For each record type: (listed, detail status)."""
    return {
        name: (
            str(records[name].pk) in _ids(api, route),
            api.get(f"{route}{records[name].pk}/").status_code,
        )
        for name, route in ROUTES.items()
    }


def _delete(project, superuser):
    assert _api(superuser).delete(f"/api/v1/projects/{project.pk}/").status_code == 204


@pytest.mark.parametrize("who", ["production-admin", "vfx-supervisor", "superuser"])
def test_records_leave_with_their_project_and_come_back_with_it(
    project, superuser, people, records, who
):
    api = _api(people[who])
    before = _seen(api, records)
    assert all(before[name] == (True, 200) for name in ROUTES), before

    _delete(project, superuser)
    assert _seen(api, records) == dict.fromkeys(ROUTES, (False, 404))

    assert _api(superuser).post(f"/api/v1/projects/{project.pk}/restore/").status_code == 200
    assert _seen(api, records) == before


def test_they_cannot_be_changed_or_acted_on(project, superuser, people, records):
    _delete(project, superuser)
    for user in (people["production-admin"], superuser):
        api = _api(user)
        milestone = f"{ROUTES['milestone']}{records['milestone'].pk}/"
        assert api.patch(milestone, {"name": "M2"}, format="json").status_code == 404
        delivery = f"{ROUTES['delivery']}{records['delivery'].pk}/"
        assert api.patch(delivery, {"name": "Renamed"}, format="json").status_code == 404
        job = f"{ROUTES['job']}{records['job'].pk}/validate/"
        assert api.post(job, {}, format="json").status_code == 404
    records["milestone"].refresh_from_db()
    records["delivery"].refresh_from_db()
    assert (records["milestone"].name, records["delivery"].name) == ("M", "Turnover")


def test_no_file_and_no_job_on_a_deleted_projects_version(project, superuser, records):
    api = _api(superuser)
    version = records["_version"]
    job = {
        "name": "Late", "version_id": str(version.pk), "dcc_tool": "Nuke",
        "source_file": "/path/late.nk", "entity_type": "Shot", "entity_id": "1",
        "entity_code": "S", "entity_name": "S",
    }  # fmt: skip
    _delete(project, superuser)

    body = registration(version, records["_root"], "shot/v001/other.exr")
    assert api.post(FILES, body, format="json").status_code == 400
    response = api.post(ROUTES["job"], job, format="json")
    assert response.status_code == 400 and set(response.json()) == {"version_id", "error"}, (
        response.content
    )

    assert api.post(f"/api/v1/projects/{project.pk}/restore/").status_code == 200
    assert api.post(FILES, body, format="json").status_code == 201
    late = api.post(ROUTES["job"], job, format="json")
    assert late.status_code == 201, late.content


def test_another_projects_and_studio_records_stay(project, superuser, people, records):
    other = ProjectFactory.create(code="LIVE")
    ProjectMembership.objects.create(
        user=people["production-admin"], project=other, status="active", role="Artist"
    )
    kept = {
        "delivery": make_package(other),
        "milestone": Milestone.objects.create(project=other, name="K", due_date=date(2026, 12, 2)),
        "task template": TaskTemplate.objects.create(project=None, name="Studio"),
        "event": _event(None, superuser, title="Studio day"),
    }
    _delete(project, superuser)
    for user in (people["production-admin"], superuser):
        api = _api(user)
        for name, record in kept.items():
            assert str(record.pk) in _ids(api, ROUTES[name]), (name, user)
            assert api.get(f"{ROUTES[name]}{record.pk}/").status_code == 200, (name, user)


@pytest.mark.parametrize("visibility", ["Team", "Organization", "Public", "Private"])
def test_every_event_of_the_project_goes_whatever_its_visibility(
    project, superuser, people, visibility
):
    """Q-74-1 = A. Its creator loses it too."""
    creator = people["production-admin"]
    event = _event(project, creator, visibility=visibility)
    _delete(project, superuser)
    for user in (creator, people["vfx-supervisor"], superuser):
        assert str(event.pk) not in _ids(_api(user), ROUTES["event"]), user
        fresh = CalendarEvent.objects.select_related("project").get(pk=event.pk)
        assert ViewerScope.of(SimpleNamespace(user=user)).sees_event(fresh) is False


@pytest.mark.parametrize("who", ["production-admin", "superuser"])
def test_the_inbox_drops_their_notifications_and_gets_them_back(
    project, superuser, people, records, who
):
    recipient = people[who]
    rows = [
        Notification.objects.create(
            recipient=recipient,
            kind=kind,
            project=project,
            target_type=target,
            target_id=records[name].pk,
        )
        for name, target, kind in (
            ("delivery", "delivery", "delivery_status"),
            ("milestone", "milestone", "milestone_due"),
            ("job", "publish_job", "publish_finished"),
            ("file", "published_file", "published_file_revoked"),
        )
    ]
    api = _api(recipient)
    inbox = "/api/v1/notifications/"
    wanted = {str(row.pk) for row in rows}
    assert wanted <= _ids(api, inbox)

    _delete(project, superuser)
    assert not {str(row.pk) for row in rows} & _ids(api, inbox)

    assert _api(superuser).post(f"/api/v1/projects/{project.pk}/restore/").status_code == 200
    assert wanted <= _ids(api, inbox)


def test_the_audit_log_keeps_a_deleted_project(project, superuser, people):
    member = people["production-admin"]
    request = SimpleNamespace(user=member)
    _delete(project, superuser)
    assert project.pk not in ProductionBaseSelector.visible_project_ids(request)
    assert project.pk not in ProductionBaseSelector.visible_project_ids(
        request, include_deleted=False
    )
    assert project.pk in ProductionBaseSelector.visible_project_ids(request, include_deleted=True)
    assert project.pk in get(AUDIT_SCOPE).visible_project_ids(request)


def test_a_schedule_row_reads_the_events_project_without_a_query_each(project, superuser):
    """``sees_event`` asks ``event.project``: the schedule list loads it with the row."""
    from apps.scheduling.selectors import ResourceScheduleSelector

    assert ResourceScheduleSelector.get_queryset().query.select_related["event"] == {"project": {}}
