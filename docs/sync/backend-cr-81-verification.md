# CR-81: an artist changes only their own tasks, and never sends one back: verification

Branch `feature/artist-task-limits` (from `develop` cae61da0). Asked for by the owner on 2026-12-10 ("no, also he can not approve or reject status") after the artist timer flow found that an artist may move another member's task. Approved the same day with the recommended answers (Q-81-1 = A, Q-81-2 = A, Q-81-3 = A). D-57, C-113.

## What changed

**Backend** (`apps/production`):
- `api/viewsets/task.py`: without `task.create`, `task.update` covers only tasks assigned to the caller (`own_tasks_only`, `is_own`). `check_update`, the chain shared by `PATCH`/`PUT` and every `bulk-update` row, refuses another person's or an unassigned task (403 `not_your_task`) and any field but `status` (403 `status_only`, naming the fields). `bulk-status` reports another person's task as `not_permitted` per row. `check_permissions` refuses `archive`, `restore`, `bulk-archive`, `bulk-restore` and `bulk-assign` for the whole request (403 `planning_only`).
- `constants/workflow.py`: `ENTERING[TASK]` gains `Retake: version.update`, so every enforced move into Retake needs it, from any route, including creating a task straight in Retake.
- `exceptions.py`: `NotYourTask`, `StatusOnly`, `PlanningOnly`.
- No migration, setting or permission code. In the seed only the artist role loses anything.

**Frontend:**
- `work/taskAccess.ts` (`useTaskAccess`): `canChangeStatus(task)`, `canPlan`, `canSendBack`.
- Status menus (task list, task page, board, shot/asset panel, My Work) are offered only on a task the caller may move.
- `statusFlow.ts` adds `task: { Retake: 'version.update' }`, so menus leave out Retake for an artist. The board's lanes and arrows and the bulk Set status follow the same rule.
- Edit and Split on the task page, and Edit, Archive, Restore (new `canRestore` hook on the shared list page), Assign and Edit fields on the list, are shown only to holders of `task.create`. An artist keeps bulk Set status, which the server applies to their own tasks.

**Differences from the proposal:** archive, restore and the bulk planning routes refuse the whole request rather than row by row (such a caller may never use them). The task form is not cut down to the status for an artist: Edit is hidden, and the status menu is the way to move a task.

## Evidence

`docs/sync/tools/test_capture_artist_task_limits.py` → `docs/sync/samples/production/_artist_task_limits_cr81.json` (test database).

| Request | Before (commit 4410e439) | After |
|---|---|---|
| artist: own task → Retake | 200 | 403 `transition_not_permitted` (needs version.update) |
| artist: own Pending Review task → Approved | 403 | 403 |
| artist: own task → In Progress; own Retake task → In Progress | 200 | 200, 200 |
| artist: own task `due_date`; `status` + `title`; archive | (not captured) | 403 `status_only`, 403 `status_only`, 403 `planning_only` |
| artist: another artist's task → Not Started, → Retake, `due_date`, take over | 200 ×4 | 403 `not_your_task` ×4 |
| artist: `bulk-status` on another artist's task | 200 | 207, `not_permitted` |
| artist: `bulk-status` / `bulk-update` on own + another's | (not captured) | own moved, the other refused |
| artist: `bulk-assign`, `archive` another artist's task | 200, 200 | 403 `planning_only` ×2 |
| lead: another artist's task → Retake, `due_date`, `bulk-assign` | 200 | 200 |

## Tests

- **Backend:** `apps/production/tests/test_cr81_artist_task_limits.py`, 31 tests (own tasks only; status only; planning routes; bulk; Retake and `version.update`; planners and a custom role with `task.create` unchanged).
  - Mutation-checked: 11 changes, every one caught.
- **Backend, existing tests that relied on the old rule** (a user with `task.update` alone editing, archiving or sending back others' tasks) were moved to a planner (`task.create`) or given `version.update`, keeping what each one tests: `test_status_workflow.py`, `test_workflow_table.py`, `test_cr68_archive_cascade.py`, `test_cr78_split_parts.py`, `security/test_privileged_fields.py`, `security/test_separation_of_duties.py`. Two CR-71 cases change by design: an artist's working moves now end in In Progress and Retake is refused, and archive/restore keeping the status is checked with a lead.
- **Backend runs:** all of `apps/production` (2,665 passed); `apps/notifications`, `apps/scheduling`, `apps/core/tests/test_contract.py` and `test_bootstrap.py` (831 passed); `ruff check .` and `manage.py check` clean.
  - basedpyright: 6 more warnings in the changed files (347 against 341), all of the `request.user is Any` kind, like the methods around them.
- **Frontend:**
  - New `work/__tests__/artistTaskLimits.test.tsx` (task page, Archived view's Restore, the captured codes).
  - Updated `work.test.tsx` and `board.test.tsx`: their mechanics run on the artist's own task or with a lead, and they assert the new refusals.
  - New cases in `shotsAssets.test.tsx` and `myWork.test.tsx`.
  - Mutation-checked: 17 changes. Two survived at first (the status menu on My Work and in the shot/asset panel), and a test was added for each.
- **Frontend checks:** typecheck, Biome (0 errors, no new warnings in changed files), 2,452 tests in 217 files, build. The unreachable check lists only tests, helpers and the existing `openapiBridge`, `openapiTypeChecks` and `permissionCatalog`.
- **Browser, real backend:** the My Work smoke (both tests: submit and send back; the timer starts the task and the submit logs its time) and the role smoke for the seeded artist and the lead artist (every route renders or is refused, no server error, no dropped session) pass.

## Known limits

- A custom role that relied on `task.update` alone to edit other people's tasks loses that until it gets `task.create`. The seed has no such role.
- An artist reaching `/tasks/{id}/edit` by its address still sees the form; saving anything but the status is refused with the server's message.
