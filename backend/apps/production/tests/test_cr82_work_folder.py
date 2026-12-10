"""
CR-82: a project names where its artists work (``work_root``, a storage root's code, and ``work_folder``, a pattern
of codes); a task's detail fills it in as ``work_path`` per OS (docs/production DECISIONS D-58, CONTRACTS C-114).
"""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import Project, ProjectMembership
from apps.production.tests.factories import (
    AssetFactory,
    EpisodeFactory,
    ProjectFactory,
    SequenceFactory,
    ShotFactory,
    TaskFactory,
)
from apps.publishing.tests.helpers import storage_root

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
PATTERN = "{project}/{sequence}/{shot}/{department}"


@pytest.fixture
def project():
    return ProjectFactory.create(code="CRE82")


@pytest.fixture
def root():
    return storage_root(
        "PROJECTS", linux_path="/mnt/projects", windows_path="P:\\", mac_path="/Volumes/projects"
    )


def _member(project, role, **extra):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[role])
    ProjectMembership.objects.create(
        user=user, project=project, status="active", role="Artist", **extra
    )
    return user


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


def _set(project, root="PROJECTS", folder=PATTERN):
    Project.objects.filter(pk=project.pk).update(work_root=root, work_folder=folder)


@pytest.fixture
def artist(project):
    return _member(project, "artist")


@pytest.fixture
def producer(project):
    return _member(project, "production-admin")


@pytest.fixture
def shot_task(project, artist):
    sequence = SequenceFactory.create(project=project, code="SQ010", name="Opening")
    shot = ShotFactory.create(project=project, code="SH0010", sequence=sequence)
    return TaskFactory.create(
        project=project,
        code="SH0010_COMP",
        shot=shot,
        entity_type="Shot",
        entity_id=str(shot.pk),
        department="Compositing",
        assignee=artist,
    )


def _work_path(user, task):
    response = _api(user).get(f"/api/v1/tasks/{task.pk}/")
    assert response.status_code == 200, response.content
    return response.json()["work_path"]


class TestWorkPath:
    def test_an_artist_reads_the_folder_of_their_task_on_each_os(
        self, project, root, artist, shot_task
    ):
        _set(project)

        assert _work_path(artist, shot_task) == {
            "linux": "/mnt/projects/CRE82/SQ010/SH0010/Compositing",
            "windows": "P:\\CRE82\\SQ010\\SH0010\\Compositing",
            "mac": "/Volumes/projects/CRE82/SQ010/SH0010/Compositing",
        }

    def test_an_os_the_root_names_no_path_for_is_blank(self, project, artist, shot_task):
        storage_root("LINUXONLY", linux_path="/mnt/linux/")
        _set(project, root="LINUXONLY", folder="{project}/{shot}")

        assert _work_path(artist, shot_task) == {
            "linux": "/mnt/linux/CRE82/SH0010",
            "windows": "",
            "mac": "",
        }

    def test_episode_asset_and_asset_type_come_from_the_task(self, project, root, artist):
        episode = EpisodeFactory.create(project=project, code="EP01")
        sequence = SequenceFactory.create(
            project=project, code="SQ020", name="Chase", episode=episode
        )
        shot = ShotFactory.create(project=project, code="SH0020", sequence=sequence)
        on_shot = TaskFactory.create(
            project=project, code="SH0020_FX", shot=shot, department="FX", assignee=artist
        )
        asset = AssetFactory.create(project=project, code="DRAGON")
        on_asset = TaskFactory.create(
            project=project, code="DRAGON_LOOK", asset=asset, department="Lookdev", assignee=artist
        )

        _set(project, folder="{project}/{episode}/{sequence}/{shot}/{task}")
        assert (
            _work_path(artist, on_shot)["linux"]
            == "/mnt/projects/CRE82/EP01/SQ020/SH0020/SH0020_FX"
        )
        _set(project, folder="{project}/assets/{asset}/{task}")
        assert (
            _work_path(artist, on_asset)["linux"] == "/mnt/projects/CRE82/assets/DRAGON/DRAGON_LOOK"
        )

    def test_null_when_off_or_a_token_has_no_value(self, project, root, artist, shot_task):
        assert _work_path(artist, shot_task) is None  # off

        _set(project, folder="{project}/{asset}")  # a shot task has no asset
        assert _work_path(artist, shot_task) is None

        general = TaskFactory.create(
            project=project, code="GEN_TASK", assignee=artist, department=""
        )
        _set(project, folder="{project}/{department}")
        assert _work_path(artist, general) is None

    def test_null_when_the_root_was_retired_or_deleted(self, project, root, artist, shot_task):
        _set(project)
        root.is_active = False
        root.save()
        assert _work_path(artist, shot_task) is None
        root.is_active = True
        root.is_deleted = True
        root.save()
        assert _work_path(artist, shot_task) is None

    def test_a_vendor_member_reads_no_studio_folder(self, project, root, shot_task):
        _set(project)
        vendor = _member(project, "artist", vendor_id="V1")
        shot_task.assignee = vendor
        shot_task.vendor_id = "V1"
        shot_task.save()

        assert _work_path(vendor, shot_task) is None

    def test_only_the_detail_carries_it(self, project, root, artist, producer, shot_task):
        _set(project)

        listed = _api(artist).get(f"/api/v1/tasks/?project_id={project.pk}").json()["results"]
        assert listed and all("work_path" not in row for row in listed)
        patched = _api(artist).patch(
            f"/api/v1/tasks/{shot_task.pk}/", {"status": "Not Started"}, format="json"
        )
        assert patched.status_code == 200 and "work_path" not in patched.json()
        bulk = _api(producer).post(
            "/api/v1/tasks/bulk-update/",
            {"items": [{"id": str(shot_task.pk), "priority": "High"}]},
            format="json",
        )
        assert bulk.status_code in (200, 207), bulk.content
        assert "work_path" not in str(bulk.json())


