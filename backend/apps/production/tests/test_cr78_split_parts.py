"""
CR-78: the parts of a split task point to the task they came from (``Task.split_from``), the badges
give each typeless main task its own status, and migration ``production.0022`` links the parts split
before it by their codes (docs/production DECISIONS D-54, CONTRACTS C-108 to C-110).
"""

from __future__ import annotations

import importlib
import uuid

import pytest
from django.apps import apps as django_apps
from rest_framework.test import APIClient

from apps.core.management.commands.init_platform import ROLE_SPECS
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.masterdata.models import MasterTaskType
from apps.production.models import ProjectMembership, Task
from apps.production.services.archive_admin import ArchiveAdminService
from apps.production.tests.factories import ProjectFactory, ShotFactory, TaskFactory
from apps.production.validators import split

pytestmark = pytest.mark.django_db

ROLES = {spec["code"]: spec["permissions"] for spec in ROLE_SPECS}
URL = "/api/v1/tasks/"
migration = importlib.import_module("apps.production.migrations.0022_cr78_task_split_from")


@pytest.fixture
def project():
    return ProjectFactory.create(code="CRSPL")


@pytest.fixture
def comp():
    return MasterTaskType.objects.create(code="cr78-comp", name="Comp", status="active")


@pytest.fixture
def shot(project):
    return ShotFactory.create(project=project, code=f"{project.code}_010")


def _role(project, code="production-admin", **membership):
    user = UserFactory.create()
    grant_permissions(user, *ROLES[code])
    ProjectMembership.objects.create(
        user=user, project=project, status="active", role="Artist", **membership
    )
    return user


