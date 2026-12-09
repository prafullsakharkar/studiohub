"""
CR-80: deleting a project frees the people booked on it (docs/production DECISIONS D-56, CONTRACTS C-112).

* Deleting a project (``DELETE``, its ``archive`` action) releases its bookings that end after the
  delete, by task and by event, whole; past ones, other projects' and studio-wide ones stay (Q-80-1 = A).
* Restoring it (``restore``, Settings -> Archived items) brings them back, unless their time was taken
  meanwhile: such a booking stays released and is logged (Q-80-2 = A).
* A permanent delete removes the bookings it released. One transaction each.
"""

from __future__ import annotations

from datetime import timedelta
from unittest import mock

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import Project
from apps.production.tests.factories import ProjectFactory, TaskFactory
from apps.scheduling.models import CalendarEvent, ResourceSchedule
from apps.scheduling.selectors.capacity import CapacitySelector, get_overbooking_alerts
from apps.scheduling.services.project_bookings import ProjectBookingService
from apps.scheduling.tests.helpers import make_resource

pytestmark = pytest.mark.django_db

SCHEDULES = "api:v1:scheduling:resource-schedule-list"


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


@pytest.fixture
def root():
    return _api(UserFactory.create(is_superuser=True))


@pytest.fixture
def show():
    return ProjectFactory.create(code="SHOW")


@pytest.fixture
def other():
    return ProjectFactory.create(code="OTHER")


def _hours(start: int, length: int = 4):
    """A window ``start`` hours from now (negative: in the past)."""
    begin = timezone.now().replace(microsecond=0) + timedelta(hours=start)
    return begin, begin + timedelta(hours=length)


def _book(resource, start: int, length: int = 4, status="Booked", **links) -> ResourceSchedule:
    begin, end = _hours(start, length)
    return ResourceSchedule.objects.create(
        resource=resource, start_time=begin, end_time=end, status=status, **links
    )


def _task(project, code="T"):
    return TaskFactory.create(project=project, code=f"{project.code}_{code}")


def _live(*bookings):
    return tuple(
        not ResourceSchedule.all_objects.get(pk=b.pk).is_deleted  # pyright: ignore[reportAttributeAccessIssue]
        for b in bookings
    )


def _tag(booking):
    return ResourceSchedule.all_objects.get(pk=booking.pk).released_with_project  # pyright: ignore[reportAttributeAccessIssue]


def _delete(root, project):
    assert root.delete(f"/api/v1/projects/{project.pk}/").status_code == 204


def _restore(root, project):
    resp = root.post(f"/api/v1/projects/{project.pk}/restore/")
    assert resp.status_code == 200, resp.content


