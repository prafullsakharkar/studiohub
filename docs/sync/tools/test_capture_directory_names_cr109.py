"""
CR-109 evidence (real responses): an administrator changes a directory login's name, and goes back.

A superuser reads a directory login (``name_set_here`` false), sets its names (``PATCH identity/users/{id}/``) and
reads it and its person again (marked, the person follows); a sign-in's refresh with another directory name leaves
it; ``name_from_directory: true`` clears the mark and the next refresh copies the directory's name. Refused: going
back with a name, and a local login going back. E-mail addresses are all ``@example.test``. Pytest test database
only, inside a rolled-back transaction.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_directory_names_cr109.py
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
def test_capture_directory_names_cr109(django_user_model, django_capture_on_commit_callbacks):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.models import ExternalIdentity, Profile
    from apps.identity.services.directory.client import DirectoryEntry
    from apps.identity.services.directory.sign_in import DirectorySignIn
    from apps.masterdata.models import Person

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=open(os.devnull, "w"), stderr=open(os.devnull, "w"))

    admin = django_user_model.objects.create_superuser(email="root@example.test", password="Dir-Names-Admin!9")
    with django_capture_on_commit_callbacks(execute=True):
        directory = django_user_model.objects.create_user(email="jdoe@example.test", password="Dir-Names-User!9")
        Profile.objects.update_or_create(user=directory, defaults={"first_name": "John", "last_name": "Doe", "display_name": "John Doe"})
        local = django_user_model.objects.create_user(email="asha@example.test", password="Dir-Names-User!9")
    identity = ExternalIdentity.objects.create(user=directory, provider="ldap", subject="uuid-jdoe", username="jdoe", dn="uid=jdoe")
    person = Person.objects.get(user=directory)
    entry = DirectoryEntry(dn="uid=jdoe", subject="uuid-jdoe", username="jdoe", email="jdoe@example.test", first_name="Johnny", last_name="Doe", display_name="Johnny Doe")

    a = APIClient()
    a.force_authenticate(user=admin)
    url = f"/api/v1/identity/users/{directory.pk}/"
    flow = {"user_detail": call(a, "GET", url), "person_detail": call(a, "GET", f"/api/v1/people/{person.pk}/")}
    with django_capture_on_commit_callbacks(execute=True):
        flow["names_patch"] = call(a, "PATCH", url, {"first_name": "Jon", "last_name": "Doe-Rao"})
    with django_capture_on_commit_callbacks(execute=True):
        DirectorySignIn.refresh(identity=identity, entry=entry)
    flow["user_after_sign_in"] = call(a, "GET", url)
    flow["person_after_sign_in"] = call(a, "GET", f"/api/v1/people/{person.pk}/")
    flow["back_with_name_400"] = call(a, "PATCH", url, {"name_from_directory": True, "first_name": "Jon"})
    flow["local_back_400"] = call(a, "PATCH", f"/api/v1/identity/users/{local.pk}/", {"name_from_directory": True})
    flow["back"] = call(a, "PATCH", url, {"name_from_directory": True})
    with django_capture_on_commit_callbacks(execute=True):
        DirectorySignIn.refresh(identity=identity, entry=entry)
    flow["person_after_back"] = call(a, "GET", f"/api/v1/people/{person.pk}/")
    assert flow["person_after_sign_in"]["body"]["name"] == "Jon Doe-Rao"
    assert flow["person_after_back"]["body"]["name"] == "Johnny Doe"

    (OUT / "identity" / "_directory_names_cr109_flow.json").write_text(json.dumps(flow, indent=1, sort_keys=True, default=str))
