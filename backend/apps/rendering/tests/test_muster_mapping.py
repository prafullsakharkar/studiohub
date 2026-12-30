"""
Muster's queue entries in StudioHub's words (docs/sync CR-111, amended 2026-12-30), pinned to the answers captured
from the studio's Dispatcher in ``docs/sync/samples/rendering/``.
"""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from apps.rendering.constants.status import RenderJobStatus
from apps.rendering.services import muster_mapping as m

SAMPLES = Path(__file__).resolve().parents[4] / "docs" / "sync" / "samples" / "rendering"


def _answer(name):
    return json.loads((SAMPLES / name).read_text())["answer"]["ResponseData"]


QUEUE = {str(job["jobId"]): job for job in _answer("queue_list.json")["queue"]}
ATTRIBUTES = {
    str(row["jobId"]): row["attributes"] for row in _answer("queue_attributes.json")["queue"]
}
TEMPLATES = {row["id"]: row["name"] for row in _answer("templates_list.json")["templates"]}


def _by_name(start):
    return next(job for job in QUEUE.values() if job["jobName"].startswith(start))


GRO = frozenset({"GRO"})


class TestWhichJobs:
    def test_the_gro_render_jobs_of_the_capture_are_followed_and_nothing_else(self):
        followed = {job["jobName"] for job in QUEUE.values() if m.follows(job, GRO)}

        assert followed == {
            "gro_shot_140_0180_previz_lyt_artist.dd",
            "gro_130_0050_lit_scene_chars_ch_source_v003_1001_1074_artist.ff_left_char12_bty",
            "gro_130_0010_lit_scene_chars_ch_source_v017_1001_1001_artist.ff_left_char11_bty",
            "gro_231_0020_lit_scene_chars_ch_source_v002_1001_1052_artist.ii_left_char01_shdwBty",
        }

    @pytest.mark.parametrize("name", ["130_0230_copy_render", "gro_253_0230_sct_mov_render"])
    def test_a_command_job_of_the_project_is_not_a_render_job(self, name):
        # The copy jobs, and the Scout step's movie jobs, run the command template (packetType 8), not frames.
        command = _by_name(name)

        assert command["project"] == "GRO" and command["packetType"] == 8
        assert not m.follows(command, GRO)

    def test_a_folder_is_not_a_job(self):
        folder = next(job for job in QUEUE.values() if job["objectType"] == 1)

        assert not m.follows(folder, GRO) and not m.is_render(folder)

    def test_a_job_without_a_project_is_followed_by_its_name(self):
        previz = _by_name("gro_shot_")

        assert previz["project"] == ""
        assert m.follows(previz, GRO)
        assert not m.follows({**previz, "jobName": "gross_render"}, GRO)

    def test_another_project_is_followed_only_when_named(self):
        other = _by_name(
            "g63_SADA_0210_lit_scene_chars_spec_source_v003_1001_1067_artist.jj_left_fog03"
        )

        assert not m.follows(other, GRO)
        assert m.follows(other, frozenset({"GRO", "G63"}))


class TestStatus:
    @pytest.mark.parametrize(
        ("code", "status", "words"),
        [
            (1, RenderJobStatus.QUEUED, "idle"),
            (2, RenderJobStatus.RUNNING, "in progress"),
            (4, RenderJobStatus.RUNNING, "in progress, warnings"),
            (8, RenderJobStatus.FAILED, "in progress, errors"),
            (1024, RenderJobStatus.COMPLETED, "completed"),
            (2048, RenderJobStatus.COMPLETED, "completed, warnings"),
            (4096, RenderJobStatus.FAILED, "completed, errors"),
        ],
    )
    def test_each_status_the_studio_queue_holds(self, code, status, words):
        assert m.status_of(code, False) == (status, words)

    def test_every_status_of_the_capture_is_known(self):
        assert {job["status"] for job in QUEUE.values()} <= set(m.STATUSES)

    def test_a_paused_job_that_waits_or_runs_is_paused(self):
        assert m.status_of(1, True) == (RenderJobStatus.PAUSED, "idle, paused")
        assert m.status_of(2, True) == (RenderJobStatus.PAUSED, "in progress, paused")

    def test_a_paused_job_that_finished_or_failed_keeps_its_status(self):
        assert m.status_of(1024, True) == (RenderJobStatus.COMPLETED, "completed")
        assert m.status_of(8, True) == (RenderJobStatus.FAILED, "in progress, errors")

    def test_an_unknown_status_is_other_with_its_number(self):
        assert m.status_of(16384, False) == (RenderJobStatus.OTHER, "status 16384")
        assert m.status_of("2", False) == (RenderJobStatus.OTHER, "status unknown")


class TestCodes:
    def test_the_shot_field_names_project_sequence_shot_and_step(self):
        job = _by_name("gro_130_0050_lit")

        assert job["shot"] == "gro/130/0050/Lighting"
        assert m.codes_of(job) == m.FarmCodes("gro", "130", "0050", "Lighting")

    def test_without_a_shot_field_the_name_gives_them(self):
        assert m.codes_of(_by_name("gro_shot_")) == m.FarmCodes("gro", "140", "0180", "previz")
        assert m.codes_of({"jobName": "gro_350_0150A_previz_lyt"}) == m.FarmCodes(
            "gro", "350", "0150A", "previz"
        )

    def test_a_job_that_names_none_gives_blanks_but_a_one_part_shot_field_names_the_project(self):
        assert m.codes_of({"jobName": "least_priority_Redshift", "shot": ""}) == m.FarmCodes()
        assert m.codes_of(_by_name("130_0230_copy_render")) == m.FarmCodes(project="gro")

    def test_the_project_is_muster_s_else_the_one_the_codes_give(self):
        assert m.farm_project(_by_name("gro_shot_")) == "GRO"
        assert m.farm_project(_by_name("gro_130_0050_lit")) == "GRO"


