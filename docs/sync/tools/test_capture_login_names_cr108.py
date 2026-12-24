"""
CR-108 evidence (real responses): an administrator changes a login's first and last name.

A superuser reads a local login (its ``first_name``/``last_name``) and its person, changes the names
(``PATCH identity/users/{id}/``) and reads the person again (its name follows), is refused both names empty and a
directory login's name (``name_managed_by_directory``); the directory login's detail (``auth_source: ldap``) is kept
for the person form. E-mail addresses are all ``@example.test``. Pytest test database only, inside a rolled-back
transaction.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_login_names_cr108.py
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
def test_capture_login_names_cr108(django_user_model, django_capture_on_commit_callbacks):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.models import ExternalIdentity, Profile
    from apps.masterdata.models import Person

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=open(os.devnull, "w"), stderr=open(os.devnull, "w"))

    admin = django_user_model.objects.create_superuser(email="root@example.test", password="Login-Names-Admin!9")
    with django_capture_on_commit_callbacks(execute=True):
        login = django_user_model.objects.create_user(email="sarah.jenkins@example.test", password="Login-Names-User!9")
        Profile.objects.update_or_create(user=login, defaults={"first_name": "Sarah", "last_name": "Jenkins", "display_name": "Sarah Jenkins"})
        directory = django_user_model.objects.create_user(email="jdoe@example.test", password="Login-Names-User!9")
        Profile.objects.update_or_create(user=directory, defaults={"first_name": "John", "last_name": "Doe", "display_name": "John Doe"})
    ExternalIdentity.objects.create(user=directory, provider="ldap", subject="uuid-jdoe", username="jdoe", dn="uid=jdoe")
    person = Person.objects.get(user=login)
    directory_person = Person.objects.get(user=directory)

    a = APIClient()
    a.force_authenticate(user=admin)
    user_url = f"/api/v1/identity/users/{login.pk}/"

    flow = {
        "user_detail": call(a, "GET", user_url),
        "person_detail": call(a, "GET", f"/api/v1/people/{person.pk}/"),
        "names_empty_400": call(a, "PATCH", user_url, {"first_name": "", "last_name": " "}),
        "directory_user_detail": call(a, "GET", f"/api/v1/identity/users/{directory.pk}/"),
        "directory_person_detail": call(a, "GET", f"/api/v1/people/{directory_person.pk}/"),
        "directory_names_400": call(a, "PATCH", f"/api/v1/identity/users/{directory.pk}/", {"first_name": "Jon"}),
    }
    with django_capture_on_commit_callbacks(execute=True):
        flow["names_patch"] = call(a, "PATCH", user_url, {"first_name": "Sara", "last_name": "Jenkins-Rao"})
    flow["person_after"] = call(a, "GET", f"/api/v1/people/{person.pk}/")
    assert flow["person_after"]["body"]["name"] == "Sara Jenkins-Rao"

    (OUT / "identity" / "_login_names_cr108_flow.json").write_text(json.dumps(flow, indent=1, sort_keys=True, default=str))
