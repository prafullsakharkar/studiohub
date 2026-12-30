"""
CR-111, Q-111-1 (amended 2026-12-30): a farm job is tied to its task by the farm's own project, sequence, shot and
step, then by its scene file under the project's work folder, then by its output under the render folder; codes that
fit no task, or several, tie it to the project only; nothing is guessed.
"""

from __future__ import annotations

import pytest

from apps.masterdata.tests.factories import MasterTaskTypeFactory
from apps.production.models import Project, Shot
from apps.production.tests.factories import (
    ProjectFactory,
    SequenceFactory,
    ShotFactory,
    TaskFactory,
)
from apps.rendering.constants.status import LinkRule
from apps.rendering.services.linking import Link, RenderJobLinker, relative_to

pytestmark = pytest.mark.django_db

SCENE = "P:\\projects\\RND1\\SQ010\\SH0100\\Lighting\\maya\\scenes\\sh0100_lgt_v012.mb"


def _link(scene_file="", output_folder=""):
    return RenderJobLinker().link(scene_file=scene_file, output_folder=output_folder)


class TestRelativeTo:
    def test_windows_paths_ignore_case_and_slashes(self):
        assert relative_to("p:/PROJECTS/RND1/a.mb", "P:\\projects", "windows") == "RND1/a.mb"

    def test_linux_paths_keep_their_case(self):
        assert relative_to("/mnt/Projects/RND1/a.mb", "/mnt/projects", "linux") is None
        assert relative_to("/mnt/projects/RND1/a.mb", "/mnt/projects/", "linux") == "RND1/a.mb"

    def test_a_sibling_folder_with_a_longer_name_is_not_below_the_root(self):
        assert relative_to("/mnt/projects2/RND1/a.mb", "/mnt/projects", "linux") is None


class TestWorkFolder:
    def test_a_windows_scene_in_the_task_folder_names_the_task(self, project, lighting):
        link = _link(scene_file=SCENE)

        assert link is not None
        assert (link.project_id, link.task_id, link.rule) == (
            project.pk,
            lighting.pk,
            LinkRule.WORK_FOLDER,
        )

    def test_the_linux_path_of_the_same_root_works_too(self, project, lighting):
        link = _link(scene_file="/mnt/projects/RND1/SQ010/SH0100/Lighting/scenes/a.mb")

        assert link is not None and link.task_id == lighting.pk

    def test_codes_are_matched_with_case_ignored(self, project, lighting):
        link = _link(scene_file="P:/projects/rnd1/sq010/sh0100/lighting/a.mb")

        assert link is not None and link.task_id == lighting.pk

    def test_two_tasks_that_fit_tie_the_job_to_the_project_only(self, project, shot, lighting):
        TaskFactory.create(
            project=project,
            code="SH0100_LGT2",
            shot=shot,
            entity_type="Shot",
            department="Lighting",
        )

        link = _link(scene_file=SCENE)

        assert link is not None
        assert (link.project_id, link.task_id) == (project.pk, None)

    def test_a_deleted_task_is_not_linked(self, project, lighting):
        lighting.is_deleted = True
        lighting.save(update_fields=["is_deleted"])

        link = _link(scene_file=SCENE)

        assert link is not None and link.task_id is None

    def test_a_path_under_no_project_links_nothing(self, project, lighting):
        assert _link(scene_file="D:\\home\\me\\test.mb") is None

    def test_a_project_without_a_work_folder_links_nothing_by_its_scene(self, project, lighting):
        Project.objects.filter(pk=project.pk).update(work_folder="", render_folder="")

        assert _link(scene_file=SCENE) is None

    def test_a_deleted_project_links_nothing(self, project, lighting):
        Project.objects.filter(pk=project.pk).update(is_deleted=True)

        assert _link(scene_file=SCENE) is None

    def test_an_inactive_root_links_nothing(self, project, lighting, root):
        root.is_active = False
        root.save(update_fields=["is_active"])

        assert _link(scene_file=SCENE) is None

    def test_a_pattern_without_a_task_token_needs_the_entity(self, project, lighting):
        Project.objects.filter(pk=project.pk).update(work_folder="{project}/{department}")

        link = _link(scene_file="P:\\projects\\RND1\\Lighting\\a.mb")

        assert link is not None and (link.project_id, link.task_id) == (project.pk, None)


