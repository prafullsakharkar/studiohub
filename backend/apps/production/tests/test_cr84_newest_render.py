"""
CR-84: ``GET tasks/{id}/renders/`` lists the renders waiting in the task's folder under the review folder
(``Project.render_folder``), the newest first, for the assignee (docs/production DECISIONS D-60, CONTRACTS C-116).
"""

from __future__ import annotations

import json
import os

import pytest
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import Project, ProjectMembership
from apps.production.services import render_listing
from apps.production.tests.factories import (
    AssetFactory,
    ProjectFactory,
    SequenceFactory,
    ShotFactory,
    TaskFactory,
)

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
FOLDER = "shows/cre84/renders"
PATTERN = "{sequence}/{shot}/{department}"
T0 = 1_700_000_000


def _member(project, role="artist", **extra):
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


@pytest.fixture
def studio(tmp_path, settings):
    root = tmp_path / "studio"
    root.mkdir()
    settings.PUBLISHING_STORAGE_MOUNTS = {"STUDIO": str(root)}
    settings.REVIEW_MEDIA_ENABLED = True
    return root


@pytest.fixture
def project(studio):
    project = ProjectFactory.create(code="CRE84")
    Project.objects.filter(pk=project.pk).update(
        review_source_root="STUDIO", review_source_folder=FOLDER, render_folder=PATTERN
    )
    return Project.objects.get(pk=project.pk)


@pytest.fixture
def artist(project):
    return _member(project)


@pytest.fixture
def task(project, artist):
    sequence = SequenceFactory.create(project=project, code="SQ010", name="Opening")
    shot = ShotFactory.create(project=project, code="SH0010", sequence=sequence)
    return TaskFactory.create(
        project=project, code="SH0010_COMP", shot=shot, department="Compositing", assignee=artist
    )


@pytest.fixture
def folder(studio):
    path = studio / FOLDER / "SQ010" / "SH0010" / "Compositing"
    path.mkdir(parents=True)
    return path


