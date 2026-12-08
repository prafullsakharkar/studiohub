# CR-71 verification: approving, reopening and splitting tasks

Branch `feature/task-approval-split` (from `develop` fdf21c95). Approved by the owner on 2026-12-08. Entry: `docs/sync/backend-change-requests.md` CR-71. Decision D-47 (`docs/production/DECISIONS.md`), contracts C-89 to C-93 (`docs/production/CONTRACTS.md`).

## Deploying

No migration, setting or dependency. **Run `manage.py init_platform`** right after the new code starts: it seeds `task.approve` for production-admin, vfx-supervisor and org-admin. Until then only superusers can approve a task. Rebuild the django and nginx images.

## What changed

| File | Change |
|---|---|
| `apps/production/constants/{permissions,workflow}.py`, `init_platform.py` | `task.approve`; entering Approved needs it; tasks under separation of duties |
| `apps/production/services/separation.py` | Who produced a task |
| `apps/production/services/approval_rollup.py` | The roll-up needs the approver's `task.approve` |
| `apps/production/services/task.py` | `TaskService.reopen` |
| `apps/production/selectors/task.py` | `combined_status`, `TaskTypeStatusSelector` |
| `apps/production/api/viewsets/task.py` | `reopen/`, `type-status/`, `restore/` keeps the status, `not_permitted` in `bulk-status` |
| `frontend/src/modules/production/work/{TaskDialogs.tsx,splitTask.ts}` (new) | Split task and Reopen on the task page |
| `frontend/src/modules/production/work/typeStatus.tsx` (new) | One badge per task type: a Tasks column on the shot and asset lists, and above a shot's or asset's tasks. A list's rows share one request. |
| `TaskBoard.tsx`, `tasks.tsx`, `statusFlow.ts`, `core/permissions/*` | Approved is offered to holders of `task.approve` only |

## Tests

- Backend `test_cr71_task_approval.py` (44). Before the older tests were updated, all of `apps/production`, `apps/masterdata` and `apps/notifications`, the `apps/identity` API tests and the bootstrap tests ran: 4,279 passed and 15 failed, all pinning the replaced rules (role lists, the roll-up without a task code, restore to In Progress). Those are updated and pass with their files (541). Not the full suite.
- Frontend: `taskApproval.test.tsx` (14) against captured responses. Gates: typecheck, Biome (0 errors), 2,342 tests in 209 files, build.
- Mutation-checked: 9 backend and 4 frontend changes, all caught.
- Browser, real backend: `e2e/live/task-split.smoke.spec.ts` as a production administrator (split in three, approve, reopen with a reason, the badges). Run with the installed Chrome, because Playwright's own browser was not downloaded here. The role smoke was not run.

## Samples

`docs/sync/samples/production/_task_approval_cr71.json` (`docs/sync/tools/test_capture_task_approval_cr71.py`, pytest test database).

## Known limits

- An approved shot still cannot be reopened, so it can say Approved while its Animation badge says Retake.
- A version sent to Retake does not move its task.
- With the roll-up switch on, a lead's approval of a version leaves the task open; the supervisor then approves the task itself.
- Nothing links the parts of a split to each other: the badge groups by task type, so tasks without a type share one badge.
