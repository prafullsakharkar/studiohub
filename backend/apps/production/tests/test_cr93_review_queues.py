"""
CR-93 (D-69, C-125): the queues of My Reviews.

``GET versions/?to_review=none``: Pending Review versions on a live, not archived task with no reviewer,
read as ``to_review=mine`` is. ``GET versions/?task_department=<name>``: versions whose task's department is
``<name>``, case ignored (Submit for review leaves the version's own ``department`` empty). Every version
response carries ``task_department``, ``task_reviewer_id`` and ``task_reviewer_name``, under the same rule as
``task_code`` (C-RP-61): empty when the caller could not open the task.
"""

from __future__ import annotations

import itertools

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.identity.tests.factories import ProfileFactory, UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import ProjectMembership
from apps.production.tests.factories import (
    ProjectFactory,
    ShotFactory,
    TaskFactory,
    VersionFactory,
)

pytestmark = pytest.mark.django_db

READER = ("project.view", "version.view", "task.view")
PENDING = "Pending Review"
_index = itertools.count(1)


@pytest.fixture
def project():
    return ProjectFactory.create(code="CRNINETHREE")


@pytest.fixture
def shot(project):
    return ShotFactory.create(project=project, code="CRNINETHREE_SH010")


def _user(project, *codes, **membership):
    user = UserFactory.create()
    grant_permissions(user, *(codes or READER))
    membership.setdefault("status", "active")
    membership.setdefault("role", "Supervisor")
    ProjectMembership.objects.create(user=user, project=project, **membership)
    return user


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


def _task(project, shot, code, reviewer=None, **fields):
    return TaskFactory.create(
        project=project,
        shot=shot,
        entity_type="Shot",
        entity_id=str(shot.pk),
        entity_code=shot.code,
        code=code,
        reviewer=reviewer,
        **fields,
    )


def _version(project, shot, task=None, *, status=PENDING, **fields):
    fields.setdefault("version_index", next(_index))
    fields.setdefault("department", "")  # as Submit for review leaves it
    return VersionFactory.create(project=project, shot=shot, task=task, status=status, **fields)


def _rows(api, params):
    response = api.get("/api/v1/versions/", params)
    assert response.status_code == 200, response.content
    return response.json()["results"]


def _codes(api, params):
    return sorted(row["code"] for row in _rows(api, params))