def _file(path, when=T0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    os.utime(path, (when, when))
    return path


def _renders(user, task, status=200):
    response = _api(user).get(f"/api/v1/tasks/{task.pk}/renders/")
    assert response.status_code == status, response.content
    return response.json()


class TestListing:
    def test_the_newest_first_movies_stills_and_sequences(self, artist, task, folder, tmp_path):
        _file(folder / "v001" / "sh0010_comp_v001.mov", T0)
        for frame in range(1001, 1049):
            _file(folder / "v002" / f"sh0010_comp_v002.{frame}.exr", T0 + 100 + frame)
        _file(folder / "v002" / "contact.png", T0 + 50)

        body = _renders(artist, task)

        assert (body["available"], body["truncated"]) == (True, False)
        assert body["renders"] == [
            {
                "path": "SQ010/SH0010/Compositing/v002/sh0010_comp_v002.%04d.exr",
                "name": "sh0010_comp_v002.%04d.exr",
                "kind": "sequence",
                "first_frame": 1001,
                "last_frame": 1048,
                "frames": 48,
                "missing": 0,
                "modified_at": "2023-11-14T22:32:28Z",  # its newest frame's
            },
            {
                "path": "SQ010/SH0010/Compositing/v002/contact.png",
                "name": "contact.png",
                "kind": "still",
                "first_frame": None,
                "last_frame": None,
                "frames": None,
                "missing": None,
                "modified_at": "2023-11-14T22:14:10Z",
            },
            {
                "path": "SQ010/SH0010/Compositing/v001/sh0010_comp_v001.mov",
                "name": "sh0010_comp_v001.mov",
                "kind": "movie",
                "first_frame": None,
                "last_frame": None,
                "frames": None,
                "missing": None,
                "modified_at": "2023-11-14T22:13:20Z",
            },
        ]
        assert str(tmp_path) not in json.dumps(body)

    def test_frames_missing_in_between_are_counted_and_padding_and_separators_kept(
        self, artist, task, folder
    ):
        for frame in (1, 2, 3, 7):
            _file(folder / f"plate_{frame:06d}.dpx")
        for frame in (10, 11):
            _file(folder / f"key-{frame}.png")

        renders = {r["name"]: r for r in _renders(artist, task)["renders"]}

        assert (
            renders["plate_%06d.dpx"]["first_frame"],
            renders["plate_%06d.dpx"]["last_frame"],
        ) == (1, 7)
        assert (renders["plate_%06d.dpx"]["frames"], renders["plate_%06d.dpx"]["missing"]) == (4, 3)
        assert renders["key-%02d.png"]["frames"] == 2

    def test_a_sequence_is_as_new_as_its_newest_frame_wherever_it_lies(self, artist, task, folder):
        _file(folder / "re_1001.exr", T0)
        _file(folder / "re_1002.exr", T0 + 500)  # a frame rendered again
        _file(folder / "re_1003.exr", T0 + 10)
        _file(folder / "take.mov", T0 + 100)

        assert [r["name"] for r in _renders(artist, task)["renders"]] == ["re_%04d.exr", "take.mov"]

    def test_numbered_movies_and_stills_of_no_frame_format_stay_files(self, artist, task, folder):
        _file(folder / "take_001.mov", T0 + 1)
        _file(folder / "take_002.mov", T0 + 2)

        renders = _renders(artist, task)["renders"]
        assert [(r["name"], r["kind"]) for r in renders] == [
            ("take_002.mov", "movie"),
            ("take_001.mov", "movie"),
        ]

    def test_what_the_worker_cannot_read_is_left_out(self, artist, task, folder):
        for name in ("comp.nk", "notes.txt", "beauty.exr", "cache.abc", "README"):
            _file(
                folder / name
            )  # an EXR without a frame number is no sequence, and no still the worker reads

        assert _renders(artist, task)["renders"] == []

    def test_at_most_ten(self, artist, task, folder):
        for i in range(12):
            _file(folder / f"take{i:02d}.mov", T0 + i)

        renders = _renders(artist, task)["renders"]
        assert [r["name"] for r in renders] == [f"take{i:02d}.mov" for i in range(11, 1, -1)]

    def test_three_levels_down_and_no_further(self, artist, task, folder):
        _file(folder / "a" / "b" / "c" / "deep.mov")
        _file(folder / "a" / "b" / "c" / "d" / "deeper.mov")

        body = _renders(artist, task)
        assert [r["name"] for r in body["renders"]] == ["deep.mov"]
        assert body["truncated"] is True

    def test_the_entry_limit_cuts_the_listing(self, artist, task, folder, monkeypatch):
        monkeypatch.setattr(render_listing, "MAX_ENTRIES", 3)
        for i in range(5):
            _file(folder / f"take{i}.mov")

        body = _renders(artist, task)
        assert (len(body["renders"]), body["truncated"]) == (3, True)

    def test_a_folder_that_does_not_exist_has_no_renders(self, artist, task):
        assert _renders(artist, task) == {"available": True, "truncated": False, "renders": []}

    def test_links_leading_out_of_the_root_are_not_followed(
        self, artist, task, folder, studio, tmp_path
    ):
        outside = tmp_path / "outside"
        _file(outside / "secret.mov")
        _file(outside / "dir" / "inner.mov")
        os.symlink(outside / "secret.mov", folder / "escape.mov")
        os.symlink(outside / "dir", folder / "escaped_dir")
        _file(studio / "elsewhere" / "inside.mov")
        os.symlink(studio / "elsewhere" / "inside.mov", folder / "linked.mov")
        os.symlink(studio / "elsewhere", folder / "linked_dir")

        names = [r["name"] for r in _renders(artist, task)["renders"]]
        assert names == [
            "linked.mov"
        ]  # a link to a file on the root is kept; a linked folder is never entered


class TestAvailable:
    def _off(self, user, task):
        assert _renders(user, task) == {"available": False, "truncated": False, "renders": []}

    def test_review_media_off(self, artist, task, folder, settings):
        _file(folder / "take.mov")
        settings.REVIEW_MEDIA_ENABLED = False
        self._off(artist, task)

    @pytest.mark.parametrize(
        "change",
        [{"render_folder": ""}, {"review_source_folder": ""}, {"review_source_root": "ARCHIVE"}],
        ids=["no-render-folder", "no-review-folder", "root-not-read"],
    )
    def test_without_a_folder_to_read(self, project, artist, task, folder, change):
        _file(folder / "take.mov")
        Project.objects.filter(pk=project.pk).update(**change)
        self._off(artist, task)

    def test_a_code_missing_on_the_task(self, project, artist):
        asset = AssetFactory.create(project=project, code="DRAGON")
        on_asset = TaskFactory.create(
            project=project, code="DRAGON_LOOK", asset=asset, department="Lookdev", assignee=artist
        )
        self._off(artist, on_asset)  # the pattern names a sequence and a shot


class TestWho:
    def test_only_the_assignee(self, project, task):
        other = _member(project)
        lead = _member(project, "lead-artist")

        for user in (other, lead):
            assert _renders(user, task, 403)["error"]["code"] == "not_your_task"

    def test_without_the_rights_to_submit(self, project, task, artist):
        viewer = UserFactory.create()
        grant_permissions(viewer, "task.view", "project.view")
        ProjectMembership.objects.create(
            user=viewer, project=project, status="active", role="Artist"
        )
        task.assignee = viewer
        task.save()

        _renders(viewer, task, 403)


class TestSettingIt:
    def _patch(self, user, project, **body):
        return _api(user).patch(f"/api/v1/projects/{project.pk}/", body, format="json")

    def test_a_producer_sets_it_and_only_those_who_see_the_review_folder_read_it(
        self, project, artist
    ):
        producer = _member(project, "production-admin")

        response = self._patch(producer, project, render_folder=" /{sequence}/{shot}/ ")
        assert response.status_code == 200, response.content
        assert response.json()["render_folder"] == "{sequence}/{shot}"
        assert "render_folder" not in _api(artist).get(f"/api/v1/projects/{project.pk}/").json()
        vendor = _member(project, "production-admin", vendor_id="V1")
        assert "render_folder" not in _api(vendor).get(f"/api/v1/projects/{project.pk}/").json()

    @pytest.mark.parametrize(
        ("folder", "says"),
        [
            ("{shot}/v{version:03}", "codes only"),
            ("{shot}/{colour}", "Unknown token"),
            ("{shot}/../x", "valid folder"),
        ],
        ids=["version-token", "unknown-token", "dot-dot"],
    )
    def test_a_bad_pattern_is_refused(self, project, folder, says):
        producer = _member(project, "production-admin")

        response = self._patch(producer, project, render_folder=folder)
        assert response.status_code == 400, response.content
        assert says in str(response.json()["render_folder"])

    def test_blank_switches_it_off(self, project):
        producer = _member(project, "production-admin")

        assert self._patch(producer, project, render_folder="").status_code == 200
        project.refresh_from_db()
        assert project.render_folder == ""
