"""
CR-68: archiving a sequence or an episode archives everything inside it, a restore brings back
exactly that, and platform admins restore or permanently delete from the Archived items page.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.deliveries.models import DeliveryPackage, DeliveryVersionRef
from apps.deliveries.services.delivery import DeliveryService
from apps.deliveries.tests.helpers import make_package, published_version
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import (
    Episode,
    PlaylistEntry,
    Project,
    ProjectMembership,
    ProjectNote,
    ReviewItem,
    Sequence,
    Shot,
    ShotAsset,
    Task,
    Timelog,
    Version,
)
from apps.production.tests.factories import (
    AssetFactory,
    EpisodeFactory,
    PlaylistFactory,
    ProjectFactory,
    ReviewFactory,
    SequenceFactory,
    ShotFactory,
    TaskFactory,
    TimelogFactory,
)
from apps.publishing.models import PublishedFile

pytestmark = pytest.mark.django_db

CODES = (
    "shot.view", "shot.update", "shot.delete",
    "sequence.view", "sequence.update", "sequence.delete",
    "episode.view", "episode.update", "episode.delete",
    "asset.view", "asset.update", "asset.delete",
    "task.view", "task.update", "task.create", "task.delete",  # task.create: archive, restore (CR-81)
    "version.view", "version.update", "version.delete",
)  # fmt: skip


def _client(project, *codes):
    user = UserFactory.create()
    grant_permissions(user, *(codes or CODES))
    ProjectMembership.objects.create(user=user, project=project, status="active", role="Artist")
    api = APIClient()
    api.force_authenticate(user=user)
    return api


def _admin(*codes):
    """A platform admin of the page: ``production.purge`` and no project membership."""
    user = UserFactory.create()
    grant_permissions(user, *(codes or ("production.purge",)))
    api = APIClient()
    api.force_authenticate(user=user)
    return api


@pytest.fixture
def show():
    return ProjectFactory.create(code="ARCH1", workflow_type="episodic")


@pytest.fixture
def tree(show):
    """An episode, a sequence and everything a sequence can hold."""
    episode = EpisodeFactory.create(project=show, code="EP1")
    sequence = SequenceFactory.create(project=show, code="SQ1", episode=episode)
    shot = ShotFactory.create(project=show, code="SH1", sequence=sequence, episode=episode)
    shot_task = TaskFactory.create(project=show, code="T-SHOT", shot=shot, entity_type="Shot")
    seq_task = TaskFactory.create(
        project=show, code="T-SEQ", sequence=sequence, entity_type="Sequence"
    )
    version = published_version(show, shot=shot, task=shot_task)
    timelog = TimelogFactory.create(
        task=shot_task, status="Approved", duration_hours=Decimal("2.50")
    )
    entry = PlaylistEntry.objects.create(
        playlist=PlaylistFactory.create(project=show), version=version
    )
    item = ReviewItem.objects.create(review=ReviewFactory.create(project=show), version=version)
    link = ShotAsset.objects.create(
        project=show, shot=shot, asset=AssetFactory.create(project=show, code="AS1")
    )
    note = ProjectNote.objects.create(project=show, task=shot_task, subject="Fix the edge")
    return {
        "episode": episode,
        "sequence": sequence,
        "shot": shot,
        "shot_task": shot_task,
        "seq_task": seq_task,
        "version": version,
        "timelog": timelog,
        "entry": entry,
        "item": item,
        "link": link,
        "note": note,
    }


def _state(rows):
    """name -> (is_deleted, archive_batch_id) of every row, read again."""
    return {
        name: type(row).all_objects.values_list("is_deleted", "archive_batch_id").get(pk=row.pk)
        for name, row in rows.items()
    }


CHILDREN = ("shot", "shot_task", "seq_task", "version", "timelog", "entry", "item", "link", "note")


class TestArchivingTakesEverythingAlong:
    @pytest.mark.parametrize("how", ["archive", "destroy", "bulk"])
    def test_a_sequence_is_archived_with_everything_inside(self, show, tree, how):
        sequence = tree["sequence"]
        client = _client(show)

        if how == "archive":
            resp = client.post(f"/api/v1/sequences/{sequence.id}/archive/")
            assert resp.status_code == 200, resp.json()
        elif how == "destroy":
            assert client.delete(f"/api/v1/sequences/{sequence.id}/").status_code == 204
        else:
            resp = client.post(
                "/api/v1/sequences/bulk-archive/", {"ids": [str(sequence.id)]}, format="json"
            )
            assert resp.json()["results"][0]["status"] == "archived", resp.json()

        state = _state({"sequence": sequence, **{name: tree[name] for name in CHILDREN}})
        assert state == dict.fromkeys(state, (True, sequence.pk))
        # The episode above it is not touched.
        assert _state({"episode": tree["episode"]})["episode"] == (False, None)

    def test_nothing_inside_is_listed_any_more(self, show, tree):
        client = _client(show)
        client.post(f"/api/v1/sequences/{tree['sequence'].id}/archive/")

        shots = client.get("/api/v1/shots/", {"project_id": str(show.id)}).json()
        tasks = client.get("/api/v1/tasks/", {"project_id": str(show.id)}).json()
        versions = client.get("/api/v1/versions/", {"project_id": str(show.id)}).json()

        assert shots["count"] == tasks["count"] == versions["count"] == 0
        # The approved hours leave the live time logs with the task.
        assert not Timelog.objects.filter(pk=tree["timelog"].pk).exists()

    def test_an_episode_takes_its_sequences_shots_and_a_shot_with_no_sequence(self, show, tree):
        loose = ShotFactory.create(project=show, code="SH-LOOSE", episode=tree["episode"])
        other = EpisodeFactory.create(project=show, code="EP2")
        elsewhere = ShotFactory.create(project=show, code="SH-ELSE", episode=other)
        client = _client(show)

        resp = client.post(f"/api/v1/episodes/{tree['episode'].id}/archive/")

        assert resp.status_code == 200, resp.json()
        episode = tree["episode"]
        state = _state(
            {"episode": episode, "sequence": tree["sequence"], "loose": loose,
             **{name: tree[name] for name in CHILDREN}}
        )  # fmt: skip
        assert state == dict.fromkeys(state, (True, episode.pk))
        assert _state({"else": elsewhere})["else"] == (False, None)

    def test_a_shot_alone_takes_its_tasks_versions_and_links(self, show, tree):
        shot = tree["shot"]
        client = _client(show)

        assert client.post(f"/api/v1/shots/{shot.id}/archive/").status_code == 200

        names = ("shot_task", "version", "timelog", "entry", "item", "link", "note")
        state = _state({"shot": shot, **{name: tree[name] for name in names}})
        assert state == dict.fromkeys(state, (True, shot.pk))
        # The sequence and its own task stay live.
        assert _state({"s": tree["sequence"], "t": tree["seq_task"]}) == {
            "s": (False, None),
            "t": (False, None),
        }

    def test_a_published_version_alone_is_still_refused(self, show, tree):
        client = _client(show)

        resp = client.post(f"/api/v1/versions/{tree['version'].id}/archive/")

        assert resp.status_code == 400
        assert "Unpublish it first" in str(resp.json())

    def test_an_asset_used_by_a_live_shot_is_still_refused(self, show, tree):
        client = _client(show)

        resp = client.post(f"/api/v1/assets/{tree['link'].asset_id}/archive/")

        assert resp.status_code == 400
        assert "Unlink it from them first" in str(resp.json())


class TestRestoreBringsBackExactlyTheBatch:
    def test_restoring_the_sequence_brings_back_what_it_took_and_nothing_else(self, show, tree):
        earlier = ShotFactory.create(project=show, code="SH-EARLY", sequence=tree["sequence"])
        client = _client(show)
        assert client.post(f"/api/v1/shots/{earlier.id}/archive/").status_code == 200
        client.post(f"/api/v1/sequences/{tree['sequence'].id}/archive/")

        resp = client.post(f"/api/v1/sequences/{tree['sequence'].id}/restore/")

        assert resp.status_code == 200, resp.json()
        state = _state({"sequence": tree["sequence"], **{name: tree[name] for name in CHILDREN}})
        assert state == dict.fromkeys(state, (False, None))
        # Archived on its own before: it stays archived, in its own batch.
        assert _state({"early": earlier})["early"] == (True, earlier.pk)
        assert Version.objects.get(pk=tree["version"].pk).is_published

    def test_a_row_under_an_archived_parent_cannot_be_restored(self, show, tree):
        client = _client(show)
        client.post(f"/api/v1/sequences/{tree['sequence'].id}/archive/")

        single = client.post(f"/api/v1/shots/{tree['shot'].id}/restore/")
        bulk = client.post(
            "/api/v1/shots/bulk-restore/", {"ids": [str(tree["shot"].id)]}, format="json"
        )
        task = client.post(f"/api/v1/tasks/{tree['seq_task'].id}/restore/")

        assert single.status_code == 400
        assert "Restore SQ1 first." in str(single.json())
        assert bulk.json()["results"][0]["status"] == "blocked"
        assert task.status_code == 400
        assert Shot.all_objects.get(pk=tree["shot"].pk).is_deleted
        assert Task.all_objects.get(pk=tree["seq_task"].pk).is_deleted

    def test_a_clash_with_a_live_row_refuses_the_whole_restore(self, show, tree):
        client = _client(show)
        client.post(f"/api/v1/shots/{tree['shot'].id}/archive/")
        # Meanwhile the same shot/asset pair was linked again.
        ShotAsset.objects.create(project=show, shot=tree["shot"], asset=tree["link"].asset)

        resp = client.post(f"/api/v1/shots/{tree['shot'].id}/restore/")

        assert resp.status_code == 400
        assert "clashes with a live one" in str(resp.json())
        assert Shot.all_objects.get(pk=tree["shot"].pk).is_deleted
        assert Task.all_objects.get(pk=tree["shot_task"].pk).is_deleted


class TestArchivedItemsPage:
    def test_every_route_needs_production_purge(self, show, tree):
        manager = _client(show, *CODES, "project.view", "project.delete")
        body = {"type": "sequence", "id": str(tree["sequence"].id)}

        assert manager.get("/api/v1/production/archive/").status_code == 403
        assert manager.post("/api/v1/production/archive/restore/", body).status_code == 403
        assert manager.post("/api/v1/production/archive/purge/", body).status_code == 403

    def test_only_platform_admin_holds_it(self):
        from apps.core.management.commands.init_platform import PERMISSION_SPECS, Command

        catalog = {spec[0]: object() for spec in PERMISSION_SPECS}
        granted = Command()._role_perm_matrix(catalog)

        assert {role for role, codes in granted.items() if "production.purge" in codes} == {
            "platform-admin"
        }

    def test_the_list_spans_projects_and_names_what_took_a_row_along(self, show, tree):
        _client(show).post(f"/api/v1/sequences/{tree['sequence'].id}/archive/")
        other = ProjectFactory.create(code="OTHER")
        lone = ShotFactory.create(project=other, code="SH-OTHER")
        lone.soft_delete()
        admin = _admin()

        roots = admin.get("/api/v1/production/archive/").json()
        everything = admin.get("/api/v1/production/archive/", {"archived_with": "any"}).json()

        assert {(r["type"], r["code"]) for r in roots["results"]} == {
            ("sequence", "SQ1"),
            ("shot", "SH-OTHER"),  # archived before CR-68 (no batch): listed as its own
        }
        rows = {(r["type"], r["code"]): r for r in everything["results"]}
        assert rows[("shot", "SH1")]["archived_with"] == {
            "type": "sequence",
            "id": str(tree["sequence"].id),
            "code": "SQ1",
        }
        assert rows[("task", "T-SEQ")]["project_code"] == "ARCH1"
        assert rows[("sequence", "SQ1")]["archived_with"] is None

    def test_the_list_filters_by_type_project_and_search(self, show, tree):
        _client(show).post(f"/api/v1/sequences/{tree['sequence'].id}/archive/")
        admin = _admin()

        by_type = admin.get(
            "/api/v1/production/archive/", {"type": "task", "archived_with": "any"}
        ).json()
        by_project = admin.get(
            "/api/v1/production/archive/", {"project_id": str(ProjectFactory.create().id)}
        ).json()
        by_search = admin.get(
            "/api/v1/production/archive/", {"search": "t-sh", "archived_with": "any"}
        ).json()

        assert {r["code"] for r in by_type["results"]} == {"T-SHOT", "T-SEQ"}
        assert by_project["count"] == 0
        assert [r["code"] for r in by_search["results"]] == ["T-SHOT"]

    def test_restore_from_the_page_brings_back_the_batch_and_the_status(self, show, tree):
        _client(show).post(f"/api/v1/shots/{tree['shot'].id}/archive/")
        assert Shot.all_objects.get(pk=tree["shot"].pk).status == "Archived"

        resp = _admin().post(
            "/api/v1/production/archive/restore/",
            {"type": "shot", "id": str(tree["shot"].id)},
            format="json",
        )

        assert resp.status_code == 200, resp.json()
        shot = Shot.objects.get(pk=tree["shot"].pk)
        assert shot.status != "Archived"
        assert Version.objects.filter(pk=tree["version"].pk).exists()

    def test_a_live_row_cannot_be_purged(self, show, tree):
        resp = _admin().post(
            "/api/v1/production/archive/purge/",
            {"type": "sequence", "id": str(tree["sequence"].id)},
            format="json",
        )

        assert resp.status_code == 400
        assert "Archive it first." in str(resp.json())
        assert Sequence.objects.filter(pk=tree["sequence"].pk).exists()

    def test_a_dry_run_deletes_nothing_and_counts_what_the_purge_deletes(self, show, tree):
        package = make_package(show)
        DeliveryService.add_version(actor=None, package=package, version_id=tree["version"].pk)
        _client(show).post(f"/api/v1/sequences/{tree['sequence'].id}/archive/")
        admin = _admin()
        body = {"type": "sequence", "id": str(tree["sequence"].id)}

        dry = admin.post(
            "/api/v1/production/archive/purge/", {**body, "dry_run": True}, format="json"
        ).json()
        assert Sequence.all_objects.filter(pk=tree["sequence"].pk).exists()
        assert not AuditLog.objects.filter(metadata__operation="purge").exists()

        real = admin.post("/api/v1/production/archive/purge/", body, format="json").json()

        assert dry["dry_run"] is True and real["dry_run"] is False
        assert dry["counts"] == real["counts"]
        assert real["counts"]["production.Sequence"] == 1
        assert real["counts"]["production.Shot"] == 1
        assert real["counts"]["production.Task"] == 2
        assert real["counts"]["publishing.PublishedFile"] == 1
        assert real["counts"]["deliveries.DeliveryVersionRef"] == 1
        assert real["total"] == sum(real["counts"].values())

    def test_a_purge_leaves_nothing_of_the_tree_but_keeps_what_is_above_it(self, show, tree):
        package = make_package(show)
        DeliveryService.add_version(actor=None, package=package, version_id=tree["version"].pk)
        other_version = published_version(show)  # not in the sequence
        _client(show).post(f"/api/v1/sequences/{tree['sequence'].id}/archive/")

        resp = _admin().post(
            "/api/v1/production/archive/purge/",
            {"type": "sequence", "id": str(tree["sequence"].id)},
            format="json",
        )

        assert resp.status_code == 200, resp.json()
        for name, row in tree.items():
            if name == "episode":
                continue
            assert not type(row).all_objects.filter(pk=row.pk).exists(), name
        assert not PublishedFile.all_objects.filter(version_id=tree["version"].pk).exists()
        assert not DeliveryVersionRef.objects.filter(version_id=tree["version"].pk).exists()
        assert DeliveryPackage.objects.filter(pk=package.pk).exists()
        assert Episode.objects.filter(pk=tree["episode"].pk).exists()
        assert Version.objects.filter(pk=other_version.pk).exists()
        audit = AuditLog.objects.get(metadata__operation="purge")
        assert audit.target_id == str(tree["sequence"].pk)
        assert audit.metadata["counts"] == resp.json()["counts"]

    def test_a_purge_of_a_project_takes_everything_in_it(self, show, tree):
        package = make_package(show)
        DeliveryService.add_version(actor=None, package=package, version_id=tree["version"].pk)
        show.soft_delete()

        resp = _admin().post(
            "/api/v1/production/archive/purge/",
            {"type": "project", "id": str(show.id)},
            format="json",
        )

        assert resp.status_code == 200, resp.json()
        assert not Project.all_objects.filter(pk=show.pk).exists()
        assert not Version.all_objects.filter(project_id=show.pk).exists()
        assert not DeliveryPackage.all_objects.filter(pk=package.pk).exists()
        assert resp.json()["counts"]["production.Project"] == 1
