"""
CR-67 evidence (real responses): `GET /api/v1/info/status/` says which systems answer.

`operational`: the test database and cache answer. `cache_down`: a cache that keeps nothing
(Django's DummyCache). `database_down`: the database connection refuses (`OperationalError`). Anonymous
requests, as the sign-in page sends them. Pytest test database only, inside a rolled-back transaction.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_status_cr67.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])
URL = "/api/v1/info/status/"


def call(client: APIClient) -> dict:
    from apps.core.api.views.status import forget_status

    forget_status()
    resp = client.get(URL)
    headers = {h: resp.get(h) for h in ("Content-Type", "X-Request-ID") if resp.get(h)}
    return {
        "request": {"method": "GET", "path": URL, "body": None},
        "status": resp.status_code,
        "headers": headers,
        "body": resp.json(),
    }


@pytest.mark.django_db
def test_capture_status_cr67(monkeypatch):
    from django.db import OperationalError, connection
    from django.db.backends.base.base import BaseDatabaseWrapper

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    client = APIClient()
    cases = {"operational": call(client)}
    with override_settings(
        CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}}
    ):
        cases["cache_down"] = call(client)

    def refuse(*args, **kwargs):
        raise OperationalError("connection refused")

    with monkeypatch.context() as m:
        m.setattr(BaseDatabaseWrapper, "cursor", refuse)  # the check runs in its own thread
        cases["database_down"] = call(client)

    assert [c["body"]["status"] for c in cases.values()] == ["operational", "degraded", "degraded"]
    out = OUT / "core" / "_status_cr67.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"view": "SystemStatusView", "cr": "CR-67", **cases}, indent=2) + "\n"
    )
