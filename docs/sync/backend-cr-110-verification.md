# CR-110 verification: a platform administrator gives and removes roles

Branch `fix/platform-admin-gives-roles`, from `develop` (ca3cec0b). Asked for and approved 2026-12-28 with A for
Q-110-1 and Q-110-2.

## Why

Every role `init_platform` seeds is a system role, and giving or removing a system role needed a superuser
(`_guard_system_mutation` in `RoleService.assign_user`/`unassign_user`). A platform-admin who is not a superuser
holds `identity.role.update` and every permission of those roles, yet **Give role** / **Remove role** on Access →
People, the role page's Users and CR-96's **Add from directory** with a role answered 403 "System records may only be
modified by a superuser." Before the change, `test_cr96_directory_add.py::TestWhoMayAdd::test_a_system_role_needs_a_superuser_and_nothing_is_made`
passed on the test database: 403 for a platform-admin giving `lead-artist`.

## What changed (backend only; no migration, permission code or setting)

- `RoleService.assign_user` and `unassign_user` (`apps/identity/services/rbac.py`) no longer call
  `_guard_system_mutation`. The system flag still protects the role itself: renaming it, granting or revoking its
  permissions, attaching or detaching groups need a superuser, and nobody deletes it (DOM-RBAC-03 unchanged).
- Both now check, in order: usable role; DOM-RBAC-04, the actor holds every permission the role grants (**removing
  too**, Q-110-2 A); not the actor's own roles (400); SEC-AUTHZ-06 through `UserAdministrationGuard.require_may_administer`
  (only a superuser changes a superuser's roles; nobody changes the roles of someone holding more). The route still
  needs `identity.role.update` (among seeded roles, only platform-admin); the last-administrator guard, security event and
  cache invalidation are unchanged.
- `UserAdministrationGuard` asks `PermissionResolver.resolve` directly instead of `RbacGuardMixin._resolve_permissions`
  (the same call), so the RBAC service can import it without an import cycle.
- CR-96's directory add drops its up-front system-role check; the role is given through `assign_user`. An existing
  linked account that holds more than the caller is refused by SEC-AUTHZ-06 inside the one transaction: 403, nothing
  made. The dry run does not see this (it reports `exists`).
- Not changed: system groups (Q-110-1 A: membership and their roles stay superuser-only); the frontend.
- Docs: `docs/identity/CONTRACTS.md` (DOM-RBAC-04, SEC-AUTHZ-06, API-ID-09, API-RBAC-03); a note in
  `docs/sync/access-people-verification.md`. The user guide (`guide/4-account.md`) never named the old rule.

## Tests

`apps/identity/tests/security/test_cr110_platform_admin_gives_roles.py`, **12 passed**, seeded roles, the actor a
platform-admin who is neither staff nor superuser:
- gives `lead-artist` (security event recorded), removes it, gives and removes `platform-admin` on a peer;
- never their own roles (400 both ways);
- an org-admin is 403 (no `identity.role.update`);
- a superuser target, and a person holding a code the actor lacks: 403 on give and on remove;
- giving or removing a role granting a code the actor lacks: 403, from a deactivated person too;
- renaming a system role or granting it a permission is still 403; a superuser still gives and removes anything.

`test_cr96_directory_add.py`: the old test becomes `test_a_platform_admin_gives_a_system_role` (200, `added`, the
account holds `lead-artist`). Identity tests touching roles, users, the directory and administration: **770 passed**.

**Mutations** (4), each caught: the system guard back on assign (3 failures); no SEC-AUTHZ-06 check on remove (2), on
give (2); no DOM-RBAC-04 check on remove (1). That one first survived, because SEC-AUTHZ-06 refuses the same cases
for an active person; it is caught by the deactivated person, whose permissions resolve to none.

Gates: `ruff check`, `manage.py check` clean; `ruff format` on the changed files; basedpyright 0 errors (an import
cycle the first version added was removed), warnings 520 + 22 against develop's 519 + 25.
