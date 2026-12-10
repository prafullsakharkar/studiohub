"""
The daily summary (docs/sync CR-85, D-61).

Runs from beat on the default queue, hourly, so the summary goes out soon after 08:00 in the studio's time zone,
whatever it is; each person gets at most one per studio day.
"""

from __future__ import annotations

from celery import shared_task

from apps.notifications.services.summary import SummaryService


@shared_task(name="notifications.daily_summary", ignore_result=True)
def daily_summary() -> int:
    return SummaryService.run()
