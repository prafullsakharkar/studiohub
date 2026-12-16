"""
CR-98: fill when each person was last seen from their sessions.

Nothing wrote ``User.last_seen`` before ``SessionActivity.touch`` did, so it was empty for everyone.
Each session kept its own ``last_activity``: the newest one is when the person was last seen. Values
already there are kept, and a person without a session stays empty. Not reversed: the column was empty.
"""

from __future__ import annotations

from django.db import migrations
from django.db.models import OuterRef, Subquery


def fill(apps, schema_editor):
    User = apps.get_model("identity", "User")
    UserSession = apps.get_model("identity", "UserSession")
    newest = (
        UserSession._base_manager.filter(user_id=OuterRef("pk"))
        .order_by("-last_activity")
        .values("last_activity")[:1]
    )
    User._base_manager.filter(last_seen__isnull=True).update(last_seen=Subquery(newest))


class Migration(migrations.Migration):
    dependencies = [
        ("identity", "0006_cr61_link_existing_by_email"),
    ]

    operations = [
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
