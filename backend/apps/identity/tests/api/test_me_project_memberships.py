"""
ADR-0033 D1/D2 (Phase 8): the frontend user payload carries project/show
memberships so route guards and the canonical engine can evaluate
production scope without fixtures.
"""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from apps.identity.choices.rbac import RolePriority
from apps.identity.models import Role, UserRole
from apps.identity.tests.factories import UserFactory
from apps.production.models.project_membership import ProjectMembership
from apps.production.tests.factories import ProjectFactory, ShowFactory


@pytest.mark.django_db
class TestMeProjectMemberships:
    def test_payload_includes_project_memberships(self):
        user = UserFactory.create()
        project = ProjectFactory.create()
        show = ShowFactory.create(project=project)
        ProjectMembership.objects.create(
            user=user, project=project, show=show, status="Active"
        )
        # deleted memberships must not surface
        other_project = ProjectFactory.create()
        ProjectMembership.objects.create(
            user=user, project=other_project, status="Active", is_deleted=True
        )

        client = APIClient()
        client.force_authenticate(user=user)
        response = client.get("/api/v1/auth/me/")

        assert response.status_code == 200
        pms = response.data["project_memberships"]
        assert len(pms) == 1
        assert pms[0]["project_id"] == str(project.id)
        assert pms[0]["show_id"] == str(show.id)
        assert pms[0]["scope"] == "SHOW"
        assert pms[0]["status"] == "active"

    def test_payload_empty_for_membershipless_user(self):
        user = UserFactory.create()
        client = APIClient()
        client.force_authenticate(user=user)
        response = client.get("/api/v1/auth/me/")
        assert response.status_code == 200
        assert response.data["project_memberships"] == []

    @pytest.mark.parametrize(
        ("kind", "expected"),
        [("superuser", True), ("admin role", True), ("inactive admin role", False), ("other role", False), ("no role", False)],
    )
    def test_all_projects_follows_the_servers_own_rule(self, kind, expected):
        """CR-101: true exactly for those the project list shows every project to."""
        user = UserFactory.create(is_superuser=kind == "superuser")
        if "role" in kind and kind != "no role":
            priority = RolePriority.ADMIN if "admin" in kind else RolePriority.ADMIN + 1
            role = Role.objects.create(
                name="Some role", code="some-role", priority=priority, is_active="inactive" not in kind
            )
            UserRole.objects.create(user=user, role=role)
        client = APIClient()
        client.force_authenticate(user=user)

        assert client.get("/api/v1/auth/me/").data["all_projects"] is expected
