"""
CR-83: ``ordering=priority`` sorts by urgency, most urgent first (Critical, High, Medium, Low), on the task list and
the project notes list; ``-priority`` the reverse (docs/production DECISIONS D-59, CONTRACTS C-115).
"""

from __future__ import annotations

import datetime

import pytest
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.api.filtersets.priority import by_urgency
from apps.production.models import ProjectMembership, ProjectNote, Task
from apps.production.tests.factories import ProjectFactory, TaskFactory

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
MADE = ("Low", "Critical", "Medium", "High")  # out of order on purpose
URGENT_FIRST = ["Critical", "High", "Medium", "Low"]


@pytest.fixture
def project():
    return ProjectFactory.create(code="CRE83")


@pytest.fixture
def artist(project):
    user = UserFactory.create()
    grant_permissions(user, *ROLES["artist"])
    ProjectMembership.objects.create(user=user, project=project, status="active", role="Artist")
    return user


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


@pytest.fixture
def tasks(project, artist):
    return [
        TaskFactory.create(
            project=project,
            code=f"CRE83_T{i}",
            assignee=artist,
            priority=priority,
            status="In Progress",
        )
        for i, priority in enumerate(MADE)
    ]


def _tasks(user, project, ordering):
    response = _api(user).get(f"/api/v1/tasks/?project_id={project.pk}&ordering={ordering}")
    assert response.status_code == 200, response.content
    return response.json()["results"]


class TestTasks:
    def test_most_urgent_first_and_the_reverse(self, project, artist, tasks):
        assert [t["priority"] for t in _tasks(artist, project, "priority")] == URGENT_FIRST
        assert [t["priority"] for t in _tasks(artist, project, "-priority")] == URGENT_FIRST[::-1]

    def test_a_tie_follows_the_next_term(self, project, artist, tasks):
        soon = TaskFactory.create(
            project=project,
            code="CRE83_SOON",
            assignee=artist,
            priority="High",
            due_date=datetime.date(2026, 1, 1),
        )
        late = TaskFactory.create(
            project=project,
            code="CRE83_LATE",
            assignee=artist,
            priority="High",
            due_date=datetime.date(2026, 6, 1),
        )
        Task.objects.filter(code="CRE83_T3").update(
            due_date=datetime.date(2026, 3, 1)
        )  # the High one made first

        rows = _tasks(artist, project, "priority,due_date")
        assert [r["priority"] for r in rows] == [
            "Critical",
            "High",
            "High",
            "High",
            "Medium",
            "Low",
        ]
        assert [r["code"] for r in rows if r["priority"] == "High"] == [
            soon.code,
            "CRE83_T3",
            late.code,
        ]
        rows = _tasks(artist, project, "-priority,due_date")
        assert [r["code"] for r in rows if r["priority"] == "High"] == [
            soon.code,
            "CRE83_T3",
            late.code,
        ]  # the tie keeps due_date ascending
        assert rows[0]["priority"] == "Low"

    def test_a_value_outside_the_four_sorts_last(self, project, artist, tasks):
        Task.objects.filter(code="CRE83_T1").update(
            priority="Someday"
        )  # cannot be written through the API

        assert [t["priority"] for t in _tasks(artist, project, "priority")] == [
            "High",
            "Medium",
            "Low",
            "Someday",
        ]

    def test_filtering_and_the_response_are_unchanged(self, project, artist, tasks):
        rows = (
            _api(artist)
            .get(f"/api/v1/tasks/?project_id={project.pk}&priority=high&ordering=priority")
            .json()["results"]
        )
        assert [r["priority"] for r in rows] == ["High"]
        assert "priority_rank" not in rows[0]

    def test_an_unknown_term_is_still_ignored(self, project, artist, tasks):
        assert len(_tasks(artist, project, "nonsense")) == 4
        assert [t["priority"] for t in _tasks(artist, project, "nonsense,priority")] == URGENT_FIRST


class TestNotes:
    def test_the_notes_list_orders_by_urgency_too(self, project, artist):
        for priority in MADE:
            ProjectNote.objects.create(
                project=project, subject=f"{priority} note", priority=priority
            )
        url = f"/api/organizations/projects/{project.pk}/notes/"

        up = _api(artist).get(f"{url}?ordering=priority")
        assert up.status_code == 200, up.content
        assert [n["priority"] for n in up.json()["results"]] == URGENT_FIRST
        down = _api(artist).get(f"{url}?ordering=-priority").json()["results"]
        assert [n["priority"] for n in down] == URGENT_FIRST[::-1]


def test_only_priority_terms_become_the_rank():
    assert by_urgency(["priority", "-priority", "due_date", "-code"]) == [
        "priority_rank",
        "-priority_rank",
        "due_date",
        "-code",
    ]
