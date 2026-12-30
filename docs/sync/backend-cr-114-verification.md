# CR-114 verification: restore brings back a deleted or archived login

Branch `fix/restore-deleted-accounts`, from `develop` (5c970b51). Asked for and approved 2026-12-30 with A for
Q-114-1, Q-114-2 and Q-114-3.

## Why

On the dev site swapnil.wani's new login was refused with `email_taken`, because an old deleted login held his
e-mail. Nothing in StudioHub could bring that login back: `users/{id}/restore/` answered 404 for it, and it took
`UserService.restore`/`activate` from a shell. The probe on the test database, as a platform administrator, before
the change:

| Request | Before | After |
|---|---|---|
| `DELETE identity/users/{id}/` | 204; `is_deleted` true, `is_active` left true | 204; inactive, sessions, tokens and keys ended |
| `GET`, `POST …/restore/` on a deleted login | 404 | 200; restore undeletes and activates |
| `POST …/activate/`, `PATCH`, `DELETE` on a deleted login | 404 | 404 (only read and restore reach it) |
| the list | leaves it out | still does; `?deleted=true` lists deleted logins only |
| `POST identity/users/` with its e-mail, any case | **500** | 400 on `email`, code `email_taken_deleted` |
| archive, then restore | 200, stays inactive | 200, active |

## What changed

**Backend** (no migration, permission code or setting):
- `UserSelector.get_queryset` (`apps/identity/selectors/user.py`): for those who see every user (`sees_everyone`,
  CR-107's rule), `retrieve` and `restore` start from `User.objects.with_deleted()` and the list with
  `?deleted=true` from `User.objects.deleted()`. Anyone else is unchanged (themselves) and gets an empty list for
  `?deleted=true`.
- `UserService.restore`: nothing to do for a live, active login (no write, no event); otherwise undelete through
  the soft-delete service and, when inactive, `activate` (tokens suspended with the account come back; a revoked one,
  `revoked_at` set, does not). The view passes the caller. It keeps `identity.user.restore` and SEC-AUTHZ-06
  (`UserAdministrationGuard` in `get_object`).
- `UserService.delete`: `_close_account` first when the login is active (it also runs the last-administrator guard).
- `UserCreateSerializer.validate_email`: a deleted login's e-mail, case ignored, raises `EmailTakenByDeletedLogin`
  (`apps/identity/exceptions/account.py`), a 400 with code `email_taken_deleted` and the message on `email`. The
  live-login check before it still gives the plain `validation_error`.
- `is_deleted` on every users answer (`UserBaseSerializer`, read only).
- Left out of what the CR proposed: the 409 `email_taken` on restore (the database's `uniq_identity_user_email_lower`
  covers deleted logins, so no other login can take a deleted login's e-mail) and the deleted login's `id` in the 400
  (the screen finds it with `?deleted=true&email=`). The CR entry says so.

**Frontend:**
- `UserSummary`/`UserDetail` carry `is_deleted`; `usersApi.deletedByEmail` reads `?deleted=true&email=` (which matches
  part of an address) and picks the exact one, case ignored.
- The Account tab: a deleted login shows **Deleted** and a sentence saying the person cannot sign in, and offers only
  **Restore** ("Restore this login so the person can sign in again?"); no Change e-mail, Set password, two-factor
  switch, roles card or sessions card on it. **Restore** shows only on a deleted or inactive login, **Deactivate** and
  **Archive** only on an active one.
- Creating a login refused with `email_taken_deleted` (with `identity.user.restore` and `people.update`) offers
  **Restore that login**: it finds the login, restores it and links it to this person unless the person already
  points at it.
- The user guide: a `restore-login` page in `assistant/studiohub_assistant/guide/4-account.md` (the guide count in
  `assistant/tests/test_guide.py` goes to 50).

**Docs:** `docs/identity/CONTRACTS.md` API-ID-01; the CR-114 entry and its applied note.

## Tests

Backend, `apps/identity/tests/security/test_cr114_restore_logins.py`, **15 passed**:
- `DELETE` leaves the login inactive and its token inactive;
- an administrator reads a deleted login (`is_deleted` true, `is_active` false); the list leaves it out,
  `?deleted=true` lists it and not a live one; activate, `PATCH` and `DELETE` on it are 404; an artist's
  `?deleted=true` is empty;
- restore brings it back active with its token, lists it again, and leaves a revoked token revoked; an archived login
  comes back active; a live, active login is not written and no `UserRestored` is published; restoring a deleted
  login publishes it; a deleted superuser is 403 for a platform-admin; a lead-artist without `identity.user.restore`
  is 403;
- a new login with a deleted login's e-mail, as typed and in capitals, is 400 `email_taken_deleted` with the message
  on `email`; a live login's e-mail is still `validation_error`.

**Backend mutations** (8), each caught: retrieve/restore never reach deleted logins (4 failures); no `?deleted=true`
(1); someone who sees only themselves gets deleted logins (1); every action reaches deleted logins (1); restore does
not activate (2); `DELETE` does not close the account (2); back to the 500 (2); restore writes a live, active login
(2). The last one first survived; the event check catches it.

Restoring a deleted login publishes `UserRestored` twice (core's `SoftDeleteMixin.restore` and
`BusinessService.restore` each publish it). That is core's, true of every soft-deleted record, and outside this CR; the
test asserts only that it is published.

Frontend, `src/modules/identity/__tests__/accountSection.test.tsx`, 5 new tests (33 in the file), served the captured
`identity/_restore_logins_cr114_flow.json`: a deleted login (badge, sentence, only Restore, restoring re-reads it); an
archived login (Restore, no Deactivate or Archive); an active login (no Restore); create refused with
`email_taken_deleted` (the lookup sends what was typed, the exact address is picked among partial matches, then
restore and link, and the offer goes away); another refusal offers nothing. **Mutations** (12), each caught.

## Gates

- Backend: identity **1,653 passed**; masterdata, core and audit **2,097 passed**; `ruff check` clean; `ruff format`
  on the new files (the changed ones keep develop's findings, no more); basedpyright 0 errors on the changed files
  (two the first version added, `User.objects.none()`, fixed); `manage.py check` clean; `makemigrations --check` no
  changes.
- Capture: `docs/sync/tools/test_capture_restore_logins_cr114.py` on the test database.
- Frontend: typecheck 0 errors, biome 0 errors, **2,901 tests passed**, build exits 0; the unreachable check lists only
  the three generated and catalog files it listed before.
- Assistant: **926 passed** (with `test_guide.py`), ruff clean.
