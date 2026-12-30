"""
CR-111: one Muster sync, and the connection test, with a stand-in client (no farm, no network).
"""

from __future__ import annotations

from typing import Any

import pytest
from django.core.cache import cache
from django.test import override_settings

from apps.identity.models import ExternalIdentity
from apps.identity.tests.factories import UserFactory
from apps.production.tests.factories import (
    ProjectFactory,
    SequenceFactory,
    ShotFactory,
    TaskFactory,
)
from apps.rendering.constants.status import LinkRule, RenderJobStatus
from apps.rendering.models import MusterConfiguration, RenderJob
from apps.rendering.services import secret
from apps.rendering.services.muster_client import REASONS, MusterFault
from apps.rendering.services.sync import MusterSyncService
from apps.rendering.tasks import sync as sync_task
from apps.rendering.tests.conftest import LATER, SEEN

pytestmark = pytest.mark.django_db

SCENE = "/ASE/01prj/GRO/prod/shotpub/100/0230/lit_scene/source/gro_100_0230_lit_v003.ma"


def _entry(job_id: int, **fields: Any) -> dict[str, Any]:
    """A queue entry as the Dispatcher lists it: a GRO lighting render of shot 100/0230 by first.last."""
    return {
        "jobId": job_id,
        "jobName": f"gro_100_0230_lit_scene_v003_1001_1050_first.last_left_bty_{job_id}",
        "templateId": 104,
        "objectType": 0,
        "packetType": 1,
        "project": "GRO",
        "shot": "gro/100/0230/Lighting",
        "owner": "admin",
        "status": 2,
        "progress": 40.4,
        "isPaused": False,
        "creationTime": 1798600000,
        "startingTime": 1798600100,
        "endingTime": 0,
        **fields,
    }


def _attributes(scene=SCENE, first="1001", last="1050"):
    return {
        "job_file": {"value": scene, "state": True},
        "start_frame": {"value": first, "state": True},
        "end_frame": {"value": last, "state": True},
    }


FOLDER = {"jobId": 1, "jobName": "Delete", "objectType": 1, "packetType": 1, "project": ""}


class FakeClient:
    def __init__(self, queue, attributes=None, fail: str | None = None, fail_at: str = "sign_in"):
        self.queue = queue
        self.attribute_rows = attributes or {}
        self.fail, self.fail_at = fail, fail_at
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _call(self, name, **params):
        self.calls.append((name, params))
        if self.fail and name == self.fail_at:
            raise MusterFault(self.fail)

    def sign_in(self):
        self._call("sign_in")

    def templates(self):
        self._call("templates")
        return {104: "MayaRenderTestEnvFrames"}

    def jobs(self, *, top=None):
        self._call("jobs", top=top)
        return self.queue[:top] if top else list(self.queue)

    def attributes(self, *, skip, top):
        self._call("attributes", skip=skip, top=top)
        ids = {str(entry["jobId"]) for entry in self.queue[skip : skip + top]}
        return {key: value for key, value in self.attribute_rows.items() if key in ids}


@pytest.fixture
def config():
    config, _ = MusterConfiguration.objects.update_or_create(
        pk=1,
        defaults={
            "enabled": True,
            "base_url": "http://192.168.1.33:9890",
            "username": "studiohub",
            "password": secret.encrypt("x"),
            "projects": ["GRO"],
            "last_tested_at": SEEN,
        },
    )
    return config


@pytest.fixture
def gro():
    project = ProjectFactory.create(code="GRO")
    sequence = SequenceFactory.create(project=project, code="GRO_100", name="100")
    shot = ShotFactory.create(project=project, code="GRO_100_0230", name="0230", sequence=sequence)
    task = TaskFactory.create(
        project=project,
        code="GRO_100_0230_LGT",
        shot=shot,
        entity_type="Shot",
        entity_id=str(shot.pk),
        department="Lighting",
    )
    artist = UserFactory.create()
    ExternalIdentity.objects.create(user=artist, subject="uid-first.last", username="first.last")
    return {"project": project, "task": task, "artist": artist}


