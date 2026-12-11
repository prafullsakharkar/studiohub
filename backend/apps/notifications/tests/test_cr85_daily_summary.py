"""
CR-85: a daily summary of your work (docs/sync; docs/review-pipeline DECISIONS D-61, CONTRACTS C-117).

``GET notifications/summary/`` answers what came back (unread task and version moves to Retake or Approved), the unread
notes, the tasks due by today still in the person's hands and the versions waiting for their review, in their reach
only. The hourly beat job e-mails it on the studio's working days from 08:00, once per person and day, to those who
turned it on, and sends nothing when it is empty.
"""

# pyright: reportAttributeAccessIssue=false

from __future__ import annotations

import datetime as dt
from unittest import mock

import pytest
from django.core import mail
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.notifications.models import Notification, NotificationPreference
from apps.notifications.services import summary as summary_module
from apps.notifications.services.summary import SummaryService
from apps.production.models import Project, ProjectMembership
from apps.production.tests.factories import ProjectFactory, TaskFactory, VersionFactory
from apps.scheduling.models import Holiday, WorkCalendar

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
#: Wednesday 9 December 2026, 09:00 UTC (no default calendar: UTC, Monday to Friday)
WEDNESDAY = dt.datetime(2026, 12, 9, 9, 0, tzinfo=dt.UTC)
TODAY = WEDNESDAY.date()
#: the sections CR-91 added, empty (a summary built by hand before them)
QUIET_TEAM = {
    "team_overdue": {"total": 0, "results": []},
    "review_waiting": {"oldest_since": None, "over_days": 0},
}


def _person(project, role="artist", **extra):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[role])
    ProjectMembership.objects.create(
        user=user, project=project, status="active", role="Artist", **extra
    )
    return user


def _row(
    user, project, kind, target, to_status=None, *, at=WEDNESDAY - dt.timedelta(hours=2), read=False
):
    target_type = (
        "task"
        if kind == "task_status"
        else "version"
        if kind in ("version_status", "review_media_ready")
        else "note"
    )
    return Notification.objects.create(
        recipient=user,
        kind=kind,
        project=project,
        target_type=target_type,
        target_id=target.pk,
        data={"from_status": "Pending Review", "to_status": to_status} if to_status else {},
        created_at=at,
        read_at=at if read else None,
    )


def _summary_on(user, **extra):
    return NotificationPreference.objects.create(user=user, daily_summary=True, **extra)


@pytest.fixture
def project():
    return ProjectFactory.create(code="CREEF")


@pytest.fixture
def artist(project):
    return _person(project)


@pytest.fixture
def supervisor(project):
    return _person(project, "vfx-supervisor")


@pytest.fixture(autouse=True)
def seeded_calendar(db):
    """
    The default calendar migration ``scheduling.0001`` seeds (STUDIO: UTC, Monday to Friday), as a new test database
    has it; a reused one may have lost it to a ``transaction=True`` test, so the migration's own function puts it back.
    """
    from importlib import import_module

    from django.apps import apps as django_apps

    import_module("apps.scheduling.migrations.0001_initial").create_default_calendar(
        django_apps, None
    )
    return WorkCalendar.objects.get(is_default=True)


@pytest.fixture
def work(project, artist, supervisor):
    """The artist's tasks and versions: one sent back, one approved, one due today, one overdue."""
    retaken = TaskFactory.create(
        project=project, code="CREEF_SH010_COMP", assignee=artist, status="Retake", due_date=TODAY
    )
    overdue = TaskFactory.create(
        project=project,
        code="CREEF_SH020_COMP",
        assignee=artist,
        status="In Progress",
        due_date=TODAY - dt.timedelta(days=3),
    )
    approved = TaskFactory.create(
        project=project, code="CREEF_SH030_COMP", assignee=artist, status="Approved", due_date=TODAY
    )
    v_retake = VersionFactory.create(
        project=project, task=retaken, code="CREEF_SH010_COMP_V001", status="Retake"
    )
    v_approved = VersionFactory.create(
        project=project, task=approved, code="CREEF_SH030_COMP_V002", status="Approved"
    )
    return {
        "retaken": retaken,
        "overdue": overdue,
        "approved": approved,
        "v_retake": v_retake,
        "v_approved": v_approved,
    }


