"""
CR-76: statuses stay in step (docs/production DECISIONS D-52, CONTRACTS C-103 to C-105).

* ``POST shots/{id}/reopen/`` sends an approved shot back to Retake, with a reason (Q-76-1 = A).
* A shot or asset follows its reopened task (Q-76-2 = A).
* The version menu's status change on a task's newest version waiting for review is the Dailies
  decision (Q-76-3 = A): the task moves with it, and approving needs ``task.approve``.
"""

from __future__ import annotations

import uuid

import pytest
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.masterdata.models import MasterTaskType
from apps.production.models import ProjectMembership, StatusHistory, Task, Version
from apps.production.tests.factories import (
    AssetFactory,
    ProjectFactory,
    ShotFactory,
    TaskFactory,
    VersionFactory,
)

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}


@pytest.fixture
def project():
    return ProjectFactory.create(code="SYNC")


def _user(project, *codes, **membership):
    user = UserFactory.create()
    grant_permissions(user, *codes)
    ProjectMembership.objects.create(
        user=user, project=project, **{"status": "active", "role": "Artist", **membership}
    )
    return user


def _role(project, code, **membership):
    return _user(project, *ROLES[code], **membership)


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


@pytest.fixture
def artist(project):
    return _role(project, "artist")


@pytest.fixture
def supervisor(project):
    return _role(project, "vfx-supervisor")


@pytest.fixture
def lead(project):
    return _role(project, "lead-artist")


@pytest.fixture
def shot(project):
    return ShotFactory.create(
        project=project, code="SYNC_SH010", status="Approved", supervisor_approved=True
    )


def _task(project, status="Pending Review", **extra) -> Task:
    code = f"{project.code}_{uuid.uuid4().hex[:6].upper()}"
    return TaskFactory.create(project=project, code=code, status=status, **extra)


def _version(task, artist, status="Pending Review", index=1) -> Version:
    return VersionFactory.create(
        project=task.project,
        task=task,
        artist=artist,
        status=status,
        version_index=index,
        code=f"{task.code}_V{index:03d}",
    )


def _status(*records):
    return tuple(
        type(r)._base_manager.values_list("status", flat=True).get(pk=r.pk) for r in records
    )


def _history(record):
    return list(
        StatusHistory.objects.filter(entity_id=record.pk)
        .order_by("changed_at", "id")
        .values_list("from_status", "to_status", "reason")
    )


def _menu(user, version, status):
    return _api(user).patch(f"/api/v1/versions/{version.pk}/", {"status": status}, format="json")


class TestReopenAShot:
    def _reopen(self, user, shot, body):
        return _api(user).post(f"/api/v1/shots/{shot.pk}/reopen/", body, format="json")

    def test_goes_to_retake_with_its_reason_and_leaves_its_tasks(self, project, shot, supervisor):
        task = _task(project, status="Approved", shot=shot)

        answer = self._reopen(supervisor, shot, {"reason": "Client wants a softer landing"})

        assert answer.status_code == 200, answer.content
        assert answer.json()["status"] == "Retake"
        shot.refresh_from_db()
        assert (shot.status, shot.supervisor_approved) == ("Retake", False)
        assert _history(shot) == [("Approved", "Retake", "Client wants a softer landing")]
        assert _status(task) == ("Approved",)

    def test_a_lead_may_as_they_may_approve_a_shot(self, project, shot, lead):
        assert self._reopen(lead, shot, {"reason": "x"}).status_code == 200

    @pytest.mark.parametrize("role", ["artist", "org-member"])
    def test_needs_shot_approve(self, project, shot, role):
        assert self._reopen(_role(project, role), shot, {"reason": "x"}).status_code == 403
        assert _status(shot) == ("Approved",)

    def test_needs_a_reason(self, project, shot, supervisor):
        for body in ({}, {"reason": ""}, {"reason": "   "}):
            assert self._reopen(supervisor, shot, body).status_code == 400
        assert _status(shot) == ("Approved",)

    @pytest.mark.parametrize("status", ["In Progress", "Retake", "Pending Review"])
    def test_only_an_approved_shot(self, project, supervisor, status):
        shot = ShotFactory.create(project=project, code="SYNC_SH020", status=status)

        answer = self._reopen(supervisor, shot, {"reason": "x"})

        assert answer.status_code == 400
        assert "Only an approved shot can be reopened." in str(answer.json())
        assert _status(shot) == (status,)

    def test_a_deleted_projects_shot_is_out_of_reach(self, project, shot, supervisor):
        project.soft_delete()

        assert self._reopen(supervisor, shot, {"reason": "x"}).status_code == 404


