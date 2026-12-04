"""
An asset that live shots use cannot be archived (D-31, C5).

Sequences and episodes are no longer refused (D-13 was replaced by CR-68): archiving one archives
everything under it (``services/archive_cascade.py``).
"""

from __future__ import annotations

from rest_framework.exceptions import ValidationError


class HasLiveChildren(ValidationError):
    """Archiving was refused because live children remain (bulk archive reports it as such)."""


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def ensure_no_live_children(instance) -> None:
    """Raise a 400 naming the live shots that use an asset."""
    from apps.production.models import Asset, ShotAsset

    if isinstance(instance, Asset):
        using = (
            ShotAsset.objects.filter(asset=instance, shot__is_deleted=False)
            .values("shot")
            .distinct()
            .count()
        )
        if using:
            raise HasLiveChildren(
                {
                    "detail": [
                        f"{instance.code} is still used by {_plural(using, 'shot')}. "
                        "Unlink it from them first."
                    ]
                }
            )