class TestBuild:
    def test_what_came_back_the_notes_what_is_due_and_what_waits(
        self, project, artist, supervisor, work
    ):
        _row(
            artist,
            project,
            "version_status",
            work["v_retake"],
            "Retake",
            at=WEDNESDAY - dt.timedelta(hours=3),
        )
        _row(
            artist,
            project,
            "version_status",
            work["v_approved"],
            "Approved",
            at=WEDNESDAY - dt.timedelta(hours=1),
        )
        _row(artist, project, "task_status", work["overdue"], "Pending Review")  # not a move back
        _row(
            artist, project, "version_status", work["v_approved"], "Retake", read=True
        )  # already read
        _row(artist, project, "review_media_ready", work["v_approved"])  # another kind

        built = SummaryService.build(artist, today=TODAY)

        assert [
            (r["type"], r["code"], r["project_code"], r["status"]) for r in built["came_back"]
        ] == [
            ("version", "CREEF_SH030_COMP_V002", "CREEF", "Approved"),
            ("version", "CREEF_SH010_COMP_V001", "CREEF", "Retake"),
        ]
        assert built["due"] == [
            {
                "id": str(work["overdue"].pk),
                "code": "CREEF_SH020_COMP",
                "project_code": "CREEF",
                "due_date": "2026-12-06",
                "status": "In Progress",
            },
            {
                "id": str(work["retaken"].pk),
                "code": "CREEF_SH010_COMP",
                "project_code": "CREEF",
                "due_date": "2026-12-09",
                "status": "Retake",
            },
        ]
        assert (built["notes"], built["to_review"]) == (0, 0)

    def test_a_task_moved_on_its_own_page_counts_too(self, project, artist, work):
        _row(artist, project, "task_status", work["retaken"], "Retake")

        assert [r["type"] for r in SummaryService.build(artist, today=TODAY)["came_back"]] == [
            "task"
        ]

    def test_unread_notes_are_counted(self, project, artist, work):
        from apps.production.models import ProjectNote

        note = ProjectNote.objects.create(
            project=project, subject="Timing", body="Hold two frames", author=artist
        )
        for kind in ("note_created", "note_mention", "note_reply"):
            _row(artist, project, kind, note)
        _row(artist, project, "note_reply", note, read=True)

        assert SummaryService.build(artist, today=TODAY)["notes"] == 3

    def test_only_tasks_still_in_their_hands_and_due_by_today(self, project, artist, work):
        TaskFactory.create(
            project=project,
            code="CREEF_TOMORROW",
            assignee=artist,
            status="Not Started",
            due_date=TODAY + dt.timedelta(days=1),
        )
        TaskFactory.create(
            project=project,
            code="CREEF_WAITING",
            assignee=artist,
            status="Pending Review",
            due_date=TODAY,
        )
        TaskFactory.create(
            project=project,
            code="CREEF_UNDATED",
            assignee=artist,
            status="In Progress",
            due_date=None,
        )
        TaskFactory.create(
            project=project, code="CREEF_OTHERS", status="In Progress", due_date=TODAY
        )

        assert [t["code"] for t in SummaryService.build(artist, today=TODAY)["due"]] == [
            "CREEF_SH020_COMP",
            "CREEF_SH010_COMP",
        ]

    def test_versions_waiting_for_their_review(self, project, artist, supervisor, work):
        mine = TaskFactory.create(
            project=project,
            code="CREEF_SH040_ANIM",
            assignee=artist,
            reviewer=supervisor,
            status="Pending Review",
        )
        VersionFactory.create(
            project=project,
            task=mine,
            code="CREEF_SH040_ANIM_V001",
            status="Pending Review",
            version_index=2,
        )
        VersionFactory.create(
            project=project,
            task=mine,
            code="CREEF_SH040_ANIM_V000",
            status="Retake",
            version_index=1,
        )
        archived = TaskFactory.create(
            project=project, code="CREEF_SH050_ANIM", reviewer=supervisor, status="Archived"
        )
        VersionFactory.create(
            project=project, task=archived, code="CREEF_SH050_ANIM_V001", status="Pending Review"
        )

        assert SummaryService.build(supervisor, today=TODAY)["to_review"] == 1

    def test_nothing_out_of_their_reach(self, project, artist, work):
        elsewhere = ProjectFactory.create(code="ELSEWHERE")
        theirs = TaskFactory.create(
            project=elsewhere,
            code="ELSEWHERE_COMP",
            assignee=artist,
            status="In Progress",
            due_date=TODAY,
        )
        _row(artist, elsewhere, "task_status", theirs, "Retake")  # not a member there
        assert SummaryService.build(artist, today=TODAY)["came_back"] == []
        assert "ELSEWHERE_COMP" not in [
            t["code"] for t in SummaryService.build(artist, today=TODAY)["due"]
        ]

        Project.objects.filter(pk=project.pk).update(
            is_deleted=True
        )  # CR-73: a deleted project's records leave
        built = SummaryService.build(artist, today=TODAY)
        assert (built["due"], built["came_back"]) == ([], [])

    def test_since_leaves_out_what_an_earlier_summary_told(self, project, artist, work):
        _row(
            artist,
            project,
            "version_status",
            work["v_retake"],
            "Retake",
            at=WEDNESDAY - dt.timedelta(days=2),
        )
        _row(
            artist,
            project,
            "version_status",
            work["v_approved"],
            "Approved",
            at=WEDNESDAY - dt.timedelta(hours=1),
        )

        built = SummaryService.build(artist, today=TODAY, since=WEDNESDAY - dt.timedelta(days=1))
        assert [r["status"] for r in built["came_back"]] == ["Approved"]


