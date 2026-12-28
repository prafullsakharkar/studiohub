# Access → People: everyone's roles, and one role for many people at once: verification

Branch `feature/access-screen` (from develop `85f8884f`). Asked by the owner on 2026-12-15 ("the simplest way to assign roles to people"). **Frontend only:** no backend file changed. The routes it uses already existed, and their answers are captured.

**Its other half is CR-96**, approved and applied on the same branch (`backend-cr-96-verification.md`). It adds directory people before their first sign-in, with the role they need, through the tab's **Add from directory…** dialog.

## What changed

**A People tab, first in Access & RBAC:** `/access/people`. `/access` now opens it for whoever may read it, else Roles as before.
- **One row per account,** active ones by default, with **Show inactive accounts** to see the rest. Each row shows:
  - the name (display name, else e-mail), with the e-mail under it and "(you)" on the caller's own row;
  - **Sign-in:** Directory or Local (`auth_source`);
  - **Roles:** the roles given directly, as cyan chips, and the roles that come through a group, as outlined chips named "Role · Group"; "No role" when there are none;
  - **Last seen**, through `formatDateTime`, else "Never";
  - **Status:** Active or Inactive.
- **Search and sort:**
  - **Search** by name or e-mail.
  - **The role filter:** every role, **No role**, or one role, which matches holders directly or through a group.
  - **Sorting** by Person or Last seen.
  - **Pages of 50,** done in the browser, since every list it reads is read whole.
- **Ticks and the bar above the table**, shown with `identity.role.update`:
  - **The count:** "N people ticked".
  - **Give role…** and **Remove role…**, off while nothing is ticked, and **Clear**.
  - **"Tick all N shown (every page)"** ticks every row that matches the search and filter.
  - **Only rows still shown count as ticked,** so changing the search or filter never acts on hidden people.
- **The dialog:** choose one role, then **Give role** or **Remove role**. It makes one call per ticked person: `POST` or `DELETE /roles/{id}/users/`, the routes the role page uses. A refusal doesn't stop the rest.
  - **Give** skips anyone who already holds the role directly. Someone who has it only through a group gets it directly.
  - **Remove** offers only the roles at least one ticked person holds directly, and skips anyone who doesn't. A role that comes from a group is removed on the group, and the dialog says so.
  - **The caller's own row is skipped:** the server refuses a change of your own roles, and the dialog says someone else must change them.
  - **The server's rules hold for every call:**
    - a system role needs a superuser (every seeded role is a system role); since CR-110 it no longer does, and the person must not hold more than the caller;
    - the caller must hold what the role grants;
    - the last administrator stays.

    A refusal is listed as "Not changed: Name: the server's reason".
  - **Afterwards** the dialog says "Gave Lead to 3 people." and "Already had it: …". Then it refreshes the role, group and user lists and `/auth/me`, the same as the role page does (`useAfterAccessChange`). Closing clears the ticks if anything changed.
- **Who sees what:**
  - **The page** needs `identity.user.view` and `identity.role.view`. Without them it says so and asks nothing.
  - **Roles through groups** need `identity.group.view`. Without it they are left out. If a group's list can't be read, a line says so.

**How the roles are read.** `GET /identity/users/` carries no roles. So the page reads each role's holders (`GET /roles/{id}/users/`), each group's members and roles, and joins them in the browser (`peopleAccess.ts`, `rolesByUser`).
- That is one request per role and two per group: about 10 roles today, and production has no groups.
- They share the role and group pages' query keys, so a change on either refreshes the other.

**Files:**
- `modules/identity/pages/PeopleAccessPage.tsx` (new: `PeopleAccessPage`, `AccessHome`);
- `modules/identity/components/RoleChangeDialog.tsx` (new);
- `modules/identity/hooks/useAccessOverview.ts` (new);
- `modules/identity/peopleAccess.ts` (new: `rolesByUser`, the filters, `changeRole`, `outcomeLines`);
- `modules/identity/routes.ts` (the People tab);
- `routes/AppRoutes.tsx` (`/access/people`, `/access` → `AccessHome`).

`/access/:section` was already in `routePermissionsRegistry.ts`.

## Checks

- `pnpm typecheck`, `pnpm exec biome check src --diagnostic-level=error` (0 errors), `pnpm test` (232 files, 2,678 tests) and `pnpm build`: all pass. `unreachable.mjs` lists only tests, `*RowKeys.ts` and helpers.
- `modules/identity/__tests__/peopleAccess.test.tsx` (7 tests). The answers are the captured `_identity_admin_flow.json` rows (`users_list`, `roles_list`, `roles_users_get`, `roles_users_assign`, `roles_users_unassign`, `groups_list_with_row`, `groups_members_get`, `groups_roles_get`), renamed into three people. The tests cover:
  - direct and group roles on the rows;
  - inactive accounts hidden until asked;
  - the role filter, including through a group, and No role;
  - giving to three ticked people: only the one without the role is posted, the holder and the caller are skipped, and `/auth/me` is read again;
  - a refusal for one person, with the rest still given;
  - removing: the role offered only when a ticked person holds it directly, and only that person's `DELETE`;
  - an artist without the permissions: a note and no request.
- **Mutation-checked:** dropping the caller's skip fails 1 test; inverting the "already holds it" check fails 3; ignoring groups fails 3.
- **Not checked against a live backend in the browser:** the role smoke doesn't cover this tab yet.