class TestSettingIt:
    def _patch(self, user, project, **body):
        return _api(user).patch(f"/api/v1/projects/{project.pk}/", body, format="json")

    def test_a_producer_sets_it_and_everyone_reads_it(self, project, root, producer, artist):
        response = self._patch(
            producer, project, work_root="projects", work_folder="/" + PATTERN + "/"
        )

        assert response.status_code == 200, response.content
        project.refresh_from_db()
        assert (project.work_root, project.work_folder) == ("PROJECTS", PATTERN)
        seen = _api(artist).get(f"/api/v1/projects/{project.pk}/").json()
        assert (seen["work_root"], seen["work_folder"]) == ("PROJECTS", PATTERN)

    def test_both_blank_switch_it_off(self, project, root, producer):
        _set(project)

        assert self._patch(producer, project, work_root="", work_folder="").status_code == 200
        project.refresh_from_db()
        assert (project.work_root, project.work_folder) == ("", "")

    @pytest.mark.parametrize(
        ("body", "field", "says"),
        [
            ({"work_root": "PROJECTS"}, "work_folder", "Name the folder"),
            ({"work_folder": PATTERN}, "work_root", "needs its storage root"),
            ({"work_root": "NOPE", "work_folder": PATTERN}, "work_root", "active storage root"),
            (
                {"work_root": "PROJECTS", "work_folder": "{project}/{colour}"},
                "work_folder",
                "Unknown token",
            ),
            (
                {"work_root": "PROJECTS", "work_folder": "{project}/v{version:03}"},
                "work_folder",
                "codes only",
            ),
            (
                {"work_root": "PROJECTS", "work_folder": "{shot}/{frame}"},
                "work_folder",
                "codes only",
            ),
            (
                {"work_root": "PROJECTS", "work_folder": "{project}/../{shot}"},
                "work_folder",
                "valid folder",
            ),
            (
                {"work_root": "PROJECTS", "work_folder": "C:/{project}"},
                "work_folder",
                "valid folder",
            ),
            (
                {"work_root": "PROJECTS", "work_folder": "{project}\\{shot}"},
                "work_folder",
                "valid folder",
            ),
            (
                {"work_root": "PROJECTS", "work_folder": "x" * 513},
                "work_folder",
                "no more than 512",
            ),  # the column's own limit
        ],
        ids=[
            "no-folder",
            "no-root",
            "unknown-root",
            "unknown-token",
            "version-token",
            "frame-token",
            "dot-dot",
            "drive",
            "backslash",
            "too-long",
        ],
    )
    def test_a_bad_value_is_refused_with_its_reason(
        self, project, root, producer, body, field, says
    ):
        response = self._patch(producer, project, **body)

        assert response.status_code == 400, response.content
        assert says in str(response.json()), response.json()
        assert field in str(response.json())

    def test_a_retired_root_cannot_be_chosen_but_a_stored_one_survives_other_writes(
        self, project, root, producer
    ):
        _set(project)
        root.is_active = False
        root.save()

        assert self._patch(producer, project, work_root="PROJECTS").status_code == 400
        assert self._patch(producer, project, work_folder="{project}/{shot}").status_code == 200

    def test_without_project_update_it_cannot_be_set(self, project, root, artist):
        response = self._patch(artist, project, work_root="PROJECTS", work_folder=PATTERN)

        assert response.status_code == 403
        project.refresh_from_db()
        assert project.work_root == ""

    def test_a_vendor_member_does_not_read_the_pattern(self, project, root):
        _set(project)
        vendor = _member(project, "artist", vendor_id="V1")

        seen = _api(vendor).get(f"/api/v1/projects/{project.pk}/").json()
        assert "work_root" not in seen and "work_folder" not in seen
