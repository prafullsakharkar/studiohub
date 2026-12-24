# CR-109 verification: an administrator changes a directory login's name

Branch `feature/directory-names` from `develop` at `55e3e2b6` (after CR-108). Approved 2026-12-24 with A for Q-109-1
to Q-109-3.

## What changed

**Backend** (migration `identity.0008`, one boolean column with a default; no permission code or setting):
- `Profile.name_set_here`. `PATCH /api/v1/identity/users/{id}/` with `first_name`/`last_name` (CR-108) now takes a
  directory login's too, and sets it (for a local login too, where nothing reads it).
- `DirectorySignIn._write_profile`, which both sign-in's refresh and the directory sync (`accounts.py`) go through,
  leaves the first, last and display name alone while it is set; the e-mail is still copied (Q-109-3).
- `name_from_directory: true` on the same route clears it (Q-109-2); refused with a name in the same request, and for a
  local login. `false` changes nothing.
- Every users answer carries `name_set_here`. `NameManagedByDirectory` (CR-108's refusal) is removed.
- The directory login's e-mail is as before: the person form does not offer it, and sign-in copies the directory's.
- Docs: ADR-0039 decision 7 amended; `docs/identity/CONTRACTS.md` SEC-LOGIN-07 and API-ID-01;
  `docs/masterdata/CONTRACTS.md` DOM-MD-PER-03.

**Frontend:** the person form, for a directory login and a holder of `identity.user.update`: **First name** and
**Last name** in place of Name, saved to the login, with "From the studio directory. A name saved here is kept…", or
once set "Set here: the studio directory's name no longer replaces it at sign-in…", and then the box **Use the studio
directory's name again**, which is sent alone (names typed with it are not). Email stays read-only ("Comes from the
studio directory"). Without the permission: Name and Email read-only, as before. The assistant guide says so.

## Evidence

`docs/sync/tools/test_capture_directory_names_cr109.py` → `docs/sync/samples/identity/_directory_names_cr109_flow.json`:
John Doe (`name_set_here: false`); `PATCH {first_name: "Jon", last_name: "Doe-Rao"}` 200, marked; a sign-in's refresh
with "Johnny Doe" leaves the person `Jon Doe-Rao`; going back with a name, and a local login going back, 400 on
`name_from_directory`; `PATCH {name_from_directory: true}` 200, unmarked; the next refresh makes the person
`Johnny Doe`. CR-108's capture no longer asks for the directory refusal.

## Tests

- Backend `apps/identity/tests/security/test_cr109_directory_names.py`, **11 passed**, with an admin who is not staff
  (CR-108's directory refusal test moved here, the other way round). Identity, masterdata and bootstrap suites:
  **3,023 passed**. `test_bootstrap.py`'s identity limit raised to 8.
- Frontend `directoryPages.test.tsx` (3 for CR-109, plus the box's absence on a local login): **2,816 passed** in
  all, typecheck, biome 0 errors, build, unreachable check. Assistant guide: 113 passed.

**Mutations**, each caught:
- Backend (7): sign-in ignoring the mark; the mark not set; going back doing nothing; `false` taken as `true`; going
  back with a name; a local login going back; the answer always `false`.
- Frontend (9): a directory login's names locked again; the box always shown; never shown; shown on a local login; a
  directory e-mail editable; the "set here" hint lost; the mark not read; names sent with the box; the box not sent.

A check that only skipped clearing an absent mark changed nothing that could be seen and was removed.

Gates: backend `ruff check`, `manage.py check`, `makemigrations --check` clean; basedpyright 0 errors on the changed
files; `ruff format` only on files formatted before or written here.
