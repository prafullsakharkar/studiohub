"""
CR-89: work that needs attention (``GET projects/{id}/attention/``); docs/production DECISIONS D-65, CONTRACTS C-121.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.models import Profile
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import ProjectMembership, StatusHistory, Task, Version
from apps.production.tests.factories import ProjectFactory, TaskFactory, VersionFactory
from apps.scheduling.models import Milestone

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}


def _user(project, role, name="", **membership):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[role])
    if name:
        Profile.objects.update_or_create(user=user, defaults={"display_name": name})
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
    return ProjectFactory.create(code="ATT")


@pytest.fixture
def supervisor(project):
    return _user(project, "vfx-supervisor", "Sam")


@pytest.fixture
def ana(project):
    return _user(project, "artist", "Ana")


def _task(project, assignee, status="In Progress", **extra) -> Task:
    return TaskFactory.create(
        project=project,
        code=f"ATT_{uuid.uuid4().hex[:6].upper()}",
        status=status,
        assignee=assignee,
        **extra,
    )


def _version(task, artist, days_ago=0, status="Pending Review", index=1) -> Version:
    version = VersionFactory.create(
        project=task.project,
        task=task,
        artist=artist,
        status=status,
        version_index=index,
        code=f"{task.code}_V{index:03d}",
    )
    Version.objects.filter(pk=version.pk).update(
        created_at=timezone.now() - timedelta(days=days_ago)
    )
    return version


def _history(entity, to_status, from_status="Pending Review", days_ago=0, entity_type="Task"):
    return StatusHistory.objects.create(
        project=entity.project,
        entity_type=entity_type,
        entity_id=entity.pk,
        entity_code=entity.code,
        from_status=from_status,
        to_status=to_status,
        changed_at=timezone.now() - timedelta(days=days_ago),
    )


def _retakes(task, n):
    for i in range(n):
        _history(task, "Retake", days_ago=10 - i)


def _get(user, project, **params):
    return _api(user).get(f"/api/v1/projects/{project.pk}/attention/", params)


def _codes(body, section):
    return [row["code"] for row in body[section]["results"]]


class TestWaiting:
    def test_versions_waiting_longer_than_the_limit_oldest_first(self, project, supervisor, ana):
        old = _version(_task(project, ana, reviewer=supervisor), ana, days_ago=6)
        older = _version(_task(project, ana, reviewer=supervisor), ana, days_ago=9)
        _version(_task(project, ana), ana, days_ago=1)  # not long enough
        _version(_task(project, ana), ana, days_ago=8, status="Approved")  # not waiting

        body = _get(supervisor, project).json()

        assert _codes(body, "waiting") == [older.code, old.code]
        row = body["waiting"]["results"][1]
        assert row["days"] == 6
        assert (row["reviewer_name"], row["artist_name"]) == ("Sam", "Ana")
        assert row["task_code"] == old.task.code
        assert body["waiting"]["total"] == 2

    def test_waiting_since_is_when_it_reached_review(self, project, supervisor, ana):
        """A version made long ago but put back in review yesterday has waited one day."""
        back = _version(_task(project, ana), ana, days_ago=20)
        _history(back, "Pending Review", from_status="Retake", days_ago=1, entity_type="Version")

        body = _get(supervisor, project).json()
        assert _codes(body, "waiting") == []
        assert _codes(_get(supervisor, project, waiting_days=1).json(), "waiting") == [back.code]

    def test_an_archived_or_deleted_task_leaves_it_out(self, project, supervisor, ana):
        _version(_task(project, ana, status="Archived"), ana, days_ago=9)
        gone = _task(project, ana)
        _version(gone, ana, days_ago=9)
        Task.all_objects.filter(pk=gone.pk).update(is_deleted=True)

        assert _codes(_get(supervisor, project).json(), "waiting") == []


class TestRetakes:
    def test_tasks_sent_back_at_least_the_limit_most_first(self, project, supervisor, ana):
        three, four, two = (
            _task(project, ana, status="Retake"),
            _task(project, ana),
            _task(project, ana),
        )
        _retakes(three, 3)
        _retakes(four, 4)
        _retakes(two, 2)

        body = _get(supervisor, project).json()

        assert _codes(body, "retakes") == [four.code, three.code]
        assert [r["count"] for r in body["retakes"]["results"]] == [4, 3]
        assert body["retakes"]["results"][0]["assignee_name"] == "Ana"
        assert _codes(_get(supervisor, project, retakes=2).json(), "retakes") == [
            four.code,
            three.code,
            two.code,
        ]

    def test_a_restore_is_not_a_retake_and_approved_work_leaves(self, project, supervisor, ana):
        restored, approved = _task(project, ana), _task(project, ana, status="Approved")
        _retakes(restored, 2)
        _history(restored, "Retake", from_status="Archived")
        _retakes(approved, 3)

        assert _codes(_get(supervisor, project).json(), "retakes") == []


class TestOverdue:
    def test_working_tasks_past_due_overdue_first(self, project, supervisor, ana):
        today = timezone.localdate()
        late = _task(project, ana, due_date=today - timedelta(days=2))
        later = _task(project, ana, status="Retake", due_date=today - timedelta(days=5))
        _task(
            project, ana, status="Pending Review", due_date=today - timedelta(days=9)
        )  # with the reviewer
        _task(project, ana, status="Approved", due_date=today - timedelta(days=9))
        _task(project, ana, due_date=today)  # due today is not late

        body = _get(supervisor, project).json()

        assert _codes(body, "overdue") == [later.code, late.code]
        assert body["overdue"]["results"][0]["days_late"] == 5

    def test_lists_stop_at_50_and_say_how_many(self, project, supervisor, ana):
        today = timezone.localdate()
        for _ in range(52):
            _task(project, ana, due_date=today - timedelta(days=1))
        body = _get(supervisor, project).json()
        assert (len(body["overdue"]["results"]), body["overdue"]["total"]) == (50, 52)


class TestMilestone:
    def test_the_next_open_milestone(self, project, supervisor):
        today = timezone.localdate()
        Milestone.objects.create(project=project, name="Past", due_date=today - timedelta(days=1))
        Milestone.objects.create(
            project=project,
            name="Done",
            due_date=today + timedelta(days=1),
            status="Completed",
            completed_at=timezone.now(),
        )
        Milestone.objects.create(project=project, name="Later", due_date=today + timedelta(days=9))
        turnover = Milestone.objects.create(
            project=project, name="Turnover", due_date=today + timedelta(days=4)
        )

        assert _get(supervisor, project).json()["next_milestone"] == {
            "id": str(turnover.pk),
            "name": "Turnover",
            "due_date": (today + timedelta(days=4)).isoformat(),
        }

    def test_none_without_one(self, project, supervisor):
        assert _get(supervisor, project).json()["next_milestone"] is None


class TestReach:
    def test_a_department_lead_sees_their_department_only(self, project, supervisor, ana):
        today = timezone.localdate()
        lead = _user(project, "lead-artist", department="Compositing")
        theirs = _task(project, ana, department="Compositing", due_date=today - timedelta(days=1))
        _task(project, ana, department="Animation", due_date=today - timedelta(days=1))
        _version(_task(project, ana, department="Animation"), ana, days_ago=9)

        body = _get(lead, project).json()
        assert _codes(body, "overdue") == [theirs.code]
        assert _codes(body, "waiting") == []

    def test_another_project_is_404_and_its_work_never_counts(self, project, supervisor, ana):
        elsewhere = ProjectFactory.create(code="OTH")
        stranger = _user(elsewhere, "artist")
        _task(elsewhere, stranger, due_date=timezone.localdate() - timedelta(days=1))

        assert _get(supervisor, elsewhere).status_code == 404
        assert _codes(_get(supervisor, project).json(), "overdue") == []

    def test_an_artist_without_version_view_is_refused(self, project):
        user = UserFactory.create()
        grant_permissions(user, "project.view", "task.view")
        ProjectMembership.objects.create(user=user, project=project, status="active", role="Artist")
        assert _get(user, project).status_code == 403

    @pytest.mark.parametrize(
        "params",
        [{"waiting_days": 0}, {"waiting_days": 31}, {"retakes": 0}, {"retakes": "x"}],
        ids=["days-0", "days-31", "retakes-0", "retakes-x"],
    )
    def test_limits_out_of_bounds_are_400(self, project, supervisor, params):
        assert _get(supervisor, project, **params).status_code == 400

    def test_the_answer_says_which_limits_were_used(self, project, supervisor):
        body = _get(supervisor, project, waiting_days=5).json()
        assert (body["waiting_days"], body["retakes_at_least"]) == (5, 3)
