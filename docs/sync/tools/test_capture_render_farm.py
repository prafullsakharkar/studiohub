"""
CR-111 evidence for Settings -> Render farm: the settings, the connection test, turning the sync on, and the jobs list
after one sync.

Real responses from the backend on the pytest test database, inside a rolled-back transaction. Only the Muster
Dispatcher is a stand-in (the sync tests' kind); the settings rules, the sync, the linking and every API layer are the
real code. The password is redacted.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_render_farm.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])
SETTINGS = "/api/v1/rendering/settings/"
TEST = "/api/v1/rendering/settings/test/"
JOBS = "/api/v1/rendering/jobs/"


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


class StandIn:
    """The Dispatcher: one GRO lighting render of shot 100/0230, or a refused sign-in."""

    def __init__(self, refuse=False):
        self.refuse = refuse

    def sign_in(self):
        from apps.rendering.services.muster_client import MusterFault

        if self.refuse:
            raise MusterFault("sign_in_refused")

    def templates(self):
        return {104: "MayaRenderTestEnvFrames"}

    def jobs(self, *, top=None):
        job = {
            "jobId": 2666209,
            "jobName": "gro_100_0230_lit_scene_chars_ch_source_v002_1001_1052_first.last_left_char01_bty",
            "templateId": 104,
            "objectType": 0,
            "packetType": 1,
            "project": "GRO",
            "shot": "gro/100/0230/Lighting",
            "owner": "admin",
            "status": 2,
            "progress": 61.5,
            "isPaused": False,
            "creationTime": 1798606438,
            "startingTime": 1798606448,
            "endingTime": 0,
        }
        return [job][:top] if top else [job]

    def attributes(self, *, skip, top):
        return {
            "2666209": {
                "job_file": {
                    "value": "/ASE/01prj/GRO/prod/shotpub/100/0230/lit_scene/chars_ch/source/"
                    "gro_100_0230_lit_scene_chars_ch_source_v002.ma",
                    "state": True,
                },
                "start_frame": {"value": "1001", "state": True},
                "end_frame": {"value": "1052", "state": True},
            }
        }


@pytest.mark.django_db
def test_capture_render_farm(monkeypatch):
    from django.core.management import call_command
    from django.db import connection

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    with open(os.devnull, "w") as quiet:
        call_command("init_platform", stdout=quiet, stderr=quiet)

    from apps.identity.models import ExternalIdentity
    from apps.identity.tests.directory_helpers import as_user, give_role
    from apps.identity.tests.factories import UserFactory
    from apps.production.tests.factories import (
        ProjectFactory,
        SequenceFactory,
        ShotFactory,
        TaskFactory,
    )
    from apps.rendering.services import muster_client
    from apps.rendering.services.sync import MusterSyncService

    admin_user = UserFactory.create(email="platform.admin@example.test", is_staff=True)
    give_role(admin_user, "platform-admin")
    admin = as_user(admin_user)
    artist_user = UserFactory.create(email="first.last@example.test")
    give_role(artist_user, "artist")
    artist = as_user(artist_user)
    ExternalIdentity.objects.create(
        user=artist_user, subject="uid-first.last", username="first.last"
    )

    project = ProjectFactory.create(code="GRO", name="GRO")
    sequence = SequenceFactory.create(project=project, code="GRO_100", name="100")
    shot = ShotFactory.create(project=project, code="GRO_100_0230", name="0230", sequence=sequence)
    TaskFactory.create(
        project=project,
        code="GRO_100_0230_LGT",
        title="Lighting",
        shot=shot,
        entity_type="Shot",
        entity_id=str(shot.pk),
        department="Lighting",
        assignee=artist_user,
    )

    stand_in = {"client": StandIn(refuse=True)}
    monkeypatch.setattr(
        muster_client.MusterClient,
        "from_configuration",
        classmethod(lambda cls, config: stand_in["client"]),
    )

    flow = {
        "settings_initial": call(admin, "GET", SETTINGS),
        "settings_artist_403": call(artist, "GET", SETTINGS),
        "test_before_saving": call(admin, "POST", TEST),
        "settings_save": call(
            admin,
            "PATCH",
            SETTINGS,
            {
                "base_url": "http://192.168.1.33:9890/",
                "username": "studiohub",
                "password": "s3cret!",
                "timeout_seconds": 15,
                "projects": ["gro", " GRO "],
            },
        ),
        "settings_http_name_400": call(
            admin, "PATCH", SETTINGS, {"base_url": "http://muster.studio.lan:9890"}
        ),
        "settings_bad_project_400": call(admin, "PATCH", SETTINGS, {"projects": ["GR O"]}),
        "settings_enable_untested_400": call(admin, "PATCH", SETTINGS, {"enabled": True}),
        "test_refused": call(admin, "POST", TEST),
    }
    stand_in["client"] = StandIn()
    flow["test_passed"] = call(admin, "POST", TEST)
    flow["settings_enable"] = call(admin, "PATCH", SETTINGS, {"enabled": True})
    flow["settings_no_projects_while_on_400"] = call(admin, "PATCH", SETTINGS, {"projects": []})
    flow["settings_connection_while_on_400"] = call(
        admin, "PATCH", SETTINGS, {"base_url": "http://192.168.1.34:9890"}
    )
    MusterSyncService.run()
    flow["settings_after_sync"] = call(admin, "GET", SETTINGS)
    flow["jobs_after_sync"] = call(admin, "GET", JOBS)
    flow["jobs_artist_own"] = call(artist, "GET", JOBS + "?owner=me")
    flow["settings_password_cleared"] = call(
        admin, "PATCH", SETTINGS, {"enabled": False, "password": ""}
    )

    out = OUT / "rendering" / "_render_farm_settings_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(flow, indent=2, sort_keys=True, default=str) + "\n")