class TestMessage:
    def test_codes_statuses_dates_and_counts_only(self, project, artist, supervisor, work):
        _row(artist, project, "version_status", work["v_retake"], "Retake")
        built = SummaryService.build(artist, today=TODAY)

        subject, text = SummaryService.message(built, today=TODAY)

        assert subject == "StudioHub: 1 back, 1 due today, 1 overdue"
        assert text.splitlines()[:9] == [
            "Your StudioHub summary for Wednesday 2026-12-09.",
            "",
            "Came back",
            "- CREEF_SH010_COMP_V001 (CREEF): Retake",
            "",
            "Due",
            "- CREEF_SH020_COMP (CREEF): overdue since 2026-12-06, In Progress",
            "- CREEF_SH010_COMP (CREEF): due today, Retake",
            "",
        ]
        assert text.rstrip().endswith("turn off the daily summary on the Notifications page.")
        for private in (supervisor.email, artist.email, project.name):
            assert private not in text

    def test_links_to_my_work_when_the_frontend_is_known(self, settings, project, artist, work):
        settings.FRONTEND_BASE_URL = "https://studio.example/"
        _subject, text = SummaryService.message(
            SummaryService.build(artist, today=TODAY), today=TODAY
        )
        assert "Open My Work: https://studio.example/my-work" in text

    def test_notes_and_reviews_in_words(self, project, artist, supervisor, work):
        subject, text = SummaryService.message(
            {"came_back": [], "notes": 1, "due": [], "to_review": 3, **QUIET_TEAM}, today=TODAY
        )
        assert subject == "StudioHub: 1 unread note, 3 to review"
        assert (
            "Unread notes on your work: 1" in text and "Versions waiting for your review: 3" in text
        )


