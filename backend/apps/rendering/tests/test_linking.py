"""
CR-111, Q-111-1: a farm job is tied to its task by its scene file under the project's work folder, then by its
output under the render folder; codes that fit no task, or several, tie it to the project only; nothing is guessed.
"""

from __future__ import annotations

import pytest

from apps.production.models import Project
from apps.production.tests.factories import ProjectFactory, TaskFactory
from apps.rendering.constants.status import LinkRule
from apps.rendering.services.linking import RenderJobLinker, relative_to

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
