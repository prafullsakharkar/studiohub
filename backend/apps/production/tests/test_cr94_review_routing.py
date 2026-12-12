"""
CR-94: review routing by department and by asset or shot (docs/production DECISIONS D-70, CONTRACTS C-126).

A task without a reviewer gets the rule for its type, then the rule for its department (any case),
then the rule for every other task, then for an asset's task the CG supervisor, then the supervisor.
Pass to supervisor hands an asset's task to the CG supervisor when there is one. A submit that finds
no reviewer tells the project's coordinator, CG supervisor and supervisor (``review_unrouted``).
"""

from __future__ import annotations

import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.masterdata.models import MasterTaskType
from apps.notifications.constants import MUTABLE_KINDS, Kind
from apps.notifications.models import Notification
from apps.production.models import ProjectDefaultReviewer, ProjectMembership, Task
from apps.production.services import review_media as media_module
from apps.production.services.version_check import NO_CG_SUPERVISOR, NO_SUPERVISOR
from apps.production.tests.factories import (
    AssetFactory,
    ProjectFactory,
    SequenceFactory,
    ShotFactory,
    TaskFactory,
    VersionFactory,
)

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
TASKS = "/api/v1/tasks/"
MOV = b"\x00\x00\x00\x14ftypqt  \x00\x00\x00\x00qt  " + b"\x00" * 64


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


def _member(project, role="artist", **membership):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[role])
    ProjectMembership.objects.create(
        user=user, project=project, **{"status": "active", "role": "Artist", **membership}
    )
    return user


def _set(project, **people):
    for field, user in people.items():
        setattr(project, field, user)
    project.save(update_fields=list(people))


def _url(project, tail=""):
    return f"/api/v1/projects/{project.pk}/default-reviewers/{tail}"


@pytest.fixture
def project():
    return ProjectFactory.create(code="RTE", supervisor=None, coordinator=None)


@pytest.fixture
def tex():
    return MasterTaskType.objects.create(
        code="CR94TEX", name="Texture", department_name="Texturing"
    )


@pytest.fixture
def lookdev():
    return MasterTaskType.objects.create(
        code="CR94LDV", name="Look Dev", department_name="Texturing"
    )


@pytest.fixture
def model():
    return MasterTaskType.objects.create(code="CR94MOD", name="Model", department_name="Modeling")


@pytest.fixture
def admin(project):
    return _member(project, "production-admin")


@pytest.fixture
def vfx(project):
    user = _member(project, "vfx-supervisor")
    _set(project, supervisor=user)
    return user


@pytest.fixture
def cg(project):
    user = _member(project, "vfx-supervisor")
    _set(project, cg_supervisor=user)
    return user


@pytest.fixture
def tex_lead(project):
    return _member(project, "lead-artist", department="Texturing")


def _create(admin, project, kind, task_type=None, **body):
    """A task made through the API, on a new asset, shot or sequence (``kind``)."""
    record = {
        "Asset": AssetFactory,
        "Shot": ShotFactory,
        "Sequence": SequenceFactory,
    }[kind].create(project=project)
    if task_type is not None:
        body["task_type_id"] = str(task_type.pk)
    response = _api(admin).post(
        TASKS,
        {
            "project_id": str(project.pk),
            "title": "Work",
            "code": f"{project.code}_T{uuid.uuid4().hex[:6]}",
            "entity_type": kind,
            "entity_id": str(record.pk),
            **body,
        },
        format="json",
    )
    assert response.status_code == 201, response.content
    task = Task.objects.get(pk=response.json()["id"])
    assert getattr(task, f"{kind.lower()}_id") == record.pk
    return task


def _rule(project, reviewer, task_type=None, department=""):
    return ProjectDefaultReviewer.objects.create(
        project=project, task_type=task_type, department=department, reviewer=reviewer
    )


