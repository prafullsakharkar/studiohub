# CR-73 verification: a deleted project's records leave the lists

Branch `fix/deleted-project-rows` (from `feature/dailies` 43775d61). Approved by the owner on 2026-12-08, Q-73-1 = A. Entry: `docs/sync/backend-change-requests.md` CR-73. Decision D-49 (`docs/production/DECISIONS.md`), contract C-97 (`docs/production/CONTRACTS.md`).

## Deploying

No migration, setting, dependency or permission code, and no frontend change. Rebuild the django image.

## What changed

`ProductionBaseSelector.scope_by_project_membership` (`apps/production/selectors/base.py`) leaves out rows whose project is deleted, for administrators too. Projects, time logs and rows without a project are kept. It is a join, not another query.

## Tests

- `test_cr73_deleted_project.py` (14): sequences, shots, assets, tasks, versions, reviews and playlists as artist, supervisor and superuser, before the delete, after it and after the restore; edit, bulk status and decision; the My Work and Dailies lists; another project; department, show and vendor members; time logs; the archived projects and Archived items lists.
- All of `apps/production`, `notifications`, `publishing`, `deliveries`, `scheduling`, `audit` and `core`: 5,235 passed.
- Mutation-checked: 5 changes, all caught. No browser run: no screen changed.

## Known limits

- Fixed by CR-74 (`backend-cr-74-verification.md`): deliveries and milestones of a deleted project are still listed, and a milestone can still be changed, by members and administrators (probed on the pytest test database, 2026-12-08). Published files read the same `visible_project_ids`, so they should behave the same; that was not probed.
- Existing time logs stay; new time cannot be logged on a deleted project's tasks, because the task is looked up through the same selector (read in the code, `serializers/timelog/create.py`).
