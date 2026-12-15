# CR-96: add directory people before they sign in, with the role they need: verification

Branch `feature/access-screen`, after the People tab (`access-people-verification.md`). Approved by the owner on 2026-12-15: Q-96-1 = A (an account that exists gets the role too), Q-96-2 = A (the chosen role instead of the default), Q-96-3 = A (200 per request). No migration, no new permission code.

## Backend

**`POST /api/v1/identity/directory/add/`** (`DirectoryConfigurationViewSet.add`, `identity.directory.manage`, `sensitive` throttle).
- **Body:** `{"usernames": [...], "role_id": uuid | null, "dry_run": bool}`, validated by `DirectoryAddSerializer`.
- **Usernames:** 1–200. Blanks are dropped, and a list with none left is 400.

**`DirectoryAccountService.add`, in order:**
1. **Directory sign-in must be on.** Otherwise 409 `directory_sign_in_off`: "Directory sign-in is off; an added account could not sign in."
2. **With `role_id`,** the role is checked before anything else:
   - **400 on `role_id`** for an unknown or deleted role, or an inactive one.
   - **403** without `identity.role.update`.
   - **403** for a system role without a superuser.
   - **403** for a role granting a permission the caller lacks.

   These are the checks of `POST /roles/{id}/users/`, so a dry run is refused the same way.
3. **The directory is asked about every username** (trimmed, duplicates dropped, case ignored) before anything changes. An outage is 503 `directory_unavailable`, and nothing is made.
4. **One row per username,** with one of these statuses:
   - `not_found`;
   - `ambiguous`: more than one entry, or the username's account belongs to an earlier entry;
   - `exists`: the entry is already linked. With a role, the account is given it unless it already holds it;
   - `own_account`: the caller's own, with a role chosen;
   - `no_email`;
   - `email_taken`: an account has that e-mail, or an earlier row in the same request does;
   - `would_add` on a dry run, else `added`.
5. **The writes run in one transaction** (none on a dry run):
   - each new account is made by `DirectorySignIn.make_account`, the code the first sign-in now uses too: an unusable password, the profile, the `ExternalIdentity`, and `user_created` with "Account added from the directory by an administrator." and `metadata.actor`;
   - then the role through `RoleService.assign_user(actor=caller)`, or the default role without one;
   - and the role for each `exists` account that lacks it.

**Answer:** `{dry_run, role: {id, code, name} | null, rows: [{username, status, email, display_name, dn}]}`.

**Refactor:** `DirectorySignIn.provision` calls `make_account` and keeps its own event text ("Account created at its first directory sign-in."). `_record_created` takes the description and extra metadata.

**Files:**
- `services/directory/accounts.py` (`add`, `AddStatus`, `AddRow`, `AddResult`, `ADD_LIMIT`);
- `services/directory/sign_in.py` (`make_account`);
- `api/serializers/directory.py` (`DirectoryAddSerializer`);
- `api/views/directory.py`;
- `api/urls.py` (`directory/add/`, name `directory-add`).

**Docs:**
- ADR-0039 decision 6 amended;
- `docs/identity/CONTRACTS.md` API-ID-09;
- `backend-change-requests.md` (APPLIED, with what was settled while building).

## Frontend

**The People tab's Add from directory…** button, shown with `identity.directory.manage`, opens `AddFromDirectoryDialog`.
1. Paste usernames (commas, semicolons, spaces or lines; duplicates dropped) and choose a role, or "The default role".
2. **Check** sends a dry run. The list then shows each row in words: "Will be added", "Has an account", "Not in the directory", "Its e-mail belongs to another account: link them on Directory (LDAP)" and so on. Above it is a sentence such as "1 person will be added as Lead Artist; 1 person with an account will hold Lead Artist."
3. **Add N people** sends the same body without the dry run. It is offered only after a check, and any edit asks for a new one.

**Afterwards** the dialog says "Added 1 person as Lead Artist; …", and the user and role lists and `/auth/me` are refreshed.

**Errors:**
- A refusal (403, 400, 409, 503) shows the server's sentence, and Add stays off.
- More than 200 names is said at once, and Check is off.

**Files:**
- `api/identity/directory.ts` (`directoryApi.add`, `DirectoryAddResult`, `DirectoryAddStatus`, `DIRECTORY_ADD_LIMIT`);
- `modules/identity/components/AddFromDirectoryDialog.tsx` (new);
- `PeopleAccessPage.tsx`.

## Checks

**Backend tests.** `apps/identity/tests/security/test_cr96_directory_add.py` has 21 tests. They cover:
- who may add;
- a system role by a platform administrator, refused with nothing made;
- a role the caller does not fully hold, refused on the check too;
- `identity.role.update` needed for a role, and not for the default one;
- a check: every field, nothing written;
- an added account: no usable password, the link, the chosen role only, the People record after commit, the event with the actor, and a later sign-in into the same account with the role kept;
- the default role;
- Q-96-1;
- `own_account`;
- `no_email`, `email_taken`, twins in one request, a padded upper-case duplicate dropped, `ambiguous`;
- 503 and 409 making nothing;
- five bad bodies (400 on their field).

**Backend gates:**
- With the sign-in, CR-58, CR-61 and command suites: 94 passed.
- `manage.py check` and `makemigrations --check` are clean.
- `ruff check` and `ruff format --check` on the changed files are clean.
- `basedpyright` on them: 0 errors.

**Backend mutation checks.** Each of these breaks fails a test:
- dropping the `identity.role.update` check;
- dropping the dry-run return;
- dropping the in-request e-mail check;
- dropping the up-front "holds the role" check (caught by the dry-run assertion; the add itself is refused anyway by `assign_user` inside the transaction);
- dropping the own-account skip.

**Captured.** `docs/sync/tools/test_capture_directory_add_cr96.py` writes `samples/identity/_directory_add_cr96_flow.json`:
- an artist, 403;
- a system role by a platform administrator, 403;
- a check and an add with every status but `own_account`;
- the add again;
- the default role;
- an empty list and 201 names, 400;
- an unknown role, 400;
- an outage, 503;
- sign-in off, 409.

**Frontend.** `peopleAccess.test.tsx` has 12 tests, 5 for the dialog, served from that capture:
- the parse;
- check then add, with the exact bodies, the sentences and `/auth/me` read again;
- an edit after a check;
- the server's refusal;
- the 200 limit.

**Frontend mutation checks:** keeping the check after an edit, always sending a dry run, and not stopping at 200 each fail a test.

**Frontend gates:**
- `pnpm typecheck`, `biome check` (0 errors), `pnpm test` (232 files, 2,683 tests) and `pnpm build` pass;
- `unreachable.mjs` lists only tests, `*RowKeys.ts` and helpers.

**Not done:** a browser run against a live backend.

## Deploying

No migration and no manual step: production deploys it from `main` by itself.
