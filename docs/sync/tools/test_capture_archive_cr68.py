"""
CR-68 evidence (real responses): archiving a sequence takes everything inside it along, and the
Archived items page lists, restores and permanently deletes.

One sequence with a shot, a task on the shot, a task on the sequence and a published version is
archived; then the page's list (roots only, and every row), a refused restore of the shot (its
sequence is still archived), a dry run and a permanent delete of the sequence, and a 403 for a
production admin without ``production.purge``. Pytest test database only, rolled back.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_archive_cr68.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from rest_framework.test import APIClient

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])


def call(client: APIClient, method: str, path: str, body=None, params=None) -> dict:
    if method == "GET":
        resp = client.get(path, params or {})
    else:
        resp = client.post(path, body or {}, format="json")
    headers = {h: resp.get(h) for h in ("Content-Type", "X-Request-ID") if resp.get(h)}
    return {
        "request": {"method": method, "path": path, "params": params, "body": body},
        "status": resp.status_code,
        "headers": headers,
        "body": resp.json() if resp.content else None,
    }


@pytest.mark.django_db
def test_capture_archive_cr68():
    from django.db import connection

    from apps.deliveries.tests.helpers import published_version
    from apps.identity.tests.factories import UserFactory
    from apps.identity.tests.rbac_helpers import grant_permissions
    from apps.production.models import ProjectMembership
    from apps.production.tests.factories import (
        EpisodeFactory,
        ProjectFactory,
        SequenceFactory,
        ShotFactory,
        TaskFactory,
    )

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    show = ProjectFactory.create(code="ARC68", name="Archive Show", workflow_type="episodic")
    episode = EpisodeFactory.create(project=show, code="EP01")
    sequence = SequenceFactory.create(project=show, code="ARC68_SQ010", name="Opening", episode=episode)
    shot = ShotFactory.create(project=show, code="ARC68_SH010", name="Wide", sequence=sequence, episode=episode)
    task = TaskFactory.create(project=show, code="ARC68_T01", title="Comp", shot=shot, entity_type="Shot")
    TaskFactory.create(project=show, code="ARC68_T02", title="Layout", sequence=sequence, entity_type="Sequence")
    published_version(show, shot=shot, task=task)

    producer = UserFactory.create(email="producer@example.com")
    grant_permissions(producer, "sequence.view", "sequence.delete", "shot.view", "shot.update")
    ProjectMembership.objects.create(user=producer, project=show, status="active", role="Producer")
    production = APIClient()
    production.force_authenticate(user=producer)

    admin_user = UserFactory.create(email="platform.admin@example.com")
    grant_permissions(admin_user, "production.purge")
    admin = APIClient()
    admin.force_authenticate(user=admin_user)

    archive_path = f"/api/v1/sequences/{sequence.id}/archive/"
    cases = {"archive_sequence": call(production, "POST", archive_path)}
    cases["restore_shot_refused"] = call(production, "POST", f"/api/v1/shots/{shot.id}/restore/")
    cases["list_roots"] = call(admin, "GET", "/api/v1/production/archive/")
    cases["list_any"] = call(admin, "GET", "/api/v1/production/archive/", params={"archived_with": "any"})
    cases["list_forbidden"] = call(production, "GET", "/api/v1/production/archive/")
    target = {"type": "sequence", "id": str(sequence.id)}
    cases["restore_child_refused"] = call(
        admin, "POST", "/api/v1/production/archive/restore/", {"type": "shot", "id": str(shot.id)}
    )
    cases["purge_dry_run"] = call(admin, "POST", "/api/v1/production/archive/purge/", {**target, "dry_run": True})
    cases["purge"] = call(admin, "POST", "/api/v1/production/archive/purge/", target)
    cases["list_after_purge"] = call(admin, "GET", "/api/v1/production/archive/")

    assert cases["archive_sequence"]["status"] == 200
    assert cases["restore_shot_refused"]["status"] == 400
    assert cases["list_forbidden"]["status"] == 403
    assert cases["purge"]["body"]["counts"] == cases["purge_dry_run"]["body"]["counts"]
    assert cases["list_after_purge"]["body"]["count"] == 0
    out = OUT / "production" / "_archive_cr68.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"view": "ArchiveListView/ArchiveRestoreView/ArchivePurgeView", "cr": "CR-68", **cases}, indent=2, default=str)
        + "\n"
    )
