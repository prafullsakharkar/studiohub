"""
CR-111: one complete read of the farm's queue becomes ``RenderJob`` rows: created, brought up to date, marked removed
when the farm no longer lists them; linked to a task while they have none, and to their owner's account (Q-111-2).
"""

from __future__ import annotations

from typing import Any

import pytest

from apps.identity.models import ExternalIdentity
from apps.identity.tests.factories import UserFactory
from apps.production.models import Project
from apps.rendering.constants.status import LinkRule, RenderJobStatus
from apps.rendering.domain.farm_job import FarmJob
from apps.rendering.models import RenderJob
from apps.rendering.services.jobs import RenderJobService, owner_for
from apps.rendering.tests.conftest import LATER, SEEN

pytestmark = pytest.mark.django_db

SCENE = "P:\\projects\\RND1\\SQ010\\SH0100\\Lighting\\scenes\\a.mb"


def _job(external_id: str = "17", **fields: Any) -> FarmJob:
    values: dict[str, Any] = {"name": "SH0100 lighting", "scene_file": SCENE, **fields}
    return FarmJob(external_id=external_id, **values)


def _directory_user(username, **extra):
    user = UserFactory.create(**extra)
    ExternalIdentity.objects.create(user=user, subject=f"uid-{username}", username=username)
    return user


class TestApply:
    def test_a_new_job_is_created_and_linked_to_its_task(self, project, lighting):
        result = RenderJobService.apply(
            [_job(status=RenderJobStatus.RUNNING, progress=40)], seen_at=SEEN
        )

        row = RenderJob.objects.get(external_id="17")
        assert (result.created, result.linked) == (1, 1)
        assert (row.project_id, row.task_id, row.link_rule) == (
            project.pk,
            lighting.pk,
            LinkRule.WORK_FOLDER,
        )
        assert (row.status, row.progress, row.last_seen_at) == (RenderJobStatus.RUNNING, 40, SEEN)

    def test_a_job_read_again_is_brought_up_to_date(self, project, lighting):
        RenderJobService.apply([_job(progress=40)], seen_at=SEEN)

        result = RenderJobService.apply(
            [_job(progress=100, status=RenderJobStatus.COMPLETED, farm_status="Completed")],
            seen_at=LATER,
        )

        row = RenderJob.objects.get(external_id="17")
        assert (result.created, result.updated) == (0, 1)
        assert (row.progress, row.status, row.farm_status, row.last_seen_at) == (
            100,
            RenderJobStatus.COMPLETED,
            "Completed",
            LATER,
        )

    def test_an_unchanged_job_only_records_when_it_was_seen(self, project, lighting):
        RenderJobService.apply([_job()], seen_at=SEEN)
        before = RenderJob.objects.get(external_id="17").updated_at

        result = RenderJobService.apply([_job()], seen_at=LATER)

        row = RenderJob.objects.get(external_id="17")
        assert result.updated == 0
        assert (row.updated_at, row.last_seen_at) == (before, LATER)

    def test_a_job_the_farm_no_longer_lists_is_marked_removed_and_kept(self, project, lighting):
        RenderJobService.apply([_job("17"), _job("18")], seen_at=SEEN)

        result = RenderJobService.apply([_job("18")], seen_at=LATER)

        assert result.removed == 1
        assert RenderJob.objects.get(external_id="17").removed_at == LATER
        assert RenderJob.objects.get(external_id="18").removed_at is None

    def test_a_removed_job_listed_again_is_back(self, project, lighting):
        RenderJobService.apply([_job()], seen_at=SEEN)
        RenderJobService.apply([], seen_at=LATER)

        RenderJobService.apply([_job()], seen_at=LATER)

        assert RenderJob.objects.get(external_id="17").removed_at is None

    def test_a_job_listed_twice_in_one_read_is_written_once(self, project, lighting):
        result = RenderJobService.apply([_job(progress=10), _job(progress=90)], seen_at=SEEN)

        assert result.created == 1
        assert RenderJob.objects.get(external_id="17").progress == 10

    def test_progress_is_kept_between_0_and_100(self, project):
        RenderJobService.apply([_job("1", progress=250), _job("2", progress=-3)], seen_at=SEEN)

        assert RenderJob.objects.get(external_id="1").progress == 100
        assert RenderJob.objects.get(external_id="2").progress == 0

    def test_a_job_keeps_its_task_when_the_folders_change(self, project, lighting):
        RenderJobService.apply([_job()], seen_at=SEEN)
        Project.objects.filter(pk=project.pk).update(work_folder="", render_folder="")

        RenderJobService.apply([_job(progress=50)], seen_at=LATER)

        assert RenderJob.objects.get(external_id="17").task_id == lighting.pk

    def test_a_job_without_a_task_is_linked_once_the_folders_are_set(self, project, lighting):
        Project.objects.filter(pk=project.pk).update(work_folder="", render_folder="")
        RenderJobService.apply([_job()], seen_at=SEEN)
        assert RenderJob.objects.get(external_id="17").task_id is None
        Project.objects.filter(pk=project.pk).update(
            work_folder="{project}/{sequence}/{shot}/{department}"
        )

        result = RenderJobService.apply([_job()], seen_at=LATER)

        assert result.linked == 1
        assert RenderJob.objects.get(external_id="17").task_id == lighting.pk

    def test_a_job_under_no_project_is_kept_unlinked(self, project):
        RenderJobService.apply([_job(scene_file="D:\\me\\test.mb")], seen_at=SEEN)

        row = RenderJob.objects.get(external_id="17")
        assert (row.project_id, row.task_id, row.link_rule) == (None, None, LinkRule.NONE)


class TestOwner:
    def test_the_directory_username_names_the_account(self, project):
        user = _directory_user("anna.k")

        RenderJobService.apply([_job(owner_name="Anna.K")], seen_at=SEEN)

        assert RenderJob.objects.get(external_id="17").owner_id == user.pk

    def test_an_e_mail_names_the_account(self, project):
        user = UserFactory.create(email="ravi@studio.test")

        assert owner_for("RAVI@studio.test") == user

    def test_an_inactive_account_is_nobody(self, project):
        _directory_user("old.timer", is_active=False)

        assert owner_for("old.timer") is None

    def test_an_unknown_name_is_nobody_and_is_kept_as_the_farm_wrote_it(self, project):
        RenderJobService.apply([_job(owner_name="render-bot")], seen_at=SEEN)

        row = RenderJob.objects.get(external_id="17")
        assert (row.owner_id, row.owner_name) == (None, "render-bot")

    def test_an_account_made_later_is_found_at_the_next_read(self, project):
        RenderJobService.apply([_job(owner_name="new.hire")], seen_at=SEEN)
        user = _directory_user("new.hire")

        RenderJobService.apply([_job(owner_name="new.hire")], seen_at=LATER)

        assert RenderJob.objects.get(external_id="17").owner_id == user.pk
