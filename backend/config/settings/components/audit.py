"""
Audit retention (TPN review TM-011): how long each audit table keeps its rows. 0 keeps them.
"""

from config.env import settings

AUDIT_RETENTION_DAYS = settings.audit_retention_days

API_REQUEST_RETENTION_DAYS = settings.api_request_retention_days

TRACK_RETENTION_DAYS = settings.track_retention_days

# Background Jobs rows, one per Celery task run (CR-97).
BACKGROUND_JOB_RETENTION_DAYS = settings.background_job_retention_days

# Tasks run so often that only their failed runs are Background Jobs rows (CR-112): the farm sync runs every minute
# and shows its own state on Settings -> Render farm.
BACKGROUND_JOB_QUIET_TASKS = ("rendering.sync_muster",)
