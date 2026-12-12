"""
CR-95: the summary of one project, for My Work's Today card on the toolbar's project (docs/sync; docs/production
DECISIONS D-71, CONTRACTS C-127; extends CR-85 and CR-91).

``GET notifications/summary/?project=<id>`` narrows every section to that project: what came back and the unread notes
by the inbox row's project, what is due, the team's late tasks and the review queue by the task's project, each still in
the caller's reach. Without ``project`` the answer is unchanged, and the daily e-mail keeps covering every project
(Q-95-1 = A). A project the caller can't see, or one that doesn't exist, gives the empty summary (Q-95-2 = A).
"""

# pyright: reportAttributeAccessIssue=false

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from django.core import mail
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.notifications.models import Notification, NotificationPreference
from apps.notifications.services.summary import SummaryService
from apps.production.models import ProjectMembership, ProjectNote
from apps.production.tests.factories import ProjectFactory, TaskFactory, VersionFactory
from apps.scheduling.models import WorkCalendar

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
#: Wednesday 9 December 2026, 09:00 UTC (the default calendar: UTC, Monday to Friday)
WEDNESDAY = dt.datetime(2026, 12, 9, 9, 0, tzinfo=dt.UTC)
TODAY = WEDNESDAY.date()
EMPTY = {
    "came_back": [],
    "notes": 0,
    "due": [],
    "to_review": 0,
    "team_overdue": {"total": 0, "results": []},
    "review_waiting": {"oldest_since": None, "over_days": 0},
}


@pytest.fixture(autouse=True)
def seeded_calendar(db):
    """The default calendar ``scheduling.0001`` seeds, put back if a ``transaction=True`` test removed it."""
    from importlib import import_module

    from django.apps import apps as django_apps

    import_module("apps.scheduling.migrations.0001_initial").create_default_calendar(
        django_apps, None
    )
    return WorkCalendar.objects.get(is_default=True)


def _member(user, project):
    ProjectMembership.objects.create(user=user, project=project, status="active", role="Artist")


def _person(role, *projects):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[role])
    for project in projects:
        _member(user, project)
    return user


def _row(user, project, kind, target, to_status=None, target_type="version"):
    return Notification.objects.create(
        recipient=user,
        kind=kind,
        project=project,
        target_type=target_type,
        target_id=target.pk,
        data={"from_status": "Pending Review", "to_status": to_status} if to_status else {},
        created_at=WEDNESDAY - dt.timedelta(hours=2),
    )


def _work(project, mia, ben):
    """On ``project``, one of each section for Mia, a lead who is also a reviewer: ``{section: code}``."""
    code = project.code
    due = TaskFactory.create(
        project=project, code=f"{code}_DUE", assignee=mia, status="In Progress", due_date=TODAY
    )
    back = VersionFactory.create(
        project=project, task=due, code=f"{code}_DUE_V001", status="Retake"
    )
    _row(mia, project, "version_status", back, "Retake")
    note = ProjectNote.objects.create(project=project, subject="Timing", body="Hold", author=ben)
    _row(mia, project, "note_created", note, target_type="note")
    waiting = TaskFactory.create(
        project=project, code=f"{code}_BEN", assignee=ben, reviewer=mia, status="Pending Review"
    )
    VersionFactory.create(
        project=project, task=waiting, code=f"{code}_BEN_V001", status="Pending Review"
    )
    TaskFactory.create(
        project=project,
        code=f"{code}_LATE",
        assignee=ben,
        status="In Progress",
        due_date=TODAY - dt.timedelta(days=2),
    )
    return {"due": f"{code}_DUE", "back": f"{code}_DUE_V001", "late": f"{code}_LATE"}


@pytest.fixture
def shows():
    return ProjectFactory.create(code="ALPHA"), ProjectFactory.create(code="BRAVO")


@pytest.fixture
def mia(shows):
    return _person("lead-artist", *shows)


@pytest.fixture
def ben(shows):
    return _person("artist", *shows)


@pytest.fixture
def work(shows, mia, ben):
    return {project.code: _work(project, mia, ben) for project in shows}


def _sections(summary):
    return {
        "back": sorted(r["code"] for r in summary["came_back"]),
        "back_projects": sorted({r["project_code"] for r in summary["came_back"]}),
        "notes": summary["notes"],
        "due": sorted(t["code"] for t in summary["due"]),
        "to_review": summary["to_review"],
        "waiting": summary["review_waiting"]["oldest_since"] is not None,
        "late": sorted(t["code"] for t in summary["team_overdue"]["results"]),
        "late_total": summary["team_overdue"]["total"],
    }