class TestTheOrder:
    def test_type_then_department_then_every_other_then_cg_then_supervisor(
        self, project, admin, tex, model, vfx, cg, tex_lead
    ):
        type_lead = _member(project, "lead-artist", department="Texturing")
        typed = _rule(project, type_lead, task_type=tex)
        _rule(project, tex_lead, department="texturing")  # matched in any case

        assert _create(admin, project, "Asset", tex).reviewer == type_lead
        typed.delete()
        assert _create(admin, project, "Asset", tex).reviewer == tex_lead
        assert _create(admin, project, "Asset", model).reviewer == cg
        assert _create(admin, project, "Shot", model).reviewer == vfx
        assert _create(admin, project, "Sequence", model).reviewer == vfx

        other_lead = _member(project, "lead-artist")
        other = _rule(project, other_lead)
        assert _create(admin, project, "Asset", model).reviewer == other_lead
        assert _create(admin, project, "Asset", tex).reviewer == tex_lead

        other.delete()
        _set(project, cg_supervisor=None)
        assert _create(admin, project, "Asset", model).reviewer == vfx

    def test_one_department_rule_covers_each_of_its_types(
        self, project, admin, tex, lookdev, tex_lead
    ):
        _rule(project, tex_lead, department="Texturing")
        assert _create(admin, project, "Asset", tex).reviewer == tex_lead
        assert _create(admin, project, "Asset", lookdev).reviewer == tex_lead

    def test_a_task_without_a_type_is_matched_by_its_own_department(self, project, admin, tex_lead):
        _rule(project, tex_lead, department="Texturing")
        task = _create(admin, project, "Asset", department="TEXTURING")
        assert task.reviewer == tex_lead

    def test_the_assignee_is_skipped_at_each_step(
        self, project, admin, tex, model, vfx, cg, tex_lead
    ):
        _rule(project, tex_lead, department="Texturing")
        assert _create(admin, project, "Asset", tex, assignee=str(tex_lead.pk)).reviewer == cg
        assert _create(admin, project, "Asset", tex, assignee=str(cg.pk)).reviewer == tex_lead
        _rule(project, cg)  # every other task: also the CG supervisor
        assert _create(admin, project, "Asset", tex, assignee=str(tex_lead.pk)).reviewer == cg
        # the rule for every other task and the CG supervisor are both the assignee: the supervisor
        assert _create(admin, project, "Asset", model, assignee=str(cg.pk)).reviewer == vfx

    def test_people_who_do_not_fit_are_skipped(self, project, admin, tex, model, vfx):
        elsewhere = _member(project, "lead-artist", department="Modeling")
        _rule(project, elsewhere, department="Texturing")  # written past the API's check
        outsider = UserFactory.create()
        grant_permissions(outsider, *ROLES["vfx-supervisor"])
        _set(project, cg_supervisor=outsider)  # no membership
        assert _create(admin, project, "Asset", tex).reviewer == vfx
        assert _create(admin, project, "Asset", model).reviewer == vfx

    def test_a_project_that_sets_neither_routes_as_before(self, project, admin, tex, vfx):
        assert _create(admin, project, "Asset", tex).reviewer == vfx
        assert _create(admin, project, "Shot", tex).reviewer == vfx

    def test_apply_fills_open_tasks_by_department_and_by_asset(
        self, project, admin, tex, model, vfx, cg, tex_lead
    ):
        texture = TaskFactory.create(
            project=project, task_type=tex, department="Texturing", status="In Progress",
            asset=AssetFactory.create(project=project),
        )  # fmt: skip
        modelling = TaskFactory.create(
            project=project, task_type=model, department="Modeling", status="In Progress",
            asset=AssetFactory.create(project=project),
        )  # fmt: skip
        shot = TaskFactory.create(
            project=project, task_type=model, department="Modeling", status="In Progress",
            shot=ShotFactory.create(project=project),
        )  # fmt: skip
        _rule(project, tex_lead, department="Texturing")

        answer = _api(admin).post(_url(project, "apply/"), {}, format="json")

        assert answer.status_code == 200, answer.content
        assert answer.json()["updated"] == 3
        reviewers = {
            task.pk: Task.objects.get(pk=task.pk).reviewer for task in (texture, modelling, shot)
        }
        assert reviewers == {texture.pk: tex_lead, modelling.pk: cg, shot.pk: vfx}


