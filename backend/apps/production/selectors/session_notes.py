"""
What each person is told when a Dailies session's held decisions are released (CR-90, D-66, Q-90-3 = A).

Each decision tells its version's artist and its task's assignee, and the assignee of each part sent back with it;
each person once per session, with every decision on their work they may open now.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from apps.production.models import SessionDecision, Task
from apps.production.selectors.notification_sources import (
    TASK,
    VERSION,
    NotificationSources,
    as_request,
)


def _id(value: Any) -> str | None:
    return str(value) if value else None


class SessionNotesSelector:
    @staticmethod
    def notes(rows: Iterable[SessionDecision]) -> list[dict[str, Any]]:
        """``[{"recipient_id", "target_type", "target_id", "items": [...]}]`` for the decisions ``rows``."""
        from django.contrib.auth import get_user_model

        rows = sorted(rows, key=lambda row: row.decided_at)
        part_ids = {pk for row in rows for pk in row.part_ids or []}
        parts = {str(t.pk): t for t in Task.objects.filter(pk__in=part_ids, is_deleted=False)}
        wanted: dict[str, list[dict[str, Any]]] = {}

        def tell(person: Any, item: dict[str, Any]) -> None:
            if not person:
                return
            items = wanted.setdefault(str(person), [])
            if all(
                (i["version_id"], i["task_id"]) != (item["version_id"], item["task_id"])
                for i in items
            ):
                items.append(item)

        for row in rows:
            version = row.version
            task = version.task if version.task_id and not version.task.is_deleted else None  # pyright: ignore[reportAttributeAccessIssue]
            base = {
                "version_id": str(version.pk),
                "version_code": version.code,
                "decision": row.decision,
                "note": row.note,
                "frame_number": row.frame_number,
            }
            own = {**base, "task_id": _id(task and task.pk), "task_code": task.code if task else ""}
            tell(version.artist_id, own)  # pyright: ignore[reportAttributeAccessIssue]
            if task is not None:
                tell(task.assignee_id, own)  # pyright: ignore[reportAttributeAccessIssue]
            for pk in row.part_ids or []:
                part = parts.get(str(pk))
                if part is not None:
                    tell(
                        part.assignee_id, {**base, "task_id": str(part.pk), "task_code": part.code}
                    )  # pyright: ignore[reportAttributeAccessIssue]

        users = {
            str(u.pk): u
            for u in get_user_model().objects.filter(pk__in=list(wanted), is_active=True)
        }
        notes = []
        for person, items in wanted.items():
            user = users.get(person)
            if user is None:
                continue
            request = as_request(user)
            tasks = NotificationSources.readable(
                request, TASK, [i["task_id"] for i in items if i["task_id"]]
            )
            versions = NotificationSources.readable(
                request, VERSION, [i["version_id"] for i in items]
            )
            kept = [
                i
                for i in items
                if (i["task_id"] in tasks if i["task_id"] else i["version_id"] in versions)
            ]
            if not kept:
                continue
            newest = kept[-1]
            notes.append(
                {
                    "recipient_id": person,
                    "target_type": TASK if newest["task_id"] else VERSION,
                    "target_id": newest["task_id"] or newest["version_id"],
                    "items": kept,
                }
            )
        return notes
