"""
CR-111, Q-111-5: who sees which render jobs (``GET rendering/jobs/``), and the Muster connection's settings
(``GET``/``PATCH rendering/settings/``, ``render.farm.manage``; the password write-only and encrypted).
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from rest_framework.test import APIClient

from apps.audit.models import ChangeLog
from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import Project, ProjectMembership
from apps.production.tests.factories import ProjectFactory, TaskFactory
from apps.rendering.constants.permissions import RenderPermissions
from apps.rendering.models import MusterConfiguration, RenderJob
from apps.rendering.services import secret
from apps.rendering.tests.conftest import SEEN

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
JOBS = "/api/v1/rendering/jobs/"
SETTINGS = "/api/v1/rendering/settings/"


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


def _member(project, role, **extra):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[role])
    ProjectMembership.objects.create(
        user=user, project=project, status="active", role="Artist", **extra
    )
    return user


def _ids(user, query=""):
    response = _api(user).get(JOBS + query)
    assert response.status_code == 200, response.content
    body = response.json()
    rows = body["results"] if isinstance(body, dict) and "results" in body else body
    return {row["external_id"] for row in rows}


def _render(external_id, *, project=None, task=None, owner=None, **fields):
    return RenderJob.objects.create(
        external_id=external_id,
        project=project,
        task=task,
        owner=owner,
        last_seen_at=SEEN,
        **fields,
    )


@pytest.fixture
def artist(project):
    return _member(project, "artist")


@pytest.fixture
def lead(project):
    return _member(project, "lead-artist")


@pytest.fixture
def jobs(project, lighting, artist):
    """One of the artist's own, one on a task assigned to them, one on another task, one on the project only, one
    on no project, one on another project."""
    other_task = TaskFactory.create(project=project, code="SH0100_FX", department="FX")
    lighting.assignee = artist
    lighting.save(update_fields=["assignee"])
    other = ProjectFactory.create(code="RND9")
    return {
        "own": _render("own", project=project, task=other_task, owner=artist),
        "assigned": _render("assigned", project=project, task=lighting),
        "other-task": _render("other-task", project=project, task=other_task),
        "project-only": _render("project-only", project=project),
        "unlinked": _render("unlinked"),
        "other-project": _render(
            "other-project", project=other, task=TaskFactory.create(project=other)
        ),
    }


class TestWhoSeesWhat:
    def test_an_artist_sees_their_own_and_their_tasks_renders(self, artist, jobs):
        assert _ids(artist) == {"own", "assigned"}

    def test_a_lead_sees_the_farm_of_their_project(self, lead, jobs):
        assert _ids(lead) == {"own", "assigned", "other-task", "project-only"}

    def test_a_farm_manager_sees_every_job(self, jobs):
        manager = UserFactory.create()
        grant_permissions(manager, RenderPermissions.FARM_MANAGE)

        assert _ids(manager) == set(jobs)

    def test_a_superuser_sees_every_job(self, jobs):
        assert _ids(UserFactory.create(is_superuser=True)) == set(jobs)

    def test_render_view_without_membership_sees_nothing_but_their_own(self, jobs):
        outsider = UserFactory.create()
        grant_permissions(outsider, RenderPermissions.VIEW, "task.view")

        assert _ids(outsider) == set()

    def test_a_vendor_member_with_render_view_does_not_see_the_farm(self, project, jobs):
        vendor_id = "11111111-1111-1111-1111-111111111111"
        vendor = _member(project, "lead-artist", vendor_id=vendor_id)
        # A task given to the vendor, which they open as a vendor member: its render is still not theirs to see.
        theirs = TaskFactory.create(project=project, code="SH0100_ROTO", vendor_id=vendor_id)
        _render("vendor-task", project=project, task=theirs)
        _render("vendor-own", project=project, task=theirs, owner=vendor)

        assert _ids(vendor) == {"vendor-own"}

    def test_nobody_sees_the_jobs_of_a_deleted_project(self, project, lead, artist, jobs):
        Project.objects.filter(pk=project.pk).update(is_deleted=True)
        manager = UserFactory.create(is_superuser=True)

        assert _ids(artist) == set()
        assert _ids(lead) == set()
        assert _ids(manager) == {"unlinked", "other-project"}

    def test_a_job_seen_by_nobody_else_is_404_on_its_own(self, artist, jobs):
        assert _api(artist).get(f"{JOBS}{jobs['other-task'].pk}/").status_code == 404
        response = _api(artist).get(f"{JOBS}{jobs['assigned'].pk}/")
        assert response.status_code == 200
        assert response.json()["task_code"] == "SH0100_LGT"
        assert response.json()["shot_code"] == "SH0100"

    def test_signed_out_is_refused(self, jobs):
        assert APIClient().get(JOBS).status_code in (401, 403)


class TestFilters:
    def test_owner_me_linked_and_status(self, lead, jobs):
        jobs["own"].owner = lead
        jobs["own"].status = "running"
        jobs["own"].save(update_fields=["owner", "status"])

        assert _ids(lead, "?owner=me") == {"own"}
        assert _ids(lead, "?linked=false") == {"project-only"}
        assert _ids(lead, "?status=running") == {"own"}
        assert _ids(lead, "?owner=someone") == set()

    def test_task_and_removed(self, lead, jobs, lighting):
        jobs["other-task"].removed_at = SEEN
        jobs["other-task"].save(update_fields=["removed_at"])

        assert _ids(lead, f"?task={lighting.pk}") == {"assigned"}
        assert _ids(lead, "?removed=true") == {"other-task"}
        assert "other-task" not in _ids(lead, "?removed=false")

    def test_an_id_that_is_not_one_is_a_400(self, lead, jobs):
        assert _api(lead).get(JOBS + "?project=nope").status_code == 400


class TestPaging:
    """CR-113: the list pages, 25 by default (Q-113-1), newest submitted first across pages."""

    def test_pages_of_25_by_default(self, project):
        manager = UserFactory.create(is_superuser=True)
        for n in range(30):
            _render(f"job-{n:02d}", project=project, submitted_at=SEEN - timedelta(minutes=n))

        first = _api(manager).get(JOBS).json()
        assert (first["count"], len(first["results"])) == (30, 25)
        assert first["next"] and first["previous"] is None
        assert first["results"][0]["external_id"] == "job-00"

        second = _api(manager).get(JOBS + "?page=2").json()
        assert [row["external_id"] for row in second["results"]] == [
            f"job-{n}" for n in range(25, 30)
        ]
        assert second["next"] is None

    def test_page_size_is_asked_and_capped(self, project):
        manager = UserFactory.create(is_superuser=True)
        for n in range(3):
            _render(f"job-{n}", project=project)

        assert len(_api(manager).get(JOBS + "?page_size=2").json()["results"]) == 2
        assert _api(manager).get(JOBS + "?page_size=9999").json()["count"] == 3


@pytest.fixture
def manager():
    user = UserFactory.create()
    grant_permissions(user, RenderPermissions.FARM_MANAGE)
    return user


class TestSettings:
    def test_only_a_farm_manager_reads_or_changes_them(self, project, lead):
        assert _api(lead).get(SETTINGS).status_code == 403
        assert _api(lead).patch(SETTINGS, {"username": "x"}, format="json").status_code == 403

    def test_the_password_is_stored_encrypted_and_never_returned(self, manager):
        response = _api(manager).patch(
            SETTINGS,
            {
                "base_url": "https://muster.studio.lan:9891/",
                "username": "studiohub",
                "password": "s3cret!",
            },
            format="json",
        )

        assert response.status_code == 200, response.content
        body = response.json()
        assert "password" not in body
        assert (body["has_password"], body["encryption_key_set"], body["base_url"]) == (
            True,
            True,
            "https://muster.studio.lan:9891",
        )
        stored = MusterConfiguration.objects.get().password
        assert stored != "s3cret!" and secret.decrypt(stored) == "s3cret!"

    def test_absent_keeps_the_password_and_empty_clears_it(self, manager):
        _api(manager).patch(SETTINGS, {"password": "s3cret!"}, format="json")

        _api(manager).patch(SETTINGS, {"username": "studiohub"}, format="json")
        assert MusterConfiguration.objects.get().password != ""

        _api(manager).patch(SETTINGS, {"password": ""}, format="json")
        assert MusterConfiguration.objects.get().password == ""

    @pytest.mark.parametrize(
        "url",
        [
            "http://muster:9890",
            "http://muster.studio.lan:9890",
            "http://8.8.8.8:9890",
            "ftp://192.168.1.33",
            "muster:9891",
            "https://muster:9891/api/login",
            "https://u:p@muster:9891",
        ],
    )
    def test_only_https_or_plain_http_to_a_private_address_is_taken(self, manager, url):
        response = _api(manager).patch(SETTINGS, {"base_url": url}, format="json")

        assert response.status_code == 400
        assert "base_url" in response.json().get("errors", response.json())

    @pytest.mark.parametrize(
        "url", ["http://192.168.1.33:9890", "http://10.0.0.5:9890", "https://muster:9891"]
    )
    def test_https_or_a_private_ip_over_http_is_taken(self, manager, url):
        response = _api(manager).patch(SETTINGS, {"base_url": url + "/"}, format="json")

        assert response.status_code == 200, response.content
        assert response.json()["base_url"] == url

    def test_the_projects_to_follow_are_upper_cased_without_repeats(self, manager):
        response = _api(manager).patch(
            SETTINGS, {"projects": ["gro", " GRO ", "", "g63"]}, format="json"
        )

        assert response.status_code == 200, response.content
        assert response.json()["projects"] == ["GRO", "G63"]

    @pytest.mark.parametrize("projects", [["GR O"], ["a/b"], "GRO"])
    def test_a_project_that_is_not_a_code_is_refused(self, manager, projects):
        assert (
            _api(manager).patch(SETTINGS, {"projects": projects}, format="json").status_code == 400
        )

    def test_turning_the_sync_on_needs_a_project_to_follow(self, manager):
        MusterConfiguration.objects.update_or_create(
            pk=1,
            defaults={
                "base_url": "http://192.168.1.33:9890",
                "username": "studiohub",
                "password": secret.encrypt("x"),
                "last_tested_at": SEEN,
            },
        )

        response = _api(manager).patch(SETTINGS, {"enabled": True}, format="json")
        assert response.status_code == 400
        assert "projects" in str(response.json())

        response = _api(manager).patch(
            SETTINGS, {"enabled": True, "projects": ["GRO"]}, format="json"
        )
        assert response.status_code == 200, response.content
        assert MusterConfiguration.objects.get().enabled is True

    def test_turning_the_sync_on_needs_a_passed_test(self, manager):
        response = _api(manager).patch(
            SETTINGS,
            {
                "enabled": True,
                "base_url": "https://muster:9891",
                "username": "studiohub",
                "password": "x",
            },
            format="json",
        )

        assert response.status_code == 400
        assert MusterConfiguration.objects.get().enabled is False

    def test_a_connection_change_clears_the_last_test(self, manager):
        MusterConfiguration.objects.update_or_create(pk=1, defaults={"last_tested_at": SEEN})

        _api(manager).patch(SETTINGS, {"username": "other"}, format="json")

        assert MusterConfiguration.objects.get().last_tested_at is None

    def test_the_change_log_records_the_change_but_not_the_password(self, manager):
        _api(manager).patch(
            SETTINGS, {"username": "studiohub", "password": "s3cret!"}, format="json"
        )

        rows = ChangeLog.objects.filter(target_type="MusterConfiguration")
        assert rows.exists()
        for row in rows:
            assert "password" not in (row.after_values or {})
            assert "password" not in (row.before_values or {})
            assert "s3cret!" not in str(row.after_values)


SETTINGS_TEST = "/api/v1/rendering/settings/test/"


class TestConnectionTestRoute:
    def test_only_a_farm_manager_runs_it(self, lead):
        assert _api(lead).post(SETTINGS_TEST).status_code == 403

    def test_it_answers_what_the_test_found(self, manager, monkeypatch):
        from apps.rendering.services import sync

        monkeypatch.setattr(
            sync.MusterSyncService,
            "test_connection",
            classmethod(lambda cls: {"ok": False, "reason": "timeout", "detail": "slow"}),
        )

        response = _api(manager).post(SETTINGS_TEST)

        assert response.status_code == 200
        assert response.json() == {"ok": False, "reason": "timeout", "detail": "slow"}
