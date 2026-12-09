"""
CR-77: submitting a task's work for review from an image sequence or a render in the project's review
folder, as well as from an uploaded file (``POST tasks/{id}/submit/``); docs/production DECISIONS D-53,
CONTRACTS C-106 and C-107.

One source per request. The version, the task's move and the default reviewer are made as for a file
(CR-72, CR-75); the sequence's frames follow on the opened row's routes (C-RP-31); a path is read
from the project's review folder with the version page's rules (C-RP-48).
"""

from __future__ import annotations

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.production.api.serializers.review_media import NO_SOURCE
from apps.production.models import ProjectDefaultReviewer, ReviewMedia, Version
from apps.production.services import review_media as media_module
from apps.production.tests.factories import ProjectFactory, ShotFactory
from apps.production.tests.test_cr72_dailies import MOV, _api, _role, _status, _task

pytestmark = pytest.mark.django_db

ROOT = "STUDIO"
FOLDER = "shows/sub/renders"
MOVIE = "sh010/comp/v003/sh010_comp_v003.mov"
PATTERN = "sh010/comp/v003/sh010_comp_v003.%04d.exr"
EXR = b"\x76\x2f\x31\x01\x02\x00\x00\x00" + b"\x00" * 8
SEQUENCE = {"name": "sh010_comp", "extension": "exr", "first_frame": 1001, "last_frame": 1002}


@pytest.fixture
def studio(tmp_path, settings):
    folder = tmp_path / "studio"
    (folder / FOLDER).mkdir(parents=True)
    settings.PUBLISHING_STORAGE_MOUNTS = {ROOT: str(folder)}
    return folder


@pytest.fixture
def queued(settings, tmp_path, monkeypatch):
    settings.MEDIA_ROOT = tmp_path / "media"
    (tmp_path / "media").mkdir()
    settings.REVIEW_MEDIA_ENABLED = True
    calls: list[str] = []
    monkeypatch.setattr(media_module, "enqueue", lambda pk: calls.append(str(pk)))
    return calls


@pytest.fixture
def project(studio):
    return ProjectFactory.create(
        code="SUBMIT", review_source_root=ROOT, review_source_folder=FOLDER
    )


@pytest.fixture
def artist(project):
    return _role(project, "artist")


@pytest.fixture
def reviewer(project):
    """The project-wide default reviewer (CR-75): a submit fills an empty reviewer with them."""
    person = _role(project, "vfx-supervisor")
    ProjectDefaultReviewer.objects.create(project=project, task_type=None, reviewer=person)
    return person


def _submit(user, task, **body):
    return _api(user).post(f"/api/v1/tasks/{task.pk}/submit/", body, format="multipart")


def _nothing_left(task, status="In Progress"):
    assert not Version.all_objects.exists()
    assert not ReviewMedia.objects.exists()
    assert _status(task) == (status,)


class TestSequence:
    def test_makes_the_version_moves_the_task_and_opens_the_upload(
        self, project, artist, reviewer, queued
    ):
        shot = ShotFactory.create(project=project)
        task = _task(project, "In Progress", assignee=artist, shot=shot, reviewer=None)

        answer = _submit(artist, task, notes="Comp v3", **SEQUENCE)

        assert answer.status_code == 202, answer.content
        version = Version.objects.get()
        assert (version.task, version.artist, version.status, version.notes) == (
            task,
            artist,
            "Pending Review",
            "Comp v3",
        )
        assert _status(task) == ("Pending Review",)
        task.refresh_from_db()
        assert task.reviewer == reviewer
        row = ReviewMedia.objects.get()
        assert (row.version, row.kind, row.status) == (version, "sequence", "uploading")
        assert (row.sequence_name, row.first_frame, row.last_frame) == ("sh010_comp", 1001, 1002)
        job = answer.json()["review_media_job"]
        assert (job["id"], job["status"]) == (str(row.pk), "uploading")
        assert queued == []  # nothing to make until the frames are in

    def test_the_artist_sends_the_frames_and_completes_it(
        self, project, artist, queued, django_capture_on_commit_callbacks
    ):
        task = _task(project, "Retake", assignee=artist)
        job = _submit(artist, task, **SEQUENCE).json()["review_media_job"]
        api = _api(artist)

        sent = api.post(
            f"/api/v1/review-media/{job['id']}/frames/",
            {
                "frames": [
                    SimpleUploadedFile(f"sh010_comp.{n}.exr", EXR + b"\x00" * 64)
                    for n in (1001, 1002)
                ]
            },
            format="multipart",
        )
        with django_capture_on_commit_callbacks(execute=True):
            done = api.post(f"/api/v1/review-media/{job['id']}/complete/")

        assert sent.status_code == 200, sent.content
        assert done.status_code == 202, done.content
        assert done.json()["status"] == "queued"
        assert queued == [job["id"]]

    @pytest.mark.parametrize(
        ("body", "field"),
        [
            ({"extension": "txt"}, "extension"),
            ({"name": "a/b"}, "name"),
            ({"first_frame": 1002, "last_frame": 1001}, "last_frame"),
            ({"first_frame": -1}, "first_frame"),
            ({"color_space": "No Such Space"}, "color_space"),
        ],
    )
    def test_a_refused_sequence_leaves_nothing(self, project, artist, queued, body, field):
        task = _task(project, "In Progress", assignee=artist)

        answer = _submit(artist, task, **{**SEQUENCE, **body})

        assert answer.status_code == 400, answer.content
        assert field in answer.json(), answer.json()
        _nothing_left(task)

    def test_too_many_frames_leaves_nothing(self, project, artist, queued, settings):
        settings.REVIEW_MEDIA_MAX_FRAMES = 10
        task = _task(project, "In Progress", assignee=artist)

        answer = _submit(artist, task, **{**SEQUENCE, "last_frame": 1011})

        assert answer.status_code == 400
        assert "last_frame" in answer.json()
        _nothing_left(task)

    def test_a_sequence_needs_every_field(self, project, artist, queued):
        task = _task(project, "In Progress", assignee=artist)

        answer = _submit(artist, task, name="sh010_comp")

        assert answer.status_code == 400
        assert set(answer.json()) >= {"extension", "first_frame", "last_frame"}
        _nothing_left(task)

    def test_only_the_assignee(self, project, artist, queued):
        task = _task(project, "In Progress", assignee=artist)
        other = _role(project, "artist")

        assert _submit(other, task, **SEQUENCE).status_code == 403
        _nothing_left(task)

    def test_an_approved_task_takes_no_new_work(self, project, artist, queued):
        task = _task(project, "Approved", assignee=artist)

        answer = _submit(artist, task, **SEQUENCE)

        assert answer.status_code == 400
        _nothing_left(task, "Approved")


