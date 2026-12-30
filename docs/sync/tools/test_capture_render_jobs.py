"""
CR-111 evidence for the task page's Renders tab: one task's render jobs, as its assignee, a lead and another artist
see them, after two syncs (the second without the running job, which the farm dropped).

Real responses from the backend on the pytest test database, inside a rolled-back transaction. Only the Muster
Dispatcher is a stand-in (the sync tests' kind); the settings rules, the sync, the linking, who sees what and every
API layer are the real code.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_render_jobs.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])
SETTINGS = "/api/v1/rendering/settings/"
JOBS = "/api/v1/rendering/jobs/"
SCENE = "/ASE/01prj/GRO/prod/shotpub/{seq}/{shot}/lit_scene/chars_ch/source/gro_{seq}_{shot}_lit_scene_chars_ch_source_{v}.ma"


def call(client, method, path, data=None):
    send = getattr(client, method.lower())
    resp = send(path, data=data, format="json") if data is not None else send(path)
    body = resp.json() if resp.content else None
    shown = (
        {k: ("<redacted>" if k == "password" else v) for k, v in data.items()}
        if isinstance(data, dict)
        else data
    )
    return {
        "request": {"method": method, "path": path, "body": shown},
        "status": resp.status_code,
        "body": body,
    }


def _job(
    job_id,
    version,
    layer,
    status,
    progress,
    created,
    *,
    started=0,
    ended=0,
    paused=False,
    seq="100",
    shot="0230",
    artist="first.last",
    step="Lighting",
):
    return {
        "jobId": job_id,
        "jobName": f"gro_{seq}_{shot}_lit_scene_chars_ch_source_{version}_1001_1052_{artist}_{layer}",
        "templateId": 104,
        "objectType": 0,
        "packetType": 1,
        "project": "GRO",
        "shot": f"gro/{seq}/{shot}/{step}",
        "owner": "admin",
        "status": status,
        "progress": progress,
        "isPaused": paused,
        "creationTime": created,
        "startingTime": started,
        "endingTime": ended,
    }


# The farm's queue at the first sync: done, failed, running and paused renders of one lighting task.
FIRST = [
    _job(
        2666150,
        "v001",
        "left_char01_bty",
        1024,
        100.0,
        1798590000,
        started=1798590010,
        ended=1798593600,
    ),
    _job(
        2666180, "v002", "left_bg_bty", 4096, 37.0, 1798600000, started=1798600010, ended=1798601200
    ),
    _job(2666209, "v002", "left_char01_bty", 2, 61.5, 1798606438, started=1798606448),
    _job(2666230, "v002", "right_char01_bty", 1, 0.0, 1798606500, paused=True),
]


# Two more at the second sync, for the Farm page: one on a shot StudioHub does not have yet (linked to the project
# only), one on another artist's task.
FARM = [
    _job(2666300, "v001", "bty", 2, 12.0, 1798607000, started=1798607010, seq="130", shot="1040"),
    _job(
        2666310,
        "v003",
        "bty",
        1024,
        100.0,
        1798604000,
        started=1798604010,
        ended=1798605000,
        shot="0240",
        artist="other.artist",
    ),
]


# One more at a third sync, for the shot page: a compositing render of the same shot by another artist, so the shot's
# Renders tab lists two tasks.
SHOT = [
    _job(
        2666400,
        "v001",
        "comp",
        1024,
        100.0,
        1798608000,
        started=1798608010,
        ended=1798608600,
        artist="other.artist",
        step="Compositing",
    ),
]


def _codes(name):
    parts = name.split("_")
    return {"seq": parts[1], "shot": parts[2], "v": parts[8]}


class StandIn:
    """The Dispatcher, answering with ``jobs``."""

    def __init__(self, jobs):
        self.queue = jobs

    def sign_in(self):
        return None

    def templates(self):
        return {104: "MayaRenderTestEnvFrames"}

    def jobs(self, *, top=None):
        return self.queue[:top] if top else list(self.queue)

    def attributes(self, *, skip, top):
        return {
            str(job["jobId"]): {
                "job_file": {"value": SCENE.format(**_codes(job["jobName"])), "state": True},
                "start_frame": {"value": "1001", "state": True},
                "end_frame": {"value": "1052", "state": True},
            }
            for job in self.queue[skip : skip + top]
        }


@pytest.mark.django_db
def test_capture_render_jobs(monkeypatch):
    from django.core.management import call_command
    from django.db import connection

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    with open(os.devnull, "w") as quiet:
        call_command("init_platform", stdout=quiet, stderr=quiet)

    from apps.identity.models import ExternalIdentity
    from apps.identity.tests.directory_helpers import as_user, give_role
    from apps.identity.tests.factories import UserFactory
    from apps.production.models import ProjectMembership
    from apps.production.tests.factories import (
        ProjectFactory,
        SequenceFactory,
        ShotFactory,
        TaskFactory,
    )
    from apps.rendering.services import muster_client
    from apps.rendering.services.sync import MusterSyncService

    def person(email, role):
        user = UserFactory.create(email=email)
        give_role(user, role)
        return user

    admin_user = UserFactory.create(email="platform.admin@example.test", is_staff=True)
    give_role(admin_user, "platform-admin")
    admin = as_user(admin_user)
    artist_user = person("first.last@example.test", "artist")
    ExternalIdentity.objects.create(
        user=artist_user, subject="uid-first.last", username="first.last"
    )
    lead_user = person("lead@example.test", "lead-artist")
    other_user = person("other.artist@example.test", "artist")
    ExternalIdentity.objects.create(
        user=other_user, subject="uid-other.artist", username="other.artist"
    )

    project = ProjectFactory.create(code="GRO", name="GRO")
    for user in (artist_user, lead_user, other_user):
        ProjectMembership.objects.create(user=user, project=project, status="active", role="Artist")
    sequence = SequenceFactory.create(project=project, code="GRO_100", name="100")
    shot = ShotFactory.create(project=project, code="GRO_100_0230", name="0230", sequence=sequence)
    task = TaskFactory.create(
        project=project,
        code="GRO_100_0230_LGT",
        title="Lighting",
        shot=shot,
        entity_type="Shot",
        entity_id=str(shot.pk),
        department="Lighting",
        assignee=artist_user,
    )
    other_shot = ShotFactory.create(
        project=project, code="GRO_100_0240", name="0240", sequence=sequence
    )
    TaskFactory.create(
        project=project,
        code="GRO_100_0230_CMP",
        title="Compositing",
        shot=shot,
        entity_type="Shot",
        entity_id=str(shot.pk),
        department="Compositing",
        assignee=other_user,
    )
    quiet_shot = ShotFactory.create(
        project=project, code="GRO_100_0250", name="0250", sequence=sequence
    )
    TaskFactory.create(
        project=project,
        code="GRO_100_0240_LGT",
        title="Lighting",
        shot=other_shot,
        entity_type="Shot",
        entity_id=str(other_shot.pk),
        department="Lighting",
        assignee=other_user,
    )

    stand_in = {"client": StandIn(FIRST)}
    monkeypatch.setattr(
        muster_client.MusterClient,
        "from_configuration",
        classmethod(lambda cls, config: stand_in["client"]),
    )
    setup = {
        "base_url": "http://192.168.1.33:9890",
        "username": "studiohub",
        "password": "s3cret!",
        "projects": ["GRO"],
    }
    assert call(admin, "PATCH", SETTINGS, setup)["status"] == 200
    assert call(admin, "POST", SETTINGS + "test/")["body"]["ok"] is True
    assert call(admin, "PATCH", SETTINGS, {"enabled": True})["status"] == 200

    task_jobs = f"{JOBS}?task={task.pk}"
    MusterSyncService.run()
    flow = {"task_jobs_first_sync": call(as_user(artist_user), "GET", task_jobs)}

    # The farm dropped the running job: StudioHub keeps it, with removed_at.
    stand_in["client"] = StandIn([job for job in FIRST if job["jobId"] != 2666209] + FARM)
    MusterSyncService.run()
    flow["task_jobs_assignee"] = call(as_user(artist_user), "GET", task_jobs)
    flow["task_jobs_lead"] = call(as_user(lead_user), "GET", task_jobs)
    flow["task_jobs_other_artist"] = call(as_user(other_user), "GET", task_jobs)
    flow["task_jobs_on_farm"] = call(as_user(artist_user), "GET", task_jobs + "&removed=false")
    # CR-113: the list pages; two a page shows the second page and its links.
    flow["task_jobs_page_1_of_2"] = call(as_user(artist_user), "GET", task_jobs + "&page_size=2")
    flow["task_jobs_page_2_of_2"] = call(
        as_user(artist_user), "GET", task_jobs + "&page_size=2&page=2"
    )

    # The Farm page: the toolbar's project, as a lead (render.view), with its filters, and the counts of its strip.
    lead = as_user(lead_user)
    farm = f"{JOBS}?project={project.pk}"
    flow["farm_lead"] = call(lead, "GET", farm)
    flow["farm_running"] = call(lead, "GET", farm + "&status=running")
    flow["farm_not_linked"] = call(lead, "GET", farm + "&linked=false")
    flow["farm_on_farm"] = call(lead, "GET", farm + "&removed=false")
    flow["farm_search_shot"] = call(lead, "GET", farm + "&search=GRO_100_0240")
    flow["farm_search_artist"] = call(lead, "GET", farm + "&search=other.artist")
    flow["farm_by_progress"] = call(lead, "GET", farm + "&ordering=-progress")
    flow["farm_count_running"] = call(
        lead, "GET", farm + "&status=running&removed=false&page_size=1"
    )
    # Without render.view: their own renders and their tasks' only.
    flow["farm_other_artist"] = call(as_user(other_user), "GET", farm)
    flow["farm_other_artist_mine"] = call(as_user(other_user), "GET", farm + "&owner=me")

    # The shot page: a third sync adds the shot's compositing render; ?shot= goes through the job's task.
    stand_in["client"] = StandIn([job for job in FIRST if job["jobId"] != 2666209] + FARM + SHOT)
    MusterSyncService.run()
    shot_jobs = f"{JOBS}?shot={shot.pk}"
    flow["shot_jobs_lead"] = call(lead, "GET", shot_jobs)
    flow["shot_jobs_artist"] = call(as_user(artist_user), "GET", shot_jobs)
    flow["shot_jobs_other_artist"] = call(as_user(other_user), "GET", shot_jobs)
    flow["shot_jobs_none"] = call(lead, "GET", f"{JOBS}?shot={quiet_shot.pk}")
    flow["shot_jobs_page_1_of_2"] = call(lead, "GET", shot_jobs + "&page_size=4")

    # My Work's render chips: the caller's own renders still on the farm, on the toolbar's project, newest first.
    mine = (
        f"{JOBS}?project={project.pk}&owner=me&removed=false&ordering=-submitted_at&page_size=500"
    )
    flow["my_work_renders_artist"] = call(as_user(artist_user), "GET", mine)
    flow["my_work_renders_other_artist"] = call(as_user(other_user), "GET", mine)
    flow["my_work_renders_lead"] = call(lead, "GET", mine)
    # ... and the tasks My Work lists beside them, as it asks for them (one status at a time).
    for name, user in (("artist", artist_user), ("other_artist", other_user)):
        task_list = f"/api/v1/tasks/?assignee_id={user.pk}&project_id={project.pk}&ordering=due_date&page_size=50"
        flow[f"my_work_tasks_{name}"] = call(
            as_user(user), "GET", task_list + "&status=Not%20Started"
        )

    out = OUT / "rendering" / "_render_jobs_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(flow, indent=2, sort_keys=True, default=str) + "\n")
