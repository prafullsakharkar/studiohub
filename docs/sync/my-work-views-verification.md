# My Work: search and views: verification

Branch `feature/my-work-views` (from `feature/artist-task-limits` 8c1792c0, so it carries CR-81). Asked for by the owner on 2026-12-10: "my work page should have search and views option like tasks page". Frontend only; no backend change.

## What changed

- **Search** (`Search my tasks`): sent as `search` with each of My Work's four requests (Retake, In Progress, Not Started, Pending Review; `assignee_id` = the caller). The server matches a task's code, title or description (`TaskViewSet` search fields; captured narrowing in `_work_flow.json` `fp_tasks_by_search_comp`). Typing waits 300 ms and is trimmed. The previous answer stays on screen while a new one loads. A search that finds nothing says "No tasks match", and the box stays so it can be cleared.
- **Views**, the same switch as the Tasks page:
  - **Card**: the page as it was, and the first view.
  - **Table**: the same sections (Fix first, Working on, Up next, Waiting for review), one row per task with project, link, due date, status menu, timer and Submit for review. A waiting task shows its version instead of the timer.
  - **Board**: the shown tasks in status lanes (`TaskBoardLanes`, the Tasks page's board, with CR-81's moves). When a section holds more than the 50 tasks it fetches, the board says how many it shows.
  - The choice is kept per browser (`studiohub.listView:/my-work`).
- **Shared pieces:**
  - The switch is now one component, `modules/directory/ListViewToggle`, used by `DirectoryListPage` and My Work. It is listed in `docs/frontend/CANONICAL_COMPONENTS.md`.
  - `useListViewMode(screen, fallback)` lets a screen start on another view. A saved choice still wins.

## Tests

- New in `myWork.test.tsx`:
  - the search reaches all four requests, trimmed, and an empty result says so;
  - Card is the first view, and Table keeps the sections, status menu and Submit;
  - the board shows lanes and is remembered;
  - the board says when it shows only some tasks.
- New in `listViewMode.test.tsx`: a screen's own first view, a saved choice winning, and a stray saved value.
- Mutation-checked: 11 changes. One survived at first (a saved "table" was ignored on a screen that starts on cards), and the hook test was added for it.
- Checks: typecheck, Biome (0 errors), 2,457 tests in 217 files, build. The unreachable check lists only the known `openapiBridge`, `openapiTypeChecks` and `permissionCatalog`.
- Browser, real backend: `e2e/live/my-work.smoke.spec.ts` now also searches (by title, and with no match), opens the table and the board, and takes screenshots (`my-work-table.png`, `my-work-board.png`). Both My Work tests pass.

## Known limits

- The table's columns are sized per section, so they do not line up from one section to the next.
- The board shows at most 50 tasks per status, as the sections do. The rest are in Tasks.
