"""
A farm job as a farm client hands it to StudioHub (docs/sync CR-111).

The Muster client turns the Dispatcher's answer into these, so nothing past it knows Muster's field names, and the
sync's rules are tested without a farm. ``status`` is already StudioHub's (``RenderJobStatus``); ``farm_status`` is
the farm's own word for it.

``has_details`` is false when the read did not include the job's details (``DETAIL_FIELDS``): the farm sends them
only in a far larger answer, so the sync asks for them once, for jobs StudioHub does not have yet, and a job it
already has keeps the ones it was given.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class FarmJob:
    external_id: str
    name: str = ""
    owner_name: str = ""
    template: str = ""
    status: str = "queued"
    farm_status: str = ""
    progress: int = 0
    first_frame: int | None = None
    last_frame: int | None = None
    scene_file: str = ""
    output_folder: str = ""
    farm_project: str = ""
    farm_department: str = ""
    farm_sequence: str = ""
    farm_shot: str = ""
    submitted_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    has_details: bool = True


#: what a read without details (``has_details=False``) leaves as it was
DETAIL_FIELDS = ("scene_file", "output_folder", "first_frame", "last_frame")
