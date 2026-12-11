# CR-92: a department lead sees who in their department is free: verification

Branch `feature/department-team` (from `develop` 149ef937). A follow-up to My Team (L1), from its report's "Open, for
the owner". Approved by the owner on 2026-12-11 with the recommended answers:
- Q-92-1 = A: a narrowed member sees only the active, internal members who share their narrowing;
- Q-92-2 = A: any narrowed internal member with `project.view` gets them, artists included.

Decision D-68, contract C-124, ADR-0033 amended.

## What changed

**Backend:**
- `production/selectors/internal_scope.py`: `members_sharing(n)`, the memberships that share a narrowing. It matches the same department as `department_tasks` does (the name in any case, or the id), and the same show when the narrowing has one. The module's docstring says the members list is the one whole-project view a narrowed member may read, limited this way.
- `production/selectors/project_scoped.py`:
  - `ProjectMembershipSelector.narrowed_on(user, project)`: the caller's active, internal memberships on the project that are narrowed;
  - `ProjectMembershipSelector.sharing_narrowing(qs, memberships=…)`: what such a caller may list, which is the members sharing one of those narrowings, active and internal only. Deleted rows are already left out by the default manager.
- `production/api/views/project_scoped.py`, `ProjectMembersView`:
  - `_has_access` also lets in a `GET` or `HEAD` from a caller with a narrowed membership on the project;
  - `get` limits the list with `sharing_narrowing` unless the caller has whole-project access;
  - `POST` still needs whole-project access.
- `production/tests/test_cr36_member_show.py`: a show-bound creator's list is now 200 with only their own show's members, where it was 404. Adding a member is still 404, as CR-92 intends.

**Frontend:**
- `modules/production/work/MyTeamPage.tsx`: My Team asks for the members on a department membership too.
  - It works out Free from them, as it does for a whole-project lead, and waits for them before saying who is free.
  - The note "Only people with open tasks are listed…" is gone.
  - A department lead still gets no department picker: the department is the membership's.

**Docs:**
- `docs/sync/backend-change-requests.md` (CR-92 applied);
- `docs/production/DECISIONS.md` (D-68) and `CONTRACTS.md` (C-124);
- `docs/adr/ADR-0033-canonical-authorization-model.md`: an amendment, which also corrects the old line saying members were "project-wide" for every internal member, while the route was in fact 404 to narrowed members;
- `docs/sync/my-team-verification.md`: its open point is closed.

## Evidence

**Before:** `docs/sync/tools/test_capture_my_team.py` → `docs/sync/samples/production/_my_team_flow.json`, kept as it was. In it the lead's members request is 404. The tool's docstring now says this assertion fails after CR-92.

**After:** `docs/sync/tools/test_capture_department_team.py` → `docs/sync/samples/production/_department_team_flow.json`, on the same project, on the pytest test database, rolled back. Project TEAM has the lead, Ana and Ben in Animation, Cara in Compositing, Sam the supervisor and Lena, a whole-project lead.
- The lead's `GET …/members/`: **200**, `count` 3, the rows of Ana, Ben and the lead, all Animation and active.
- Ana, an artist of Animation: the same three rows (Q-92-2 = A).
- The lead's `POST …/members/` to add Cara: 403. The seeded lead-artist role has no `project.update`, and that check runs before the project check.
- The administrator still gets all 6 members.

## Tests

**Backend:**
- `test_cr92_department_members.py`: 19 tests.
  - **The department lead:**
    - gets the active, internal members of the department, by name, by id, and by both;
    - by name in any case; by id alone;
    - a deleted membership is left out, and so are inactive, vendor and client members, and another project's members;
    - the rows carry the usual fields;
    - an artist of the department gets the same.
  - **A show-bound member:**
    - gets their show's members;
    - with a department as well, a member must match both.
  - **Unchanged:**
    - a whole-project member and an administrator get all 7;
    - an external member, an inactive narrowed member and a stranger get 404;
    - a narrowed creator still cannot add a member (404);
    - a narrowed member cannot change or remove a member by id (404);
    - without `project.view` the list is refused (403);
    - the summary and dashboard stay 404.
- Targeted set: **496 passed**. It covers:
  - `test_cr92`, `test_cr36`, `test_cr37`, `test_cr38`, `test_cr57`, `test_cr60`, `test_cr73`, `test_cr75`;
  - `test_project_creator`, `test_project_scoping`, `test_project_membership_canonical`, `test_lifecycle_protection`;
  - all of `production/tests/security/`.
- Static checks:
  - `ruff check` is clean on every changed file;
  - `ruff format` was applied to `internal_scope.py` and to the new test file. The other three changed files were already unformatted at the base and were left that way;
  - `manage.py check` is clean, and `makemigrations --check` finds no changes;
  - basedpyright: 0 errors in the changed files, the same as at the base. The 32 new warnings are of the kinds these files already have: an untyped `request`, and `Any`.
- **Mutation checks:** 12 of 12 caught. Each one did one of these:
  - turned the access off;
  - let `POST` through as well as `GET`;
  - dropped the narrowing in `get`;
  - kept inactive, vendor or client members;
  - counted an external membership as narrowed;
  - matched the department case-sensitively, or dropped the name or the id match;
  - ignored the show, or ignored the department.

  One more first survived: dropping `is_deleted=False`. It is equivalent, because the default manager (`SoftDeleteManager`) already leaves deleted rows out. The redundant filter was removed rather than kept as dead code.

**Frontend:**
- `work/__tests__/myTeam.test.tsx` now has 16 tests, 13 before. The department lead's tests are served from the new capture (who they are, their tasks and their members), so the ids agree:
  - the members are asked once, and there is no department picker;
  - Free lists Ben;
  - with nobody free, it says "Everyone in Animation has open work";
  - while the members are on their way, nothing is shown, and Free does not claim anyone is busy;
  - when the members cannot be read, the page offers to try again.
- **Mutation checks:** 5 of 5 caught:
  - the members not asked;
  - the members ignored;
  - not waiting for the members (this one first survived, and the waiting test was added for it);
  - Free hidden;
  - a members error ignored.
- Gates:
  - `pnpm typecheck` is clean;
  - `biome check src --diagnostic-level=error` shows 0 errors;
  - `pnpm test`: 227 files, **2,593 tests**;
  - `pnpm build` is clean;
  - `unreachable.mjs` lists only tests, `*RowKeys.ts` files, helpers, the generated OpenAPI bridge and `permissionCatalog.ts`, the same list as on `main`.

## Deploying

- No migration, setting, permission code or beat change, and `init_platform` is not needed.
- Rebuild the django images and the nginx image together, as for every release.
- Behaviour: department and show leads, and artists with such a membership, can now read the members of their own department (and show). Tell leads that My Team now shows who is free.

## Not checked here

- The browser role smoke: its seed has no department memberships, so it would not reach the new answer. The page was checked through the captured answers.
