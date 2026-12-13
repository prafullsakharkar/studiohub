# CR-95 verification: the Today card on the toolbar's project

Branch `feature/today-by-project`, from develop `c0728262`. Approved by the owner on 2026-12-12: Q-95-1 = A (the daily e-mail keeps covering every project), Q-95-2 = A (a project the caller can't see gives the empty summary). D-71, C-127.

## What changed

**Backend** (no migration, no permission code):
- `GET notifications/summary/` takes `project`, a UUID read by `SummaryQuerySerializer`. With it, every section is of that project only:
  - `came_back` and `notes` by the inbox row's `project`;
  - `due`, `to_review`, `review_waiting` and `team_overdue` by the task's project, through `_on` in `production/selectors/notification_sources.py`.
- Without `project`, or with it empty, the answer is unchanged. A value that isn't a UUID is a 400 on `project`.
- **A project the caller can't see** gives the empty summary: every section is already read inside the caller's reach, so no extra check is needed.
- `SummaryService.run`, the daily e-mail, calls `build` without a project.
- **A fix found on the way:** `SummaryService.build`'s `came_back` loop named its project label `project`. With a `project` parameter that shadowed the filter, so the loop variable is now `label`.

**Frontend:**
- `notificationsApi.summary(project, signal)` sends `?project=`, and `keys.summary(project)` keys the query by it.
- `TodaySummary` takes `project` (required), so a switch in the toolbar reads it again.
- My Work renders the card only when the toolbar has a project.

## Checks

| Gate | Result |
|---|---|
| New backend tests (`apps/notifications/tests/test_cr95_summary_project.py`) | 11 passed |
| `apps/notifications/tests/` (CR-85 and CR-91 included) | 217 passed |
| Production tests about notifications, summary, attention, dailies, leads (`-k`) | 107 passed |
| `ruff check .`, `manage.py check` | clean, no issues |
| basedpyright on the four changed modules | 0 errors; 538 warnings against develop's 529. The 9 new ones are kinds these files already have: an unannotated serializer field, `query_params`, `validated_data` |
| Frontend `pnpm typecheck`, `biome check src` (errors), `pnpm test`, `pnpm build` | 0, 0 errors, 229 files / 2,654 tests passed, 0 |
| `unreachable.mjs` | the same three files as develop (generated OpenAPI bridges, permission catalog) |

**Deliberate breaks** (each made, the tests run, the code put back):

*Backend:*
- **Caught (8):**
  - `_on` ignoring the project;
  - the inbox not narrowed;
  - `due` not narrowed;
  - `to_review` not narrowed;
  - `review_waiting` not narrowed;
  - the team not narrowed;
  - the route dropping `project`;
  - `project` made required.
- **Not caught, so the code was removed:**
  - **An explicit "empty `project` means none" branch.** DRF already reads an empty query value of a field that isn't required as left out.
  - **`allow_null`**, for the same reason.

*Frontend (4 of 4 caught):*
- the client dropping `project`;
- the query key ignoring it;
- the card shown without a project;
- the card asking a fixed project.

**Capture:** `docs/sync/tools/test_capture_summary_project.py` writes `docs/sync/samples/notifications/_summary_project_flow.json` from the pytest test database, with these steps:

| Step | Answer |
|---|---|
| An artist on Alpha and Bravo, a task due today on each, a version sent back on Alpha | (setup) |
| `?project=<Alpha>` | `due` ALP_SH010_ANIM; `came_back` ALP_SH010_V001 |
| `?project=<Bravo>` | `due` BRV_SH010_ANIM; `came_back` empty |
| No project | both tasks; the Alpha version |
| `?project=<Hidden>` (not a member) | 200, empty |
| `?project=ALP` | 400, `project: ["Must be a valid UUID."]` |

The Today card's tests read that capture.

## Not done
- No browser smoke run. The change is one query parameter on a card that `todaySummary.test.tsx` and `myWork.test.tsx` cover from the captured answers.
- The development database holds no person with open work on both projects, so nothing differs there today (CR-95's evidence).
