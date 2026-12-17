# CR-100: whoever creates a project is a member of it, administrators too: verification

Branch `fix/project-creator-member`, from develop `7bab778a`. Asked for by the owner on 2026-12-17. Decision D-72, contract C-128.

One data migration, `production.0028`. No setting, API field, route or permission change, and no change to the application's frontend code.

## The cause

The toolbar was not stale: the form already reloads `/auth/me/` after a project is created. An administrator **by role** who is not a superuser got no membership (D-14), and the browser goes by memberships for everyone but superusers. Both of production's projects were in that state (read only, 2026-12-17).

## Before and after

In a browser, signed in with the seeded `platform-admin` role, against a throwaway backend:

| Step | Before | After |
|---|---|---|
| Save a new project | "403 Forbidden, Access Denied" instead of the project | its page opens |
| The toolbar | "No Projects" when it is the only one | shows and selects the new project |
| Create a sequence in it | not possible: the form takes its project from the toolbar | created, as `SMKNEW_SQ010` |

## Checked

- **New tests** in `apps/production/tests/test_project_creator.py`: an administrator by role and a superuser who create a project are members of it, and `/auth/me/` says so; the migration adds only creators with no membership row, and a second run adds nobody. `test_platform_admin_gets_no_membership` is gone with the rule it held.
- **Mutations, each caught:** administrators skipped; existing memberships ignored; only live memberships counted (a removed creator would come back); inactive accounts and deleted accounts added.
- **`apps/production`, `apps/scheduling`, `apps/notifications`, the identity API and bootstrap tests:** 4,040 passed. `ruff check`, `manage.py check` and `makemigrations --check` are clean.
- **Browser smoke:** `docs/sync/tools/run_role_smoke.sh --grep "creates a project"`, new, with a new seeded account `studioadmin`. It fails with the old rule and passes now.
- **Frontend:** typecheck, Biome and the 279 tests of the directory, layouts, permissions and production modules pass.

## Known limits

- An administrator by role still doesn't see a project **another** person created until somebody adds them: CR-101, proposed.
- A creator who was removed from their project, or whose membership is suspended or ended, is not added back by the migration.