class TestRules:
    def test_a_department_rule_is_saved_and_read(self, project, admin, tex, tex_lead, cg):
        body = {"rules": [{"department": " Texturing ", "reviewer_id": str(tex_lead.pk)}]}

        answer = _api(admin).put(_url(project), body, format="json")

        assert answer.status_code == 200, answer.content
        [rule] = answer.json()["rules"]
        assert (rule["department"], rule["task_type_id"], rule["reviewer"]["id"]) == (
            "Texturing",
            None,
            str(tex_lead.pk),
        )
        assert answer.json()["cg_supervisor"]["id"] == str(cg.pk)
        assert answer.json()["supervisor"] is None  # the factory's supervisor was cleared

    def test_a_rule_without_department_keeps_its_meaning(self, project, admin, tex, tex_lead):
        whole = _member(project, "lead-artist")
        body = {
            "rules": [
                {"task_type_id": str(tex.pk), "reviewer_id": str(tex_lead.pk)},
                {"reviewer_id": str(whole.pk)},
            ]
        }

        answer = _api(admin).put(_url(project), body, format="json")

        assert answer.status_code == 200, answer.content
        assert sorted(
            (r["task_type_name"] or "", r["department"]) for r in answer.json()["rules"]
        ) == [
            ("", None),
            ("Texture", None),
        ]

    def test_a_type_and_a_department_together_is_400(self, project, admin, tex, tex_lead):
        body = {
            "rules": [
                {
                    "task_type_id": str(tex.pk),
                    "department": "Texturing",
                    "reviewer_id": str(tex_lead.pk),
                }
            ]
        }
        answer = _api(admin).put(_url(project), body, format="json")
        assert answer.status_code == 400
        assert "not both" in str(answer.json())
        assert not ProjectDefaultReviewer.objects.filter(project=project).exists()

    def test_a_second_rule_for_a_department_in_any_case_is_400(self, project, admin, tex_lead):
        body = {
            "rules": [
                {"department": "Texturing", "reviewer_id": str(tex_lead.pk)},
                {"department": "TEXTURING", "reviewer_id": str(tex_lead.pk)},
            ]
        }
        answer = _api(admin).put(_url(project), body, format="json")
        assert answer.status_code == 400
        assert "same department" in str(answer.json())

    def test_the_reviewer_must_see_the_department(self, project, admin):
        elsewhere = _member(project, "lead-artist", department="Modeling")
        body = {"rules": [{"department": "Texturing", "reviewer_id": str(elsewhere.pk)}]}
        assert _api(admin).put(_url(project), body, format="json").status_code == 400
        body = {"rules": [{"department": "modeling", "reviewer_id": str(elsewhere.pk)}]}
        assert _api(admin).put(_url(project), body, format="json").status_code == 200

    def test_a_cg_supervisor_who_cannot_stand_in_is_read_as_null(self, project, admin):
        outsider = UserFactory.create()
        _set(project, cg_supervisor=outsider)
        assert _api(admin).get(_url(project)).json()["cg_supervisor"] is None

    def test_the_database_refuses_a_type_with_a_department(self, project, tex, tex_lead):
        with pytest.raises(IntegrityError), transaction.atomic():
            _rule(project, tex_lead, task_type=tex, department="Texturing")

    def test_the_database_refuses_a_second_department_rule_in_any_case(self, project, tex_lead):
        _rule(project, tex_lead, department="Texturing")
        with pytest.raises(IntegrityError), transaction.atomic():
            _rule(project, tex_lead, department="texturing")
        _rule(project, tex_lead)  # the rule for every other task is its own
        with pytest.raises(IntegrityError), transaction.atomic():
            _rule(project, tex_lead)


def _task(project, assignee, reviewer, **extra) -> Task:
    return TaskFactory.create(
        project=project,
        code=f"{project.code}_{uuid.uuid4().hex[:6].upper()}",
        status="Pending Review",
        assignee=assignee,
        reviewer=reviewer,
        **extra,
    )


def _version(task, artist):
    return VersionFactory.create(
        project=task.project,
        task=task,
        artist=artist,
        status="Pending Review",
        version_index=1,
        code=f"{task.code}_V001",
    )


def _check(user, version, **body):
    return _api(user).post(f"/api/v1/versions/{version.pk}/check/", body, format="json")


@pytest.fixture
def lead(project):
    return _member(project, "lead-artist")


@pytest.fixture
def artist(project):
    return _member(project, "artist")


