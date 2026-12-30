"""
Celery configuration.
"""

import ssl

from celery.schedules import crontab

from config.env import settings

CELERY_BROKER_URL = settings.celery_broker_url

CELERY_RESULT_BACKEND = settings.celery_result_backend


def _tls_options() -> dict[str, object]:
    """TLS options for a ``rediss://`` broker / result backend: verify the server against our CA."""
    options: dict[str, object] = {"ssl_cert_reqs": ssl.CERT_REQUIRED}
    if settings.redis_ca_cert:
        options["ssl_ca_certs"] = settings.redis_ca_cert
    return options


# False: plain redis://. A rediss:// URL is verified against REDIS_CA_CERT (TPN review TM-009).
CELERY_BROKER_USE_SSL = _tls_options() if CELERY_BROKER_URL.startswith("rediss://") else False

CELERY_REDIS_BACKEND_USE_SSL = (
    _tls_options() if CELERY_RESULT_BACKEND.startswith("rediss://") else False
)

CELERY_ACCEPT_CONTENT = ["json"]

CELERY_TASK_SERIALIZER = "json"

CELERY_RESULT_SERIALIZER = "json"

CELERY_TIMEZONE = settings.time_zone

CELERY_TASK_TRACK_STARTED = True

CELERY_TASK_TIME_LIMIT = 30 * 60

CELERY_RESULT_EXPIRES = 86400

CELERY_BEAT_SCHEDULE = {
    "identity-cleanup": {
        "task": "identity.cleanup",
        "schedule": crontab(hour=3, minute=15),
    },
    "identity-security-alerts": {
        "task": "identity.security_alerts",
        "schedule": crontab(minute=5),
    },
    "audit-purge": {
        "task": "audit.purge",
        "schedule": crontab(hour=3, minute=45),
    },
    # Review media jobs left in `processing` by a worker that died (review-pipeline RP-5).
    "production-review-media-sweep": {
        "task": "production.sweep_review_media",
        "schedule": crontab(minute="*/10"),
    },
    # In-app notifications older than NOTIFICATIONS_RETENTION_DAYS (review-pipeline RP-6).
    "notifications-purge": {
        "task": "notifications.purge",
        "schedule": crontab(hour=4, minute=10),
    },
    # Milestones due or overdue, reminded once per person and stage (review-pipeline RP-13).
    "notifications-milestone-reminders": {
        "task": "notifications.milestone_reminders",
        "schedule": crontab(minute=20),
    },
    # The daily summary, e-mailed on working days from 08:00 in the studio's time zone, once per person (CR-85).
    "notifications-daily-summary": {
        "task": "notifications.daily_summary",
        "schedule": crontab(minute=25),
    },
    # Dailies session notes still held an hour after the session's last decision (CR-90): every 15 minutes.
    "production-send-session-notes": {
        "task": "production.send_session_notes",
        "schedule": crontab(minute="*/15"),
    },
    # The Muster farm's jobs of the followed projects, every minute while the sync is on (CR-111, Q-111-3).
    "rendering-sync-muster": {
        "task": "rendering.sync_muster",
        "schedule": crontab(minute="*"),
    },
}

# Review media runs on its own queue, consumed only by the `celery-media` worker, which has ffmpeg.
# The general worker consumes the default queue and never takes these (review-pipeline RP-5).
CELERY_TASK_ROUTES = {
    "production.process_review_media": {"queue": "media"},
    "production.discard_review_media": {"queue": "media"},
}