class TestNoReviewer:
    def test_only_pending_review_on_a_live_task_with_no_reviewer(self, project, shot):
        me = _user(project)
        nobodys = _task(project, shot, "CRNINETHREE_T1")
        reviewed = _task(project, shot, "CRNINETHREE_T2", reviewer=me)
        deleted = _task(project, shot, "CRNINETHREE_T3", is_deleted=True)
        archived = _task(project, shot, "CRNINETHREE_T4", status="Archived")

        _version(project, shot, nobodys, code="WAITING")
        _version(project, shot, nobodys, code="IN_PROGRESS", status="In Progress")
        _version(project, shot, nobodys, code="APPROVED", status="Approved")
        _version(project, shot, nobodys, code="RETAKE", status="Retake")
        _version(project, shot, nobodys, code="GONE", is_deleted=True)
        _version(project, shot, reviewed, code="REVIEWED")
        _version(project, shot, None, code="NO_TASK")
        _version(project, shot, deleted, code="DELETED_TASK")
        _version(project, shot, archived, code="ARCHIVED_TASK")

        assert _codes(_api(me), {"to_review": "none"}) == ["WAITING"]
        # "mine" is unchanged
        assert _codes(_api(me), {"to_review": "mine"}) == ["REVIEWED"]

    def test_inside_the_callers_reach(self, project, shot):
        anim = _task(project, shot, "CRNINETHREE_ANIM", department="Animation")
        comp = _task(project, shot, "CRNINETHREE_COMP", department="Compositing")
        vendors = _task(
            project, shot, "CRNINETHREE_VEND", department="Compositing", vendor_id="v-1"
        )
        _version(project, shot, anim, code="ANIM")
        _version(project, shot, comp, code="COMP")
        _version(project, shot, vendors, code="VEND")
        other = ProjectFactory.create(code="CRNINETHREEB")
        other_shot = ShotFactory.create(project=other, code="CRNINETHREEB_SH010")
        _version(other, other_shot, _task(other, other_shot, "CRNINETHREEB_T1"), code="OTHER")

        whole = _user(project)
        lead = _user(project, role="Lead", department="animation")
        vendor = _user(project, role="Artist", vendor_id="v-1")
        stranger = UserFactory.create()
        grant_permissions(stranger, *READER)

        assert _codes(_api(whole), {"to_review": "none"}) == ["ANIM", "COMP", "VEND"]
        assert _codes(_api(lead), {"to_review": "none"}) == ["ANIM"]
        assert _codes(_api(vendor), {"to_review": "none"}) == ["VEND"]
        assert _codes(_api(stranger), {"to_review": "none"}) == []

    def test_with_project_checked_and_ordering(self, project, shot):
        me = _user(project)
        other = ProjectFactory.create(code="CRNINETHREEC")
        ProjectMembership.objects.create(user=me, project=other, status="active", role="Supervisor")
        other_shot = ShotFactory.create(project=other, code="CRNINETHREEC_SH010")
        task = _task(project, shot, "CRNINETHREE_T1")
        _version(project, shot, task, code="FIRST")
        _version(project, shot, task, code="SECOND", checked_by=me, checked_at=timezone.now())
        _version(other, other_shot, _task(other, other_shot, "CRNINETHREEC_T1"), code="ELSEWHERE")

        api = _api(me)
        assert _codes(api, {"to_review": "none", "project": str(project.pk)}) == ["FIRST", "SECOND"]
        assert _codes(
            api, {"to_review": "none", "project": str(project.pk), "checked": "true"}
        ) == ["SECOND"]
        assert _codes(
            api, {"to_review": "none", "project": str(project.pk), "checked": "false"}
        ) == ["FIRST"]
        ordered = [row["code"] for row in _rows(api, {"to_review": "none", "ordering": "-code"})]
        assert ordered == ["SECOND", "FIRST", "ELSEWHERE"]

    def test_another_value_is_still_a_400(self, project):
        me = _user(project)
        for value in ("nobody", "true", str(me.pk)):
            response = _api(me).get("/api/v1/versions/", {"to_review": value})
            assert response.status_code == 400
            assert response.json()["to_review"] == [
                f"Select a valid choice. {value} is not one of the available choices."
            ]


class TestTaskDepartment:
    def test_by_the_tasks_department_in_any_case(self, project, shot):
        me = _user(project)
        tex = _task(project, shot, "CRNINETHREE_TEX", department="Texturing & Look Dev")
        lgt = _task(project, shot, "CRNINETHREE_LGT", department="Lighting")
        _version(project, shot, tex, code="SUBMITTED")  # the version's own department is empty
        _version(project, shot, tex, code="OLD_STYLE", department="Texturing & Look Dev")
        _version(project, shot, lgt, code="LIGHTING", department="Texturing & Look Dev")
        _version(project, shot, None, code="NO_TASK", department="Texturing & Look Dev")

        api = _api(me)
        for name in ("Texturing & Look Dev", "texturing & look dev", "  TEXTURING & LOOK DEV "):
            assert _codes(api, {"task_department": name}) == ["OLD_STYLE", "SUBMITTED"]
        assert _codes(api, {"task_department": "Lighting"}) == ["LIGHTING"]
        assert _codes(api, {"task_department": "Light"}) == []  # the whole name, not a part
        assert len(_codes(api, {"task_department": ""})) == 4  # no filter
        # the version's own department filter is unchanged
        assert _codes(api, {"department": "Texturing & Look Dev"}) == [
            "LIGHTING",
            "NO_TASK",
            "OLD_STYLE",
        ]

    def test_with_status_and_to_review(self, project, shot):
        me = _user(project)
        tex = _task(project, shot, "CRNINETHREE_TEX", department="Texturing")
        mine = _task(project, shot, "CRNINETHREE_MINE", department="Texturing", reviewer=me)
        _version(project, shot, tex, code="WAITING")
        _version(project, shot, tex, code="DONE", status="Approved")
        _version(project, shot, mine, code="MINE")

        api = _api(me)
        assert _codes(api, {"task_department": "texturing", "status": PENDING}) == [
            "MINE",
            "WAITING",
        ]
        assert _codes(api, {"task_department": "texturing", "to_review": "none"}) == ["WAITING"]
        assert _codes(api, {"task_department": "texturing", "to_review": "mine"}) == ["MINE"]

    def test_inside_the_callers_reach(self, project, shot):
        anim = _task(project, shot, "CRNINETHREE_ANIM", department="Animation")
        comp = _task(project, shot, "CRNINETHREE_COMP", department="Compositing")
        _version(project, shot, anim, code="ANIM")
        _version(project, shot, comp, code="COMP")
        lead = _user(project, role="Lead", department="Animation")
        assert _codes(_api(lead), {"task_department": "Compositing"}) == []
        assert _codes(_api(lead), {"task_department": "Animation"}) == ["ANIM"]


