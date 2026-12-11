"""
CR-86: a lead passes checked work on for approval, recorded on the version (``POST versions/{id}/check/``);
docs/production DECISIONS D-62, CONTRACTS C-118.
"""

from __future__ import annotations

import uuid

import pytest
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.notifications.constants import MUTABLE_KINDS, Kind
from apps.notifications.models import Notification
from apps.production.models import ProjectMembership, ProjectNote, ReviewItem, Task, Version
from apps.production.tests.factories import (
    ProjectFactory,
    ReviewFactory,
    TaskFactory,
    VersionFactory,
)

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}


def _user(project, role, **membership):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[role])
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
    return ProjectFactory.create(code="CHK")


@pytest.fixture
def supervisor(project):
    user = _user(project, "vfx-supervisor")
    project.supervisor = user
    project.save(update_fields=["supervisor"])
    return user


@pytest.fixture
def lead(project):
    return _user(project, "lead-artist")


@pytest.fixture
def artist(project):
    return _user(project, "artist")


def _task(project, assignee, reviewer, **extra) -> Task:
    code = f"{project.code}_{uuid.uuid4().hex[:6].upper()}"
    return TaskFactory.create(
        project=project,
        code=code,
        status="Pending Review",
        assignee=assignee,
        reviewer=reviewer,
        **extra,
    )


def _version(task, artist, status="Pending Review", index=1) -> Version:
    return VersionFactory.create(
        project=task.project,
        task=task,
        artist=artist,
        status=status,
        version_index=index,
        code=f"{task.code}_V{index:03d}",
    )


def _check(user, version, **body):
    return _api(user).post(f"/api/v1/versions/{version.pk}/check/", body, format="json")


def _fresh(record):
    return type(record)._base_manager.get(pk=record.pk)


class TestCheck:
    def test_records_the_check_and_hands_the_task_to_the_supervisor(
        self, project, supervisor, lead, artist
    ):
        task = _task(project, artist, lead)
        version = _version(task, artist)

        answer = _check(lead, version)

        assert answer.status_code == 200, answer.content
        body = answer.json()
        assert body["checked_by_id"] == str(lead.pk)
        assert body["checked_by_name"]
        assert body["checked_at"]
        assert body["status"] == "Pending Review"
        assert _fresh(task).reviewer_id == supervisor.pk
        assert _fresh(task).status == "Pending Review"
        assert _fresh(version).checked_by_id == lead.pk

    def test_a_named_approver_receives_it_instead(self, project, supervisor, lead, artist):
        other = _user(project, "vfx-supervisor")
        task = _task(project, artist, lead)
        version = _version(task, artist)

        answer = _check(lead, version, reviewer_id=str(other.pk))

        assert answer.status_code == 200, answer.content
        assert _fresh(task).reviewer_id == other.pk

    def test_the_supervisors_queue_lists_it_and_the_checked_filter_finds_it(
        self, project, supervisor, lead, artist
    ):
        checked = _version(_task(project, artist, lead), artist)
        unchecked = _version(_task(project, artist, supervisor), artist)
        assert _check(lead, checked).status_code == 200

        queue = _api(supervisor).get("/api/v1/versions/?to_review=mine").json()["results"]
        assert {row["id"] for row in queue} == {str(checked.pk), str(unchecked.pk)}
        only = (
            _api(supervisor).get("/api/v1/versions/?to_review=mine&checked=true").json()["results"]
        )
        assert [row["id"] for row in only] == [str(checked.pk)]
        rest = (
            _api(supervisor).get("/api/v1/versions/?to_review=mine&checked=false").json()["results"]
        )
        assert [row["id"] for row in rest] == [str(unchecked.pk)]

    def test_the_note_is_an_open_note_on_the_task_with_its_frame(
        self, project, supervisor, lead, artist
    ):
        task = _task(project, artist, lead)
        version = _version(task, artist)

        assert (
            _check(lead, version, note="Good to go, check the hands", frame_number=1012).status_code
            == 200
        )

        note = ProjectNote.objects.get(task=task)
        assert note.body == "Good to go, check the hands"
        assert note.frame_number == 1012
        assert note.subject == f"Checked: {version.code}"
        assert note.status == "Open"

    def test_no_note_writes_no_note(self, project, supervisor, lead, artist):
        task = _task(project, artist, lead)
        assert _check(lead, _version(task, artist), note="   ").status_code == 200
        assert not ProjectNote.objects.filter(task=task).exists()

    def test_tells_the_new_reviewer_by_name_and_it_cannot_be_muted(
        self, project, supervisor, lead, artist, django_capture_on_commit_callbacks
    ):
        version = _version(_task(project, artist, lead), artist)

        with django_capture_on_commit_callbacks(execute=True):
            assert _check(lead, version).status_code == 200

        told = list(Notification.objects.values_list("recipient_id", "kind", "target_id"))
        assert told == [(supervisor.pk, Kind.VERSION_CHECKED, version.pk)]
        assert Kind.VERSION_CHECKED not in MUTABLE_KINDS

    def test_a_decision_afterwards_keeps_the_check(self, project, supervisor, lead, artist):
        task = _task(project, artist, lead)
        version = _version(task, artist)
        assert _check(lead, version).status_code == 200

        decided = _api(supervisor).post(
            f"/api/v1/versions/{version.pk}/decision/", {"decision": "approve"}, format="json"
        )

        assert decided.status_code == 200, decided.content
        assert decided.json()["version"]["checked_by_id"] == str(lead.pk)
        assert _fresh(version).status == "Approved"

    def test_a_new_version_starts_unchecked(self, project, supervisor, lead, artist):
        task = _task(project, artist, lead)
        assert _check(lead, _version(task, artist)).status_code == 200
        newer = _version(task, artist, index=2)
        body = _api(lead).get(f"/api/v1/versions/{newer.pk}/").json()
        assert (body["checked_by_id"], body["checked_by_name"], body["checked_at"]) == (
            None,
            "",
            None,
        )


