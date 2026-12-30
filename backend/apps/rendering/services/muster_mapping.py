"""
Muster's job, in StudioHub's words (docs/sync CR-111, amended 2026-12-30).

Pure functions over one entry of ``queue/list``; what each field held at the studio is in
``docs/sync/samples/rendering/``.

- **Which jobs.** A render job is a job (``objectType`` 0) of a frame-based template (``packetType`` 1; the command
  template, which copies files, is 8). It is followed when its ``project`` is one of the configuration's projects or,
  with ``project`` empty, when its name starts with such a project's code and ``_``.
- **Status.** Muster's job ``status`` is a number the documentation does not give. Read from the studio's queue (the
  chunks' own states agree): 1 idle, 2 in progress, 4 in progress with warnings, 8 in progress with errors, 1024
  completed, 2048 completed with warnings, 4096 completed with errors. A paused job (``isPaused``) that is waiting or
  running is ``paused``. A number not in the table is ``other`` with the number in ``farm_status``. Muster gives an
  ending time to unfinished jobs too, so ``finished_at`` is read only for the last three.
- **Where it belongs.** ``shot`` reads ``<project>/<sequence>/<shot>/<step>`` (``gro/100/0230/Lighting``); a job
  without it (previz renders) names them in its name, ``<project>_[shot_]<sequence>_<shot>_<step>_...``.
- **Whose.** The submitter's login is a shared one (``admin``, ``lite``); the artist is in the job's name, the last
  part such as ``haidar.ali``. Without one the job's ``owner`` is kept.
- **Paths.** ``job_file`` is the scene; the output is ``MAYADESTINATION`` when set, else the folder of the first
  image path in ``frames_mask`` (base64 text: a layer name, then one image path per line).
"""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from apps.rendering.constants.status import RenderJobStatus
from apps.rendering.domain.farm_job import FarmJob

RENDER_PACKET_TYPE = 1

#: Muster's job status -> (StudioHub's status, the farm's words for it)
STATUSES: dict[int, tuple[str, str]] = {
    1: (RenderJobStatus.QUEUED, "idle"),
    2: (RenderJobStatus.RUNNING, "in progress"),
    4: (RenderJobStatus.RUNNING, "in progress, warnings"),
    8: (RenderJobStatus.FAILED, "in progress, errors"),
    1024: (RenderJobStatus.COMPLETED, "completed"),
    2048: (RenderJobStatus.COMPLETED, "completed, warnings"),
    4096: (RenderJobStatus.FAILED, "completed, errors"),
}
_PAUSABLE = (RenderJobStatus.QUEUED, RenderJobStatus.RUNNING)

_NAME_CODES = re.compile(
    r"^(?P<project>[A-Za-z0-9]+)_(?:shot_)?(?P<sequence>\d+)_(?P<shot>\d+[A-Za-z]?)_(?P<step>[A-Za-z]+)(?:_|$)"
)
_PERSON = re.compile(r"^[a-z]+(?:\.[a-z]+)+$")
#: name parts that look like ``first.last`` but are files
_FILE_ENDINGS = frozenset(
    {"ma", "mb", "hip", "hiplc", "hipnc", "nk", "exr", "abc", "usd", "usda", "usdc", "py"}
)


@dataclass(frozen=True)
class FarmCodes:
    project: str = ""
    sequence: str = ""
    shot: str = ""
    step: str = ""


def is_render(job: dict[str, Any]) -> bool:
    return job.get("objectType") == 0 and job.get("packetType") == RENDER_PACKET_TYPE


def codes_of(job: dict[str, Any]) -> FarmCodes:
    """The project, sequence, shot and step the job names (its Shot field, else its name); blanks when neither."""
    parts = [part.strip() for part in str(job.get("shot") or "").split("/")]
    if len(parts) == 4 and all(parts):
        return FarmCodes(*parts)
    match = _NAME_CODES.match(str(job.get("jobName") or "").strip())
    if match:
        return FarmCodes(**match.groupdict())
    return FarmCodes(project=parts[0] if len(parts) == 1 else "")


def farm_project(job: dict[str, Any]) -> str:
    """The job's project code, upper-cased: Muster's ``project``, else the one its Shot field or name gives."""
    return (str(job.get("project") or "").strip() or codes_of(job).project).upper()


def follows(job: dict[str, Any], projects: frozenset[str] | set[str]) -> bool:
    """Whether StudioHub keeps the job: a render job of one of ``projects`` (upper-case codes)."""
    if not is_render(job):
        return False
    project = str(job.get("project") or "").strip().upper()
    if project:
        return project in projects
    name = str(job.get("jobName") or "").strip().upper()
    return any(name.startswith(f"{code}_") for code in projects)


