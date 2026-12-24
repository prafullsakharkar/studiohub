# CR-106 verification: an administrator sets the password of a local account

Branch `feature/admin-set-password`, from `main` at `f39849b4` (v4.64.0). Approved 2026-12-24 with A for Q-106-1 to Q-106-3.
The request: "allow admin to change user password which are not directory users".

## What changed

**Backend** (no migration, no new permission code, no setting):
- `POST /api/v1/identity/users/{id}/set-password/ {"new_password", "confirm_password", "must_change"}` →
  `200 {"detail", "must_change"}` (`UserViewSet.set_password`, API-ID-10). Needs `identity.user.reset_password`
  (platform-admin, org-admin, Q-106-3 = A) and is in `ADMINISTRATIVE_ACTIONS`, so SEC-AUTHZ-06 applies: nobody sets
  a superuser's password unless a superuser, nor that of someone holding permissions they lack. `sensitive` throttle
  (`FailClosedScopedRateThrottle`, 20/min); the viewset's `throttle_scope = None` keeps its other actions as they were.
- `UserSetPasswordSerializer`: both passwords required (whitespace kept), they must match (400 `confirm_password`),
  `must_change` defaults to true (Q-106-1 = A).
- `UserService.set_password_by_admin`: one's own account is 400 `own_account` (`OwnPasswordNotByAdministrator`,
  Q-106-2 = A); then `UserPasswordService.set_password` → `PasswordService.set_password`, which already refused a
  directory account (400 `password_managed_by_directory`), applied DOM-PWD-01 and the history, ended every session and
  refresh token and recorded `PASSWORD_CHANGED`; with `must_change` it then sets `must_change_password` (the change
  itself clears it, so false leaves it clear). One transaction.
- The policy's and history's messages are answered on `new_password` (the view turns Django's `ValidationError` into
  a field error), so the dialog shows them under the field.
- `PasswordService.set_password` takes `actor`; the security event then carries `metadata.actor_id` when someone
  else set the password. Never the password.

**Frontend:**
- `usersApi.setPassword` (`src/api/identity/users.ts`).
- **Set password** on a person's **Account** tab (`AccountSection.tsx`), with `identity.user.reset_password`, for a local
  login other than one's own; not for a directory login (as Reset password is not).
- `SetPasswordDialog.tsx` (`FormDialog` + `useServerForm`): the new password twice, "Ask them to choose their own at
  next sign-in" ticked; a mismatch is caught before the request; the server's messages land on their fields or in
  the banner; on success the server's sentence is the notice and the dialog closes.

**Assistant guide:** a page "Set someone else's password" (`guide/4-account.md`, `needs: identity.user.reset_password`);
the pinned page count is 49.

## As applied, against the CR

- The CR said "400 on `new_password`" for the policy. `PasswordService` raises Django's `ValidationError`, which DRF
  answered as `non_field_errors`; the view now puts it on `new_password`. Only this route; the create and
  self-service paths are unchanged.
- The response for an unticked `must_change` is "Password set." with `must_change: false`.

## Evidence

Captured from the backend on the pytest test database (`docs/sync/tools/test_capture_user_set_password_cr106.py` →
`docs/sync/samples/identity/_user_set_password_cr106_flow.json`; passwords in requests shown as `<password>`):

| Case | Status | Body |
|---|---|---|
| `set` (must_change left out) | 200 | `{"detail": "Password set. The person must choose their own at the next sign-in.", "must_change": true}` |
| `set_keep` (`must_change: false`) | 200 | `{"detail": "Password set.", "must_change": false}` |
| `policy_400` ("short") | 400 | `new_password: ["Password must be at least 12 characters long."]` |
| `current_400` | 400 | `new_password: ["Choose a password you have not used in your last 5 passwords."]` |
| `mismatch_400` | 400 | `confirm_password: ["Passwords do not match."]` |
| `own_account_400` | 400 | `error.code = "own_account"` |
| `directory_400` | 400 | `error.code = "password_managed_by_directory"` |
| `no_grant_403` | 403 | `permission_denied` |

## Tests

- Backend: `apps/identity/tests/security/test_cr106_admin_set_password.py`, **15 passed**, with real sign-ins: the
  new password works and the old does not, the change owed or not, a pending change cleared when unticked, a live
  session ended, the security event's actor and no password in it; refused: directory account, own account,
  mismatch, policy, the current password, no grant, a superuser target, a stronger target; a superuser may set a
  superuser's; the `sensitive` throttle.
- Neighbouring identity tests (user administration, admin reset, user viewset actions, directory sign-in,
  restricted sessions, password reset API): **108 passed** with the new file.
- Frontend: `src/modules/identity/__tests__/accountSection.test.tsx`, **24 passed** (7 new), against the captured
  responses.
- Assistant: **924 passed**; `ruff check` clean.
- Gates: backend `ruff check`, `manage.py check` clean; `ruff format` on the changed files only; basedpyright on the
  changed files: 0 errors (its warnings are the untyped `request`/`pk` of the actions beside it). Frontend
  `pnpm typecheck`, `biome check` (0 errors).

**Mutations**, each caught by a failing test:
- Backend (9): no own-account check; `must_change` ignored; no directory refusal; the `update` grant in place of
  `reset_password`; the action out of `ADMINISTRATIVE_ACTIONS`; no actor in the event; `must_change` defaulting to
  false; the policy message left as `non_field_errors`; the `login` throttle scope.
- Frontend (7): the button shown for a directory login; for one's own; without the grant; the box unticked by
  default; no mismatch check; the dialog left open after success; a wrong `confirm_password` sent.

## Found after the merge

On dev, **Set password** did not show for a platform-admin who is not staff: the user directory showed other users
only to superusers and staff, so the Account tab loaded nothing (404). The tests here made the administrator staff.
Fixed by CR-107 (`docs/sync/backend-cr-107-verification.md`).

## Not included

Sending the password anywhere; several people at once; directory accounts.