def _api(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


def _task(project, code=None, **extra) -> Task:
    code = code or f"{project.code}_{uuid.uuid4().hex[:6].upper()}"
    return TaskFactory.create(project=project, code=code, title=extra.pop("title", code), **extra)


def _part_item(main, name, **data):
    return {
        "code": f"{main.code}_{name}",
        "data": {
            "title": f"{main.title} · {name}",
            "entity_type": "Shot",
            "entity_id": str(main.shot_id),
            "task_type_id": str(main.task_type_id) if main.task_type_id else None,
            "split_from": str(main.pk),
            **data,
        },
    }


def _bulk_split(user, main, *names):
    body = {
        "project_id": str(main.project_id),
        "atomic": True,
        "items": [_part_item(main, n) for n in names],
    }
    return _api(user).post(f"{URL}bulk-create/", body, format="json")


def _link(task):
    return Task.all_objects.values_list("split_from_id", flat=True).get(pk=task.pk)


def _patch(user, task, **body):
    return _api(user).patch(f"{URL}{task.pk}/", body, format="json")


def _create(user, project, **body):
    return _api(user).post(URL, {"project_id": str(project.pk), **body}, format="json")


class TestLinking:
    def test_a_split_links_every_part_and_the_main_task_lists_them(self, project, shot, comp):
        main = _task(project, f"{project.code}_COMP", shot=shot, task_type=comp)
        user = _role(project)

        answer = _bulk_split(user, main, "FG", "BG")

        assert answer.json()["committed"] is True, answer.json()
        parts = Task.objects.filter(code__in=[f"{main.code}_FG", f"{main.code}_BG"])
        assert {_link(p) for p in parts} == {main.pk}
        api = _api(user)
        detail = api.get(f"{URL}{main.pk}/").json()
        assert (detail["split_from_id"], detail["split_from_code"], detail["parts_count"]) == (
            None,
            None,
            2,
        )
        listed = api.get(URL, {"split_from": str(main.pk)}).json()["results"]
        assert sorted(row["code"] for row in listed) == sorted(p.code for p in parts)
        assert {
            (row["split_from_id"], row["split_from_code"], row["parts_count"]) for row in listed
        } == {(str(main.pk), main.code, 0)}
        in_list = next(
            row
            for row in api.get(URL, {"project_id": str(project.pk)}).json()["results"]
            if row["id"] == str(main.pk)
        )
        assert in_list["parts_count"] == 2

    def test_a_single_create_links_and_answers_the_link(self, project, shot, comp):
        main = _task(project, shot=shot, task_type=comp)

        answer = _create(
            _role(project), project, **_part_item(main, "ROTO")["data"], code=f"{main.code}_ROTO"
        )

        assert answer.status_code == 201, answer.json()
        body = answer.json()
        assert (body["split_from_id"], body["split_from_code"], body["parts_count"]) == (
            str(main.pk),
            main.code,
            0,
        )
        assert "split_from" not in body

    def test_a_malformed_or_unknown_id_is_refused(self, project, shot, comp):
        main = _task(project, shot=shot, task_type=comp)
        user = _role(project)
        item = _part_item(main, "X")["data"]

        bad = _create(user, project, **{**item, "split_from": "nope"}, code=f"{main.code}_X")
        unknown = _create(
            user, project, **{**item, "split_from": str(uuid.uuid4())}, code=f"{main.code}_Y"
        )

        assert bad.status_code == 400 and "split_from" in bad.json()
        assert unknown.status_code == 400
        assert unknown.json()["split_from"] == ["Unknown task."]
        assert not Task.objects.filter(code__in=[f"{main.code}_X", f"{main.code}_Y"]).exists()

    @pytest.mark.parametrize("where", ["shot", "type", "project"])
    def test_another_shot_type_or_project_is_refused(self, project, shot, comp, where):
        other_project = ProjectFactory.create(code="CRSPX")
        other_type = MasterTaskType.objects.create(code="cr78-roto", name="Roto", status="active")
        user = _role(project)
        ProjectMembership.objects.create(
            user=user, project=other_project, status="active", role="Artist"
        )
        if where == "shot":
            main = _task(
                project,
                shot=ShotFactory.create(project=project, code=f"{project.code}_020"),
                task_type=comp,
            )
        elif where == "type":
            main = _task(project, shot=shot, task_type=other_type)
        else:
            main = _task(
                other_project,
                shot=ShotFactory.create(project=other_project, code="CRSPX_010"),
                task_type=comp,
            )
        item = {
            "title": "Part",
            "entity_type": "Shot",
            "entity_id": str(shot.pk),
            "task_type_id": str(comp.pk),
            "split_from": str(main.pk),
        }

        answer = _create(user, project, **item, code=f"{project.code}_PART")

        assert answer.status_code == 400
        assert split.MISMATCH in str(answer.json())
        assert not Task.objects.filter(code=f"{project.code}_PART").exists()

    def test_a_general_task_of_another_project_is_refused(self, project):
        other_project = ProjectFactory.create(code="CRSPG")
        user = _role(project)
        ProjectMembership.objects.create(
            user=user, project=other_project, status="active", role="Artist"
        )
        main = _task(other_project, entity_type="General", entity_id="", task_type=None)
        item = {"title": "Part", "entity_type": "General", "split_from": str(main.pk)}

        answer = _create(user, project, **item, code=f"{project.code}_GEN")

        assert answer.status_code == 400
        assert answer.json()["split_from"] == [split.MISMATCH]

    def test_an_archived_main_task_or_a_part_cannot_be_named(self, project, shot, comp):
        user = _role(project)
        archived = _task(project, shot=shot, task_type=comp, is_deleted=True)
        main = _task(project, shot=shot, task_type=comp)
        part = _task(project, f"{main.code}_A", shot=shot, task_type=comp, split_from=main)

        on_archived = _create(
            user, project, **_part_item(archived, "B")["data"], code=f"{archived.code}_B"
        )
        on_part = _create(user, project, **_part_item(part, "C")["data"], code=f"{part.code}_C")

        assert split.MAIN_ARCHIVED in str(on_archived.json())
        assert split.MAIN_IS_PART in str(on_part.json())
        assert Task.objects.filter(project=project).count() == 2

    def test_a_task_cannot_be_its_own_part_and_a_task_with_parts_cannot_become_one(
        self, project, shot, comp
    ):
        user = _role(project)
        main = _task(project, shot=shot, task_type=comp)
        other = _task(project, shot=shot, task_type=comp)
        _task(project, f"{other.code}_A", shot=shot, task_type=comp, split_from=other)

        itself = _patch(user, main, split_from=str(main.pk))
        with_parts = _patch(user, other, split_from=str(main.pk))

        assert split.NOT_ITSELF in str(itself.json())
        assert split.HAS_PARTS in str(with_parts.json())
        assert (_link(main), _link(other)) == (None, None)

    def test_a_task_the_caller_cannot_open_reads_as_unknown(self, project, shot, comp):
        vendor = str(uuid.uuid4())
        member = _role(project, "artist", vendor_id=vendor)
        grant_permissions(member, "task.create")
        hidden = _task(project, shot=shot, task_type=comp)

        answer = _create(
            member,
            project,
            **_part_item(hidden, "V")["data"],
            code=f"{hidden.code}_V",
            vendor_id="",
        )

        assert answer.status_code == 400
        assert answer.json()["split_from"] == ["Unknown task."]
        assert not Task.objects.filter(code=f"{hidden.code}_V").exists()

    def test_an_update_links_and_clears(self, project, shot, comp):
        user = _role(project)
        main = _task(project, shot=shot, task_type=comp)
        loose = _task(project, shot=shot, task_type=comp)

        linked = _patch(user, loose, split_from=str(main.pk))
        assert linked.status_code == 200, linked.json()
        assert _link(loose) == main.pk
        assert _patch(user, loose, title="Still a part").status_code == 200
        assert _link(loose) == main.pk

        cleared = _patch(user, loose, split_from=None)
        assert cleared.status_code == 200
        assert _link(loose) is None

    def test_a_part_and_its_main_task_keep_their_shot_and_type(self, project, shot, comp):
        user = _role(project)
        roto = MasterTaskType.objects.create(code="cr78-roto2", name="Roto", status="active")
        elsewhere = ShotFactory.create(project=project, code=f"{project.code}_030")
        main = _task(project, shot=shot, task_type=comp)
        part = _task(project, f"{main.code}_A", shot=shot, task_type=comp, split_from=main)

        part_type = _patch(user, part, task_type_id=str(roto.pk))
        main_type = _patch(user, main, task_type_id=str(roto.pk))
        main_shot = _patch(user, main, entity_type="Shot", entity_id=str(elsewhere.pk))

        assert part_type.status_code == 400 and split.MISMATCH in str(part_type.json())
        assert main_type.status_code == 400 and "task_type_id" in str(main_type.json())
        assert split.PARTS_KEEP_PLACE in str(main_type.json())
        assert main_shot.status_code == 400 and "entity_id" in str(main_shot.json())
        assert Task.objects.get(pk=part.pk).task_type_id == comp.pk
        assert Task.objects.get(pk=main.pk).shot_id == shot.pk

    def test_bulk_update_cannot_set_it(self, project, shot, comp):
        main = _task(project, shot=shot, task_type=comp)
        loose = _task(project, shot=shot, task_type=comp)
        body = {"items": [{"id": str(loose.pk), "data": {"split_from": str(main.pk)}}]}

        _api(_role(project)).post(f"{URL}bulk-update/", body, format="json")

        assert _link(loose) is None


class TestArchiveAndDelete:
    def test_archiving_the_main_task_leaves_its_parts(self, project, shot, comp):
        user = _role(project)
        main = _task(project, shot=shot, task_type=comp)
        part = _task(project, f"{main.code}_A", shot=shot, task_type=comp, split_from=main)

        assert _api(user).post(f"{URL}{main.pk}/archive/").status_code == 200

        live = Task.objects.get(pk=part.pk)
        assert (live.is_deleted, live.split_from_id) == (False, main.pk)
        assert _api(user).get(f"{URL}{part.pk}/").json()["split_from_code"] == main.code

    def test_an_archived_part_is_not_counted(self, project, shot, comp):
        main = _task(project, shot=shot, task_type=comp)
        _task(project, f"{main.code}_A", shot=shot, task_type=comp, split_from=main)
        _task(
            project, f"{main.code}_B", shot=shot, task_type=comp, split_from=main, is_deleted=True
        )

        assert _api(_role(project)).get(f"{URL}{main.pk}/").json()["parts_count"] == 1

    def test_a_permanent_delete_clears_the_link(self, project, shot, comp):
        main = _task(project, shot=shot, task_type=comp, is_deleted=True)
        part = _task(project, f"{main.code}_A", shot=shot, task_type=comp, split_from=main)

        ArchiveAdminService.purge("task", main)

        assert not Task.all_objects.filter(pk=main.pk).exists()
        assert _link(part) is None


class TestPartsCount:
    def test_a_vendor_member_counts_only_the_parts_they_can_open(self, project, shot, comp):
        vendor = str(uuid.uuid4())
        member = _role(project, "artist", vendor_id=vendor)
        main = _task(project, shot=shot, task_type=comp, vendor_id=vendor)
        _task(
            project, f"{main.code}_A", shot=shot, task_type=comp, split_from=main, vendor_id=vendor
        )
        _task(project, f"{main.code}_B", shot=shot, task_type=comp, split_from=main)

        api = _api(member)
        assert api.get(f"{URL}{main.pk}/").json()["parts_count"] == 1
        assert api.get(URL, {"split_from": str(main.pk)}).json()["count"] == 1
        assert _api(_role(project)).get(f"{URL}{main.pk}/").json()["parts_count"] == 2

    def test_an_update_answer_counts_only_the_parts_the_caller_can_open(self, project, shot, comp):
        vendor = str(uuid.uuid4())
        member = _role(project, "artist", vendor_id=vendor)
        # Renaming a task that is not one's own needs ``task.create`` (CR-81).
        grant_permissions(member, "task.update", "task.create")
        main = _task(project, shot=shot, task_type=comp, vendor_id=vendor)
        _task(
            project, f"{main.code}_A", shot=shot, task_type=comp, split_from=main, vendor_id=vendor
        )
        _task(project, f"{main.code}_B", shot=shot, task_type=comp, split_from=main)

        answer = _patch(member, main, title="Renamed")

        assert answer.status_code == 200, answer.json()
        assert answer.json()["parts_count"] == 1

    def test_the_list_query_count_does_not_grow_with_parts(
        self, project, shot, comp, django_assert_max_num_queries
    ):
        user = _role(project)
        mains = [_task(project, shot=shot, task_type=comp) for _ in range(2)]
        api = _api(user)
        api.get(URL, {"project_id": str(project.pk)})  # warm the permission cache

        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as before:
            api.get(URL, {"project_id": str(project.pk)})
        for main in mains + [_task(project, shot=shot, task_type=comp) for _ in range(4)]:
            _task(project, f"{main.code}_A", shot=shot, task_type=comp, split_from=main)
        with django_assert_max_num_queries(len(before)):
            answer = api.get(URL, {"project_id": str(project.pk)})
        assert answer.json()["count"] == 12


class TestTypeStatus:
    def _get(self, user, *shots):
        query = {"entity_type": "Shot", "entity_ids": ",".join(str(s.pk) for s in shots)}
        return _api(user).get(f"{URL}type-status/", query)

    def test_each_typeless_main_task_has_its_own_badge(self, project, shot, comp):
        _task(project, shot=shot, task_type=comp, status="Approved")
        paint = _task(
            project,
            f"{project.code}_PAINT",
            title="Paint",
            shot=shot,
            task_type=None,
            status="Approved",
        )
        _task(
            project,
            f"{paint.code}_A",
            title="Paint · A",
            shot=shot,
            task_type=None,
            status="Retake",
            split_from=paint,
        )
        cleanup = _task(
            project,
            f"{project.code}_CLEAN",
            title="Cleanup",
            shot=shot,
            task_type=None,
            status="Not Started",
        )

        (row,) = self._get(_role(project), shot).json()["results"]

        assert [
            (
                t["task_type_id"],
                t["task_type_name"],
                t["group_task_id"],
                t["group_name"],
                t["status"],
                t["total"],
                t["approved"],
            )
            for t in row["types"]
        ] == [
            (str(comp.pk), "Comp", None, None, "Approved", 1, 1),
            (None, None, str(cleanup.pk), "Cleanup", "Not Started", 1, 0),
            (None, None, str(paint.pk), "Paint", "Retake", 2, 1),
        ]

    def test_a_part_whose_main_task_is_hidden_keeps_its_main_task_name(self, project, shot):
        vendor = str(uuid.uuid4())
        member = _role(project, "artist", vendor_id=vendor)
        paint = _task(project, f"{project.code}_PAINT", title="Paint", shot=shot, task_type=None)
        _task(
            project,
            f"{paint.code}_A",
            title="Paint · A",
            shot=shot,
            task_type=None,
            split_from=paint,
            vendor_id=vendor,
            status="Retake",
        )

        (row,) = self._get(member, shot).json()["results"]

        assert [(t["group_task_id"], t["group_name"], t["total"]) for t in row["types"]] == [
            (str(paint.pk), "Paint", 1)
        ]


class TestMigration:
    def _row(self, task_id, code, *, shot="shot", task_type="type", project="project"):
        return (task_id, code, project, shot, None, None, task_type)

    def test_parts_are_linked_by_their_code(self):
        rows = [
            self._row(1, "SH010_COMP"),
            self._row(2, "sh010_comp_fg"),
            self._row(3, "SH010_COMP_BG"),
        ]

        assert migration.plan_links(rows) == {2: 1, 3: 1}

    def test_the_longest_code_wins_and_a_chain_stays_one_level(self):
        rows = [self._row(1, "A"), self._row(2, "A_B"), self._row(3, "A_B_C")]

        assert migration.plan_links(rows) == {3: 2}

    def test_only_the_same_place_type_and_project_and_a_real_suffix(self):
        rows = [
            self._row(1, "SH010_COMP"),
            self._row(2, "SH010_COMP_FG", task_type="other"),
            self._row(3, "SH010_COMP_BG", shot="other"),
            self._row(4, "SH010_COMP_MG", project="other"),
            self._row(5, "SH010_COMPX"),
            self._row(6, "SH010_COMP_"),
            self._row(7, ""),
        ]

        assert migration.plan_links(rows) == {}

    def test_a_numbered_code_is_not_a_part(self):
        rows = [
            self._row(1, "MUS_TREATY_TEXTURING"),
            self._row(2, "MUS_TREATY_TEXTURING_2"),
            self._row(3, "MUS_TREATY_TEXTURING_3"),
            self._row(4, "MUS_TREATY_TEXTURING_2_FG"),
            self._row(5, "MUS_TREATY_TEXTURING_V2"),
        ]

        assert migration.plan_links(rows) == {4: 2, 5: 1}

    def test_the_migration_links_live_tasks(self, project, shot, comp):
        main = _task(project, f"{project.code}_COMP", shot=shot, task_type=comp)
        part = _task(project, f"{main.code}_FG", shot=shot, task_type=comp)
        archived = _task(project, f"{main.code}_BG", shot=shot, task_type=comp, is_deleted=True)
        loose = _task(project, f"{project.code}_LIGHT", shot=shot, task_type=comp)

        migration.link_existing_splits(django_apps, None)

        assert (_link(main), _link(part), _link(archived), _link(loose)) == (
            None,
            main.pk,
            None,
            None,
        )
