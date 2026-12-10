"""
Sorting by priority by urgency (docs/sync CR-83, D-59).

``priority`` is text (``TaskPriority``: Critical, High, Medium, Low), so ``order_by("priority")`` sorted it
alphabetically, Low between High and Medium. ``ordering=priority`` now means most urgent first and ``-priority`` the
reverse; a value outside the four sorts last. Requests and responses still carry the text.
"""

from __future__ import annotations

from typing import Any

from django.db.models import Case, IntegerField, QuerySet, Value, When
from rest_framework.filters import OrderingFilter

from apps.production.constants.task import TaskPriority

FIELD = "priority"
RANK = "priority_rank"


def priority_rank() -> Case:
    """0 for Critical up to 3 for Low, in ``TaskPriority``'s declared order; anything else after them."""
    values = list(TaskPriority.values)
    return Case(
        *(When(priority=value, then=Value(rank)) for rank, value in enumerate(values)),
        default=Value(len(values)),
        output_field=IntegerField(),
    )


def by_urgency(ordering: list[str]) -> list[str]:
    """``ordering`` with each ``priority`` term turned into the rank, direction kept."""
    return [
        f"{'-' if term.startswith('-') else ''}{RANK}" if term.lstrip("-") == FIELD else term
        for term in ordering
    ]


class PriorityOrderingFilter(OrderingFilter):
    """DRF's ordering, except that an allowed ``priority`` term orders by urgency."""

    def filter_queryset(self, request: Any, queryset: QuerySet[Any], view: Any) -> QuerySet[Any]:
        ordering = self.get_ordering(request, queryset, view)
        if not ordering:
            return queryset
        terms = list(ordering)
        if any(term.lstrip("-") == FIELD for term in terms):
            queryset = queryset.annotate(**{RANK: priority_rank()})
            terms = by_urgency(terms)
        return queryset.order_by(*terms)
