# CR-107 verification: a platform administrator sees every user

Branch `fix/platform-admin-sees-users`, from `feature/admin-set-password` (CR-106). Approved 2026-12-24 with A for Q-107-1.

## Why

On dev, CR-106's **Set password** did not show for a platform-admin (`platform-admin` + `artist`, not staff): the user
directory showed other users only to superusers and staff, so `GET identity/users/{id}/` was 404 and the person's
Account tab had no login and no buttons, though the role holds `identity.user.reset_password` and the rest.

## What changed (backend only; no migration, permission code or setting)

- `RoleSelector.holds_admin_role(user)` (`apps/identity/selectors/rbac.py`): a direct, live assignment of an active,
  live ADMIN-priority role (today `platform-admin`). Roles through a group do not count, as before for CR-101.
- `UserSelector.get_queryset`: superusers, staff **and** such role holders see every user; anyone else only themselves.
- `ProductionBaseSelector._has_global_admin_role` now asks `RoleSelector.holds_admin_role` (the same query it ran), so
  the user directory (CR-107) and every-project reach (CR-101) share one rule. Its fail-closed `except` is kept.
- Unchanged: permission codes (`identity.user.view` to read, each action its own), SEC-AUTHZ-06 (no action on a
  superuser unless one, nor on someone holding more), SEC-AUTHZ-07 (`is_staff` granted only by a superuser), the
  frontend.
- Docs: ADR-0034 (context and D3 amended), `docs/identity/CONTRACTS.md` API-ID-01, CR-106's verification (the gap).

## Tests

`apps/identity/tests/security/test_cr107_admin_role_sees_users.py`, **13 passed**, actors never staff:
- a platform-admin lists and reads another user, and sets their password (CR-106);
- SEC-AUTHZ-06 still refuses a superuser target (read 200, reset 403);
- reading still needs `identity.user.view` (403 without it);
- a Manager, Lead or Member role: 404 and a list of themselves only; an inactive or deleted ADMIN role, a deleted
  assignment, an ADMIN role through a group: 404;
- production's `is_platform_admin` follows identity's rule.

Neighbours (CR-106, project creator CR-100/101, user administration): **55 passed**. Identity and production suites: **4,576 passed**.

**Mutations** (6), each caught: the selector ignoring the role; Manager counting as admin; an inactive role, a deleted
role or a deleted assignment counting; production keeping a rule of its own. A seventh, removing a `None` guard,
survived because `filter(user=None)` already matches nothing: the guard was dead and was removed.

Gates: `ruff check`, `manage.py check` clean; `ruff format` on the changed files that were formatted before
(`selectors/user.py` and `production/selectors/base.py` were not, and are left so); basedpyright 0 errors.
