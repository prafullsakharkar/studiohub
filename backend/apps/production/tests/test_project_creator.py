"""
What creating a project gives its creator (DECISIONS.md D-06, D-14).

The creator becomes a member labelled "Production Admin". The label is display
only: nothing branches on it, the membership grants visibility of the project
and no permission, so the creator's rights are exactly the global codes they
already held. The one thing the creator record adds: a creator who holds
``project.update`` may add members to the project they created, and to no other.
Administrators become members too (CR-100, D-72): the browser goes by memberships.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest
from django.apps import apps as django_apps
from rest_framework.test import APIClient

from apps.identity.choices.rbac import RolePriority
from apps.identity.models import Role, UserRole
from apps.identity.services.permission_cache import PermissionCacheService
from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.production.models import Project, ProjectMembership
from apps.production.tests.factories import ProjectFactory

pytestmark = pytest.mark.django_db

CODES = {"project.view", "project.create"}


def _creator():
    user = UserFactory.create()
    grant_permissions(user, *CODES)
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def _create(client):
    resp = client.post("/api/v1/projects/", {"code": "OWN1", "name": "Owned"}, format="json")
    assert resp.status_code == 201, resp.json()
    return Project.objects.get(code="OWN1")


def test_the_creators_permission_set_is_exactly_what_they_already_held():
    user, client = _creator()
    before = set(PermissionCacheService.get_permissions(user=user))

    _create(client)
    PermissionCacheService.invalidate(user=user)
    after = set(PermissionCacheService.get_permissions(user=user))

    assert before == after
    assert {
        code for code in after if code.split(".")[0] in {"project", "shot", "task", "version"}
    } == CODES


def test_the_membership_is_visibility_only():
    user, client = _creator()
    project = _create(client)

    membership = ProjectMembership.objects.get(user=user, project=project)
    assert (membership.role, membership.scope, membership.status) == (
        "Production Admin",
        "PROJECT",
        "active",
    )
    # Visible ...
    assert [row["code"] for row in client.get("/api/v1/projects/").json()["results"]] == ["OWN1"]
    # ... but nothing beyond the codes: no edits, no shots, no members, no deletion.
    assert (
        client.patch(f"/api/v1/projects/{project.id}/", {"name": "x"}, format="json").status_code
        == 403
    )
    assert client.delete(f"/api/v1/projects/{project.id}/").status_code == 403
    shot = {"project_id": str(project.id), "code": "S1", "name": "s"}
    assert client.post("/api/v1/shots/", shot, format="json").status_code == 403
    member = {"user_id": str(UserFactory.create().id), "role": "Artist"}
    assert (
        client.post(
            f"/api/organizations/projects/{project.id}/members/", member, format="json"
        ).status_code
        == 403
    )


def test_a_creator_who_may_update_projects_can_add_members_to_their_own_project_only():
    user = UserFactory.create()
    grant_permissions(user, "project.view", "project.create", "project.update")
    client = APIClient()
    client.force_authenticate(user=user)
    own = _create(client)
    elsewhere = ProjectFactory.create(code="NOTMINE")
    ProjectMembership.objects.create(user=user, project=elsewhere, status="active", role="Artist")
    newcomer = UserFactory.create()
    body = {"user_id": str(newcomer.id), "role": "Artist"}

    added = client.post(f"/api/organizations/projects/{own.id}/members/", body, format="json")
    refused = client.post(
        f"/api/organizations/projects/{elsewhere.id}/members/", body, format="json"
    )

    assert added.status_code == 201, added.json()
    assert ProjectMembership.objects.filter(user=newcomer, project=own).exists()
    assert refused.status_code == 403
    assert not ProjectMembership.objects.filter(user=newcomer, project=elsewhere).exists()


def test_creating_the_project_adds_no_member_rights_without_the_update_code():
    user, client = _creator()
    own = _create(client)
    body = {"user_id": str(UserFactory.create().id), "role": "Artist"}

    assert (
        client.post(
            f"/api/organizations/projects/{own.id}/members/", body, format="json"
        ).status_code
        == 403
    )


def test_renaming_the_role_changes_nothing():
    user, client = _creator()
    project = _create(client)
    probes = [
        ("get", "/api/v1/projects/"),
        ("get", f"/api/v1/projects/{project.id}/"),
        ("get", f"/api/organizations/projects/{project.id}/summary"),
        ("patch", f"/api/v1/projects/{project.id}/"),
    ]

    def outcomes():
        return [
            getattr(client, verb)(
                url, {"name": "x"} if verb == "patch" else None, format="json"
            ).status_code
            for verb, url in probes
        ]

    before = outcomes()
    ProjectMembership.objects.filter(user=user, project=project).update(
        role="Artist", roles=["Artist"]
    )
    assert outcomes() == before


def test_no_production_source_branches_on_the_membership_role_name():
    root = Path(__file__).resolve().parents[1]
    pattern = re.compile(
        r"""\.role\s*(==|!=|in\b)|role__(iexact|exact|in|contains|icontains)\b|roles__|["']Production Admin["']\s*(==|in\b)"""
    )
    offenders = []
    for path in root.rglob("*.py"):
        if "tests" in path.parts or "migrations" in path.parts:
            continue
        for number, line in enumerate(path.read_text().splitlines(), start=1):
            if pattern.search(line):
                offenders.append(f"{path.relative_to(root)}:{number}: {line.strip()}")
    assert offenders == []