class TestArtist:
    @pytest.mark.parametrize(
        ("name", "artist"),
        [
            (
                "gro_130_0050_lit_scene_chars_ch_source_v003_1001_1074_artist.ff_left_char12_bty",
                "artist.ff",
            ),
            ("gro_shot_140_0180_previz_lyt_artist.dd", "artist.dd"),
            ("hairpinbend-Set-artist.bb-cam_SADA_2650", "artist.bb"),
            ("gro_old_cfx_v002.ma_GRO_test", ""),
            ("gro_sample_scene.ma_render", ""),
            ("least_priority_Redshift", ""),
            ("first.one_then_second.two", "second.two"),
        ],
    )
    def test_the_last_first_dot_last_part_of_the_name(self, name, artist):
        assert m.artist_of(name) == artist


class TestFarmJob:
    def test_a_job_with_its_details(self):
        job = _by_name("gro_231_0020_lit")
        farm_job = m.to_farm_job(job, ATTRIBUTES[str(job["jobId"])], TEMPLATES)

        assert farm_job.external_id == str(job["jobId"])
        assert farm_job.owner_name == "artist.ii"
        assert farm_job.template == "MayaRenderTestEnvFrames"
        assert (farm_job.status, farm_job.progress) == (RenderJobStatus.COMPLETED, 100)
        assert (
            farm_job.farm_project,
            farm_job.farm_sequence,
            farm_job.farm_shot,
            farm_job.farm_department,
        ) == (
            "GRO",
            "231",
            "0020",
            "Lighting",
        )
        assert farm_job.has_details
        assert farm_job.scene_file == (
            "/ASE/01prj/GRO/prod/shotpub/231/0020/lit_scene/chars_ch/source/gro_231_0020_lit_scene_chars_ch_source_v002.ma"
        )
        assert (farm_job.first_frame, farm_job.last_frame) == (1001, 1052)
        assert farm_job.submitted_at == datetime.fromtimestamp(job["creationTime"], UTC)
        assert farm_job.finished_at == datetime.fromtimestamp(job["endingTime"], UTC)

    def test_a_job_read_without_details_says_so(self):
        job = _by_name("gro_130_0050_lit")
        farm_job = m.to_farm_job(job, None, TEMPLATES)

        assert not farm_job.has_details
        assert (farm_job.scene_file, farm_job.first_frame) == ("", None)

    def test_an_unfinished_job_has_not_finished_even_with_an_ending_time(self):
        running = next(job for job in QUEUE.values() if job["status"] == 2 and job["endingTime"])

        assert m.to_farm_job(running, None, TEMPLATES).finished_at is None

    def test_without_an_artist_the_farm_login_is_the_owner(self):
        job = {**_by_name("gro_130_0050_lit"), "jobName": "lighting_render"}

        assert m.to_farm_job(job, None, TEMPLATES).owner_name == job["owner"]

    def test_progress_is_rounded_and_nothing_odd_breaks_it(self):
        job = _by_name("gro_130_0050_lit")

        assert m.to_farm_job({**job, "progress": 63.93}, None, TEMPLATES).progress == 64
        assert m.to_farm_job({**job, "progress": None, "creationTime": 0}, None, {}).progress == 0
        assert m.to_farm_job({**job, "creationTime": 0}, None, {}).submitted_at is None


class TestOutputFolder:
    def test_the_destination_when_it_is_switched_on(self):
        attributes = {"MAYADESTINATION": {"value": "/mnt/render/out", "state": True}}

        assert m.output_folder_of(attributes) == "/mnt/render/out"

    def test_a_destination_switched_off_is_not_the_output(self):
        # As captured: a value left in the field with its box unticked.
        attributes = ATTRIBUTES[str(_by_name("hairpinbend")["jobId"])]

        assert (
            attributes["MAYADESTINATION"]["state"] is False
            and attributes["MAYADESTINATION"]["value"]
        )
        assert m.output_folder_of(attributes) != attributes["MAYADESTINATION"]["value"]

    def test_else_the_folder_of_the_first_image_in_the_frames_mask(self):
        mask = base64.b64encode(
            b"Default\n/mnt/render/SQ/0010/beauty.####.exr\n/mnt/other/x.exr\n"
        ).decode()

        assert (
            m.output_folder_of({"frames_mask": {"value": mask, "state": True}})
            == "/mnt/render/SQ/0010"
        )

    def test_a_destination_that_is_off_or_a_mask_that_is_not_base64_gives_nothing(self):
        assert m.output_folder_of({"MAYADESTINATION": {"value": "/x", "state": False}}) == ""
        assert m.output_folder_of({"frames_mask": {"value": "not base64!", "state": True}}) == ""