class TestRenderFolder:
    def test_the_output_under_the_render_folder_names_the_task(self, project, lighting):
        link = _link(
            scene_file="D:\\local\\copy.mb",
            output_folder="P:\\projects\\RND1\\review\\SQ010\\SH0100\\Lighting\\v012",
        )

        assert link is not None
        assert (link.task_id, link.rule) == (lighting.pk, LinkRule.RENDER_FOLDER)

    def test_the_work_folder_wins_when_both_fit(self, project, lighting):
        link = _link(
            scene_file=SCENE, output_folder="P:\\projects\\RND1\\review\\SQ010\\SH0100\\Lighting"
        )

        assert link is not None and link.rule == LinkRule.WORK_FOLDER

    def test_a_task_found_by_the_render_folder_beats_a_project_only_scene(
        self, project, shot, lighting
    ):
        Project.objects.filter(pk=project.pk).update(work_folder="{project}/{department}")

        link = _link(
            scene_file="P:\\projects\\RND1\\Lighting\\a.mb",
            output_folder="P:\\projects\\RND1\\review\\SQ010\\SH0100\\Lighting",
        )

        assert link is not None
        assert (link.task_id, link.rule) == (lighting.pk, LinkRule.RENDER_FOLDER)


class TestTwoProjects:
    def test_any_work_folder_rule_is_tried_before_any_render_folder_rule(
        self, project, lighting, root
    ):
        # RND1 is read first: without the order, its render folder would win over RND2's work folder.
        other = ProjectFactory.create(code="RND2")
        Project.objects.filter(pk=other.pk).update(
            work_root="PROJECTS", work_folder="{project}/{task}"
        )
        theirs = TaskFactory.create(project=other, code="T01")

        link = _link(
            scene_file="P:\\projects\\RND2\\T01\\scene.mb",
            output_folder="P:\\projects\\RND1\\review\\SQ010\\SH0100\\Lighting",
        )

        assert link is not None
        assert (link.task_id, link.rule) == (theirs.pk, LinkRule.WORK_FOLDER)

    def test_each_project_links_its_own_folders(self, project, lighting, root):
        other = ProjectFactory.create(code="RND2")
        Project.objects.filter(pk=other.pk).update(
            work_root="PROJECTS", work_folder="{project}/{task}"
        )
        theirs = TaskFactory.create(project=other, code="T01")

        mine = _link(scene_file=SCENE)
        their = _link(scene_file="P:\\projects\\RND2\\T01\\scene.mb")

        assert mine is not None and mine.task_id == lighting.pk
        assert their is not None and their.task_id == theirs.pk


def _farm(project="RND1", sequence="SQ010", shot="SH0100", step="Lighting", **paths) -> Link:
    link = _farm_or_none(project, sequence, shot, step, **paths)
    assert link is not None
    return link


def _farm_or_none(project, sequence, shot, step, **paths) -> Link | None:
    return RenderJobLinker().link(
        scene_file=paths.get("scene_file", ""),
        output_folder=paths.get("output_folder", ""),
        farm_project=project,
        farm_sequence=sequence,
        farm_shot=shot,
        farm_department=step,
    )


@pytest.fixture
def gro():
    """As made on production 2026-12-30: GRO_<seq> sequences named <seq>, GRO_<seq>_<shot> shots named <shot>."""
    project = ProjectFactory.create(code="GRO")
    sequence = SequenceFactory.create(project=project, code="GRO_100", name="100")
    shot = ShotFactory.create(project=project, code="GRO_100_0230", name="0230", sequence=sequence)
    other = ShotFactory.create(
        project=project,
        code="GRO_130_0230",
        name="0230",
        sequence=SequenceFactory.create(project=project, code="GRO_130", name="130"),
    )
    scout = MasterTaskTypeFactory.create(code="scout", name="Scout", status="active")

    def task(code, on=shot, **extra):
        return TaskFactory.create(
            project=project, code=code, shot=on, entity_type="Shot", entity_id=str(on.pk), **extra
        )

    return {
        "project": project,
        "shot": shot,
        "lighting": task("GRO_100_0230_LGT", department="Lighting"),
        "scout": task("GRO_100_0230_SCT", task_type=scout),
        "other_lighting": task("GRO_130_0230_LGT", on=other, department="Lighting"),
    }


