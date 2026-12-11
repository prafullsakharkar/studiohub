# My Team (L1) and reviewer notices (R1): verification

Branch `feature/my-team` (from `develop` 058d7618). Steps L1 and R1 of the lead and supervisor workflow, chosen by the
owner on 2026-12-11 with these decisions: "my team" is **everyone in the lead's department on the project**, and leads
**land on My Team** after signing in. **No backend change.**

## What it does

**L1 My Team** (`/my-team`, `work/MyTeamPage.tsx`, the logic in `work/myTeam.ts`):
- **The department** is the lead's membership's department. A membership that names none covers the whole project: the lead picks one of the departments the project's active members are in. When there is only one it is taken without asking, and the choice is kept in this browser per person and project.
- **The project** is the chosen project of the header when the lead is a member of it, otherwise their first active, internal membership. A Project select appears with more than one.
- **The work:** the department's open tasks on the project, read one status at a time as My Work reads its groups (`tasks/?project=&department=&status=&ordering=due_date&page_size=200`), then grouped by assignee.
- **Each person's card** gives what they have to fix, what's overdue, and what they're working on, have up next and have waiting for review, then their tasks: code (to the task), title, shot or asset, due date, status. People with something to fix come first, then those with overdue work, then by name. Overdue means a date before today on work not waiting for review.
- **Figures:** people with work, to fix, overdue, waiting for review, not assigned. Unassigned tasks have their own list.
- **Free:** department members with no open task. Only shown to a lead of the whole project; see "Backend facts".
- **Where people start:** artists on My Work, leads (they also hold `task.create`) on My Team, everyone else on the dashboard (`routes/HomeRedirect.tsx`). The sidebar has My Team under My Work for holders of `task.view` and `task.create`, and the route registry asks the same.

**R1 reviewer notices** (`notifications/desktopNotices.ts`): RP-19's inbox row to the reviewer of a version's task (`review_media_to_review`, "a copy is ready for you to review") makes a desktop notice too: "To review: <version>", the description and the project, opening the version's Media tab. The switch on the notifications page now reads "Tell me on the desktop when my work is sent back or approved, or work is ready for me to review". The count notice for more than three now reads "N more for you".

## Backend facts, captured

`docs/sync/tools/test_capture_my_team.py` → `docs/sync/samples/production/_my_team_flow.json` (test database, rolled back):
- The lead's `/auth/me` membership carries `department: "Animation"` and `project_code`, not the project's name.
- **A membership naming a department is not whole-project access, so `GET /api/organizations/projects/{id}/members/` answers that lead 404** (`ProjectScopeMixin` with `user_has_full_project_access`). Such a lead cannot see who in the department has no open task. The page doesn't ask, and says why nobody is listed as free.
- The same lead's plain task list is already narrowed to the department (the four Animation tasks, not Compositing). `department=Animation` gives the same rows.
- Lena, a lead whose membership names no department, reads the members (200, 6 with their departments) and the department's tasks.
- The capture helper keeps three rows of a list, so this tool stores the members and task lists whole, and gives everyone a profile name (e-mails are redacted).

R1 uses the captured row of `notifications/_copy_to_review_flow.json`.

## Tests

- `work/__tests__/myTeam.test.tsx` (13):
  - the team worked out: ordering, free, unassigned, overdue, departments, vendor memberships;
  - a lead starts on My Team;
  - the department lead's requests (never the members list) and the page;
  - the whole-project lead choosing a department, seeing who is free, the single department, the remembered choice;
  - no project.

  The clock is pinned to the capture date: the overdue task's date is the day before it.
- `work/__tests__/myWork.test.tsx`: a lead now starts on `/my-team`.
- `notifications/__tests__/desktopNotices.test.tsx` (+3): the reviewer's row makes a notice and the artist's copy-ready row doesn't; its text; a click opens the version and marks the row read.
- **Mutation-checked:**
  - L1: 11 changes, every one caught after one survivor (fix-first ordering on its own, now covered);
  - R1: 3 changes, all caught.
- **Gates:**
  - `pnpm typecheck`;
  - `biome check src` (0 errors);
  - `pnpm test`: 222 files, 2,543 tests;
  - `pnpm build`;
  - the unreachable check (only test files).

- **Browser role smoke** (`docs/sync/tools/run_role_smoke.sh --grep "(lead artist|seeded artist): every route"`, throwaway backend on the test database): 2 passed. The lead artist opens `/my-team` ("shown"), the seeded artist is refused it, with no 403 request, no server error, no dropped session. `e2e/live/roles.smoke.spec.ts` lists `/my-team`: shown for every role but the artist.

## Not checked here

- A lead reading their own team in the browser with real people and tasks: the smoke's seed has no department memberships, so it shows that the page opens and is refused correctly. The team itself was checked through the captured answers.

## Open, for the owner

- **A lead whose membership names a department never sees who is free.** Showing them needs the server to let such a member read the members of their own department, which would be a change request. Until then the page lists only people with open tasks for those leads.
