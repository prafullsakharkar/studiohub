"""CR-69: the dashboard's ``velocity`` counts the live tasks approved each week, from ``StatusHistory``."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.production.models import ProjectMembership, StatusHistory
from apps.production.selectors.dashboard import ProjectDashboardSelector
from apps.production.services.status import StatusService
from apps.production.tests.factories import ProjectFactory, ShotFactory, TaskFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def project(staff_user):
    project = ProjectFactory.create(code="CR69")
    ProjectMembership.objects.get_or_create(
        user=staff_user, project=project, defaults={"status": "active", "role": "Artist"}
    )
    return project


def velocity(client, project):
    response = client.get(f"/api/v1/projects/{project.id}/dashboard/")
    assert response.status_code == 200, response.content
    return response.json()["velocity"]


def monday(weeks_ago: int = 0):
    today = timezone.localdate()
    return today - timedelta(days=today.weekday(), weeks=weeks_ago)


def at(weeks_ago: int = 0, day: int = 1):
    """Noon on ``day`` (0 = Monday, clamped to today in the current week) of the week ``weeks_ago``."""
    date = monday(weeks_ago) + timedelta(days=day)
    date = min(date, timezone.localdate())
    return timezone.make_aware(datetime.combine(date, time(12)))


def change(task, when, to_status="Approved", from_status="Pending Review"):
    return StatusHistory.objects.create(
        project=task.project,
        entity_type="Task",
        entity_id=task.pk,
        entity_code=task.code,
        from_status=from_status,
        to_status=to_status,
        changed_at=when,
    )


def by_week(rows):
    return {row["week_start"]: row["completed"] for row in rows["weeks"]}


class TestWeeks:
    def test_twelve_weeks_oldest_first_each_a_monday_the_current_one_last(
        self, staff_client, project
    ):
        rows = velocity(staff_client, project)
        starts = [row["week_start"] for row in rows["weeks"]]
        assert starts == [monday(n).isoformat() for n in range(11, -1, -1)]
        assert all(row["completed"] == 0 for row in rows["weeks"])
        assert rows["since"] is None

    def test_an_approval_counts_in_its_week_and_since_is_the_first_change(
        self, staff_client, project
    ):
        task = TaskFactory.create(project=project, code="T1")
        first = change(task, at(5), to_status="In Progress", from_status="Not Started")
        change(task, at(3))
        rows = velocity(staff_client, project)
        assert by_week(rows) == {monday(n).isoformat(): (1 if n == 3 else 0) for n in range(12)}
        assert rows["since"].startswith(
            first.changed_at.astimezone(ZoneInfo("UTC")).date().isoformat()
        )

    def test_the_real_write_path_is_counted(self, staff_client, project, staff_user):
        task = TaskFactory.create(project=project, code="T2", status="Pending Review")
        StatusService.transition_status(
            actor=staff_user, entity=task, to_status="Approved", enforce=False
        )
        assert by_week(velocity(staff_client, project))[monday().isoformat()] == 1

    def test_weeks_older_than_the_window_are_left_out(self, staff_client, project):
        task = TaskFactory.create(project=project, code="T3")
        change(task, at(12))
        rows = velocity(staff_client, project)
        assert sum(by_week(rows).values()) == 0
        assert rows["since"] is not None


class TestWhatCounts:
    def test_approved_retaken_and_approved_again_in_one_week_counts_once(
        self, staff_client, project
    ):
        task = TaskFactory.create(project=project, code="T4")
        change(task, at(2, 0))
        change(task, at(2, 1), to_status="Retake", from_status="Approved")
        change(task, at(2, 2), from_status="Retake")
        assert by_week(velocity(staff_client, project))[monday(2).isoformat()] == 1

    def test_approved_again_in_a_later_week_counts_there_too(self, staff_client, project):
        task = TaskFactory.create(project=project, code="T5")
        change(task, at(4))
        change(task, at(3, 0), to_status="Retake", from_status="Approved")
        change(task, at(2), from_status="Retake")
        weeks = by_week(velocity(staff_client, project))
        assert (
            weeks[monday(4).isoformat()],
            weeks[monday(3).isoformat()],
            weeks[monday(2).isoformat()],
        ) == (1, 0, 1)

    def test_distinct_tasks_add_up(self, staff_client, project):
        for code in ("T6", "T7", "T8"):
            change(TaskFactory.create(project=project, code=code), at(1))
        assert by_week(velocity(staff_client, project))[monday(1).isoformat()] == 3

    def test_a_restore_putting_approved_back_is_not_new_work(self, staff_client, project):
        task = TaskFactory.create(project=project, code="T9")
        change(task, at(1), from_status="Archived")
        assert by_week(velocity(staff_client, project))[monday(1).isoformat()] == 0

    def test_finished_to_finished_is_not_new_work(self, staff_client, project):
        task = TaskFactory.create(project=project, code="T10")
        change(task, at(1), to_status="approved", from_status="Completed")
        assert by_week(velocity(staff_client, project))[monday(1).isoformat()] == 0

    def test_any_finished_status_counts_case_ignored(self, staff_client, project):
        change(TaskFactory.create(project=project, code="T11"), at(1), to_status="completed")
        change(TaskFactory.create(project=project, code="T12"), at(1), to_status="DONE")
        assert by_week(velocity(staff_client, project))[monday(1).isoformat()] == 2

    def test_a_shot_approval_does_not_count(self, staff_client, project):
        shot = ShotFactory.create(project=project, code="SH010")
        StatusHistory.objects.create(
            project=project,
            entity_type="Shot",
            entity_id=shot.pk,
            entity_code=shot.code,
            from_status="Client Review",
            to_status="Approved",
            changed_at=at(1),
        )
        rows = velocity(staff_client, project)
        assert sum(by_week(rows).values()) == 0
        assert rows["since"] is None

    def test_an_archived_task_does_not_count(self, staff_client, project):
        task = TaskFactory.create(project=project, code="T13")
        change(task, at(1))
        task.delete()
        assert by_week(velocity(staff_client, project))[monday(1).isoformat()] == 0

    def test_another_projects_task_does_not_count(self, staff_client, project):
        other = ProjectFactory.create(code="CR69B")
        change(TaskFactory.create(project=other, code="T14"), at(1))
        rows = velocity(staff_client, project)
        assert sum(by_week(rows).values()) == 0
        assert rows["since"] is None


class TestSelector:
    def test_the_week_starts_on_monday_in_the_server_time_zone(self, settings, project):
        settings.TIME_ZONE = "Asia/Kolkata"
        task = TaskFactory.create(project=project, code="T15")
        today = timezone.localdate()
        this_monday = today - timedelta(days=today.weekday())
        # 00:30 on Monday in Kolkata is still Sunday in UTC: it belongs to this week, not the last.
        change(task, timezone.make_aware(datetime.combine(this_monday, time(0, 30))))
        weeks = ProjectDashboardSelector._velocity(project, today)["weeks"]
        assert weeks[-1] == {"week_start": this_monday.isoformat(), "completed": 1}
        assert weeks[-2]["completed"] == 0

    def test_two_queries(self, project):
        change(TaskFactory.create(project=project, code="T16"), at(1))
        with CaptureQueriesContext(connection) as queries:
            ProjectDashboardSelector._velocity(project, timezone.localdate())
        assert len(queries) == 2