class TestPass:
    def test_an_assets_task_goes_to_the_cg_supervisor(self, project, vfx, cg, lead, artist):
        task = _task(project, artist, lead, asset=AssetFactory.create(project=project))
        answer = _check(lead, _version(task, artist))
        assert answer.status_code == 200, answer.content
        assert Task.objects.get(pk=task.pk).reviewer == cg

    def test_a_shots_task_goes_to_the_supervisor(self, project, vfx, cg, lead, artist):
        task = _task(project, artist, lead, shot=ShotFactory.create(project=project))
        assert _check(lead, _version(task, artist)).status_code == 200
        assert Task.objects.get(pk=task.pk).reviewer == vfx

    def test_without_a_cg_supervisor_an_asset_goes_to_the_supervisor(
        self, project, vfx, lead, artist
    ):
        task = _task(project, artist, lead, asset=AssetFactory.create(project=project))
        assert _check(lead, _version(task, artist)).status_code == 200
        assert Task.objects.get(pk=task.pk).reviewer == vfx

    def test_a_cg_supervisor_who_cannot_approve_is_refused(self, project, vfx, lead, artist):
        _set(project, cg_supervisor=_member(project, "lead-artist"))
        task = _task(project, artist, lead, asset=AssetFactory.create(project=project))
        answer = _check(lead, _version(task, artist))
        assert answer.status_code == 400
        assert NO_CG_SUPERVISOR in str(answer.json())
        assert Task.objects.get(pk=task.pk).reviewer == lead

    def test_nobody_to_receive_it_names_what_is_missing(self, project, lead, artist):
        asset = _task(project, artist, lead, asset=AssetFactory.create(project=project))
        shot = _task(project, artist, lead, shot=ShotFactory.create(project=project))
        assert NO_CG_SUPERVISOR in str(_check(lead, _version(asset, artist)).json())
        assert NO_SUPERVISOR in str(_check(lead, _version(shot, artist)).json())

    def test_a_named_receiver_wins(self, project, vfx, cg, lead, artist):
        task = _task(project, artist, lead, asset=AssetFactory.create(project=project))
        assert _check(lead, _version(task, artist), reviewer_id=str(vfx.pk)).status_code == 200
        assert Task.objects.get(pk=task.pk).reviewer == vfx


@pytest.fixture
def media(settings, tmp_path, monkeypatch):
    settings.MEDIA_ROOT = tmp_path
    settings.REVIEW_MEDIA_ENABLED = True
    monkeypatch.setattr(media_module, "enqueue", lambda pk: None)


def _submit(artist, task, capture):
    with capture(execute=True):
        answer = _api(artist).post(
            f"{TASKS}{task.pk}/submit/",
            {"file": SimpleUploadedFile("clip.mov", MOV)},
            format="multipart",
        )
    assert answer.status_code == 202, answer.content
    return answer.json()["id"]


def _unrouted():
    return Notification.objects.filter(kind=Kind.REVIEW_UNROUTED)


class TestSubmit:
    def test_an_assets_task_without_a_reviewer_goes_to_the_cg_supervisor(
        self, project, vfx, cg, artist, media, django_capture_on_commit_callbacks
    ):
        task = TaskFactory.create(
            project=project, assignee=artist, status="In Progress",
            asset=AssetFactory.create(project=project),
        )  # fmt: skip
        version_id = _submit(artist, task, django_capture_on_commit_callbacks)
        assert Task.objects.get(pk=task.pk).reviewer == cg
        mine = _api(cg).get("/api/v1/versions/", {"to_review": "mine"}).json()["results"]
        assert [row["id"] for row in mine] == [version_id]


