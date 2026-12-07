# CR-69 verification: the dashboard's Velocity Trend shows the tasks approved each week

Branch `feature/velocity-trend` (from `develop` 5a53ad5d). Requested by the owner and approved on 2026-12-07, live tasks only. Entry: `docs/sync/backend-change-requests.md` CR-69. Contract: `docs/production/CONTRACTS.md` C-84. Payload: `docs/api/dashboard.md`.

## What changed

### Backend (no migration, permission code, setting or dependency)

| File | Change |
|---|---|
| `apps/production/selectors/dashboard.py` | `velocity` in the payload: `_velocity()` reads `StatusHistory` (project, `entity_type="Task"`, last 12 Monday weeks in `TIME_ZONE`, `to_status` approved/completed/done case ignored, not from `Archived` or a finished status, live tasks only), `TruncWeek` and a distinct count per week, zero-filled; `since` = earliest task status change. Two queries |

### Frontend

| File | Change |
|---|---|
| `src/features/dashboard/types/index.ts`, `schemas/dashboardSchema.ts`, `types/dashboardRowKeys.ts` | `DashboardVelocity` (`weeks`, `since`), optional on `ProjectDashboardData` (a server before CR-69 leaves it out) |
| `src/features/dashboard/utils/dashboardMetrics.ts` | `velocitySeries()`: the 12 weeks as bars; a week that ended before `since` has no record (null), not 0; the last week is the current one; dates through `formatDate`, read as local days |
| `src/features/dashboard/components/DashboardWidget.tsx` | The Velocity Trend tab: bar chart "Tasks approved per week", "Recorded since <date>", this week drawn lighter, a screen-reader table of the weeks; with `since` null "No task has been approved in StudioHub yet in this project"; without `velocity` the former "Velocity history is unavailable" |
| `src/features/dashboard/pages/ProjectDashboardPage.tsx` | Passes `velocity` to the widget |

## Tests

- Backend `apps/production/tests/test_cr69_dashboard_velocity.py` (15): 12 Monday weeks oldest first, zero-filled, `since` null without history; an approval in its week and `since`; the real write path (`StatusService.transition_status`); weeks before the window left out; approved, retaken and re-approved in one week counts once; re-approved later counts again; distinct tasks add up; a restore (Archived → Approved) and finished → finished not counted; any finished status, case ignored; a shot approval neither counted nor `since`; an archived task and another project's task not counted; the week boundary in `TIME_ZONE` (Asia/Kolkata); two queries.
- Related backend suites: `test_dashboard.py`, `test_dashboard_cr30_31.py`, `test_cr53_dashboard_deliveries.py`, `test_cr54_55_budget_counts.py`, `test_derived_values.py`, `test_frontend_contract.py`, `security/test_external_segregation.py`: 130 passed with the new file. `ruff check` clean, `manage.py check` clean, basedpyright: no new error in the changed files (the 8 in `dashboard.py` were there before).
- Frontend: `dashboardContract.test.ts` (the payload's keys with `velocity` optional on the old capture, exact on the new one; the schema; the captured counts), `dashboard.test.tsx` (the tab's weeks with "no record" before `since`, "Recorded since", this week; the empty state; a server without CR-69; the page passing the payload's velocity). Gates: typecheck, Biome (0 errors), 2,296 tests in 206 files, build, unreachable list unchanged.
- Mutation-checked, all caught: backend 7 (a restore counted, no distinct, archived tasks counted, no zero fill, weeks in UTC, only `approved`, shots in `since`); frontend 4 (every week recorded, the page not passing `velocity`, `since` null charted, no current week).
- Browser: the dashboard against the captured response at 1440×900 (Vite and Playwright): bars in the weeks of 10/26 (2), 11/16 (1) and this week (1, lighter), no bar before 10/13, no page error.

## Samples

`docs/sync/samples/dashboards/_velocity_cr69.json` (`docs/sync/tools/test_capture_dashboard_velocity_cr69.py`, pytest test database): a project whose history has a first change 8 weeks ago, two approvals 6 weeks ago, one 3 weeks ago, one this week through `PATCH /api/v1/tasks/{id}/`, a restore 1 week ago and an approval 2 weeks ago of a task archived since; the weeks read `[0,0,0,0,0,2,0,0,1,0,0,1]`. An empty project has `since: null`.

## Known limits

- History starts with the first status change made in StudioHub (production phase 3, 2026-10-26); a task imported or created with its status already Approved has no row and is not counted.
- `dashboards/_flow.json` was not re-captured (its dates are pinned by other tests); it has no `velocity`, which the type allows.
