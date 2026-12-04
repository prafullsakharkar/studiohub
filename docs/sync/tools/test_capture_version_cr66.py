"""
CR-66 evidence (real responses): `GET /api/v1/info/version/` names the build's release.

`release` is a build of a tag (APP_VERSION=v4.32.0, DJANGO_ENV=production), `between` a build between
releases (`git describe --tags` of a later commit), `none` a build without APP_VERSION. Anonymous
requests, as the sign-in page sends them. Pytest test database only, inside a rolled-back transaction.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_version_cr66.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])
URL = "/api/v1/info/version/"


def call(client: APIClient) -> dict:
    resp = client.get(URL)
    headers = {h: resp.get(h) for h in ("Content-Type", "X-Request-ID") if resp.get(h)}
    return {
        "request": {"method": "GET", "path": URL, "body": None},
        "status": resp.status_code,
        "headers": headers,
        "body": resp.json(),
    }


@pytest.mark.django_db
def test_capture_version_cr66():
    from django.db import connection

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    client = APIClient()
    cases = {}
    with override_settings(APP_VERSION="v4.32.0", APP_ENVIRONMENT="production"):
        cases["release"] = call(client)
    with override_settings(APP_VERSION="v4.32.0-2-gabc1234", APP_ENVIRONMENT="docker"):
        cases["between"] = call(client)
    with override_settings(APP_VERSION="", APP_ENVIRONMENT="local"):
        cases["none"] = call(client)

    assert all(case["status"] == 200 for case in cases.values())
    out = OUT / "core" / "_version_cr66.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"view": "VersionInfoView", "cr": "CR-66", **cases}, indent=2) + "\n")