def _run(client, now=SEEN):
    return MusterSyncService.run(now=now, client_factory=lambda _config: client)


class TestSync:
    def test_nothing_happens_while_the_sync_is_off(self, config):
        MusterConfiguration.objects.filter(pk=1).update(enabled=False)
        client = FakeClient([_entry(10)])

        assert _run(client) is None
        assert client.calls == [] and not RenderJob.objects.exists()

    def test_a_new_job_is_kept_with_its_details_linked_and_owned(self, config, gro):
        client = FakeClient([FOLDER, _entry(10)], {"10": _attributes()})

        outcome = _run(client)

        assert outcome == {
            "created": 1,
            "updated": 0,
            "removed": 0,
            "linked": 1,
            "kept": 1,
            "details_read": 1,
        }
        job = RenderJob.objects.get()
        assert (job.external_id, job.status, job.farm_status, job.progress) == (
            "10",
            RenderJobStatus.RUNNING,
            "in progress",
            40,
        )
        assert (job.scene_file, job.first_frame, job.last_frame, job.template) == (
            SCENE,
            1001,
            1050,
            "MayaRenderTestEnvFrames",
        )
        assert (job.project_id, job.task_id, job.link_rule) == (
            gro["project"].pk,
            gro["task"].pk,
            LinkRule.FARM_SHOT,
        )
        assert (job.owner_name, job.owner_id) == ("first.last", gro["artist"].pk)
        # Details only from the first job StudioHub does not have: position 1, to the end.
        assert ("attributes", {"skip": 1, "top": 1}) in client.calls

    def test_a_job_already_kept_is_read_without_details_and_keeps_them(self, config, gro):
        _run(FakeClient([_entry(10)], {"10": _attributes()}))
        client = FakeClient([_entry(10, status=1024, progress=100, endingTime=1798600900)])

        outcome = _run(client, now=LATER)

        assert [name for name, _ in client.calls] == ["sign_in", "templates", "jobs"]
        assert outcome is not None and outcome["updated"] == 1 and outcome["details_read"] == 0
        job = RenderJob.objects.get()
        assert (job.status, job.progress, job.scene_file, job.first_frame) == (
            RenderJobStatus.COMPLETED,
            100,
            SCENE,
            1001,
        )
        assert job.finished_at is not None and job.last_seen_at == LATER

    def test_details_are_read_from_the_first_new_job_only(self, config, gro):
        _run(FakeClient([_entry(10)], {"10": _attributes()}))
        client = FakeClient(
            [_entry(10), _entry(11, project="G63"), _entry(12), _entry(13)],
            {"12": _attributes(), "13": _attributes()},
        )

        _run(client, now=LATER)

        assert ("attributes", {"skip": 2, "top": 2}) in client.calls
        assert set(RenderJob.objects.values_list("external_id", flat=True)) == {"10", "12", "13"}

    def test_other_projects_command_jobs_and_folders_are_never_kept(self, config, gro):
        queue = [
            FOLDER,
            _entry(20, project="G63", shot="g63/SADA/0210/Lighting"),
            _entry(21, packetType=8, templateId=103, jobName="130_0230_copy_render"),
            _entry(22, project="", jobName="gro_shot_100_0230_previz_lyt_first.last", shot=""),
        ]

        _run(FakeClient(queue, {"20": _attributes(), "21": {}, "22": _attributes()}))

        assert list(RenderJob.objects.values_list("external_id", "farm_department")) == [
            ("22", "previz")
        ]

    def test_a_new_job_the_details_answer_left_out_waits_for_the_next_sync(self, config, gro):
        client = FakeClient([_entry(10), _entry(11)], {"11": _attributes()})

        outcome = _run(client)

        assert outcome is not None and outcome["kept"] == 1
        assert list(RenderJob.objects.values_list("external_id", flat=True)) == ["11"]

    def test_a_job_the_farm_no_longer_lists_is_marked_removed(self, config, gro):
        _run(FakeClient([_entry(10), _entry(11)], {"10": _attributes(), "11": _attributes()}))

        _run(FakeClient([_entry(11)]), now=LATER)

        assert RenderJob.objects.get(external_id="10").removed_at == LATER
        assert RenderJob.objects.get(external_id="11").removed_at is None

    def test_a_success_records_when_and_clears_the_last_error(self, config, gro):
        MusterConfiguration.objects.filter(pk=1).update(last_sync_error="old")

        _run(FakeClient([_entry(10)], {"10": _attributes()}))

        config.refresh_from_db()
        assert (config.last_synced_at, config.last_sync_error) == (SEEN, "")

    @pytest.mark.parametrize("fail_at", ["sign_in", "templates", "jobs", "attributes"])
    def test_a_failure_writes_no_job_and_says_why(self, config, gro, fail_at):
        _run(FakeClient([_entry(10)], {"10": _attributes()}))
        client = FakeClient(
            [_entry(11)], {"11": _attributes()}, fail="unreachable", fail_at=fail_at
        )

        assert _run(client, now=LATER) == {"error": "unreachable"}

        config.refresh_from_db()
        assert (config.last_sync_error, config.last_synced_at) == (REASONS["unreachable"], SEEN)
        assert list(RenderJob.objects.values_list("external_id", "removed_at")) == [("10", None)]

    def test_an_empty_queue_while_jobs_are_kept_is_a_bad_answer_not_every_job_removed(
        self, config, gro
    ):
        _run(FakeClient([_entry(10)], {"10": _attributes()}))

        assert _run(FakeClient([]), now=LATER) == {"error": "bad_answer"}
        assert RenderJob.objects.get().removed_at is None

    @override_settings(RENDER_FARM_ENCRYPTION_KEYS=())
    def test_a_password_that_cannot_be_read_is_an_error_not_a_crash(self, config):
        assert MusterSyncService.run(now=SEEN) == {"error": "secret_unavailable"}

        config.refresh_from_db()
        assert "RENDER_FARM_ENCRYPTION_KEY" in config.last_sync_error