class TestRefusals:
    @pytest.mark.parametrize("status", ["In Progress", "Approved", "Retake"])
    def test_only_a_version_waiting_for_review(self, project, supervisor, lead, artist, status):
        version = _version(_task(project, artist, lead), artist, status=status)
        answer = _check(lead, version)
        assert answer.status_code == 409
        assert answer.json()["error"]["code"] == "status_conflict"

    def test_once(self, project, supervisor, lead, artist):
        version = _version(_task(project, artist, lead), artist)
        assert _check(lead, version).status_code == 200
        again = _check(_user(project, "lead-artist"), version)
        assert again.status_code == 409
        assert again.json()["error"]["code"] == "already_checked"
        assert _fresh(version).checked_by_id == lead.pk

    def test_only_the_newest_version_of_the_task(self, project, supervisor, lead, artist):
        task = _task(project, artist, lead)
        older = _version(task, artist)
        _version(task, artist, index=2)
        answer = _check(lead, older)
        assert answer.status_code == 400
        assert "version" in answer.json().get("errors", answer.json())

    def test_not_your_own_work(self, project, supervisor, lead, artist):
        assigned = _version(_task(project, lead, supervisor), artist)
        made = _version(_task(project, artist, supervisor), lead)
        for version in (assigned, made):
            answer = _check(lead, version)
            assert answer.status_code == 403
            assert answer.json()["error"]["code"] == "own_work"
            assert _fresh(version).checked_at is None

    def test_a_task_out_of_reach(self, project, supervisor, artist):
        outsider = _user(project, "lead-artist", department="Compositing")
        version = _version(_task(project, artist, supervisor, department="Animation"), artist)
        answer = _check(outsider, version)
        assert answer.status_code in (403, 404)
        assert _fresh(version).checked_at is None

    def test_a_version_in_reach_on_a_task_out_of_reach(self, project, supervisor, artist):
        """A department lead opens every version of a review that holds one of theirs, another department's too."""
        comp_lead = _user(project, "lead-artist", department="Compositing")
        theirs = _version(_task(project, artist, supervisor, department="Compositing"), artist)
        version = _version(_task(project, artist, supervisor, department="Animation"), artist)
        review = ReviewFactory.create(project=project)
        for shown in (theirs, version):
            ReviewItem.objects.create(review=review, version=shown)
        assert _api(comp_lead).get(f"/api/v1/versions/{version.pk}/").status_code == 200

        answer = _check(comp_lead, version)

        assert answer.status_code == 403
        assert "cannot open this version's task" in answer.json()["detail"]
        assert _fresh(version).checked_at is None

    def test_without_version_update(self, project, supervisor, artist):
        other = _user(project, "artist")
        answer = _check(other, _version(_task(project, artist, supervisor), artist))
        assert answer.status_code == 403

    def test_no_supervisor(self, project, lead, artist):
        task = _task(project, artist, lead)
        version = _version(task, artist)
        answer = _check(lead, version)
        assert answer.status_code == 400
        assert answer.json()["error"]["code"] == "no_approver"
        assert _fresh(version).checked_at is None
        assert _fresh(task).reviewer_id == lead.pk

    def test_a_receiver_who_cannot_approve(self, project, supervisor, lead, artist):
        other_lead = _user(project, "lead-artist")
        task = _task(project, artist, lead)
        version = _version(task, artist)
        answer = _check(lead, version, reviewer_id=str(other_lead.pk))
        assert answer.status_code == 400
        assert answer.json()["error"]["code"] == "no_approver"
        assert _fresh(task).reviewer_id == lead.pk

    def test_a_receiver_who_does_not_see_the_task(self, project, supervisor, lead, artist):
        elsewhere = _user(project, "vfx-supervisor", department="Compositing")
        task = _task(project, artist, lead, department="Animation")
        answer = _check(lead, _version(task, artist), reviewer_id=str(elsewhere.pk))
        assert answer.status_code == 400
        assert answer.json()["error"]["code"] == "no_approver"

    def test_the_assignee_never_receives_their_own_task(self, project, lead, artist):
        boss = _user(project, "vfx-supervisor")
        task = _task(project, boss, lead)
        answer = _check(lead, _version(task, artist), reviewer_id=str(boss.pk))
        assert answer.status_code == 400
        assert answer.json()["error"]["code"] == "no_approver"

    def test_an_unknown_receiver(self, project, supervisor, lead, artist):
        answer = _check(
            lead, _version(_task(project, artist, lead), artist), reviewer_id=str(uuid.uuid4())
        )
        assert answer.status_code == 400
        assert answer.json()["error"]["code"] == "no_approver"

    def test_a_note_needs_note_create(self, project, supervisor, artist):
        reviewer = UserFactory.create()
        grant_permissions(reviewer, "version.view", "version.update", "task.view")
        ProjectMembership.objects.create(
            user=reviewer, project=project, status="active", role="Lead"
        )
        version = _version(_task(project, artist, reviewer), artist)
        assert _check(reviewer, version, note="Looks right").status_code == 403
        assert _fresh(version).checked_at is None