class TestUnrouted:
    def test_with_no_route_the_coordinator_and_supervisors_are_told_once(
        self, project, cg, artist, media, django_capture_on_commit_callbacks
    ):
        coordinator = _member(project, "production-admin")
        _set(project, coordinator=coordinator)
        task = TaskFactory.create(
            project=project, assignee=artist, status="In Progress",
            shot=ShotFactory.create(project=project),
        )  # fmt: skip  # a shot's task: the CG supervisor does not stand in

        version_id = _submit(artist, task, django_capture_on_commit_callbacks)

        assert Task.objects.get(pk=task.pk).reviewer is None
        rows = sorted(
            (str(recipient), kind, str(target))
            for recipient, kind, target in _unrouted().values_list(
                "recipient_id", "target_type", "target_id"
            )
        )
        assert rows == sorted(
            [(str(coordinator.pk), "version", version_id), (str(cg.pk), "version", version_id)]
        )

    def test_the_artist_and_people_who_cannot_open_it_are_not_told(
        self, project, artist, media, django_capture_on_commit_callbacks
    ):
        stranger = UserFactory.create()
        _set(project, coordinator=artist, supervisor=stranger)  # neither fits as a reviewer
        task = TaskFactory.create(
            project=project, assignee=artist, status="In Progress",
            shot=ShotFactory.create(project=project),
        )  # fmt: skip
        _submit(artist, task, django_capture_on_commit_callbacks)
        assert not _unrouted().exists()

    def test_with_a_route_nobody_is_told(
        self, project, vfx, artist, media, django_capture_on_commit_callbacks
    ):
        _set(project, coordinator=_member(project, "production-admin"))
        task = TaskFactory.create(
            project=project, assignee=artist, status="In Progress",
            shot=ShotFactory.create(project=project),
        )  # fmt: skip
        _submit(artist, task, django_capture_on_commit_callbacks)
        assert Task.objects.get(pk=task.pk).reviewer == vfx
        assert not _unrouted().exists()

    def test_a_task_that_has_a_reviewer_tells_nobody(
        self, project, lead, artist, media, django_capture_on_commit_callbacks
    ):
        _set(project, coordinator=_member(project, "production-admin"))
        task = TaskFactory.create(
            project=project, assignee=artist, reviewer=lead, status="In Progress",
            shot=ShotFactory.create(project=project),
        )  # fmt: skip
        _submit(artist, task, django_capture_on_commit_callbacks)
        assert not _unrouted().exists()

    def test_it_can_be_muted(self, project, artist, media, django_capture_on_commit_callbacks):
        coordinator = _member(project, "production-admin")
        _set(project, coordinator=coordinator)
        assert Kind.REVIEW_UNROUTED in MUTABLE_KINDS
        muted = _api(coordinator).put(
            "/api/v1/notifications/preferences/",
            {"muted_kinds": [Kind.REVIEW_UNROUTED]},
            format="json",
        )
        assert muted.status_code == 200, muted.content
        task = TaskFactory.create(
            project=project, assignee=artist, status="In Progress",
            shot=ShotFactory.create(project=project),
        )  # fmt: skip
        _submit(artist, task, django_capture_on_commit_callbacks)
        assert not _unrouted().exists()


class TestProject:
    def test_the_cg_supervisor_is_written_and_read(self, project, admin):
        cg = _member(project, "vfx-supervisor")
        url = f"/api/v1/projects/{project.pk}/"

        written = _api(admin).patch(url, {"cg_supervisor": str(cg.pk)}, format="json")
        assert written.status_code == 200, written.content

        read = _api(admin).get(url).json()
        assert read["cg_supervisor_id"] == str(cg.pk)
        assert read["cg_supervisor_name"] == cg.email  # no profile: the e-mail
        assert written.json()["cg_supervisor"] == str(cg.pk)  # the write answers as for supervisor
        assert _api(admin).patch(url, {"cg_supervisor": None}, format="json").status_code == 200
        cleared = _api(admin).get(url).json()
        assert (cleared["cg_supervisor_id"], cleared["cg_supervisor_name"]) == (None, "")

    def test_an_external_member_does_not_read_it(self, project, cg):
        vendor = _member(project, "artist", vendor_id="VEN-1")
        read = _api(vendor).get(f"/api/v1/projects/{project.pk}/")
        assert read.status_code == 200, read.content
        assert "cg_supervisor_id" not in read.json()
        assert "cg_supervisor_name" not in read.json()

    def test_the_list_reads_it_without_a_query_per_row(self, admin):
        admin.is_superuser = True
        admin.save(update_fields=["is_superuser"])
        api = _api(admin)

        def count():
            with CaptureQueriesContext(connection) as queries:
                assert api.get("/api/v1/projects/").status_code == 200
            return len(queries)

        ProjectFactory.create(cg_supervisor=UserFactory.create())
        api.get("/api/v1/projects/")  # warm the permission cache
        one = count()
        for _ in range(3):
            ProjectFactory.create(cg_supervisor=UserFactory.create())
        assert count() == one