class TestTheShotFollowsItsTask:
    def test_a_reopened_task_reopens_its_approved_shot(self, project, shot, supervisor):
        task = _task(project, status="Approved", shot=shot)

        answer = _api(supervisor).post(
            f"/api/v1/tasks/{task.pk}/reopen/", {"reason": "Soft"}, format="json"
        )

        assert answer.status_code == 200, answer.content
        shot.refresh_from_db()
        assert (shot.status, shot.supervisor_approved) == ("Retake", False)
        assert _history(shot) == [("Approved", "Retake", f"Task {task.code} reopened")]
        assert _history(task)[-1] == ("Approved", "Retake", "Soft")

    def test_and_its_approved_asset(self, project, supervisor):
        asset = AssetFactory.create(project=project, code="SYNC_HERO", status="Approved")
        task = _task(project, status="Approved", asset=asset)

        _api(supervisor).post(f"/api/v1/tasks/{task.pk}/reopen/", {"reason": "Soft"}, format="json")

        assert _status(asset) == ("Retake",)
        assert _history(asset) == [("Approved", "Retake", f"Task {task.code} reopened")]

    def test_a_part_sent_back_by_a_decision_reopens_its_shot(
        self, project, shot, artist, supervisor
    ):
        anim = MasterTaskType.objects.create(code="ANIM", name="Animation")
        own = _task(project, shot=shot, task_type=anim, assignee=artist)
        part = _task(project, status="Approved", shot=shot, task_type=anim)
        version = _version(own, artist)

        answer = _api(supervisor).post(
            f"/api/v1/versions/{version.pk}/decision/",
            {"decision": "retake", "note": "Heavier", "parts": [str(part.pk)]},
            format="json",
        )

        assert answer.status_code == 200, answer.content
        assert _status(part, shot) == ("Retake", "Retake")

    def test_an_override_out_of_approved_reopens_its_shot(self, project, shot):
        fixer = _user(project, *ROLES["vfx-supervisor"], "production.status.override")
        task = _task(project, status="Approved", shot=shot)

        answer = _api(fixer).patch(
            f"/api/v1/tasks/{task.pk}/",
            {"status": "In Progress", "override_reason": "Approved by mistake"},
            format="json",
        )

        assert answer.status_code == 200, answer.content
        assert _status(task, shot) == ("In Progress", "Retake")

    @pytest.mark.parametrize("status", ["In Progress", "Pending Review", "On Hold"])
    def test_a_shot_that_is_not_approved_is_left_alone(self, project, supervisor, status):
        shot = ShotFactory.create(project=project, code="SYNC_SH030", status=status)
        task = _task(project, status="Approved", shot=shot)

        _api(supervisor).post(f"/api/v1/tasks/{task.pk}/reopen/", {"reason": "x"}, format="json")

        assert _status(shot) == (status,)
        assert _history(shot) == []

    def test_archiving_an_approved_task_reopens_nothing(self, project, shot, supervisor):
        task = _task(project, status="Approved", shot=shot)

        assert _api(supervisor).post(f"/api/v1/tasks/{task.pk}/archive/").status_code in (200, 204)

        assert _status(shot) == ("Approved",)

    def test_a_task_moving_between_working_states_reopens_nothing(self, project, shot, supervisor):
        task = _task(project, status="In Progress", shot=shot)

        _api(supervisor).patch(f"/api/v1/tasks/{task.pk}/", {"status": "Retake"}, format="json")

        assert _status(task, shot) == ("Retake", "Approved")