class TestStorage:
    def test_a_movie_in_the_review_folder(self, project, artist, reviewer, queued):
        task = _task(project, "In Progress", assignee=artist, reviewer=None)

        answer = _submit(artist, task, path=MOVIE, color_space="ACEScg")

        assert answer.status_code == 202, answer.content
        version = Version.objects.get()
        row = ReviewMedia.objects.get()
        assert (row.version, row.kind, row.color_space) == (version, "movie", "ACEScg")
        assert (row.storage_root, row.storage_path) == (ROOT, f"{FOLDER}/{MOVIE}")
        assert _status(task) == ("Pending Review",)
        task.refresh_from_db()
        assert task.reviewer == reviewer
        assert answer.json()["review_media_job"]["id"] == str(row.pk)
        assert FOLDER not in answer.content.decode()

    def test_a_frame_pattern_with_its_range(self, project, artist, queued):
        task = _task(project, "In Progress", assignee=artist)

        answer = _submit(artist, task, path=PATTERN, first_frame=1001, last_frame=1002)

        assert answer.status_code == 202, answer.content
        row = ReviewMedia.objects.get()
        assert (row.kind, row.first_frame, row.last_frame) == ("sequence", 1001, 1002)

    @pytest.mark.parametrize(
        ("body", "field"),
        [
            ({"path": "../other/x.mov"}, "path"),
            ({"path": "sh010/x.txt"}, "path"),
            ({"path": PATTERN}, "first_frame"),
            ({"path": MOVIE, "first_frame": 1, "last_frame": 2}, "path"),
        ],
    )
    def test_a_refused_path_leaves_nothing_and_names_no_directory(
        self, project, artist, queued, body, field
    ):
        task = _task(project, "In Progress", assignee=artist)

        answer = _submit(artist, task, **body)

        assert answer.status_code == 400, answer.content
        assert field in answer.json(), answer.json()
        assert FOLDER not in answer.content.decode() and "studio" not in answer.content.decode()
        _nothing_left(task)

    def test_a_project_without_a_review_folder(self, project, artist, queued):
        project.review_source_root = project.review_source_folder = ""
        project.save(update_fields=["review_source_root", "review_source_folder"])
        task = _task(project, "In Progress", assignee=artist)

        answer = _submit(artist, task, path=MOVIE)

        assert answer.status_code == 400
        assert answer.json()["path"] == ["This project has no review folder on studio storage."]
        _nothing_left(task)

    def test_switched_off(self, project, artist, queued, settings):
        settings.REVIEW_MEDIA_ENABLED = False
        task = _task(project, "In Progress", assignee=artist)

        assert _submit(artist, task, path=MOVIE).status_code == 409
        _nothing_left(task)


class TestOneSource:
    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"notes": "nothing"},
            {"path": MOVIE, **SEQUENCE},
            {"file": "upload", "path": MOVIE},
            {"file": "upload", **SEQUENCE},
            {"file": "upload", "extension": "exr"},
        ],
        ids=[
            "none",
            "notes-only",
            "path-and-sequence",
            "file-and-path",
            "file-and-sequence",
            "file-and-extension",
        ],
    )
    def test_none_or_more_than_one_is_refused(self, project, artist, queued, body):
        task = _task(project, "In Progress", assignee=artist)
        if body.get("file") == "upload":
            body = {**body, "file": SimpleUploadedFile("clip.mov", MOV)}

        answer = _submit(artist, task, **body)

        assert answer.status_code == 400
        assert answer.json()["detail"] == [NO_SOURCE]
        _nothing_left(task)

    def test_a_file_takes_no_frame_range(self, project, artist, queued):
        task = _task(project, "In Progress", assignee=artist)

        answer = _submit(
            artist, task, file=SimpleUploadedFile("clip.mov", MOV), first_frame=1, last_frame=2
        )

        assert answer.status_code == 400
        assert "first_frame" in answer.json()
        _nothing_left(task)

    def test_a_file_alone_is_as_before(self, project, artist, queued):
        task = _task(project, "In Progress", assignee=artist)

        answer = _submit(artist, task, file=SimpleUploadedFile("clip.mov", MOV))

        assert answer.status_code == 202, answer.content
        assert ReviewMedia.objects.get().kind == "movie"
        assert _status(task) == ("Pending Review",)
