# CR-70 verification: an approved time log stays editable

Branch `feature/approved-timelog-edit` (from `develop` 00bed72f). Requested and decided by the owner on 2026-12-07: an edited log stays Approved; its person and approvers may edit it. Entry: `docs/sync/backend-change-requests.md` CR-70. Decision D-45 (`docs/production/DECISIONS.md`), contract C-85 (`docs/production/CONTRACTS.md`).

## What changed

No migration, permission code, setting or dependency.

| File | Change |
|---|---|
| `apps/production/api/viewsets/base.py` | Hook `guard_update` (by default `guard_mutable`), called by `check_update` |
| `apps/production/api/viewsets/timelog.py` | `guard_update`: an Approved log is edited by its person or a holder of `timelog.approve`, otherwise 403. `guard_mutable` (delete) still 409, new text |
| `frontend/src/modules/production/work/timelogs.tsx` | Edit on an approved row for its person and approvers (Time logs page and the project's tab); no Delete; the Hours hint no longer names adjustments |
| `frontend/src/modules/directory/{types.ts,DirectoryFormPage.tsx}` | `alsoInvalidate`: saving a time log also reloads the tasks, whose logged hours changed |

## Tests

- Backend `test_timelog_rules.py` (`TestApproved`): its person and an approver edit it, it stays Approved with the same approval and no new status history, the task's hours follow; the change log has the old and new hours; someone else is 403; the approve code without `timelog.update` is 403; no move out of Approved; hours stay positive; delete is 409. With the status, workflow, lifecycle, derived values, contract, permission matrix, security and CR-68 suites: 817 passed. `ruff check`, `manage.py check` clean; basedpyright 0 errors in the timelog files.
- Frontend: `work.test.tsx`, `workContracts.test.ts`. Gates: typecheck, Biome (0 errors), 2,309 tests in 206 files, build.
- Mutation-checked, all caught: backend 3 (approver only, owner only, anyone), frontend 5 (owner dropped, approver dropped, everyone, Delete offered, tasks not reloaded).
- Not run: the live browser smoke.

## Samples

`docs/sync/samples/production/_timelog_edit_cr70.json` (`docs/sync/tools/test_capture_timelog_edit_cr70.py`, pytest test database). `_work_flow.json` was not re-captured; its `timelogs_patch_approved` (409) is the behaviour before CR-70.

## Known limits

- A person can change their own approved hours with no second approval (D-45). This includes a vendor's artist who is a project member.
- The Time logs list does not mark a log edited after approval; the change is in Audit & Activity.
- The form refuses negative hours, so an approved adjustment entry (API only) cannot be corrected from the screen.
