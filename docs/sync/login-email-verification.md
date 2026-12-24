# Change a login's e-mail; a person's name and e-mail from their login (frontend only)

Branch `feature/login-email`, from `develop` at `015f2258`. Asked on 2026-12-24: editing a person's e-mail answered
"Owned by the linked user account; change it there." and there was no "there" in the web application.

## The backend, as it is (no change)

Captured on the pytest test database (`docs/sync/tools/test_capture_login_email.py` →
`docs/sync/samples/identity/_login_email_flow.json`):

| Case | Status | Body |
|---|---|---|
| `PATCH /people/{id}/ {email}` on a person with a login | 400 | `email: ["Owned by the linked user account; change it there."]` |
| `PATCH /identity/users/{id}/ {email}` taken by another login | 400 | `email: ["user with this email already exists."]` |
| `PATCH /identity/users/{id}/ {email}` | 200 | the login, `email` the new address |
| `GET /people/{id}/` afterwards | 200 | the person's `email` is the new address (DOM-MD-PER-10 sync) |

A directory login's e-mail and name are copied from the directory at each sign-in (`DirectorySignIn`), so a change
made in StudioHub would not last.

## What changed

- The person form's name and e-mail: superseded the same day by CR-108 (`docs/sync/backend-cr-108-verification.md`),
  which gives a local login's First name, Last name and Email on the form. The read-only fields with where to change
  them, written here first as `lockedOnEdit`, are now `DirectoryFormConfig.onEdit` (`locked`, `hidden`, `hints`).
- The Account tab: **Change e-mail** (`identity.user.update`, not for a directory login), a dialog with the new
  address (`ChangeEmailDialog.tsx`): an unchanged address (case ignored) sends nothing; the server's refusal lands on
  the field; on success the login and the person are read again. `usersApi.update` takes `email`.
- The assistant's guide: the Set password page says what Change e-mail does.

## Tests

- `src/modules/directory/__tests__/directoryPages.test.tsx`: the person-form tests are CR-108's now.
- `src/modules/identity/__tests__/accountSection.test.tsx`: 4 new (starts from the login's address, sends only
  `{email}`, notice, reloads; the taken-address message on the field; nothing sent for an invalid or unchanged
  address; not offered for a directory login or without `identity.user.update`).
- Frontend: **2,810 passed** (237 files), `pnpm typecheck`, `biome check` 0 errors, `pnpm build`, the unreachable
  check (nothing new). Assistant guide test: 113 passed.

**Mutations** (9), each caught: locked for a person without a login; never locked; a locked field sent (caught once the
test changes the disabled input); not read-only; no hint; Change e-mail for a directory login; without the permission;
an unchanged address sent; no reload after the change.

## Not included

Changing another person's name (their profile's; no administrator route is used); directory logins, whose e-mail and
name come from the directory.
