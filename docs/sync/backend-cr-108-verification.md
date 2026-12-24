# CR-108 verification: an administrator changes a login's first and last name

Branch `feature/login-email` (with the Change e-mail work, `docs/sync/login-email-verification.md`), from `develop`
at `015f2258`. Approved 2026-12-24 with A for Q-108-1 to Q-108-3.

## What changed

**Backend** (no migration, permission code or setting):
- `PATCH /api/v1/identity/users/{id}/` takes `first_name` and `last_name` (`UserUpdateSerializer`, trimmed, up to 100),
  under its rules (`identity.user.update`, SEC-AUTHZ-06). Both empty, counting the part not sent, is a 400 on
  `first_name` ("Give a first name or a last name.").
- `UserService.update` writes them to the login's profile (made if missing) with `display_name` "First Last", in the
  same transaction as the rest of the update; the existing sync gives the linked person the name after commit.
- A directory login's names are a 400 `name_managed_by_directory` (`NameManagedByDirectory`), nothing changed, the
  e-mail of the same request included.
- Every users answer carries `first_name`/`last_name` (`ProfileNameField`, `""` without a profile); `POST` ignores them.
- Docs: `docs/identity/CONTRACTS.md` API-ID-01, `docs/masterdata/CONTRACTS.md` DOM-MD-PER-03.

**Frontend:**
- `DirectoryFormConfig.onEdit(record, can)` → `{locked, hidden, hints}` (replacing the `lockedOnEdit` written earlier the
  same day): locked fields are read-only with where they are changed and never sent; hidden ones are not shown.
- The person form reads the person and, with a login, the login (`login`: `local`, `ldap`, `none`, or `unknown` when
  the caller cannot read it):
  - a local login and `identity.user.update`: **First name** and **Last name** in place of Name, and **Email**
    ("also the address they sign in with"), all saved to the login; the other fields to the person (Q-108-1, Q-108-3);
  - a directory login: Name and Email read-only, "Comes from the studio directory: change it there." (Q-108-2);
  - without the permission, or a login the caller cannot read: read-only, where to change them;
  - no login: one Name and the person's own Email, as before.
- `UserSummary`/`UserDetail` gain `first_name`/`last_name` by hand (the OpenAPI snapshot predates them).
- The assistant's guide: the Set password page says how a name and e-mail are changed.

## Evidence

`docs/sync/tools/test_capture_login_names_cr108.py` → `docs/sync/samples/identity/_login_names_cr108_flow.json`: the
login's names (`Sarah`/`Jenkins`, `local`) and its person (`Sarah Jenkins`); `PATCH {first_name: "Sara", last_name:
"Jenkins-Rao"}` 200, the person then `Sara Jenkins-Rao`; both empty 400 on `first_name`; a directory login
(`auth_source: ldap`) 400 `name_managed_by_directory`.

## Tests

- Backend `apps/identity/tests/security/test_cr108_login_names.py`, **14 passed**, with an admin who is not staff:
  profile and person follow; one part keeps the other; one part emptied while the other stays; names with the
  e-mail in one request; a login without a profile; refused both empty, the last part emptied, over 100, a directory
  login (e-mail untouched), no `identity.user.update`, a superuser target; detail and list carry them; create ignores
  them. Identity and masterdata suites: **2,982 passed**; with the identity API tests: 349 passed.
- Frontend `directoryPages.test.tsx` (7 for CR-108) and `accountSection.test.tsx`: **2,814 passed** in all,
  typecheck, biome 0 errors, build, unreachable check. Assistant guide: 113 passed.

**Mutations**, each caught:
- Backend (8): `display_name` not kept; a directory login allowed; the both-empty check refusing either empty; the
  part not sent ignored; no maximum length; create taking the names; plus two in the rework below.
- Frontend (9): no permission check; the directory hint lost; a person without a login shown names; the e-mail sent to
  the person; an empty person `PATCH`; an unreadable login failing the form; a directory login read as local; hidden
  fields shown; the record's hint dropped.

Lines that no mutation could tell from their removal were removed as dead: a second trim in the service and the
serializer (the field trims), an early return, the profile cache assignment (creating a profile fills it), and a
check that hidden fields are not sent (they are never touched). Saving the profile with `update_fields` is kept:
equal in effect, it writes only what changed.

Gates: backend `ruff check`, `manage.py check` clean; `ruff format` on the files that were formatted before and on
`update.py`, rewritten here (`serializers/user/base.py` was not formatted before and is left so); basedpyright 0 errors.

## Changed after

CR-109 (`docs/sync/backend-cr-109-verification.md`, same day) lifts the refusal of a directory login's name: it is
saved and kept from the directory's copy; `name_managed_by_directory` is gone.