def status_of(code: Any, paused: Any) -> tuple[str, str]:
    """StudioHub's status and the farm's words (``farm_status``) for Muster's ``status`` and ``isPaused``."""
    status, words = (
        STATUSES.get(code, (RenderJobStatus.OTHER, f"status {code}"))
        if isinstance(code, int)
        else (
            RenderJobStatus.OTHER,
            "status unknown",
        )
    )
    if paused is True and status in _PAUSABLE:
        return RenderJobStatus.PAUSED, f"{words}, paused"
    return status, words


def artist_of(name: str) -> str:
    """The last ``first.last`` part of a job's name (``_``, ``-`` or space between parts), else ``""``."""
    found = ""
    for part in re.split(r"[_\-\s]+", name or ""):
        if _PERSON.match(part) and part.rsplit(".", 1)[-1] not in _FILE_ENDINGS:
            found = part
    return found


#: Muster's statuses of a job that has finished (completed, with or without warnings or errors)
FINISHED_STATUSES = frozenset({1024, 2048, 4096})


def _finished(code: Any) -> bool:
    return isinstance(code, int) and code in FINISHED_STATUSES


def _when(seconds: Any) -> datetime | None:
    if not isinstance(seconds, int | float) or isinstance(seconds, bool) or seconds <= 0:
        return None
    try:
        return datetime.fromtimestamp(seconds, UTC)
    except (OverflowError, OSError, ValueError):
        return None


def _value(attributes: dict[str, Any], name: str) -> str:
    entry = attributes.get(name)
    value = entry.get("value") if isinstance(entry, dict) else None
    return value.strip() if isinstance(value, str) else ""


def _frame(attributes: dict[str, Any], name: str) -> int | None:
    text = _value(attributes, name)
    try:
        return int(text) if text else None
    except ValueError:
        return None


def output_folder_of(attributes: dict[str, Any]) -> str:
    destination = attributes.get("MAYADESTINATION")
    if (
        isinstance(destination, dict)
        and destination.get("state")
        and _value(attributes, "MAYADESTINATION")
    ):
        return _value(attributes, "MAYADESTINATION")
    mask = _value(attributes, "frames_mask")
    if not mask:
        return ""
    try:
        text = base64.b64decode(mask, validate=True).decode("utf-8")
    except (binascii.Error, ValueError):
        return ""
    for line in text.splitlines():
        line = line.strip()
        if "/" in line or "\\" in line:
            return re.split(r"[/\\][^/\\]*$", line)[0]
    return ""


def _template(template_id: Any, templates: dict[int, str]) -> str:
    return templates.get(template_id, "")[:150] if isinstance(template_id, int) else ""


def to_farm_job(
    job: dict[str, Any], attributes: dict[str, Any] | None, templates: dict[int, str]
) -> FarmJob:
    """The ``FarmJob`` of one queue entry; ``attributes`` ``None`` gives one without details."""
    codes = codes_of(job)
    status, words = status_of(job.get("status"), job.get("isPaused"))
    progress = job.get("progress")
    name = str(job.get("jobName") or "").strip()
    details: dict[str, Any] = {"has_details": False}
    if attributes is not None:
        details = {
            "has_details": True,
            "scene_file": _value(attributes, "job_file")[:1024],
            "output_folder": output_folder_of(attributes)[:1024],
            "first_frame": _frame(attributes, "start_frame"),
            "last_frame": _frame(attributes, "end_frame"),
        }
    return FarmJob(
        external_id=str(job.get("jobId", "")),
        name=name[:255],
        owner_name=(artist_of(name) or str(job.get("owner") or "").strip())[:150],
        template=_template(job.get("templateId"), templates),
        status=status,
        farm_status=words[:64],
        progress=round(progress)
        if isinstance(progress, int | float) and not isinstance(progress, bool)
        else 0,
        farm_project=farm_project(job)[:255],
        farm_department=codes.step[:255],
        farm_sequence=codes.sequence[:255],
        farm_shot=codes.shot[:255],
        submitted_at=_when(job.get("creationTime")),
        started_at=_when(job.get("startingTime")),
        # Muster also gives an ending time to jobs still waiting or running; only a finished one has finished.
        finished_at=_when(job.get("endingTime")) if _finished(job.get("status")) else None,
        **details,
    )
