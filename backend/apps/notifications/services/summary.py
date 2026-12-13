"""
A person's daily summary (docs/sync CR-85, D-61; amends Q-RP-7 for this one opt-in message).

``build`` reads, for one person and only within their reach now, what came back (their unread task and version rows
moved to Retake or Approved), how many unread notes on their work they have, their tasks due by today that are still
theirs to work on, and how many versions wait for their review. ``GET notifications/summary/`` answers it; ``run``
(beat, hourly) e-mails it on the studio's working days from ``SEND_HOUR``, once per person and day, to those who turned
it on, and sends nothing when every section is empty.

The e-mail names codes, statuses, dates and counts only (Q-85-2): never note text, people's or clients' names.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from apps.core.logging.logger import get_logger
from apps.notifications.constants import Kind, TargetType
from apps.notifications.models import NotificationPreference
from apps.notifications.selectors.inbox import InboxSelector
from apps.production.selectors.notification_sources import (
    REVIEW_OVER_DAYS,
    NotificationSources,
    as_request,
)
from apps.scheduling.selectors.notification_sources import ScheduleNotificationSources

logger = get_logger("notifications")

#: the studio's local hour from which a working day's summary goes out (Q-85-3)
SEND_HOUR = 8
#: the moves that bring work back to its artist
COME_BACK = ("Retake", "Approved")
CAME_BACK_KINDS = (Kind.TASK_STATUS, Kind.VERSION_STATUS)
NOTE_KINDS = (Kind.NOTE_CREATED, Kind.NOTE_MENTION, Kind.NOTE_REPLY)
#: the most rows that came back a summary lists
LIMIT = 20
#: what a first summary looks back on
FIRST_WINDOW = timedelta(hours=24)


class SummaryService:
    @staticmethod
    def build(
        user: Any, *, today: Any, since: datetime | None = None, project: UUID | None = None
    ) -> dict[str, Any]:
        """
        ``{"came_back", "notes", "due", "to_review"}`` for ``user`` on ``today`` (the studio's date). ``since`` limits
        what came back to rows written after it; without it, every unread one counts. ``project`` narrows every
        section to that project (CR-95, My Work on the toolbar's project); the e-mail leaves it out (Q-95-1 = A).
        """
        unread = InboxSelector.visible(as_request(user)).filter(read_at__isnull=True)
        if project is not None:
            unread = unread.filter(project_id=project)
        back = unread.filter(kind__in=CAME_BACK_KINDS, data__to_status__in=COME_BACK)
        if since is not None:
            back = back.filter(created_at__gt=since)
        rows = list(back.order_by("-created_at")[:LIMIT])
        labels = InboxSelector.page_labels(rows)
        came_back = []
        for row in rows:
            target = labels["targets"].get(row.target_type, {}).get(str(row.target_id), {})
            label = labels["projects"].get(str(row.project_id), {})  # pyright: ignore[reportAttributeAccessIssue]
            came_back.append(
                {
                    "type": "task" if row.target_type == TargetType.TASK else "version",
                    "id": str(row.target_id),
                    "code": target.get("code") or target.get("name") or "",
                    "project_code": label.get("code", ""),
                    "status": (row.data or {}).get("to_status"),
                    "at": row.created_at,
                }
            )
        return {
            "came_back": came_back,
            "notes": unread.filter(kind__in=NOTE_KINDS).count(),
            "due": NotificationSources.due_tasks(user, today, project=project),
            "to_review": NotificationSources.to_review_count(user, project),
            # CR-91: for leads and reviewers
            "team_overdue": NotificationSources.team_overdue(user, today, project=project),
            "review_waiting": NotificationSources.review_waiting(user, timezone.now(), project),
        }

    @staticmethod
    def is_empty(summary: dict[str, Any]) -> bool:
        return not (
            summary["came_back"]
            or summary["notes"]
            or summary["due"]
            or summary["to_review"]
            or summary["team_overdue"]["total"]
        )

    @staticmethod
    def message(summary: dict[str, Any], *, today: Any) -> tuple[str, str]:
        """The e-mail's subject and plain text: codes, statuses, dates and counts only (Q-85-2)."""
        due_today = [t for t in summary["due"] if t["due_date"] == today.isoformat()]
        overdue = [t for t in summary["due"] if t["due_date"] != today.isoformat()]
        parts = [
            (len(summary["came_back"]), "back"),
            (len(due_today), "due today"),
            (len(overdue), "overdue"),
            (summary["notes"], "unread notes" if summary["notes"] != 1 else "unread note"),
            (summary["to_review"], "to review"),
            (summary["team_overdue"]["total"], "late in your team"),
        ]
        subject = "StudioHub: " + ", ".join(f"{count} {label}" for count, label in parts if count)
        lines = [f"Your StudioHub summary for {today:%A %Y-%m-%d}.", ""]
        if summary["came_back"]:
            lines.append("Came back")
            lines += [
                f"- {r['code']} ({r['project_code']}): {r['status']}" for r in summary["came_back"]
            ]
            lines.append("")
        if summary["due"]:
            lines.append("Due")
            lines += [
                f"- {t['code']} ({t['project_code']}): {'due today' if t in due_today else 'overdue since ' + t['due_date']}, {t['status']}"
                for t in summary["due"]
            ]
            lines.append("")
        if summary["notes"]:
            lines += [f"Unread notes on your work: {summary['notes']}", ""]
        if summary["to_review"]:
            waiting = summary["review_waiting"]
            line = f"Versions waiting for your review: {summary['to_review']}"
            if waiting["oldest_since"]:
                line += f", the oldest since {timezone.localtime(waiting['oldest_since']):%Y-%m-%d}"
            if waiting["over_days"]:
                line += f" ({waiting['over_days']} waiting more than {REVIEW_OVER_DAYS} days)"
            lines += [line, ""]
        team = summary["team_overdue"]
        if team["total"]:
            # Codes and dates only, no names of people (Q-91-2 = A, Q-85-2).
            lines.append("Late in your team")
            lines += [
                f"- {t['code']} ({t['project_code']}): overdue since {t['due_date']}, {t['status']}"
                for t in team["results"]
            ]
            if team["total"] > len(team["results"]):
                lines.append(f"- and {team['total'] - len(team['results'])} more")
            lines.append("")
        base = (getattr(settings, "FRONTEND_BASE_URL", "") or "").rstrip("/")
        if base:
            lines.append(f"Open My Work: {base}/my-work")
        lines.append("To stop these e-mails, turn off the daily summary on the Notifications page.")
        return subject, "\n".join(lines) + "\n"

    @classmethod
    def run(cls, now: datetime | None = None) -> int:
        """Send the summaries due at ``now`` (default: now); the number of e-mails sent."""
        local, working = ScheduleNotificationSources.studio_now(now)
        if not working or local.hour < SEND_HOUR:
            return 0
        today = local.date()
        start_of_day = local.replace(hour=0, minute=0, second=0, microsecond=0)
        due = (
            NotificationPreference.objects.filter(
                daily_summary=True, user__is_active=True, user__is_deleted=False
            )
            .exclude(summary_at__gte=start_of_day)
            .exclude(user__email="")
            .select_related("user")
        )
        sent = 0
        for preference in due:
            try:
                sent += cls._send(preference, today=today, now=now or timezone.now())
            except Exception:  # noqa: BLE001 - one person's summary must never stop the others
                logger.exception("daily_summary_failed", user_id=str(preference.user_id))  # pyright: ignore[reportAttributeAccessIssue]
        return sent

    @classmethod
    def _send(cls, preference: NotificationPreference, *, today: Any, now: datetime) -> int:
        user = preference.user
        since = preference.summary_at or (now - FIRST_WINDOW)
        summary = cls.build(user, today=today, since=since)
        if not cls.is_empty(summary):
            subject, text = cls.message(summary, today=today)
            send_mail(subject=subject, message=text, from_email=None, recipient_list=[user.email])
        NotificationPreference.objects.filter(pk=preference.pk).update(summary_at=now)
        return 0 if cls.is_empty(summary) else 1