class TestDeleteReleases:
    def test_future_and_running_bookings_by_task_and_by_event(self, root, show, other):
        artist, studio = make_resource(), make_resource()
        task = _task(show)
        event = CalendarEvent.objects.create(
            title="Spotting",
            event_type="Meeting",
            project=show,
            start_time=timezone.now(),
            end_time=timezone.now() + timedelta(hours=1),
        )
        future = _book(artist, 24, task=task)
        running = _book(artist, -2, task=task)
        by_event = _book(artist, 48, event=event)
        past = _book(artist, -24, task=task)
        theirs = _book(artist, 72, task=_task(other))
        wide = _book(studio, 24)

        _delete(root, show)

        assert _live(future, running, by_event, past, theirs, wide) == (
            False,
            False,
            False,
            True,
            True,
            True,
        )
        assert {_tag(future), _tag(running), _tag(by_event)} == {show.pk}
        assert _tag(past) is None

    def test_the_archive_action_too_and_who_released_them(self, show):
        booking = _book(make_resource(), 24, task=_task(show))
        user = UserFactory.create(is_superuser=True)

        assert _api(user).post(f"/api/v1/projects/{show.pk}/archive/").status_code == 200

        assert _live(booking) == (False,)
        assert Project.all_objects.get(pk=show.pk).is_deleted
        released = ResourceSchedule.all_objects.get(pk=booking.pk)
        assert released.deleted_by_id == user.pk  # pyright: ignore[reportAttributeAccessIssue]

    def test_capacity_and_overbooking_drop_them_and_the_time_can_be_booked(self, root, show, other):
        # Running now, so at least two of its hours fall in this week, over a capacity of one.
        artist = make_resource(capacity_hours_per_week=1)
        _book(artist, -1, 3, task=_task(show))
        before = CapacitySelector.resource_week(artist.pk).allocated_hours
        assert before > 0 and get_overbooking_alerts()

        _delete(root, show)

        assert CapacitySelector.resource_week(artist.pk).allocated_hours < before
        assert get_overbooking_alerts() == []
        begin, end = _hours(-1, 3)
        planner = UserFactory.create(is_superuser=True)
        grant_permissions(planner, "schedule.create")
        resp = _api(planner).post(
            reverse(SCHEDULES),
            {
                "resource": str(artist.pk),
                "start_time": begin.isoformat(),
                "end_time": end.isoformat(),
                "status": "Booked",
                "task": str(_task(other, "C").pk),
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content

    def test_a_failure_rolls_the_delete_back(self, root, show):
        booking = _book(make_resource(), 24, task=_task(show))
        client = root
        client.raise_request_exception = False

        with mock.patch.object(ProjectBookingService, "release", side_effect=RuntimeError("down")):
            resp = client.delete(f"/api/v1/projects/{show.pk}/")

        assert resp.status_code == 500
        assert not Project.all_objects.get(pk=show.pk).is_deleted
        assert _live(booking) == (True,)


class TestRestoreBringsBack:
    def test_they_come_back_untagged(self, root, show):
        artist = make_resource()
        bookings = (_book(artist, 24, task=_task(show)), _book(artist, 48, task=_task(show, "B")))
        _delete(root, show)

        _restore(root, show)

        assert _live(*bookings) == (True, True)
        assert {_tag(b) for b in bookings} == {None}

    def test_one_whose_time_was_taken_stays_released_and_is_logged(self, root, show, other):
        artist = make_resource()
        taken = _book(artist, 24, task=_task(show))
        free = _book(artist, 48, task=_task(show, "B"))
        available = _book(artist, 72, status="Available", task=_task(show, "C"))
        _delete(root, show)
        _book(artist, 25, 2, task=_task(other))
        _book(artist, 71, 4, task=_task(other, "B"))

        with mock.patch("apps.scheduling.services.project_bookings.logger") as logger:
            _restore(root, show)

        assert _live(taken, free, available) == (False, True, True)
        assert _tag(taken) == show.pk
        logger.warning.assert_called_once_with(
            "project_bookings_not_restored",
            project_id=str(show.pk),
            booking_ids=[str(taken.pk)],
        )

    def test_a_booking_deleted_on_its_own_before_stays_deleted(self, root, show):
        artist = make_resource()
        own = _book(artist, 24, task=_task(show))
        own.delete()
        _delete(root, show)

        _restore(root, show)

        assert _live(own) == (False,)

    def test_from_settings_archived_items(self, root, show):
        booking = _book(make_resource(), 24, task=_task(show))
        _delete(root, show)
        admin = UserFactory.create()
        grant_permissions(admin, "production.purge")

        resp = _api(admin).post(
            "/api/v1/production/archive/restore/",
            {"type": "project", "id": str(show.pk)},
            format="json",
        )

        assert resp.status_code == 200, resp.content
        assert _live(booking) == (True,)


class TestPurge:
    def test_removes_the_released_bookings_and_a_dry_run_counts_them(self, root, show):
        artist = make_resource()
        released = _book(artist, 24, task=_task(show))
        past = _book(artist, -24, task=_task(show, "B"))
        _delete(root, show)
        admin = UserFactory.create()
        grant_permissions(admin, "production.purge")
        body = {"type": "project", "id": str(show.pk)}

        dry = _api(admin).post(
            "/api/v1/production/archive/purge/", {**body, "dry_run": True}, format="json"
        )
        assert dry.status_code == 200, dry.content
        assert ResourceSchedule.all_objects.filter(pk=released.pk).exists()

        done = _api(admin).post("/api/v1/production/archive/purge/", body, format="json")

        assert done.status_code == 200, done.content
        assert {**dry.json(), "dry_run": False} == done.json()
        assert "scheduling.ResourceSchedule" in str(done.json())
        assert not ResourceSchedule.all_objects.filter(pk=released.pk).exists()
        assert ResourceSchedule.objects.filter(pk=past.pk).exists()
