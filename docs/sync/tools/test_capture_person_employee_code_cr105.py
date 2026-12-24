"""
CR-105 evidence (real responses): a person's employee code.

A directory manager (superuser) creates a person with a code, changes it, and is refused a code in use (another case)
and one with a space; the people list is searched, filtered and sorted by it; a signed-in user with no permission
reads a person and sees the code (Q-105-3 = A). E-mail addresses are redacted to user@example.test.
Pytest test database only, inside a rolled-back transaction.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_person_employee_code_cr105.py
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest
from rest_framework.test import APIClient

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def clean(v):
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [clean(x) for x in v]
    if isinstance(v, str):
        return EMAIL.sub("user@example.test", v)
    return v


def call(client, method, path, data=None):
    send = getattr(client, method.lower())
    resp = send(path, data=data, format="json") if data is not None else send(path)
    try:
        body = resp.json()
    except Exception:
        body = {"_non_json": resp.get("Content-Type"), "_len": len(resp.content)}
    headers = {h: resp.get(h) for h in ("Content-Type", "X-Request-ID") if resp.get(h)}
    return {"request": {"method": method, "path": path, "body": data}, "status": resp.status_code, "headers": headers, "body": clean(body)}


@pytest.mark.django_db
def test_capture_person_employee_code_cr105(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=open(os.devnull, "w"), stderr=open(os.devnull, "w"))

    admin = django_user_model.objects.create_superuser(email="root@example.test", password="Cr105-Admin-Pass!9")
    reader_user = django_user_model.objects.create_user(email="reader@example.test", password="Cr105-Reader-Pass!9")
    a = APIClient()
    a.force_authenticate(user=admin)
    reader = APIClient()
    reader.force_authenticate(user=reader_user)

    flow: dict = {}
    flow["create"] = call(a, "POST", "/api/v1/people/", {"name": "Asha Rao", "employee_code": "MA0123", "seniority": "Senior", "timezone": "Asia/Kolkata", "availability_status": "Available"})
    assert flow["create"]["status"] == 201, flow["create"]
    pid = flow["create"]["body"]["id"]
    assert a.post("/api/v1/people/", {"name": "Ben Ito", "employee_code": "MA0007"}, format="json").status_code == 201
    assert a.post("/api/v1/people/", {"name": "Cara Noor"}, format="json").status_code == 201

    flow["create_duplicate_400"] = call(a, "POST", "/api/v1/people/", {"name": "Dup", "employee_code": "ma0123"})
    flow["create_space_400"] = call(a, "POST", "/api/v1/people/", {"name": "Spaced", "employee_code": "MA 0124"})
    flow["patch_code"] = call(a, "PATCH", f"/api/v1/people/{pid}/", {"employee_code": "MA0200"})
    flow["patch_clear_seniority"] = call(a, "PATCH", f"/api/v1/people/{pid}/", {"seniority": ""})
    flow["list_search"] = call(a, "GET", "/api/v1/people/?search=ma0200")
    flow["list_filter"] = call(a, "GET", "/api/v1/people/?employee_code=ma0007")
    flow["list_ordering"] = call(a, "GET", "/api/v1/people/?ordering=employee_code")
    flow["detail_reader"] = call(reader, "GET", f"/api/v1/people/{pid}/")
    flow["patch_reader_403"] = call(reader, "PATCH", f"/api/v1/people/{pid}/", {"employee_code": "MA9999"})

    for key in ("create_duplicate_400", "create_space_400"):
        assert flow[key]["status"] == 400, flow[key]
    assert flow["detail_reader"]["body"]["employee_code"] == "MA0200"
    assert flow["patch_reader_403"]["status"] == 403
    assert [r["name"] for r in flow["list_ordering"]["body"]["results"]] == ["Cara Noor", "Ben Ito", "Asha Rao"]

    (OUT / "masterdata").mkdir(parents=True, exist_ok=True)
    (OUT / "masterdata" / "_person_employee_code_cr105_flow.json").write_text(json.dumps(flow, indent=1, sort_keys=True, default=str))
