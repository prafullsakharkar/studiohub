# pyright: reportAttributeAccessIssue=false
"""
CR-88: a lead approves the team's time in one action (``POST timelogs/bulk-approve/``); docs/production DECISIONS
D-64, CONTRACTS C-120.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.notifications.constants import MUTABLE_KINDS, Kind
from apps.notifications.models import Notification
from apps.production.models import ProjectMembership, StatusHistory, Timelog
from apps.production.services.timelog import TimelogService
from apps.production.tests.factories import ProjectFactory, TaskFactory, TimelogFactory

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
URL = "/api/v1/timelogs/bulk-approve/"


def _user(project, role):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[role])
    ProjectMembership.objects.create(user=user, project=project, status="active", role="Artist")
    return user


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


@pytest.fixture
def project():
    return ProjectFactory.create(code="TIM")


@pytest.fixture
def lead(project):
    return _user(project, "lead-artist")


@pytest.fixture
def ana(project):
    return _user(project, "artist")


@pytest.fixture
def ben(project):
    return _user(project, "artist")


def _log(person, project, hours="8", day=14, status="Submitted", task=None):
    task = task or TaskFactory.create(
        project=project, code=f"TIM_{uuid.uuid4().hex[:6].upper()}", assignee=person
    )
    return TimelogFactory.create(
        task=task,
        project=project,
        person=person,
        duration_hours=Decimal(hours),
        date=date(2026, 12, day),
        status=status,
    )


def _approve(user, *logs, ids=None):
    body = {"ids": ids if ids is not None else [str(log.pk) for log in logs]}
    return _api(user).post(URL, body, format="json")


def _status(log):
    return Timelog.all_objects.get(pk=log.pk).status


class TestBulkApprove:
    def test_approves_every_submitted_log_and_records_each(self, project, lead, ana, ben):
        logs = [_log(ana, project, day=d) for d in (14, 15)] + [_log(ben, project)]

        answer = _approve(lead, *logs)

        assert answer.status_code == 200, answer.content
        assert answer.json() == {"approved": [str(log.pk) for log in logs], "skipped": []}
        for log in logs:
            fresh = Timelog.objects.get(pk=log.pk)
            assert (fresh.status, fresh.approved_by_id) == ("Approved", lead.pk)
            assert fresh.approved_at is not None
        moves = StatusHistory.objects.filter(
            entity_id__in=[log.pk for log in logs], to_status="Approved"
        )
        assert moves.count() == 3

    def test_skips_what_cannot_be_approved_and_goes_on(self, project, lead, ana):
        own = _log(lead, project)
        done = _log(ana, project, status="Approved")
        rejected = _log(ana, project, status="Rejected")
        fine = _log(ana, project)
        missing = uuid.uuid4()

        answer = _approve(
            lead, ids=[str(own.pk), str(done.pk), str(missing), str(rejected.pk), str(fine.pk)]
        )

        assert answer.status_code == 200, answer.content
        assert answer.json() == {
            "approved": [str(fine.pk)],
            "skipped": [
                {"id": str(own.pk), "reason": "own_time"},
                {"id": str(done.pk), "reason": "not_submitted"},
                {"id": str(missing), "reason": "not_found"},
                {"id": str(rejected.pk), "reason": "not_submitted"},
            ],
        }
        assert _status(own) == "Submitted"
        assert _status(fine) == "Approved"

    def test_a_log_out_of_reach_is_not_found(self, project, lead):
        elsewhere = ProjectFactory.create(code="OTH")
        stranger = _user(elsewhere, "artist")
        theirs = _log(stranger, elsewhere)
        deleted = _log(stranger, project)
        deleted.is_deleted = True
        deleted.save(update_fields=["is_deleted"])

        answer = _approve(lead, theirs, deleted)

        assert [s["reason"] for s in answer.json()["skipped"]] == ["not_found", "not_found"]
        assert _status(theirs) == "Submitted"

    def test_without_timelog_approve_it_is_refused(self, project, ana, ben):
        log = _log(ben, project)

        assert _approve(ana, log).status_code == 403
        assert _status(log) == "Submitted"

    @pytest.mark.parametrize(
        "ids", [[], "not-a-list", ["nope"]], ids=["empty", "not-a-list", "not-a-uuid"]
    )
    def test_a_bad_body_is_400(self, lead, ids):
        assert _approve(lead, ids=ids).status_code == 400

    def test_duplicate_ids_and_more_than_500_are_400(self, project, lead, ana):
        log = _log(ana, project)
        assert _approve(lead, ids=[str(log.pk), str(log.pk)]).status_code == 400
        assert _approve(lead, ids=[str(uuid.uuid4()) for _ in range(501)]).status_code == 400
        assert _status(log) == "Submitted"

    def test_a_log_approved_meanwhile_counts_once(self, project, lead, ana):
        log = _log(ana, project)
        TimelogService.approve(actor=lead, timelog=Timelog.objects.get(pk=log.pk))

        answer = _approve(lead, log)

        assert answer.json()["skipped"] == [{"id": str(log.pk), "reason": "not_submitted"}]
        assert StatusHistory.objects.filter(entity_id=log.pk, to_status="Approved").count() == 1


class TestNotice:
    def test_one_notice_per_person_with_the_count_and_hours(
        self, project, lead, ana, ben, django_capture_on_commit_callbacks
    ):
        older = _log(ana, project, hours="8", day=14)
        newer = _log(ana, project, hours="4.5", day=16)
        bens = _log(ben, project, hours="6")

        with django_capture_on_commit_callbacks(execute=True):
            assert _approve(lead, older, newer, bens).status_code == 200

        rows = {row.recipient_id: row for row in Notification.objects.all()}
        assert set(rows) == {ana.pk, ben.pk}
        assert rows[ana.pk].kind == Kind.TIME_APPROVED
        assert rows[ana.pk].data == {"count": 2, "hours": "12.50"}
        assert str(rows[ana.pk].target_id) == str(newer.task_id)
        assert rows[ben.pk].data == {"count": 1, "hours": "6.00"}
        assert str(rows[ana.pk].actor_id) == str(lead.pk)
        # the inbox route gives the same (C-120)
        [listed] = _api(ana).get("/api/v1/notifications/").json()["results"]
        assert listed["data"] == {"count": 2, "hours": "12.50"}

    def test_nothing_approved_tells_nobody(self, project, lead, django_capture_on_commit_callbacks):
        own = _log(lead, project)
        with django_capture_on_commit_callbacks(execute=True):
            _approve(lead, own)
        assert not Notification.objects.exists()

    def test_it_can_be_muted(self, project, lead, ana, django_capture_on_commit_callbacks):
        assert Kind.TIME_APPROVED in MUTABLE_KINDS
        assert (
            _api(ana)
            .put(
                "/api/v1/notifications/preferences/",
                {"muted_kinds": [Kind.TIME_APPROVED]},
                format="json",
            )
            .status_code
            == 200
        )
        with django_capture_on_commit_callbacks(execute=True):
            _approve(lead, _log(ana, project))
        assert not Notification.objects.filter(recipient=ana).exists()
