"""
CR-92 (D-68, C-124): a member narrowed by department or show lists the project's members who share the narrowing.

``GET projects/{id}/members/`` was a whole-project view, 404 to every narrowed member, so a department lead could not see
who in the department had no open task (My Team's "Free"). Now such a member gets the active, internal members of the
same department (and show); everything else about the members routes is unchanged.
"""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_all_known_codes, grant_permissions
from apps.production.models import ProjectMembership
from apps.production.tests.factories import ProjectFactory, ShowFactory

pytestmark = pytest.mark.django_db


def members_url(project):
    return f"/api/organizations/projects/{project.pk}/members/"


def client_for(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def person(email):
    user = UserFactory.create(email=email)
    grant_all_known_codes(user)
    return user


def join(project, user, **fields):
    fields = {"status": "active", "role": "Artist", **fields}
    return ProjectMembership.objects.create(user=user, project=project, **fields)


def emails(response):
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["count"] == len(body["results"])
    return sorted(row["email"] for row in body["results"])


@pytest.fixture
def project():
    return ProjectFactory.create(code="CR92")


@pytest.fixture
def team(project):
    """Animation: the lead, Ana, Ben (by id only), an inactive one, a vendor's member; Compositing: Cara; no department: Lena."""
    people = {
        name: person(f"{name}@cr92.test")
        for name in ("lead", "ana", "ben", "gone", "vendor", "cara", "lena")
    }
    join(project, people["lead"], department="Animation", department_id="d-anim", role="Lead")
    join(project, people["ana"], department="animation")
    join(project, people["ben"], department_id="d-anim")
    join(project, people["gone"], department="Animation", status="inactive")
    join(project, people["vendor"], department="Animation", vendor_id="v-1")
    join(project, people["cara"], department="Compositing")
    join(project, people["lena"], role="Lead")
    return people


class TestADepartmentLeadSeesTheirDepartment:
    def test_the_active_internal_members_of_the_department_by_name_or_id(self, project, team):
        assert emails(client_for(team["lead"]).get(members_url(project))) == [
            "ana@cr92.test",
            "ben@cr92.test",
            "lead@cr92.test",
        ]

    def test_by_name_alone_in_any_case(self, project, team):
        ProjectMembership.objects.filter(user=team["lead"]).update(
            department="ANIMATION", department_id=""
        )
        assert emails(client_for(team["lead"]).get(members_url(project))) == [
            "ana@cr92.test",
            "lead@cr92.test",
        ]

    def test_by_id_alone(self, project, team):
        ProjectMembership.objects.filter(user=team["lead"]).update(department="")
        assert emails(client_for(team["lead"]).get(members_url(project))) == [
            "ben@cr92.test",
            "lead@cr92.test",
        ]

    def test_a_deleted_membership_is_left_out(self, project, team):
        ProjectMembership.objects.filter(user=team["ana"]).update(is_deleted=True)
        assert "ana@cr92.test" not in emails(client_for(team["lead"]).get(members_url(project)))

    def test_a_client_member_is_left_out(self, project, team):
        client_member = person("client@cr92.test")
        join(project, client_member, department="Animation", client_id="c-1")
        assert "client@cr92.test" not in emails(client_for(team["lead"]).get(members_url(project)))

    def test_the_rows_have_the_usual_fields(self, project, team):
        row = client_for(team["lead"]).get(members_url(project)).json()["results"][0]
        for field in (
            "id",
            "user_id",
            "name",
            "email",
            "role",
            "status",
            "department",
            "department_id",
            "vendor_id",
        ):
            assert field in row

    def test_an_artist_of_the_department_sees_the_same(self, project, team):
        """Q-92-2 = A: any narrowed internal member with project.view, not only leads."""
        assert emails(client_for(team["ana"]).get(members_url(project))) == [
            "ana@cr92.test",
            "lead@cr92.test",
        ]

    def test_another_project_s_members_never_show(self, project, team):
        other = ProjectFactory.create(code="CR92B")
        join(other, person("elsewhere@cr92.test"), department="Animation")
        assert "elsewhere@cr92.test" not in emails(
            client_for(team["lead"]).get(members_url(project))
        )


class TestAShowBoundMember:
    def test_sees_the_members_of_their_show(self, project, team):
        show, other = (
            ShowFactory.create(project=project, code="S1"),
            ShowFactory.create(project=project, code="S2"),
        )
        bound, mate, elsewhere = (
            person("bound@cr92.test"),
            person("mate@cr92.test"),
            person("s2@cr92.test"),
        )
        join(project, bound, show=show)
        join(project, mate, show=show, department="Compositing")
        join(project, elsewhere, show=other)
        assert emails(client_for(bound).get(members_url(project))) == [
            "bound@cr92.test",
            "mate@cr92.test",
        ]

    def test_with_a_department_too_both_must_match(self, project, team):
        show = ShowFactory.create(project=project, code="S1")
        both, same, show_only = (
            person("both@cr92.test"),
            person("same@cr92.test"),
            person("showonly@cr92.test"),
        )
        join(project, both, show=show, department="Animation")
        join(project, same, show=show, department="Animation")
        join(project, show_only, show=show, department="Compositing")
        assert emails(client_for(both).get(members_url(project))) == [
            "both@cr92.test",
            "same@cr92.test",
        ]


class TestNothingElseChanges:
    def test_a_whole_project_member_still_gets_everyone(self, project, team):
        assert len(emails(client_for(team["lena"]).get(members_url(project)))) == 7

    def test_an_administrator_still_gets_everyone(self, project, team, admin_user):
        assert len(emails(client_for(admin_user).get(members_url(project)))) == 7

    def test_an_external_member_still_gets_404(self, project, team):
        assert client_for(team["vendor"]).get(members_url(project)).status_code == 404

    def test_an_inactive_narrowed_member_still_gets_404(self, project, team):
        assert client_for(team["gone"]).get(members_url(project)).status_code == 404

    def test_a_stranger_still_gets_404(self, project, team):
        assert client_for(person("stranger@cr92.test")).get(members_url(project)).status_code == 404

    def test_a_narrowed_member_still_cannot_add_even_as_the_creator(self, project, team):
        project.created_by = team["lead"]
        project.save()
        response = client_for(team["lead"]).post(
            members_url(project), {"user_id": str(team["cara"].pk)}, format="json"
        )
        assert response.status_code == 404
        assert ProjectMembership.objects.filter(project=project, user=team["cara"]).count() == 1

    def test_a_narrowed_member_still_cannot_change_or_remove_one_by_id(self, project, team):
        row = ProjectMembership.objects.get(project=project, user=team["ana"])
        client = client_for(team["lead"])
        assert (
            client.patch(
                f"{members_url(project)}{row.pk}/", {"role": "Lead"}, format="json"
            ).status_code
            == 404
        )
        assert client.delete(f"{members_url(project)}{row.pk}/").status_code == 404

    def test_without_project_view_it_is_refused(self, project):
        bare = UserFactory.create(email="bare@cr92.test")
        grant_permissions(bare, "task.view")
        join(project, bare, department="Animation")
        assert client_for(bare).get(members_url(project)).status_code == 403

    def test_other_whole_project_views_stay_closed(self, project, team):
        client = client_for(team["lead"])
        for tail in ("summary/", "dashboard/"):
            assert (
                client.get(f"/api/organizations/projects/{project.pk}/{tail}").status_code == 404
            ), tail
