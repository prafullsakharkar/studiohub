"""Filters for the people list. ``has_user`` narrows it to people with (or without) a linked login (docs/sync CR-57); ``employee_code`` finds one by their code (CR-105)."""

from __future__ import annotations

import django_filters

from apps.masterdata.models import Person


class PersonFilter(django_filters.FilterSet):
    has_user = django_filters.BooleanFilter(field_name="user", lookup_expr="isnull", exclude=True)
    #: One person by their employee code, case ignored (CR-105).
    employee_code = django_filters.CharFilter(lookup_expr="iexact")

    class Meta:
        model = Person
        fields = ["status", "department", "team", "office", "has_user", "employee_code"]
