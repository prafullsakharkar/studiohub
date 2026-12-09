"""
CR-75: a project's default reviewers. A new task without a reviewer gets the rule for its type, then
the project-wide rule, then the project's supervisor; a submit fills an empty reviewer; the apply
route fills open tasks (docs/production DECISIONS D-51, CONTRACTS C-99..C-101).
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.masterdata.models import MasterTaskType
from apps.production.models import ProjectDefaultReviewer, ProjectMembership, Task
from apps.production.models.task_template import TaskTemplate, TaskTemplateItem
from apps.production.services import review_media as media_module
from apps.production.services.task_template import TaskTemplateService
from apps.production.tests.factories import ProjectFactory, ShotFactory, TaskFactory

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


def _url(project, tail=""):
    return f"/api/v1/projects/{project.pk}/default-reviewers/{tail}"


@pytest.fixture
def project():
    return ProjectFactory.create(code="REV")  # its supervisor is no member: never a default


@pytest.fixture
def comp():
    return MasterTaskType.objects.create(
        code="CR75COMP", name="Compositing", department_name="Comp"
    )


@pytest.fixture
def anim():
    return MasterTaskType.objects.create(code="CR75ANIM", name="Animation", department_name="Anim")


@pytest.fixture
def admin(project):
    return _member(project, "production-admin")


@pytest.fixture
def comp_sup(project):
    return _member(project, "vfx-supervisor")


@pytest.fixture
def lead_sup(project):
    return _member(project, "vfx-supervisor")


def _rules(project, **by_type):
    """``by_type``: a task type (or ``None`` under the key ``rest``) -> reviewer."""
    for task_type, reviewer in by_type.values():
        ProjectDefaultReviewer.objects.create(
            project=project, task_type=task_type, reviewer=reviewer
        )


def _create(admin, project, **body):
    response = _api(admin).post(
        TASKS,
        {
            "project_id": str(project.pk),
            "title": "Work",
            "code": f"{project.code}_T{uuid4().hex[:4]}",
            "entity_type": "Shot",
            **body,
        },
        format="json",
    )
    assert response.status_code == 201, response.content
    return Task.objects.get(pk=response.json()["id"])


class TestANewTask:
    def test_takes_its_types_rule_then_the_project_rule_then_the_supervisor(
        self, project, admin, comp, anim, comp_sup, lead_sup
    ):
        _rules(project, a=(comp, comp_sup), b=(None, lead_sup))
        assert _create(admin, project, task_type_id=str(comp.pk)).reviewer == comp_sup
        assert _create(admin, project, task_type_id=str(anim.pk)).reviewer == lead_sup
        assert _create(admin, project).reviewer == lead_sup

        ProjectDefaultReviewer.objects.filter(task_type__isnull=True).delete()
        assert _create(admin, project, task_type_id=str(anim.pk)).reviewer is None

        supervisor = _member(project, "vfx-supervisor")
        project.supervisor = supervisor
        project.save(update_fields=["supervisor"])
        assert _create(admin, project, task_type_id=str(anim.pk)).reviewer == supervisor
        assert _create(admin, project, task_type_id=str(comp.pk)).reviewer == comp_sup

    def test_a_reviewer_sent_with_it_wins(self, project, admin, comp, comp_sup, lead_sup):
        _rules(project, a=(comp, comp_sup))
        task = _create(admin, project, task_type_id=str(comp.pk), reviewer=str(lead_sup.pk))
        assert task.reviewer == lead_sup

    def test_its_assignee_and_a_former_member_are_skipped(
        self, project, admin, comp, comp_sup, lead_sup
    ):
        _rules(project, a=(comp, comp_sup), b=(None, lead_sup))
        mine = _create(admin, project, task_type_id=str(comp.pk), assignee=str(comp_sup.pk))
        assert mine.reviewer == lead_sup

        ProjectMembership.objects.filter(user=comp_sup).update(status="inactive")
        assert _create(admin, project, task_type_id=str(comp.pk)).reviewer == lead_sup
        comp_sup.is_active = False
        ProjectMembership.objects.filter(user=comp_sup).update(status="active")
        comp_sup.save(update_fields=["is_active"])
        assert _create(admin, project, task_type_id=str(comp.pk)).reviewer == lead_sup

    def test_a_department_member_reviews_their_departments_type_only(
        self, project, admin, comp, anim
    ):
        comp_lead = _member(project, "vfx-supervisor", department="Comp")
        _rules(project, a=(comp, comp_lead), b=(anim, comp_lead))
        assert _create(admin, project, task_type_id=str(comp.pk)).reviewer == comp_lead
        assert _create(admin, project, task_type_id=str(anim.pk)).reviewer is None

    def test_a_project_wide_rule_needs_a_whole_project_member(self, project, admin, comp):
        """Even for a task of their own department: the rule covers every type (narrowed later)."""
        comp_lead = _member(project, "vfx-supervisor", department="Comp")
        _rules(project, rest=(None, comp_lead))
        assert _create(admin, project, task_type_id=str(comp.pk)).reviewer is None

    def test_a_vendor_or_show_member_is_never_a_default(self, project, admin, comp):
        from apps.production.tests.factories import ShowFactory

        vendor = _member(project, "vfx-supervisor", vendor_id="VEN-1")
        show_bound = _member(project, "vfx-supervisor", show=ShowFactory.create(project=project))
        _rules(project, a=(comp, vendor), b=(None, show_bound))
        assert _create(admin, project, task_type_id=str(comp.pk)).reviewer is None

    def test_bulk_add_and_templates_get_it_too(self, project, admin, comp, comp_sup):
        _rules(project, a=(comp, comp_sup))
        response = _api(admin).post(
            f"{TASKS}bulk-create/",
            {
                "project_id": str(project.pk),
                "items": [
                    {
                        "code": f"{project.code}_B1",
                        "data": {
                            "title": "One",
                            "entity_type": "Shot",
                            "task_type_id": str(comp.pk),
                        },
                    }
                ],
            },
            format="json",
        )
        assert response.status_code in (200, 201, 207), response.content
        assert Task.objects.get(code=f"{project.code}_B1").reviewer == comp_sup

        template = TaskTemplate.objects.create(project=project, name="Shot start")
        TaskTemplateItem.objects.create(template=template, task_type=comp, name="Comp")
        shot = ShotFactory.create(project=project)
        created = TaskTemplateService.apply(user=admin, template=template, entity=shot)["created"]
        assert [task.reviewer for task in created] == [comp_sup]


class TestTheRoutes:
    def test_read_by_members_and_replaced_by_editors(
        self, project, admin, comp, comp_sup, lead_sup
    ):
        body = {
            "rules": [
                {"task_type_id": str(comp.pk), "reviewer_id": str(comp_sup.pk)},
                {"task_type_id": None, "reviewer_id": str(lead_sup.pk)},
            ]
        }
        artist = _member(project, "artist")
        assert _api(artist).put(_url(project), body, format="json").status_code == 403

        answer = _api(admin).put(_url(project), body, format="json")
        assert answer.status_code == 200, answer.content
        read = _api(artist).get(_url(project))
        assert read.status_code == 200
        assert read.json() == answer.json()
        rules = {rule["task_type_id"]: rule for rule in read.json()["rules"]}
        assert rules[str(comp.pk)]["task_type_name"] == "Compositing"
        assert rules[str(comp.pk)]["reviewer"]["id"] == str(comp_sup.pk)
        assert rules[None]["reviewer"]["id"] == str(lead_sup.pk)
        assert read.json()["supervisor"] is None  # not a member

        emptied = _api(admin).put(_url(project), {"rules": []}, format="json")
        assert emptied.json()["rules"] == []
        assert not ProjectDefaultReviewer.objects.filter(project=project).exists()

    def test_a_type_can_be_named_by_its_code(self, project, admin, comp, comp_sup):
        body = {"rules": [{"task_type_id": comp.code, "reviewer_id": str(comp_sup.pk)}]}
        answer = _api(admin).put(_url(project), body, format="json")
        assert answer.json()["rules"][0]["task_type_id"] == str(comp.pk)

    def test_bad_rules_are_refused_and_nothing_changes(
        self, project, admin, comp, comp_sup, lead_sup
    ):
        _rules(project, a=(comp, comp_sup))
        outsider = UserFactory.create()
        comp_lead = _member(project, "vfx-supervisor", department="Comp")
        cases = [
            [{"task_type_id": "NOPE", "reviewer_id": str(comp_sup.pk)}],
            [{"task_type_id": str(comp.pk), "reviewer_id": str(outsider.pk)}],
            [{"task_type_id": str(comp.pk), "reviewer_id": str(uuid4())}],
            [
                {"task_type_id": str(comp.pk), "reviewer_id": str(comp_sup.pk)},
                {"task_type_id": str(comp.pk), "reviewer_id": str(lead_sup.pk)},
            ],
            [{"task_type_id": None, "reviewer_id": str(comp_lead.pk)}],  # narrowed: not every task
        ]
        for rules in cases:
            answer = _api(admin).put(_url(project), {"rules": rules}, format="json")
            assert answer.status_code == 400, (rules, answer.content)
            assert "rules" in answer.json(), answer.content
        assert list(
            ProjectDefaultReviewer.objects.filter(project=project).values_list(
                "reviewer", flat=True
            )
        ) == [comp_sup.pk]

    def test_a_department_member_may_take_their_departments_type(self, project, admin, comp):
        comp_lead = _member(project, "vfx-supervisor", department="Comp")
        body = {"rules": [{"task_type_id": str(comp.pk), "reviewer_id": str(comp_lead.pk)}]}
        assert _api(admin).put(_url(project), body, format="json").status_code == 200

    def test_the_supervisor_shows_when_they_may_stand_in(self, project, admin):
        supervisor = _member(project, "vfx-supervisor")
        project.supervisor = supervisor
        project.save(update_fields=["supervisor"])
        assert _api(admin).get(_url(project)).json()["supervisor"]["id"] == str(supervisor.pk)

    def test_an_external_member_and_a_deleted_project_get_404(self, project, admin, comp_sup):
        vendor = _member(project, "production-admin", vendor_id="VEN-1")
        assert _api(vendor).get(_url(project)).status_code == 404
        superuser = UserFactory.create(is_superuser=True, is_staff=True)
        assert _api(superuser).delete(f"/api/v1/projects/{project.pk}/").status_code == 204
        assert _api(superuser).get(_url(project)).status_code == 404
        assert _api(superuser).post(_url(project, "apply/"), {}, format="json").status_code == 404


class TestApply:
    def test_fills_open_tasks_only_and_counts_first(self, project, admin, comp, comp_sup, lead_sup):
        _rules(project, a=(comp, comp_sup))
        open_comp = TaskFactory.create(project=project, task_type=comp, status="In Progress")
        other = TaskFactory.create(project=project, status="Not Started")  # nobody fits
        approved = TaskFactory.create(project=project, task_type=comp, status="Approved")
        has_one = TaskFactory.create(
            project=project, task_type=comp, status="Retake", reviewer=lead_sup
        )
        for task in (open_comp, other, approved):
            Task.objects.filter(pk=task.pk).update(reviewer=None)

        preview = _api(admin).post(_url(project, "apply/"), {"dry_run": True}, format="json")
        assert preview.status_code == 200, preview.content
        assert preview.json() == {
            "dry_run": True,
            "updated": 1,
            "left_empty": 1,
            "by_reviewer": [
                {
                    "reviewer": {
                        "id": str(comp_sup.pk),
                        "name": preview.json()["by_reviewer"][0]["reviewer"]["name"],
                    },
                    "tasks": 1,
                }
            ],
        }
        open_comp.refresh_from_db()
        assert open_comp.reviewer_id is None
        assert not AuditLog.objects.filter(project_id=project.pk).exists()

        done = _api(admin).post(_url(project, "apply/"), {}, format="json").json()
        assert (done["dry_run"], done["updated"], done["left_empty"]) == (False, 1, 1)
        for task in (open_comp, other, approved, has_one):
            task.refresh_from_db()
        assert open_comp.reviewer == comp_sup
        assert other.reviewer is None and approved.reviewer is None
        assert has_one.reviewer == lead_sup
        assert AuditLog.objects.filter(project_id=project.pk).count() == 1

    def test_needs_the_project_edit_code(self, project, comp_sup):
        artist = _member(project, "artist")
        assert _api(artist).post(_url(project, "apply/"), {}, format="json").status_code == 403


@pytest.fixture
def media(settings, tmp_path, monkeypatch):
    settings.MEDIA_ROOT = tmp_path
    settings.REVIEW_MEDIA_ENABLED = True
    monkeypatch.setattr(media_module, "enqueue", lambda pk: None)


class TestSubmit:
    def test_fills_an_empty_reviewer_so_it_reaches_their_list(
        self, project, comp, comp_sup, media, django_capture_on_commit_callbacks
    ):
        artist = _member(project, "artist")
        task = TaskFactory.create(
            project=project, task_type=comp, assignee=artist, status="In Progress",
            shot=ShotFactory.create(project=project),
        )  # fmt: skip
        Task.objects.filter(pk=task.pk).update(reviewer=None)
        _rules(project, a=(comp, comp_sup))

        with django_capture_on_commit_callbacks(execute=True):
            answer = _api(artist).post(
                f"{TASKS}{task.pk}/submit/",
                {"file": SimpleUploadedFile("clip.mov", MOV)},
                format="multipart",
            )
        assert answer.status_code == 202, answer.content
        task.refresh_from_db()
        assert task.reviewer == comp_sup
        assert task.status == "Pending Review"
        mine = _api(comp_sup).get("/api/v1/versions/", {"to_review": "mine"}).json()["results"]
        assert [row["id"] for row in mine] == [answer.json()["id"]]

    def test_keeps_a_reviewer_already_set(self, project, comp, comp_sup, lead_sup, media):
        artist = _member(project, "artist")
        task = TaskFactory.create(
            project=project, task_type=comp, assignee=artist, reviewer=lead_sup,
            status="In Progress", shot=ShotFactory.create(project=project),
        )  # fmt: skip
        _rules(project, a=(comp, comp_sup))
        answer = _api(artist).post(
            f"{TASKS}{task.pk}/submit/",
            {"file": SimpleUploadedFile("clip.mov", MOV)},
            format="multipart",
        )
        assert answer.status_code == 202, answer.content
        task.refresh_from_db()
        assert task.reviewer == lead_sup
