"""What a render job is, in StudioHub's words; the farm's own status is kept beside it (``farm_status``)."""

from django.db import models


class FarmKind(models.TextChoices):
    MUSTER = "muster", "Muster"


class RenderJobStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    RUNNING = "running", "Running"
    PAUSED = "paused", "Paused"
    COMPLETED = "completed", "Completed"
    FAILED = "failed", "Failed"
    # A status of the farm's that has no meaning here yet; ``farm_status`` says which.
    OTHER = "other", "Other"


class LinkRule(models.TextChoices):
    """How a job was tied to its project and task (Q-111-1)."""

    NONE = "", "Not linked"
    WORK_FOLDER = "work_folder", "Scene in the task's work folder"
    RENDER_FOLDER = "render_folder", "Output in the task's render folder"
