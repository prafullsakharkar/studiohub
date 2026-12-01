# CR-62: verification

The last-administrator guard (DOM-RBAC-05) now counts the people who can really administer, and it also stops the last of them from being deactivated. Branch `fix/last-admin-guard`. The change request, its approval and the details settled while applying it are in `backend-change-requests.md` (CR-62).

## What was wrong

- **Who counted.** The guard counted anyone holding a code under `identity.role.`, `identity.permission.`, `identity.group.` or `identity.user.`, including the read `identity.user.view`. `artist`, `lead-artist`, `org-member`, `production-admin` and `vfx-supervisor` all hold that code. On the development database, 489 of 490 active accounts counted, so the guard never refused anything while one artist existed.
- **Account closing.** Deactivating, archiving, suspending, and an update setting `is_active: false` did not call the guard.

## What changed (backend only; no migration, no new permission code)

- `services/rbac.py`:
  - `is_administrative_code(code)` and `READ_PERMISSION_SUFFIX = ".view"`;
  - `_admin_holder_ids` excludes `.view` codes and adds active, live superusers;
  - its docstring states the rule.
- `services/directory/sign_in.py`: CR-61's `_may_link_at_sign_in` calls the same helper, so the two cannot drift.
- `services/user.py`:
  - `_close_account` (shared by `deactivate`, `archive` and, through `deactivate`, `suspend`) reads the administrators before closing and checks them after;
  - `update` does the same when it turns `is_active` or `is_superuser` off;
  - a refusal is the existing `ValidationError` "Operation would remove the last user with administrative permissions.", a 400 through the API. The transaction rolls back, so nothing changes.
- `services/directory/accounts.py`: the sync catches that refusal for one leaver, lists the account under `skipped` (it stays active) and goes on with the others.

Who counts, on the development database (read-only, before the change): `admin@studiohub.local` (platform-admin, superuser) and two `org-admin` accounts, 3 in all. Nothing there is refused today.

## The behaviour (tests)

`apps/identity/tests/security/test_cr62_last_admin_guard.py`, 42 tests on the seeded roles. The actor in the RBAC cases is an inactive superuser: it passes the actor checks without being counted, so the guard alone decides.
- **What is administrative:**
  - the four `.view` codes are not; write codes under the four prefixes are; codes outside them are not;
  - none of `artist`, `lead-artist`, `org-member`, `production-admin`, `vfx-supervisor` counts;
  - `org-admin` and `platform-admin` do.
- **With an artist present** (each of these was allowed before):
  - removing the last `platform-admin` role, deleting the account, revoking the last write code from the role, and leaving the group that grants the role are refused;
  - revoking only the read is allowed;
  - a second administrator can still be removed.
- **Closing an account:**
  - `deactivate` and `archive` of the last administrator are refused;
  - an update turning off `is_active` or `is_superuser` is refused;
  - an update of anything else is not guarded;
  - a second administrator can be deactivated or archived, and an artist can be deactivated;
  - `POST /api/v1/identity/users/{id}/deactivate/` by the last administrator on their own account is a 400 with the message, and the account stays active.
- **Superusers:**
  - an active superuser with no role counts; an inactive or deleted one does not;
  - the last `org-admin` role can be removed while a superuser remains;
  - a superuser who is the only administrator cannot be deleted, deactivated or archived.
- **Directory sync:** the last administrator, whose entry is gone, is `skipped` and stays active; another leaver in the same run is still deactivated.

**Existing tests adjusted.** `TestLastAdministratorGuardIsolated` (3 tests) and `TestLastAdministratorRace` used an active superuser as the actor only to get past the actor checks (PLAN WP 4.2). That superuser now counts, which made every removal allowed. It is now created inactive, with a comment, and those tests still check the same thing. No other existing test changed. The CR-61 tests pass unchanged through the shared helper.

## Checks

- **Mutation checks:** each change below broke the code on purpose, and each made a test fail; every file was restored and `git status` checked after:
  - the guard counting `.view`;
  - superusers not counted;
  - inactive superusers counted;
  - the helper counting `.view`;
  - account closing unguarded;
  - `update` unguarded;
  - `update` ignoring `is_superuser`;
  - the sync not catching the refusal.
- **Backend:**
  - `ruff check .` clean;
  - the changed files that were formatted are still formatted (`rbac.py` re-formatted, only the new lines moved);
  - `manage.py check` and `makemigrations --check` clean;
  - `basedpyright` on the changed files: 0 errors (as on `develop`), 1,021 warnings against 996, all "unknown type" notes on ORM calls; the new test file 0 errors.
- **Tests:** the identity and core apps, **1,923 passed** (after the last change). Only these two apps close accounts or call the guard: `core/tests/integration/test_disabled_user_three_apps.py` deactivates a user while a superuser exists, and it passes.
- **Frontend:** nothing changed. The refusal is a 400 the user and role screens already show (`notify.fromError`).

## Not done

- **Dry run.** A dry-run sync does not try the guard, so it can list the last administrator under `deactivated` while the real run lists them under `skipped`.
- **Inactive superuser actor.** The service actor checks let a superuser through without looking at `is_active`. That is only reachable from code (an inactive account cannot authenticate to the API), and it is unchanged here.
- No full test suite run (targeted apps only), and no browser run.
