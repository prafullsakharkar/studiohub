"""
CR-91: the daily summary for leads and reviewers: the team's late tasks and how long the review queue has waited;
docs/production DECISIONS D-67, CONTRACTS C-123 (extends CR-85, D-61).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.models import Profile
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.notifications.models import NotificationPreference
from apps.notifications.services.summary import SummaryService
from apps.production.models import Project, ProjectMembership, StatusHistory, Task, Version
from apps.production.tests.factories import ProjectFactory, TaskFactory, VersionFactory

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


@pytest.fixture
def project():
    return ProjectFactory.create(code="LDS")


@pytest.fixture
def lead(project):
    return _user(project, "lead-artist", "Lee", department="Animation")


@pytest.fixture
def ben(project):
    return _user(project, "artist", "Ben")


def _late(project, assignee, days=3, department="Animation", status="In Progress", **extra) -> Task:
    return TaskFactory.create(
        project=project,
        code=f"LDS_{uuid.uuid4().hex[:6].upper()}",
        status=status,
        assignee=assignee,
        department=department,
        due_date=timezone.localdate() - timedelta(days=days),
        **extra,
    )


def _summary(user):
    return SummaryService.build(user, today=timezone.localdate())


def _codes(summary):
    return [t["code"] for t in summary["team_overdue"]["results"]]


class TestTeamOverdue:
    def test_the_late_tasks_of_the_leads_department_overdue_first(self, project, lead, ben):
        later = _late(project, ben, days=5)
        late = _late(project, ben, days=1)
        _late(project, ben, department="Compositing")  # another department
        _late(project, ben, status="Pending Review")  # with the reviewer
        _late(project, ben, days=0)  # due today is not late
        _late(project, None)  # nobody's
        _late(project, lead)  # the lead's own: in their own "due"

        summary = _summary(lead)

        assert _codes(summary) == [later.code, late.code]
        first = summary["team_overdue"]["results"][0]
        assert (first["assignee_name"], first["project_code"], first["status"]) == (
            "Ben",
            "LDS",
            "In Progress",
        )
        assert summary["team_overdue"]["total"] == 2
        assert [t["code"] for t in summary["due"]] != [] and all(
            t["code"] not in _codes(summary) for t in summary["due"]
        )

    def test_a_whole_project_lead_sees_the_whole_project(self, project, ben):
        lead = _user(project, "lead-artist")
        comp = _late(project, ben, department="Compositing")
        anim = _late(project, ben, days=4)
        assert _codes(_summary(lead)) == [anim.code, comp.code]

    def test_an_artist_leads_nobody(self, project, ben):
        artist = _user(project, "artist")
        _late(project, ben)
        assert _summary(artist)["team_overdue"] == {"total": 0, "results": []}

    def test_another_project_and_a_deleted_one_do_not_count(self, project, lead, ben):
        elsewhere = ProjectFactory.create(code="OTH")
        _late(elsewhere, _user(elsewhere, "artist"))
        gone = ProjectFactory.create(code="GON")
        ProjectMembership.objects.create(user=lead, project=gone, status="active", role="Lead")
        _late(gone, _user(gone, "artist"), department="")
        Project.all_objects.filter(pk=gone.pk).update(is_deleted=True)

        assert _codes(_summary(lead)) == []

    def test_ten_at_most_with_the_total(self, project, lead, ben):
        for _ in range(12):
            _late(project, ben)
        team = _summary(lead)["team_overdue"]
        assert (len(team["results"]), team["total"]) == (10, 12)


class TestReviewWaiting:
    def _waiting(self, project, reviewer, artist, days_ago):
        task = TaskFactory.create(
            project=project,
            code=f"LDS_{uuid.uuid4().hex[:6].upper()}",
            status="Pending Review",
            assignee=artist,
            reviewer=reviewer,
        )
        version = VersionFactory.create(
            project=project,
            task=task,
            artist=artist,
            status="Pending Review",
            version_index=1,
            code=f"{task.code}_V001",
        )
        Version.objects.filter(pk=version.pk).update(
            created_at=timezone.now() - timedelta(days=days_ago)
        )
        return version

    def test_the_oldest_and_how_many_waited_more_than_two_days(self, project, ben):
        supervisor = _user(project, "vfx-supervisor")
        self._waiting(project, supervisor, ben, 5)
        self._waiting(project, supervisor, ben, 3)
        self._waiting(project, supervisor, ben, 1)

        summary = _summary(supervisor)

        assert summary["to_review"] == 3
        assert summary["review_waiting"]["over_days"] == 2
        assert (timezone.now() - summary["review_waiting"]["oldest_since"]).days == 5

    def test_back_in_review_counts_from_its_return(self, project, ben):
        supervisor = _user(project, "vfx-supervisor")
        version = self._waiting(project, supervisor, ben, 9)
        StatusHistory.objects.create(
            project=project,
            entity_type="Version",
            entity_id=version.pk,
            entity_code=version.code,
            from_status="Retake",
            to_status="Pending Review",
            changed_at=timezone.now() - timedelta(hours=5),
        )
        assert _summary(supervisor)["review_waiting"]["over_days"] == 0

    def test_an_empty_queue(self, project, lead):
        assert _summary(lead)["review_waiting"] == {"oldest_since": None, "over_days": 0}


class TestMessage:
    def test_a_team_section_alone_is_still_sent_without_names(self, project, lead, ben):
        late = _late(project, ben)
        summary = _summary(lead)
        assert not SummaryService.is_empty(summary)

        subject, text = SummaryService.message(summary, today=timezone.localdate())

        assert subject == "StudioHub: 1 late in your team"
        assert f"- {late.code} (LDS): overdue since {late.due_date}, In Progress" in text
        assert "Ben" not in text and ben.email not in text

    def test_the_queue_line_says_its_age(self, project, ben):
        supervisor = _user(project, "vfx-supervisor")
        TestReviewWaiting()._waiting(project, supervisor, ben, 4)
        _, text = SummaryService.message(_summary(supervisor), today=timezone.localdate())
        oldest = (timezone.localtime() - timedelta(days=4)).date().isoformat()
        assert (
            f"Versions waiting for your review: 1, the oldest since {oldest} (1 waiting more than 2 days)"
            in text
        )

    def test_more_than_ten_says_how_many_more(self, project, lead, ben):
        for _ in range(12):
            _late(project, ben)
        _, text = SummaryService.message(_summary(lead), today=timezone.localdate())
        assert "- and 2 more" in text

    def test_the_hourly_run_mails_a_lead_with_only_team_news(self, project, lead, ben):
        NotificationPreference.objects.update_or_create(user=lead, defaults={"daily_summary": True})
        _late(project, ben)
        today = timezone.localdate()
        next_monday = today + timedelta(days=7 - today.weekday())
        monday = datetime(next_monday.year, next_monday.month, next_monday.day, 9, tzinfo=UTC)
        sent = SummaryService.run(monday)
        assert sent == 1 and mail.outbox[0].subject == "StudioHub: 1 late in your team"


class TestApi:
    def test_the_answer_carries_both_sections(self, project, lead, ben):
        _late(project, ben)
        api = APIClient()
        api.force_authenticate(user=lead)
        body = api.get("/api/v1/notifications/summary/").json()
        assert body["team_overdue"]["total"] == 1
        assert set(body["team_overdue"]["results"][0]) == {
            "id",
            "code",
            "project_code",
            "assignee_id",
            "assignee_name",
            "due_date",
            "status",
        }
        assert body["review_waiting"] == {"oldest_since": None, "over_days": 0}