class TestRun:
    def test_one_e_mail_to_each_person_who_turned_it_on(self, project, artist, supervisor, work):
        _summary_on(artist)
        _row(artist, project, "version_status", work["v_retake"], "Retake")

        assert SummaryService.run(WEDNESDAY) == 1
        assert [(m.to, m.subject) for m in mail.outbox] == [
            ([artist.email], "StudioHub: 1 back, 1 due today, 1 overdue")
        ]
        assert NotificationPreference.objects.get(user=artist).summary_at == WEDNESDAY

    def test_off_by_default(self, project, artist, work):
        assert SummaryService.run(WEDNESDAY) == 0
        NotificationPreference.objects.create(user=artist, muted_kinds=["task_status"])
        assert SummaryService.run(WEDNESDAY) == 0
        assert mail.outbox == []

    def test_once_a_day_across_the_hourly_runs_and_again_the_next_day(self, project, artist, work):
        _summary_on(artist)
        _row(artist, project, "version_status", work["v_retake"], "Retake")

        SummaryService.run(WEDNESDAY)
        SummaryService.run(WEDNESDAY + dt.timedelta(hours=1))
        assert len(mail.outbox) == 1
        _row(
            artist,
            project,
            "version_status",
            work["v_approved"],
            "Approved",
            at=WEDNESDAY + dt.timedelta(hours=5),
        )
        SummaryService.run(WEDNESDAY + dt.timedelta(days=1))
        assert len(mail.outbox) == 2
        assert "CREEF_SH010_COMP_V001" not in mail.outbox[1].body  # told yesterday
        assert "- CREEF_SH030_COMP_V002 (CREEF): Approved" in mail.outbox[1].body

    @pytest.mark.parametrize(
        "when",
        [
            WEDNESDAY.replace(hour=7, minute=59),
            dt.datetime(2026, 12, 12, 9, 0, tzinfo=dt.UTC),
            dt.datetime(2026, 12, 13, 9, 0, tzinfo=dt.UTC),
        ],
        ids=["before-eight", "saturday", "sunday"],
    )
    def test_not_before_eight_nor_on_a_day_off(self, project, artist, work, when):
        _summary_on(artist)
        assert SummaryService.run(when) == 0
        assert NotificationPreference.objects.get(user=artist).summary_at is None

    def test_the_studios_calendar_decides_the_day_and_the_hour(self, project, artist, work):
        _summary_on(artist)
        # one default calendar at a time: the studio's replaces the seeded one
        WorkCalendar.objects.filter(is_default=True).update(is_default=False)
        calendar = WorkCalendar.objects.create(
            code="KIRI",
            name="Kiritimati",
            time_zone="Pacific/Kiritimati",
            working_weekdays=[2, 3, 4, 5, 6],
            is_default=True,
        )
        # 19:00 UTC on Tuesday is 09:00 on Wednesday in UTC+14
        assert SummaryService.run(dt.datetime(2026, 12, 8, 19, 0, tzinfo=dt.UTC)) == 1
        # Saturday is worked there; a holiday is not
        NotificationPreference.objects.filter(user=artist).update(summary_at=None)
        Holiday.objects.create(
            calendar=calendar, name="Founders", holiday_date=dt.date(2026, 12, 12)
        )
        assert SummaryService.run(dt.datetime(2026, 12, 11, 20, 0, tzinfo=dt.UTC)) == 0
        assert (
            SummaryService.run(dt.datetime(2026, 12, 18, 20, 0, tzinfo=dt.UTC)) == 1
        )  # Saturday the 19th there

    def test_nothing_to_say_sends_nothing_and_is_not_asked_again_that_day(
        self, project, supervisor
    ):
        _summary_on(supervisor)
        with mock.patch.object(SummaryService, "build", wraps=SummaryService.build) as build:
            assert SummaryService.run(WEDNESDAY) == 0
            SummaryService.run(WEDNESDAY + dt.timedelta(hours=1))
        assert mail.outbox == []
        assert build.call_count == 1

    def test_inactive_deleted_or_address_less_people_get_nothing(self, project, work, monkeypatch):
        people = [_person(project) for _ in range(4)]
        for person in people:
            _summary_on(person)
        type(people[0]).objects.filter(pk=people[0].pk).update(is_active=False)
        type(people[1]).objects.filter(pk=people[1].pk).update(is_deleted=True)
        type(people[2]).objects.filter(pk=people[2].pk).update(email="")
        # something to say for everyone, so only who is asked decides
        full = {"came_back": [], "notes": 1, "due": [], "to_review": 0, **QUIET_TEAM}
        monkeypatch.setattr(SummaryService, "build", staticmethod(lambda user, **kwargs: full))

        assert SummaryService.run(WEDNESDAY) == 1
        assert [m.to for m in mail.outbox] == [[people[3].email]]

    def test_one_failure_does_not_stop_the_others_and_is_tried_again(
        self, project, work, monkeypatch
    ):
        first, second = _person(project), _person(project)
        for person in (first, second):
            _summary_on(person)
            TaskFactory.create(
                project=project, assignee=person, status="In Progress", due_date=TODAY
            )
        real = summary_module.send_mail

        def flaky(**kwargs):
            if kwargs["recipient_list"] == [first.email]:
                raise OSError("relay down")
            return real(**kwargs)

        monkeypatch.setattr(summary_module, "send_mail", flaky)
        assert SummaryService.run(WEDNESDAY) == 1
        assert [m.to for m in mail.outbox] == [[second.email]]
        assert NotificationPreference.objects.get(user=first).summary_at is None
        monkeypatch.setattr(summary_module, "send_mail", real)
        assert SummaryService.run(WEDNESDAY + dt.timedelta(hours=1)) == 1