def _admin_by_role():
    user = UserFactory.create()
    grant_permissions(user, *CODES)
    role = Role.objects.create(name="Studio admin", code="studio-admin", priority=RolePriority.ADMIN)
    UserRole.objects.create(user=user, role=role)
    return user


@pytest.mark.parametrize("kind", ["by role", "superuser"])
def test_an_administrator_who_creates_a_project_is_a_member_of_it(kind):
    user = _admin_by_role() if kind == "by role" else UserFactory.create(is_superuser=True)
    client = APIClient()
    client.force_authenticate(user=user)

    project = _create(client)

    membership = ProjectMembership.objects.get(project=project)
    assert (membership.user_id, membership.role, membership.scope, membership.status) == (
        user.id,
        "Production Admin",
        "PROJECT",
        "active",
    )
    # What the browser goes by: the toolbar, the project's page and the create forms.
    me = client.get("/api/v1/auth/me/").json()
    me = me.get("user", me)
    assert [m["project_id"] for m in me["project_memberships"]] == [str(project.id)]


def test_the_migration_adds_only_creators_who_never_had_a_membership():
    role = Role.objects.create(name="Production Admin", code="production-admin")
    missing = _admin_by_role()
    added = ProjectFactory.create(created_by=missing)
    removed = ProjectFactory.create(created_by=missing)
    ProjectMembership.objects.create(user=missing, project=removed, role="Lead")
    ProjectMembership.objects.filter(project=removed).update(is_deleted=True)
    suspended = ProjectFactory.create(created_by=missing)
    ProjectMembership.objects.create(
        user=missing, project=suspended, role="Lead", status="suspended"
    )
    ProjectFactory.create(created_by=UserFactory.create(is_active=False))
    gone = UserFactory.create()
    ProjectFactory.create(created_by=gone)
    type(gone)._base_manager.filter(pk=gone.pk).update(is_deleted=True)
    ProjectFactory.create(created_by=None)
    before = set(ProjectMembership.all_objects.values_list("id", "status", "is_deleted"))

    migration = importlib.import_module("apps.production.migrations.0028_cr100_creator_members")
    migration.add_creators(django_apps, None)
    migration.add_creators(django_apps, None)  # a second run adds nobody

    rows = ProjectMembership.all_objects.all()
    assert before <= set(rows.values_list("id", "status", "is_deleted"))
    new = rows.exclude(id__in=[row[0] for row in before]).get()
    assert (new.project_id, new.user_id, new.role, new.roles, new.role_ref_id, new.scope, new.status) == (
        added.id,
        missing.id,
        "Production Admin",
        ["Production Admin"],
        role.id,
        "PROJECT",
        "active",
    )
