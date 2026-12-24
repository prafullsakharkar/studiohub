"""A person's employee code (docs/sync CR-105; CONTRACTS §5.5 DOM-MD-PER-12).

Optional, as HR gives it (1 to 30 of letters, digits, ``-``, ``_``, ``/``, ``.``), unique ignoring case among
live people, seen by whoever can open the person, searchable, sortable and filterable on the people list.
"""

from __future__ import annotations

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from apps.identity.tests.factories import UserFactory
from apps.identity.tests.rbac_helpers import grant_permissions
from apps.masterdata.constants.permissions import MasterdataPermissions as P
from apps.masterdata.models import Person
from apps.masterdata.services.person import PersonService

pytestmark = pytest.mark.django_db

API = "/api/v1"


@pytest.fixture
def actor():
    return UserFactory.create()


def client_for(*codes):
    user = UserFactory.create()
    if codes:
        grant_permissions(user, *codes)
    api = APIClient(raise_request_exception=False)
    api.force_authenticate(user=user)
    return api


def errors_of(excinfo: pytest.ExceptionInfo[ValidationError]) -> dict[str, list[str]]:
    return excinfo.value.message_dict


class TestTheService:
    def test_a_code_is_kept_as_given_without_the_spaces_around_it(self, actor):
        row = PersonService.create(
            actor=actor, data={"name": "Asha Rao", "employee_code": "  MA0123 "}
        )
        assert row.employee_code == "MA0123"

    def test_it_is_optional_and_any_number_of_people_have_none(self, actor):
        first = PersonService.create(actor=actor, data={"name": "One"})
        second = PersonService.create(actor=actor, data={"name": "Two", "employee_code": ""})
        assert (first.employee_code, second.employee_code) == ("", "")

    @pytest.mark.parametrize("code", ["A", "MA-0123", "emp_7", "IN/2026/004", "v1.2", "X" * 30])
    def test_these_codes_are_taken(self, actor, code):
        assert (
            PersonService.create(
                actor=actor, data={"name": "P", "employee_code": code}
            ).employee_code
            == code
        )

    @pytest.mark.parametrize("code", ["MA 0123", "MA#1", "Ä1", "X" * 31, "a\tb"])
    def test_these_codes_are_refused(self, actor, code):
        with pytest.raises(ValidationError) as excinfo:
            PersonService.create(actor=actor, data={"name": "P", "employee_code": code})
        assert set(errors_of(excinfo)) == {"employee_code"}

    def test_a_code_in_use_is_refused_whatever_its_case(self, actor):
        PersonService.create(actor=actor, data={"name": "One", "employee_code": "MA0123"})
        with pytest.raises(ValidationError) as excinfo:
            PersonService.create(actor=actor, data={"name": "Two", "employee_code": "ma0123"})
        assert errors_of(excinfo) == {
            "employee_code": ["A person with this employee_code already exists."]
        }

    def test_an_update_to_a_code_in_use_is_refused_and_keeping_ones_own_is_not(self, actor):
        PersonService.create(actor=actor, data={"name": "One", "employee_code": "MA0123"})
        two = PersonService.create(actor=actor, data={"name": "Two", "employee_code": "MA0124"})
        with pytest.raises(ValidationError):
            PersonService.update(actor=actor, instance=two, data={"employee_code": "MA0123"})
        same = PersonService.update(
            actor=actor, instance=two, data={"employee_code": "MA0124", "description": "d"}
        )
        assert (same.employee_code, same.description) == ("MA0124", "d")

    def test_a_deleted_persons_code_is_free_and_their_restore_is_refused_once_it_is_taken(
        self, actor
    ):
        gone = PersonService.create(actor=actor, data={"name": "Gone", "employee_code": "MA0123"})
        PersonService.soft_delete(actor=actor, instance=gone)
        PersonService.create(actor=actor, data={"name": "New", "employee_code": "MA0123"})
        with pytest.raises(ValidationError) as excinfo:
            PersonService.restore(actor=actor, instance=Person.all_objects.get(pk=gone.pk))
        assert set(errors_of(excinfo)) == {"employee_code"}


class TestTheDatabase:
    def test_two_live_people_cannot_hold_one_code_in_any_case(self):
        Person.objects.create(name="One", employee_code="MA0123")
        with pytest.raises(IntegrityError), transaction.atomic():
            Person.objects.create(name="Two", employee_code="ma0123")

    def test_blank_codes_and_deleted_peoples_codes_do_not_count(self):
        Person.objects.create(name="One")
        Person.objects.create(name="Two")
        Person.objects.create(name="Gone", employee_code="MA0123", is_deleted=True)
        assert Person.objects.create(name="Three", employee_code="MA0123").pk


class TestTheApi:
    def test_whoever_can_open_a_person_sees_their_code(self):
        person = Person.objects.create(name="Jane Doe", employee_code="MA0123")
        reader = client_for()
        assert reader.get(f"{API}/people/{person.pk}/").json()["employee_code"] == "MA0123"
        assert reader.get(f"{API}/people/").json()["results"][0]["employee_code"] == "MA0123"

    def test_a_directory_manager_sets_and_changes_it(self):
        writer = client_for(P.DIRECTORY_MANAGE)
        created = writer.post(
            f"{API}/people/", {"name": "Asha Rao", "employee_code": "MA0123"}, format="json"
        )
        assert created.status_code == 201, created.content
        assert created.json()["employee_code"] == "MA0123"
        pk = created.json()["id"]
        changed = writer.patch(f"{API}/people/{pk}/", {"employee_code": "MA0200"}, format="json")
        assert changed.status_code == 200, changed.content
        assert Person.objects.get(pk=pk).employee_code == "MA0200"

    def test_a_code_in_use_or_with_a_space_is_a_400_on_the_field(self):
        Person.objects.create(name="One", employee_code="MA0123")
        writer = client_for(P.DIRECTORY_MANAGE)
        for code in ("ma0123", "MA 0124"):
            response = writer.post(
                f"{API}/people/", {"name": "Two", "employee_code": code}, format="json"
            )
            assert response.status_code == 400, response.content
            assert "employee_code" in str(response.json())
        assert Person.objects.filter(name="Two").count() == 0

    def test_without_directory_manage_it_cannot_be_set(self):
        person = Person.objects.create(name="Jane Doe")
        response = client_for().patch(
            f"{API}/people/{person.pk}/", {"employee_code": "MA0123"}, format="json"
        )
        assert response.status_code == 403
        person.refresh_from_db()
        assert person.employee_code == ""

    def test_the_list_searches_filters_and_sorts_by_it(self):
        Person.objects.create(name="Bea", employee_code="MA0002")
        Person.objects.create(name="Ann", employee_code="MA0001")
        Person.objects.create(name="Cal")
        reader = client_for()

        def names(query: str) -> list[str]:
            response = reader.get(f"{API}/people/?{query}")
            assert response.status_code == 200, response.content
            return [row["name"] for row in response.json()["results"]]

        # A plain reader's search covers the code (it is not personal data, Q-105-3 = A).
        assert names("search=ma0002") == ["Bea"]
        assert names("employee_code=ma0001") == ["Ann"]
        assert names("employee_code=MA00") == []
        assert names("ordering=employee_code") == ["Cal", "Ann", "Bea"]
        assert names("ordering=-employee_code") == ["Bea", "Ann", "Cal"]