class TestResponseFields:
    def test_department_and_reviewer_of_the_task(self, project, shot):
        reviewer = UserFactory.create(email="sam@cr93.test")
        ProfileFactory.create(user=reviewer, display_name="Sam Supervisor")
        plain = UserFactory.create(email="ravi@cr93.test")  # no profile: the e-mail
        me = _user(project)
        _version(
            project,
            shot,
            _task(project, shot, "CRNINETHREE_T1", reviewer=reviewer, department="Lighting"),
            code="NAMED",
        )
        _version(
            project,
            shot,
            _task(project, shot, "CRNINETHREE_T2", reviewer=plain, department="Lighting"),
            code="EMAIL",
        )
        _version(project, shot, _task(project, shot, "CRNINETHREE_T3"), code="NOBODY")
        _version(project, shot, None, code="NO_TASK", department="Lighting")

        rows = {row["code"]: row for row in _rows(_api(me), {})}
        assert (
            rows["NAMED"]["task_department"],
            rows["NAMED"]["task_reviewer_id"],
            rows["NAMED"]["task_reviewer_name"],
        ) == (
            "Lighting",
            str(reviewer.pk),
            "Sam Supervisor",
        )
        assert rows["EMAIL"]["task_reviewer_name"] == "ravi@cr93.test"
        assert rows["NOBODY"]["task_reviewer_id"] is None
        assert rows["NOBODY"]["task_reviewer_name"] == ""
        assert rows["NOBODY"]["task_department"] == ""
        assert (
            rows["NO_TASK"]["task_department"],
            rows["NO_TASK"]["task_reviewer_id"],
            rows["NO_TASK"]["task_reviewer_name"],
        ) == (
            "",
            None,
            "",
        )
        detail = _api(me).get(f"/api/v1/versions/{rows['NAMED']['id']}/")
        assert detail.status_code == 200
        assert detail.json()["task_reviewer_name"] == "Sam Supervisor"
        assert detail.json()["task_department"] == "Lighting"

    def test_empty_when_the_caller_cannot_open_the_task(self, project, shot):
        reviewer = UserFactory.create()
        _version(
            project,
            shot,
            _task(project, shot, "CRNINETHREE_T1", reviewer=reviewer, department="Lighting"),
            code="V1",
        )
        no_tasks = _user(project, "project.view", "version.view")
        row = _rows(_api(no_tasks), {})[0]
        assert row["task_code"] is None  # C-RP-61, as before
        assert (row["task_department"], row["task_reviewer_id"], row["task_reviewer_name"]) == (
            "",
            None,
            "",
        )

    def test_no_query_per_row(self, project, shot):
        me = _user(project)

        def make(count):
            for _ in range(count):
                reviewer = UserFactory.create()
                n = next(_index)
                _version(
                    project,
                    shot,
                    _task(project, shot, f"CRNINETHREE_Q{n}", reviewer=reviewer, department="FX"),
                    code=f"Q{n}",
                )

        api = _api(me)
        make(2)
        _rows(api, {})  # warms the caller's permissions
        with CaptureQueriesContext(connection) as few:
            assert len(_rows(api, {})) == 2
        make(4)
        _rows(api, {})
        with CaptureQueriesContext(connection) as many:
            assert len(_rows(api, {})) == 6
        assert len(many.captured_queries) == len(few.captured_queries)