class TestFarmShot:
    def test_the_shot_field_names_the_task_by_the_project_s_codes(self, gro):
        link = _farm("gro", "100", "0230", "Lighting")

        assert (link.project_id, link.task_id, link.rule) == (
            gro["project"].pk,
            gro["lighting"].pk,
            LinkRule.FARM_SHOT,
        )

    def test_the_same_shot_number_in_another_sequence_is_another_task(self, gro):
        assert _farm("GRO", "130", "0230", "lighting").task_id == gro["other_lighting"].pk

    def test_the_step_is_a_task_type_when_it_is_no_department(self, gro):
        assert _farm("GRO", "100", "0230", "Scout").task_id == gro["scout"].pk

    def test_a_shot_whose_code_differs_is_found_by_its_name(self, gro):
        odd = ShotFactory.create(
            project=gro["project"], code="GRO_ODD_77", name="0777", sequence=gro["shot"].sequence
        )
        task = TaskFactory.create(
            project=gro["project"],
            code="GRO_ODD_77_LGT",
            shot=odd,
            entity_type="Shot",
            entity_id=str(odd.pk),
            department="Lighting",
        )

        assert _farm("GRO", "100", "0777", "Lighting").task_id == task.pk

    def test_codes_written_as_studiohub_s_own_are_found_too(self, project, shot, lighting):
        assert _farm("RND1", "SQ010", "SH0100", "Lighting").task_id == lighting.pk

    def test_without_a_sequence_the_shot_alone_must_be_one(self, gro, project, shot, lighting):
        assert _farm("RND1", "", "SH0100", "Lighting").task_id == lighting.pk
        # GRO's 0230 is a shot of two sequences: nothing is guessed.
        link = _farm("GRO", "", "0230", "Lighting")
        assert (link.project_id, link.task_id) == (gro["project"].pk, None)

    def test_a_step_no_task_has_or_two_tasks_share_ties_the_project_only(self, gro):
        assert _farm("GRO", "100", "0230", "Compositing").task_id is None
        TaskFactory.create(
            project=gro["project"],
            code="GRO_100_0230_LGT2",
            shot=gro["shot"],
            entity_type="Shot",
            entity_id=str(gro["shot"].pk),
            department="Lighting",
        )

        link = _farm("GRO", "100", "0230", "Lighting")
        assert (link.project_id, link.task_id, link.rule) == (
            gro["project"].pk,
            None,
            LinkRule.FARM_SHOT,
        )

    def test_a_deleted_shot_or_task_is_not_found(self, gro):
        type(gro["lighting"]).objects.filter(pk=gro["lighting"].pk).update(is_deleted=True)
        assert _farm("GRO", "100", "0230", "Lighting").task_id is None

        Shot.objects.filter(pk=gro["shot"].pk).update(is_deleted=True)
        assert _farm("GRO", "100", "0230", "Scout").task_id is None

    def test_a_project_studiohub_does_not_have_falls_back_to_the_folders(self, project, lighting):
        link = _farm("G63", "SADA", "0210", "Lighting", scene_file=SCENE)

        assert (link.task_id, link.rule) == (lighting.pk, LinkRule.WORK_FOLDER)

    def test_no_codes_and_no_folders_is_no_link(self, gro):
        assert _farm_or_none("XYZ", "", "", "") is None

    def test_a_folder_that_names_the_task_wins_over_a_shot_field_that_does_not(
        self, project, lighting
    ):
        link = _farm("RND1", "SQ010", "SH9999", "Lighting", scene_file=SCENE)

        assert (link.task_id, link.rule) == (lighting.pk, LinkRule.WORK_FOLDER)

    def test_the_shot_field_wins_over_the_folders_when_both_name_a_task(
        self, project, shot, lighting
    ):
        comp = TaskFactory.create(
            project=project,
            code="SH0100_CMP",
            shot=shot,
            entity_type="Shot",
            entity_id=str(shot.pk),
            department="Compositing",
        )

        link = _farm("RND1", "SQ010", "SH0100", "Compositing", scene_file=SCENE)

        assert (link.task_id, link.rule) == (comp.pk, LinkRule.FARM_SHOT)

    def test_a_deleted_project_is_not_linked(self, gro):
        Project.objects.filter(pk=gro["project"].pk).update(is_deleted=True)

        assert _farm_or_none("GRO", "100", "0230", "Lighting") is None