class TestApi:
    def _api(self, user):
        api = APIClient()
        api.force_authenticate(user=user)
        return api

    def test_the_preference_is_off_until_turned_on_and_the_muted_kinds_stay(self, artist):
        api = self._api(artist)
        assert api.get("/api/v1/notifications/preferences/").json()["daily_summary"] is False
        api.put(
            "/api/v1/notifications/preferences/", {"muted_kinds": ["task_status"]}, format="json"
        )

        on = api.put("/api/v1/notifications/preferences/", {"daily_summary": True}, format="json")
        assert on.status_code == 200, on.content
        assert (on.json()["daily_summary"], on.json()["muted_kinds"]) == (True, ["task_status"])
        kinds = api.put("/api/v1/notifications/preferences/", {"muted_kinds": []}, format="json")
        assert (kinds.json()["daily_summary"], kinds.json()["muted_kinds"]) == (True, [])

    def test_an_empty_change_or_a_bad_value_is_refused(self, artist):
        api = self._api(artist)
        assert api.put("/api/v1/notifications/preferences/", {}, format="json").status_code == 400
        bad = api.put(
            "/api/v1/notifications/preferences/",
            {"daily_summary": True, "muted_kinds": ["note_mention"]},
            format="json",
        )
        assert bad.status_code == 400
        assert (
            api.get("/api/v1/notifications/preferences/").json()["daily_summary"] is False
        )  # nothing half-saved

    def test_the_summary_is_the_callers_own(self, project, artist, supervisor, work):
        _row(artist, project, "version_status", work["v_retake"], "Retake")

        mine = self._api(artist).get("/api/v1/notifications/summary/")
        theirs = self._api(supervisor).get("/api/v1/notifications/summary/")

        assert mine.status_code == 200, mine.content
        body = mine.json()
        assert set(body) == {
            "date",
            "came_back",
            "notes",
            "due",
            "to_review",
            "team_overdue",
            "review_waiting",
        }
        assert [r["code"] for r in body["came_back"]] == ["CREEF_SH010_COMP_V001"]
        assert set(body["came_back"][0]) == {"type", "id", "code", "project_code", "status", "at"}
        assert theirs.json()["came_back"] == [] and theirs.json()["due"] == []
        assert APIClient().get("/api/v1/notifications/summary/").status_code == 401
