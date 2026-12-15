"""
CR-96 evidence: adding directory people before their first sign-in, with a role, from the API.

Real responses from the backend on the pytest test database, inside a rolled-back transaction. Only the
directory is ldap3's in-memory mock (the fake the backend tests use); every API layer is the real code.

    cd backend
    SYNC_SAMPLES_OUT=../docs/sync/samples \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q \
      ../docs/sync/tools/test_capture_directory_add_cr96.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

OUT = Path(os.environ["SYNC_SAMPLES_OUT"])
ADD = "/api/v1/identity/directory/add/"


def call(client, method, path, data=None):
    send = getattr(client, method.lower())
    resp = send(path, data=data, format="json") if data is not None else send(path)
    try:
        body = resp.json()
    except Exception:
        body = {"_non_json": resp.get("Content-Type"), "_len": len(resp.content)}
    return {"request": {"method": method, "path": path, "body": data}, "status": resp.status_code, "body": body}


@pytest.mark.django_db
def test_capture_directory_add_cr96(monkeypatch):
    from django.core.cache import cache
    from django.core.management import call_command
    from django.db import connection

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    call_command("init_platform", stdout=open(os.devnull, "w"), stderr=open(os.devnull, "w"))
    cache.clear()

    from apps.identity.models import Role
    from apps.identity.tests.directory_helpers import FakeDirectory, as_user, configure, give_role, session
    from apps.identity.tests.factories import UserFactory

    fake = FakeDirectory()
    fake.install(monkeypatch)
    configure()

    admin = as_user(UserFactory.create(email="superuser@example.test", is_superuser=True, is_staff=True))
    platform_admin_user = UserFactory.create(email="platform.admin@example.test")
    give_role(platform_admin_user, "platform-admin")
    platform_admin = as_user(platform_admin_user)
    artist_user = UserFactory.create(email="artist@example.test")
    give_role(artist_user, "artist")
    artist = as_user(artist_user)
    UserFactory.create(email="taken@example.test")

    fake.add("jdoe", mail="jane@example.test", given="Jane", sn="Doe")
    fake.add("sam", mail="sam@example.test", given="Sam", sn="Signed")
    fake.add("nomail", no_mail=True, given="No", sn="Mail")
    fake.add("taken", mail="taken@example.test", given="Tak", sn="En")
    fake.add("twin")
    fake.add("twin", dn="uid=twin,ou=more,ou=people,dc=studio,dc=test", subject="uuid-twin-2")
    fake.add("kim", mail="kim@example.test", given="Kim", sn="Default")
    session("sam")

    lead = Role.objects.get(code="lead-artist")
    names = ["jdoe", "sam", "ghost", "nomail", "taken", "twin"]

    flow: dict = {}
    flow["add_artist"] = call(artist, "POST", ADD, {"usernames": ["jdoe"]})
    flow["add_system_role_not_superuser"] = call(platform_admin, "POST", ADD, {"usernames": ["jdoe"], "role_id": str(lead.pk), "dry_run": True})
    flow["add_check"] = call(admin, "POST", ADD, {"usernames": names, "role_id": str(lead.pk), "dry_run": True})
    flow["add"] = call(admin, "POST", ADD, {"usernames": names, "role_id": str(lead.pk)})
    flow["add_again"] = call(admin, "POST", ADD, {"usernames": ["jdoe"], "role_id": str(lead.pk), "dry_run": True})
    flow["add_default_role"] = call(admin, "POST", ADD, {"usernames": ["kim"]})
    flow["add_empty"] = call(admin, "POST", ADD, {"usernames": []})
    flow["add_too_many"] = call(admin, "POST", ADD, {"usernames": [f"u{i}" for i in range(201)]})
    flow["add_unknown_role"] = call(admin, "POST", ADD, {"usernames": ["jdoe"], "role_id": "00000000-0000-4000-8000-000000000000"})
    fake.down = True
    flow["add_outage"] = call(admin, "POST", ADD, {"usernames": ["jdoe"]})
    fake.down = False
    configure(enabled=False)
    flow["add_sign_in_off"] = call(admin, "POST", ADD, {"usernames": ["jdoe"]})

    (OUT / "identity").mkdir(parents=True, exist_ok=True)
    (OUT / "identity" / "_directory_add_cr96_flow.json").write_text(json.dumps(flow, indent=1, sort_keys=True, default=str))
