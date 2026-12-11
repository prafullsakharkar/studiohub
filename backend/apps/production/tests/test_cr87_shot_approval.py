"""
CR-87: approving and reopening a shot is the supervisor's, and a shot is approved only once its live
tasks are; docs/production DECISIONS D-63.
"""

from __future__ import annotations

import uuid

import pytest
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import ProjectMembership, Shot
from apps.production.services.status import StatusService
from apps.production.tests.factories import ProjectFactory, ShotFactory, TaskFactory

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}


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
    return ProjectFactory.create(code="SAP")


@pytest.fixture
def supervisor(project):
    return _user(project, "vfx-supervisor")


@pytest.fixture
def shot(project):
    return ShotFactory.create(project=project, code="SAP_010", status="Pending Review")


def _task(shot, status, **extra):
    return TaskFactory.create(
        project=shot.project,
        shot=shot,
        code=f"{shot.code}_{uuid.uuid4().hex[:4].upper()}",
        status=status,
        **extra,
    )


def _approve(user, shot):
    return _api(user).post(f"/api/v1/shots/{shot.pk}/approve/", {}, format="json")


def _fresh(shot):
    return Shot._base_manager.get(pk=shot.pk)


class TestLeadsNoLongerApproveShots:
    def test_the_lead_role_does_not_hold_shot_approve(self):
        assert "shot.approve" not in ROLES["lead-artist"]
        assert "shot.update" in ROLES["lead-artist"]
        assert "shot.approve" in ROLES["vfx-supervisor"]

    def test_a_lead_cannot_approve_or_reopen_a_shot(self, project, shot):
        lead = _user(project, "lead-artist")
        assert _approve(lead, shot).status_code == 403
        approved = ShotFactory.create(project=project, code="SAP_020", status="Approved")
        reopen = _api(lead).post(
            f"/api/v1/shots/{approved.pk}/reopen/", {"reason": "Wrong"}, format="json"
        )
        assert reopen.status_code == 403
        assert (_fresh(shot).status, _fresh(approved).status) == ("Pending Review", "Approved")

    def test_a_lead_cannot_approve_a_shot_with_patch(self, project, shot):
        lead = _user(project, "lead-artist")
        answer = _api(lead).patch(
            f"/api/v1/shots/{shot.pk}/", {"status": "Approved"}, format="json"
        )
        assert answer.status_code == 403
        assert _fresh(shot).status == "Pending Review"


class TestTasksFirst:
    @pytest.mark.parametrize(
        "open_status", ["Not Started", "In Progress", "Pending Review", "Retake"]
    )
    def test_an_open_task_holds_the_shot_back(self, supervisor, shot, open_status):
        _task(shot, "Approved")
        waiting = _task(shot, open_status)

        answer = _approve(supervisor, shot)

        assert answer.status_code == 409, answer.content
        body = answer.json()
        assert body["error"]["code"] == "tasks_open"
        assert waiting.code in body["detail"]
        fresh = _fresh(shot)
        assert (fresh.status, fresh.supervisor_approved) == ("Pending Review", False)

    def test_once_every_task_is_approved_the_shot_is(self, supervisor, shot):
        _task(shot, "Approved")
        _task(shot, "Approved")
        answer = _approve(supervisor, shot)
        assert answer.status_code == 200, answer.content
        assert (_fresh(shot).status, _fresh(shot).supervisor_approved) == ("Approved", True)

    def test_archived_and_deleted_tasks_do_not_count(self, supervisor, shot):
        _task(shot, "Approved")
        _task(shot, "Archived")
        gone = _task(shot, "In Progress")
        gone.is_deleted = True
        gone.save(update_fields=["is_deleted"])
        assert _approve(supervisor, shot).status_code == 200

    def test_a_shot_without_tasks_may_be_approved(self, supervisor, shot):
        assert _approve(supervisor, shot).status_code == 200

    def test_another_shots_tasks_do_not_count(self, project, supervisor, shot):
        other = ShotFactory.create(project=project, code="SAP_030")
        _task(other, "In Progress")
        assert _approve(supervisor, shot).status_code == 200

    def test_a_patch_to_approved_is_held_back_too(self, supervisor, shot):
        _task(shot, "In Progress")
        answer = _api(supervisor).patch(
            f"/api/v1/shots/{shot.pk}/", {"status": "Approved"}, format="json"
        )
        assert answer.status_code == 409, answer.content
        assert answer.json()["error"]["code"] == "tasks_open"
        assert _fresh(shot).status == "Pending Review"

    def test_names_ten_tasks_at_most(self, supervisor, shot):
        codes = sorted(_task(shot, "In Progress").code for _ in range(12))
        detail = _approve(supervisor, shot).json()["detail"]
        assert all(code in detail for code in codes[:10])
        assert not any(code in detail for code in codes[10:])
        assert detail.endswith("and more.")

    def test_other_moves_of_the_shot_are_not_held_back(self, supervisor, shot):
        _task(shot, "In Progress")
        StatusService.transition_status(actor=supervisor, entity=shot, to_status="In Progress")
        assert _fresh(shot).status == "In Progress"

    def test_a_system_move_is_not_held_back(self, supervisor, shot):
        _task(shot, "In Progress")
        StatusService.transition_status(
            actor=supervisor, entity=shot, to_status="Approved", enforce=False
        )
        assert _fresh(shot).status == "Approved"
