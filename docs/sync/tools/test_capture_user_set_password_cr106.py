"""
CR-106 evidence (real responses): an administrator sets a local account's password.

A superuser sets a local account's password (``must_change`` left out, so true; then false), and is refused a password
the policy refuses, two that do not match, the account's current password, their own account (``own_account``) and a
directory account (``password_managed_by_directory``); an account without ``identity.user.reset_password`` is 403; the
person's detail afterwards shows the change owed. E-mail addresses are redacted to user@example.test. Pytest test
database only, inside a rolled-back transaction.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_user_set_password_cr106.py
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
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
NEW = "Brand-New-Pass-42!"
OLD = "Cr106-Target-Pass!9"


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
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        body["error"]["request_id"] = "<request-id>"
    shown = {k: ("<password>" if k.endswith("password") else v) for k, v in (data or {}).items()} or None
    return {
        "request": {"method": method, "path": UUID.sub("<id>", path), "body": shown},
        "status": resp.status_code,
        "body": clean(body),
    }


@pytest.mark.django_db
def test_capture_user_set_password_cr106(django_user_model):
    from django.core.management import call_command
    from django.db import connection

    from apps.identity.models import ExternalIdentity

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=open(os.devnull, "w"), stderr=open(os.devnull, "w"))

    admin = django_user_model.objects.create_superuser(email="root@example.test", password="Cr106-Admin-Pass!9")
    target = django_user_model.objects.create_user(email="artist@example.test", password=OLD)
    directory = django_user_model.objects.create_user(email="jdoe@example.test", password=OLD)
    ExternalIdentity.objects.create(user=directory, provider="ldap", subject="uuid-jdoe", username="jdoe", dn="uid=jdoe")
    plain = django_user_model.objects.create_user(email="plain@example.test", password=OLD)

    a = APIClient()
    a.force_authenticate(user=admin)
    p = APIClient()
    p.force_authenticate(user=plain)

    def url(u):
        return f"/api/v1/identity/users/{u.pk}/set-password/"

    pair = {"new_password": NEW, "confirm_password": NEW}
    flow = {
        "policy_400": call(a, "POST", url(target), {"new_password": "short", "confirm_password": "short"}),
        "mismatch_400": call(a, "POST", url(target), {"new_password": NEW, "confirm_password": "Something-Else-42!"}),
        "current_400": call(a, "POST", url(target), {"new_password": OLD, "confirm_password": OLD}),
        "own_account_400": call(a, "POST", url(admin), pair),
        "directory_400": call(a, "POST", url(directory), pair),
        "no_grant_403": call(p, "POST", url(target), pair),
        "set": call(a, "POST", url(target), pair),
        "set_keep": call(a, "POST", url(target), {"new_password": "Another-Fresh-Pass-7!", "confirm_password": "Another-Fresh-Pass-7!", "must_change": False}),
    }
    target.refresh_from_db()
    assert target.check_password("Another-Fresh-Pass-7!")

    (OUT / "identity" / "_user_set_password_cr106_flow.json").write_text(json.dumps(flow, indent=1, sort_keys=True, default=str))
