# CR-61: verification

A successful directory sign-in links the local account that already has the entry's e-mail, when the studio turns it on, instead of refusing it with `ldap_email_conflict`. Branch `feature/ldap-link-at-sign-in`. The change request, its approval and the one change made while applying it are in `backend-change-requests.md` (CR-61).

## What changed

**Backend**
- `DirectoryConfiguration.link_existing_by_email` (boolean, off by default), migration `identity.0006_cr61_link_existing_by_email` (one column, reversible). It is editable through `PATCH /api/v1/identity/directory/` (`EDITABLE_FIELDS`), shown by the serializer, and audited by field name like the other settings.
- `DirectorySignIn.provision`: when an account already has the entry's e-mail, it is linked if the switch is on and `_may_link_at_sign_in` holds. Otherwise the refusal is still `ldap_email_conflict`. `_may_link_at_sign_in` requires an account that is:
  - active and not deleted;
  - not a superuser;
  - not linked to any entry yet;
  - holding no administrative permission: no code under `identity.role.`, `identity.permission.`, `identity.group.` or `identity.user.` other than a `.view`, as `PermissionResolver` resolves the account's codes.
- `DirectorySignIn._link_at_sign_in` does what an administrator's link does:
  - creates the `ExternalIdentity`;
  - makes the local password unusable and revokes the other sessions;
  - grants the default role only to an account with no platform role;
  - refreshes the name and e-mail from the entry;
  - records a security event "Account linked to the directory at sign-in." (`area: directory_link`, `how: sign_in`).
  
  Two first sign-ins at once link once: the `IntegrityError` path returns the account the other request linked.

**Frontend**
- Directory (LDAP) screen, "New accounts" card: the checkbox "Link existing accounts by e-mail at sign-in", with a hint saying what it does and that superusers, administrators, and inactive or deleted accounts are never linked this way.
- `openapi.ts` gains the key. Only `link_existing_by_email` was added to the committed schema (`DirectoryConfiguration`, `PatchedDirectoryConfiguration`): a full regeneration would also bring routes the committed schema lacks (CR-58's link and sync, among others), which is not part of this change.

**Docs**
- ADR-0039 decision 6: an amendment (the switch, the conditions, the risk accepted). The Data section names the column.
- `docs/identity/CONTRACTS.md`: SEC-LOGIN-07 (the exception to "never linked by e-mail by itself") and API-ID-09 (the new key).

## The behaviour (tests)

`apps/identity/tests/security/test_cr61_link_at_sign_in.py`, 13 tests through the real login route against ldap3's in-memory directory:
- **Switch off:** `ldap_email_conflict`, nothing linked, the local password still works (as before).
- **Switch on, an ordinary account:**
  - linked, with no second account made;
  - the local password no longer signs in;
  - the profile follows the entry;
  - the security event's metadata is exactly `{area, how, username}`;
  - roles kept (`vfx-supervisor`, which holds `identity.user.view`), no default role added;
  - an account with no role gets `artist`;
  - the e-mail is matched whatever its case;
  - later sign-ins reuse the link (one event);
  - a wrong directory password links nothing.
- **Switch on, still refused:**
  - a superuser;
  - an `org-admin`;
  - an inactive account;
  - a deleted account;
  - an account already linked to another entry.
- **The setting:** shown as `false`, saved by `PATCH`, and recorded as "Directory settings changed." with `fields: ["link_existing_by_email"]`.

Frontend (`src/modules/identity/__tests__/directory.test.tsx`): the switch shows the captured value (off), and ticking it and saving sends `link_existing_by_email: true`; the hint is shown. The sample `identity/_directory_flow.json` was captured again with `docs/sync/tools/test_capture_directory.py`, which now also records `patch_link_existing` and `patch_link_existing_off`. Apart from IDs and times, the new capture also drops `delivery.view` from the artist's codes, which CR-53 removed.

## Checks

- **Mutation checks (backend):** each of these broke the code on purpose, and a test failed:
  - the switch ignored;
  - a superuser allowed;
  - an inactive account allowed;
  - a deleted account allowed;
  - the administrative check dropped;
  - `.view` counted as administrative;
  - the default role always granted;
  - the local password kept;
  - no security event.
  
  One survived, and it is equivalent: dropping the "already linked" check still refuses, because the database constraint `uniq_identity_external_user` rejects a second identity for the account and the sign-in is refused (`ldap_email_conflict`). The explicit check stays, so the rule does not depend on the constraint.
- **Mutation checks (frontend):** two, each failing the new test: the form ignoring the saved value, and the checkbox bound to another field.
- **Backend:**
  - `ruff check .` clean;
  - `manage.py check` (no new issue);
  - `makemigrations --check` (no changes);
  - the changed files were already formatted and still are;
  - `basedpyright` on the changed files: 0 errors (as on `develop`), 231 warnings against 195, the new ones being "unknown type" notes on Django ORM calls in the new code;
  - tests: the identity app, **1,462 passed**; after the last edits the directory, settings, CR-58, CR-61 and bootstrap tests, **124 passed**;
  - `apps/core/tests/test_bootstrap.py` allows identity a sixth migration, with the reason in its comment.
- **Frontend:**
  - `pnpm typecheck` clean;
  - Biome: 0 errors;
  - **195 test files, 2,221 tests**;
  - `pnpm build`;
  - `unreachable.mjs` shows nothing new.

## Not done

- **The last-administrator guard** (`RbacGuardMixin._admin_holder_ids`) still counts every holder of `identity.user.view` as an administrator, so it would not stop the real last administrator from being removed while any artist exists. It is unchanged here; it needs its own change request. (Done: CR-62, `backend-cr-62-verification.md`.)
- **The development database** is not migrated by this branch. After merging, run `manage.py migrate` (identity `0006`), then turn the switch on from the screen if wanted. 480 imported accounts there were already linked by hand on 2026-12-01.
- No browser run of the screen.
