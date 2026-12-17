# CR-101: administrators by role see every project in the browser: verification

Branch `fix/project-creator-member`, after CR-100. Approved by the owner on 2026-12-17 with **Q-101-1 = A**. Decision D-73, contract C-129.

No migration, setting, route or permission change. One new read-only field: `all_projects` on the signed-in user.

## The change

- **Server:** `serialize_frontend_user` adds `all_projects`, from `ProductionBaseSelector.is_platform_admin`, the rule the project routes already apply. Nothing the server allows or refuses changes.
- **Browser:** `reachesEveryProject` (`core/permissions/access.ts`) is true for a superuser or `all_projects`. The toolbar, the project page's guard, the project part of every permission check, the narrowed-member check and the client-member check use it.
- **Unchanged:** permission codes (an administrator by role is offered only what their codes allow), and everything that asks for `is_superuser` itself.

## Checked

- **Backend:** `all_projects` for a superuser, a holder of an ADMIN-priority role, one whose role is inactive, a holder of another role, and nobody's role. With the identity API and security tests: 1,081 passed. `ruff check` is clean.
- **Frontend:** `allProjects.test.ts`, new; the full suite, 2,687 passed; typecheck, Biome and build are clean.
- **Mutations, each caught:** `all_projects` ignored; the toolbar, the project checks, the narrowed-member check and the client check each going by `is_superuser` again; `all_projects` granting every permission code.
- **In a browser,** against a throwaway backend (`docs/sync/tools/run_role_smoke.sh --grep "administrator by role"`): an administrator by role chooses a producer's project in the toolbar, opens its page and creates a sequence in it, without being a member.

## Known limits

- Someone given or losing an administrator role sees the change after the next page load.
- The toolbar lists the first 100 projects, as before.