def _api(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


class TestOneProject:
    def test_every_section_is_of_that_project_only(self, shows, mia, work):
        alpha, bravo = shows
        for project, other in ((alpha, bravo), (bravo, alpha)):
            mine = work[project.code]
            assert _sections(SummaryService.build(mia, today=TODAY, project=project.pk)) == {
                "back": [mine["back"]],
                "back_projects": [project.code],
                "notes": 1,
                "due": [mine["due"]],
                "to_review": 1,
                "waiting": True,
                "late": [mine["late"]],
                "late_total": 1,
            }, f"{project.code} shows nothing of {other.code}"

    def test_without_a_project_every_project_as_before(self, shows, mia, work):
        both = _sections(SummaryService.build(mia, today=TODAY))
        assert both == {
            "back": sorted(w["back"] for w in work.values()),
            "back_projects": ["ALPHA", "BRAVO"],
            "notes": 2,
            "due": sorted(w["due"] for w in work.values()),
            "to_review": 2,
            "waiting": True,
            "late": sorted(w["late"] for w in work.values()),
            "late_total": 2,
        }

    def test_the_route_reads_project(self, shows, mia, work):
        alpha, _bravo = shows
        answer = _api(mia).get("/api/v1/notifications/summary/", {"project": str(alpha.pk)})
        assert answer.status_code == 200, answer.content
        body = answer.json()
        assert [t["code"] for t in body["due"]] == ["ALPHA_DUE"]
        assert [r["code"] for r in body["came_back"]] == ["ALPHA_DUE_V001"]
        assert (body["notes"], body["to_review"], body["team_overdue"]["total"]) == (1, 1, 1)

    def test_an_empty_project_is_every_project(self, shows, mia, work):
        body = _api(mia).get("/api/v1/notifications/summary/?project=").json()
        assert (body["notes"], body["to_review"], len(body["due"])) == (2, 2, 2)

    def test_still_in_the_callers_reach(self, shows, mia, ben, work):
        """Ben is an artist: no team, nothing to review; his own tasks of that project only."""
        alpha, bravo = shows
        TaskFactory.create(
            project=alpha, code="ALPHA_BENS", assignee=ben, status="Retake", due_date=TODAY
        )
        summary = SummaryService.build(ben, today=TODAY, project=alpha.pk)
        assert [t["code"] for t in summary["due"]] == ["ALPHA_LATE", "ALPHA_BENS"]
        assert (summary["to_review"], summary["team_overdue"]["total"]) == (0, 0)
        assert [
            t["code"] for t in SummaryService.build(ben, today=TODAY, project=bravo.pk)["due"]
        ] == ["BRAVO_LATE"]


class TestNotTheirs:
    def test_a_project_they_cannot_see_gives_the_empty_summary(self, shows, mia, work):
        hidden = ProjectFactory.create(code="HIDDEN")
        TaskFactory.create(
            project=hidden, code="HIDDEN_DUE", assignee=mia, status="In Progress", due_date=TODAY
        )
        _row(mia, hidden, "task_status", TaskFactory.create(project=hidden), "Retake", "task")
        answer = _api(mia).get("/api/v1/notifications/summary/", {"project": str(hidden.pk)})
        assert answer.status_code == 200
        assert {k: v for k, v in answer.json().items() if k != "date"} == EMPTY

    def test_a_project_that_does_not_exist_gives_the_empty_summary(self, mia, work):
        answer = _api(mia).get("/api/v1/notifications/summary/", {"project": str(uuid.uuid4())})
        assert answer.status_code == 200
        assert {k: v for k, v in answer.json().items() if k != "date"} == EMPTY

    def test_a_value_that_is_not_an_id_is_400_on_the_field(self, mia):
        answer = _api(mia).get("/api/v1/notifications/summary/", {"project": "ALPHA"})
        assert answer.status_code == 400
        assert "project" in str(answer.json())

    def test_anonymous_is_401(self, shows):
        assert (
            APIClient()
            .get("/api/v1/notifications/summary/", {"project": str(shows[0].pk)})
            .status_code
            == 401
        )


class TestTheEmail:
    def test_the_daily_e_mail_still_covers_every_project(self, shows, mia, work):
        NotificationPreference.objects.create(user=mia, daily_summary=True)
        assert SummaryService.run(WEDNESDAY) == 1
        [message] = mail.outbox
        for code in ("ALPHA_DUE", "BRAVO_DUE", "ALPHA_DUE_V001", "BRAVO_DUE_V001"):
            assert code in message.body


class TestCost:
    def test_one_project_costs_no_more_queries_than_every_project(self, shows, mia, work):
        alpha, _bravo = shows
        with CaptureQueriesContext(connection) as every:
            SummaryService.build(mia, today=TODAY)
        with CaptureQueriesContext(connection) as one:
            SummaryService.build(mia, today=TODAY, project=alpha.pk)
        assert len(one.captured_queries) <= len(every.captured_queries)
