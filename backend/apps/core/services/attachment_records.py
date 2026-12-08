"""
The records an attachment can belong to (CR-52).

Core knows no domain, so it asks the provider registered under ``ATTACHMENT_RECORDS`` (Production):
which kinds of record carry files, which of them a user may open, and whether a user may delete
other people's files. Without a provider no record carries files (fail closed).
"""

from __future__ import annotations

from typing import Any

from django.db.models import Q

from apps.core import providers

ATTACHMENT_RECORDS = "core.attachment_records"


def entity_types() -> tuple[str, ...]:
    """The accepted ``entity_type`` values."""
    provider = providers.get(ATTACHMENT_RECORDS)
    return tuple(provider.entity_types) if provider is not None else ()


def readable_q(user: Any, entity_type: str | None = None) -> Q:
    """The attachments on records ``user`` may open now, of one ``entity_type`` or of all."""
    provider = providers.get(ATTACHMENT_RECORDS)
    q = Q(pk__in=[])
    for kind in entity_types():
        if provider is not None and entity_type in (None, kind):
            q |= Q(entity_type=kind, entity_id__in=provider.readable_ids(user, kind))
    return q


def may_open(user: Any, entity_type: str, entity_id: Any) -> bool:
    """Whether ``user`` may open this live record."""
    provider = providers.get(ATTACHMENT_RECORDS)
    if provider is None or entity_type not in entity_types():
        return False
    return provider.readable_ids(user, entity_type).filter(pk=entity_id).exists()


def may_delete_any(user: Any) -> bool:
    """Whether ``user`` may delete other people's files on the records they can open."""
    provider = providers.get(ATTACHMENT_RECORDS)
    return provider is not None and provider.may_delete_any(user)


def person_name(user: Any) -> str:
    """What to call the person who uploaded a file."""
    provider = providers.get(ATTACHMENT_RECORDS)
    return provider.person_name(user) if provider is not None else str(user)
