"""
CR-114 evidence (real responses): restore brings back a deleted or archived login.

A superuser deletes a local login (it is closed too), reads it (``is_deleted: true``) and its person (which still points
at it), finds it with ``?deleted=true&email=``, is refused a new login with its e-mail (400 ``email_taken_deleted``),
restores it (active again) and reads it again; an archived login is restored to active. A lead-artist, who sees only
themselves, gets nothing for ``?deleted=true``. E-mail addresses are all ``@example.test``. Pytest test database only,
inside a rolled-back transaction.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_restore_logins_cr114.py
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
    body = resp.json() if resp.content else None
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        body["error"]["request_id"] = "<request-id>"
    shown = (
        {k: ("<redacted>" if k == "password" else v) for k, v in data.items()}
        if isinstance(data, dict)
        else data
    )
    return {
        "request": {"method": method, "path": UUID.sub("<id>", path), "body": shown},
        "status": resp.status_code,
        "body": body,
    }


@pytest.mark.django_db
def test_capture_restore_logins_cr114(django_user_model, django_capture_on_commit_callbacks):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.models import Profile
    from apps.identity.tests.directory_helpers import give_role
    from apps.masterdata.models import Person

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    with open(os.devnull, "w") as quiet:
        call_command("init_platform", stdout=quiet, stderr=quiet)

    admin = django_user_model.objects.create_superuser(
        email="root@example.test", password="Restore-Logins-Admin!9"
    )
    with django_capture_on_commit_callbacks(execute=True):
        login = django_user_model.objects.create_user(
            email="swati.wagh@example.test", password="Restore-Logins-User!9"
        )
        Profile.objects.update_or_create(
            user=login,
            defaults={"first_name": "Swati", "last_name": "Wagh", "display_name": "Swati Wagh"},
        )
        shelved = django_user_model.objects.create_user(
            email="kiran.rao@example.test", password="Restore-Logins-User!9"
        )
        lead = django_user_model.objects.create_user(
            email="lead@example.test", password="Restore-Logins-User!9"
        )
    give_role(login, "artist")
    give_role(lead, "lead-artist")
    person = Person.objects.get(user=login)

    a = APIClient()
    a.force_authenticate(user=admin)
    user_url = f"/api/v1/identity/users/{login.pk}/"

    flow = {"delete": call(a, "DELETE", user_url)}
    flow["deleted_detail"] = call(a, "GET", user_url)
    flow["deleted_person"] = call(a, "GET", f"/api/v1/people/{person.pk}/")
    flow["deleted_list"] = call(
        a, "GET", "/api/v1/identity/users/?deleted=true&email=swati.wagh@example.test"
    )
    flow["create_refused"] = call(
        a,
        "POST",
        "/api/v1/identity/users/",
        {"email": "Swati.Wagh@example.test", "password": "Restore-Logins-New!9"},
    )
    as_lead = APIClient()
    as_lead.force_authenticate(user=lead)
    flow["deleted_list_as_lead"] = call(as_lead, "GET", "/api/v1/identity/users/?deleted=true")
    flow["restore"] = call(a, "POST", f"{user_url}restore/")
    flow["restored_detail"] = call(a, "GET", user_url)
    flow["restored_person"] = call(a, "GET", f"/api/v1/people/{person.pk}/")

    shelved_url = f"/api/v1/identity/users/{shelved.pk}/"
    flow["archive"] = call(a, "POST", f"{shelved_url}archive/")
    flow["archived_detail"] = call(a, "GET", shelved_url)
    flow["restore_archived"] = call(a, "POST", f"{shelved_url}restore/")
    flow["restored_archived_detail"] = call(a, "GET", shelved_url)

    assert flow["deleted_detail"]["body"]["is_deleted"] is True
    assert flow["create_refused"]["body"]["error"]["code"] == "email_taken_deleted"
    assert flow["restored_detail"]["body"]["is_active"] is True
    assert flow["restored_archived_detail"]["body"]["is_active"] is True

    out = OUT / "identity" / "_restore_logins_cr114_flow.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(flow, indent=1, sort_keys=True, default=str) + "\n")
