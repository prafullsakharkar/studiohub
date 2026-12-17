"""`assistant.use` is given per person, through the role `ai-assistant` (docs/sync CR-103)."""

from __future__ import annotations

import pytest
from django.core.management import call_command

from apps.core.management.commands.init_platform import (
    ASSISTANT_USE,
    PERMISSION_SPECS,
    ROLE_SPECS,
    Command,
)
from apps.identity.models import Permission, Role, RolePermission, UserRole
from apps.identity.resolvers.permission import PermissionResolver
from apps.identity.tests.factories import UserFactory

ROLE = "ai-assistant"
OTHERS = sorted(spec["code"] for spec in ROLE_SPECS if spec["code"] not in (ROLE, "platform-admin"))


def test_one_role_grants_it_and_nothing_else():
    matrix = Command()._role_perm_matrix({spec[0]: object() for spec in PERMISSION_SPECS})

    assert matrix[ROLE] == [ASSISTANT_USE]
    assert {code for code, held in matrix.items() if ASSISTANT_USE in held} == {
        ROLE,
        "platform-admin",
    }


@pytest.mark.django_db
def test_a_database_where_every_role_had_it_is_brought_in_line(seeded_platform_module):
    permission = Permission.objects.get(code=ASSISTANT_USE)
    for role in Role.objects.filter(code__in=OTHERS):
        RolePermission.objects.get_or_create(
            role=role, permission=permission, defaults={"granted": True}
        )

    call_command("init_platform", verbosity=0)

    holders = RolePermission.all_objects.filter(permission=permission)
    assert set(holders.values_list("role__code", flat=True)) == {ROLE, "platform-admin"}


@pytest.mark.django_db
def test_an_artist_has_it_only_with_the_role(seeded_platform_module):
    artist = UserFactory()
    UserRole.objects.create(user=artist, role=Role.objects.get(code="artist"))
    before = PermissionResolver.resolve(user=artist)
    assert ASSISTANT_USE not in before

    UserRole.objects.create(user=artist, role=Role.objects.get(code=ROLE))

    assert PermissionResolver.resolve(user=artist) == before | {ASSISTANT_USE}
