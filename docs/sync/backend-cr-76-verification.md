# CR-76 verification: statuses stay in step

Branch `feature/status-sync` (from `develop` 0e2bc5d0). Approved by the owner on 2026-12-09, Q-76-1 = A, Q-76-2 = A, Q-76-3 = A. Entry: `docs/sync/backend-change-requests.md` CR-76. Decision D-52 (`docs/production/DECISIONS.md`, D-48 amended for Q-72-2), contracts C-103 to C-105 (`docs/production/CONTRACTS.md`).

## Deploying

No migration, setting, dependency or permission code. Rebuild the django images (and restart the Celery workers, which run the same code) and the nginx image (the frontend).

Nothing changes on deploy for records as they are: an approved shot whose task was reopened before this change still says Approved. Reopen it from its page.

## What changed

**Backend**
- `ShotService.reopen` and `POST shots/{id}/reopen/` (`shot.approve`, a `reason`): an approved shot goes to Retake, with the reason in its history, and `supervisor_approved` is cleared. Any other status is a 400. The status map is unchanged; the move is made by the action, as a task's Reopen is.
- `services/status_follow.py`, called by `StatusService.transition_status` for every task move. A task leaving Approved for a working status moves its approved shot and asset to Retake in the same transaction, with "Task {code} reopened". A shot's `supervisor_approved` is cleared.
- `VersionDecisionService.menu_decision` and `VersionViewSet._apply_update`:
  - A single `PATCH` to Approved, Retake or In Progress, on a version that is in Pending Review and is its task's newest, is made by `VersionDecisionService.decide` (no note). The version's other fields are saved after it.
  - Bulk items (`allow_override=False`) and every other case go the old way.

**Frontend**
- `shotsApi.reopen`.
- **Reopen Shot** on the shot page's actions, for holders of `shot.approve` when the shot is Approved. It opens a dialog that asks for a reason.
- **Reopen** in the Shots list's row actions, with the same rule; it asks for the reason.
- The Versions list's status menu now refreshes tasks too, since a menu change can move the task.

## Tests

**Backend**
- `apps/production/tests/test_cr76_status_sync.py` (31):
  - reopening a shot: Retake with its reason, tasks untouched, `supervisor_approved` cleared; allowed for leads; refused for an artist and an org member, without a reason, from any other status, and on a deleted project;
  - following: a task's Reopen, a part sent back by a decision and a status override each reopen the approved shot (and asset); a shot that is not approved, archiving an approved task, and moves between working states change nothing;
  - the menu:
    - Approved, Retake and In Progress move the task;
    - a lead's approval is 403 with nothing changed, but a lead can send back;
    - nobody approves their own work, and the self-approval override does not open the decision;
    - other fields in the same `PATCH` are saved;
    - an older version, a version not waiting for review, a version without a task (which keeps the override) and Not Started all move the version alone.
- Existing tests adapted to Q-76-3. Each now uses an older version, which the roll-up still covers:
  - `test_rp3_approval_rollup.py` (`_work` gives the task a newer version);
  - `test_cr71_task_approval.py::TestRollup`;
  - `apps/notifications/tests/test_rp6_notifications.py::test_the_roll_up_tells_the_assignee_that_the_task_was_approved`.

  A new test pins the menu on the newest version: the task is approved and the artist gets one notice, as from Dailies.
- `apps/production`, `notifications`, `core`, `scheduling`, `deliveries`, `publishing` and `audit`: 5,294 passed and 1 failed, the RP-6 roll-up notice test, adapted as above. After that, the RP-6 file and the CR-76 file passed (81).
- Mutation-checked: 17 changes, all caught. The first run left "a version must have a task" uncaught; the taskless-version override test was added for it.
- ruff check, `manage.py check` and `makemigrations --check` are clean. basedpyright reports no errors in the changed files.

**Captured samples**
- `docs/sync/samples/production/_status_sync_flow.json`, made by `docs/sync/tools/test_capture_status_sync.py` on the pytest test database.
- It covers: shot reopen (200, 400 not approved, 400 no reason, 403 artist) and its history; a task's Reopen and the shot after it; a lead's menu approval (403); the menu's Retake and Approve, and the task after each.

**Frontend**
- `api/production/__tests__/statusSyncContracts.test.ts` (5) pins the capture.
- `modules/shots/__tests__/shotWorkspace.test.tsx`: Reopen Shot only on an approved shot, disabled until a reason is typed, the reason sent trimmed.
- `modules/production/work/__tests__/shotsAssets.test.tsx` (2 new): the list's Reopen only on an approved shot, only with `shot.approve` (someone with `shot.update` alone does not see it), and the reason sent.
- Mutation-checked: 6 changes. Five are caught. The sixth, dropping the route's trailing slash, makes no difference: the API client adds the slash itself (`src/api/client/url.ts`).
- Gates: `pnpm typecheck`, biome at error level (0 errors) and `pnpm build` are clean; `pnpm test` passes 214 files, 2,395 tests; `unreachable.mjs` reports nothing new.
- Live run, `src/test/live/statusSync.live.test.tsx`, through `docs/sync/tools/run_role_smoke.sh --vitest` on a throwaway seeded backend: 2 passed. Reopen Shot on the page of an approved shot sent it to Retake with `supervisor_approved` false. Reopening an approved task on an approved shot sent the shot to Retake.

## Known limits

- A task added to an approved shot leaves the shot Approved; only a task leaving Approved reopens it.
- The project's "approve the task when its version is approved" switch (RP-3) now matters only for versions the decision does not cover: an older version of the task. Approving a task's newest version from the menu approves the task whatever the switch says, as Dailies always has.
- On a task's newest version waiting for review, the menu no longer takes a status override or the self-approval override (D-52).
- Assets have no Reopen action: their status menu already allows any move.
