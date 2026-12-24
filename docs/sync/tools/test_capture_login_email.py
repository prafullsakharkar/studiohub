"""
Evidence (real responses): an administrator changes a login's e-mail, and its person follows.

A superuser changes a local login's e-mail (``PATCH identity/users/{id}/``), is refused one another login has, and the
linked person's e-mail is then the new one; the person form's own e-mail change is refused while the person has a
login (``Owned by the linked user account``). E-mail addresses are kept as written (all ``@example.test``). Pytest test
database only, inside a rolled-back transaction.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_login_email.py
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest
from rest_framework.test import APIClient

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def call(client, method, path, data=None):
    send = getattr(client, method.lower())
    resp = send(path, data=data, format="json") if data is not None else send(path)
    body = resp.json()
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        body["error"]["request_id"] = "<request-id>"
    return {"request": {"method": method, "path": UUID.sub("<id>", path), "body": data}, "status": resp.status_code, "body": body}


@pytest.mark.django_db
def test_capture_login_email(django_user_model, django_capture_on_commit_callbacks):
    from django.core.management import call_command
    from django.db import connection

    from apps.masterdata.models import Person

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=open(os.devnull, "w"), stderr=open(os.devnull, "w"))

    admin = django_user_model.objects.create_superuser(email="root@example.test", password="Login-Email-Admin!9")
    with django_capture_on_commit_callbacks(execute=True):
        login = django_user_model.objects.create_user(email="old.name@example.test", password="Login-Email-User!9")
    person = Person.objects.get(user=login)

    a = APIClient()
    a.force_authenticate(user=admin)
    user_url = f"/api/v1/identity/users/{login.pk}/"
    person_url = f"/api/v1/people/{person.pk}/"

    flow = {"person_email_refused": call(a, "PATCH", person_url, {"email": "new.name@example.test"})}
    flow["user_email_taken"] = call(a, "PATCH", user_url, {"email": "root@example.test"})
    with django_capture_on_commit_callbacks(execute=True):
        flow["user_email"] = call(a, "PATCH", user_url, {"email": "new.name@example.test"})
    flow["person_after"] = call(a, "GET", person_url)
    assert flow["person_after"]["body"]["email"] == "new.name@example.test"

    (OUT / "identity" / "_login_email_flow.json").write_text(json.dumps(flow, indent=1, sort_keys=True, default=str))