class TestTheVersionMenu:
    @pytest.mark.parametrize(
        ("status", "outcome"),
        [("Approved", "Approved"), ("Retake", "Retake"), ("In Progress", "In Progress")],
    )
    def test_moves_the_task_with_the_newest_version(
        self, project, artist, supervisor, status, outcome
    ):
        task = _task(project, assignee=artist)
        version = _version(task, artist)

        answer = _menu(supervisor, version, status)

        assert answer.status_code == 200, answer.content
        assert answer.json()["status"] == outcome
        assert _status(version, task) == (outcome, outcome)

    def test_a_lead_cannot_approve_from_the_menu_but_sends_back(self, project, artist, lead):
        task = _task(project, assignee=artist)
        version = _version(task, artist)

        refused = _menu(lead, version, "Approved")

        assert refused.status_code == 403
        assert "task.approve" in str(refused.json())
        assert _status(version, task) == ("Pending Review", "Pending Review")
        assert _menu(lead, version, "Retake").status_code == 200
        assert _status(version, task) == ("Retake", "Retake")

    def test_nobody_approves_their_own_work(self, project, supervisor):
        task = _task(project, assignee=supervisor)
        version = _version(task, supervisor)

        assert _menu(supervisor, version, "Approved").status_code == 403
        assert _status(version, task) == ("Pending Review", "Pending Review")

    def test_the_self_approval_override_does_not_open_the_decision(self, project):
        """D-52: the decision path takes no override_reason."""
        maker = _user(project, *ROLES["vfx-supervisor"], "production.sod.override")
        task = _task(project, assignee=maker)
        version = _version(task, maker)

        answer = _api(maker).patch(
            f"/api/v1/versions/{version.pk}/",
            {"status": "Approved", "override_reason": "Nobody else is in today"},
            format="json",
        )

        assert answer.status_code == 403
        assert _status(version, task) == ("Pending Review", "Pending Review")

    def test_other_fields_of_the_same_patch_are_saved(self, project, artist, supervisor):
        task = _task(project, assignee=artist)
        version = _version(task, artist)

        answer = _api(supervisor).patch(
            f"/api/v1/versions/{version.pk}/",
            {"status": "Retake", "notes": "See the feet"},
            format="json",
        )

        assert answer.status_code == 200, answer.content
        version.refresh_from_db()
        assert (version.status, version.notes) == ("Retake", "See the feet")
        assert _status(task) == ("Retake",)

    def test_an_older_version_moves_alone(self, project, artist, supervisor):
        task = _task(project, assignee=artist)
        old = _version(task, artist, index=1)
        _version(task, artist, index=2)

        assert _menu(supervisor, old, "Retake").status_code == 200
        assert _status(old, task) == ("Retake", "Pending Review")

    def test_a_version_not_waiting_for_review_moves_alone(self, project, artist, supervisor):
        task = _task(project, status="In Progress", assignee=artist)
        version = _version(task, artist, status="In Progress")

        assert _menu(supervisor, version, "Retake").status_code == 200
        assert _status(version, task) == ("Retake", "In Progress")

    def test_a_version_without_a_task_moves_alone(self, project, artist, lead):
        version = VersionFactory.create(
            project=project, artist=artist, status="Pending Review", code="SYNC_V001"
        )

        assert _menu(lead, version, "Approved").status_code == 200
        assert _status(version) == ("Approved",)

    def test_a_version_without_a_task_keeps_the_override(self, project):
        """Outside the decision, the self-approval override works as before (D-52)."""
        maker = _user(project, *ROLES["vfx-supervisor"], "production.sod.override")
        version = VersionFactory.create(
            project=project, artist=maker, status="Pending Review", code="SYNC_V002"
        )

        answer = _api(maker).patch(
            f"/api/v1/versions/{version.pk}/",
            {"status": "Approved", "override_reason": "Nobody else is in today"},
            format="json",
        )

        assert answer.status_code == 200, answer.content
        assert _status(version) == ("Approved",)

    @pytest.mark.parametrize("status", ["Not Started"])
    def test_other_statuses_move_the_version_alone(self, project, artist, supervisor, status):
        task = _task(project, assignee=artist)
        version = _version(task, artist)

        assert _menu(supervisor, version, status).status_code == 200
        assert _status(version, task) == (status, "Pending Review")

    def test_reopening_an_approved_task_from_a_retake_reopens_its_shot_too(
        self, project, shot, artist, supervisor
    ):
        """The menu's Retake on an approved task's newest version leaves the task alone, as Dailies does."""
        task = _task(project, status="Approved", shot=shot, assignee=artist)
        version = _version(task, artist)

        assert _menu(supervisor, version, "Retake").status_code == 200
        assert _status(version, task, shot) == ("Retake", "Approved", "Approved")