class TestConnectionTest:
    def test_settings_must_be_saved_first(self):
        assert MusterSyncService.test_connection()["ok"] is False

    def test_a_pass_is_remembered(self, config):
        MusterConfiguration.objects.filter(pk=1).update(last_tested_at=None)
        client = FakeClient([_entry(10)])

        answer = MusterSyncService.test_connection(client_factory=lambda _config: client)

        assert answer["ok"] is True and "tested_at" in answer
        assert ("jobs", {"top": 1}) in client.calls
        assert MusterConfiguration.objects.get().last_tested_at is not None

    def test_a_failure_says_why_and_forgets_the_last_pass(self, config):
        client = FakeClient([], fail="sign_in_refused")

        answer = MusterSyncService.test_connection(client_factory=lambda _config: client)

        assert answer == {
            "ok": False,
            "reason": "sign_in_refused",
            "detail": REASONS["sign_in_refused"],
        }
        assert MusterConfiguration.objects.get().last_tested_at is None


class TestBeatTask:
    def test_a_sync_still_running_is_not_started_twice(self, config, monkeypatch):
        calls = []
        monkeypatch.setattr(MusterSyncService, "run", classmethod(lambda cls: calls.append(1)))
        _ = cache.add(sync_task.LOCK_KEY, "1", timeout=60)
        try:
            assert sync_task.sync_muster() is None
            assert calls == []
        finally:
            cache.delete(sync_task.LOCK_KEY)

        _ = sync_task.sync_muster()

        assert calls == [1] and cache.get(sync_task.LOCK_KEY) is None
