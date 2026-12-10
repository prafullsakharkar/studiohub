# My Work: search and views: verification

Branch `feature/my-work-views` (from `feature/artist-task-limits` 8c1792c0, so it carries CR-81). Asked for by the owner on 2026-12-10: "my work page should have search and views option like tasks page". Frontend only; no backend change.

## What changed

- **Search** (`Search my tasks`): sent as `search` with each of My Work's four requests (Retake, In Progress, Not Started, Pending Review; `assignee_id` = the caller). The server matches a task's code, title or description (`TaskViewSet` search fields; captured narrowing in `_work_flow.json` `fp_tasks_by_search_comp`). Typing waits 300 ms and is trimmed. The previous answer stays on screen while a new one loads. A search that finds nothing says "No tasks match", and the box stays so it can be cleared.
- **Views**, the same switch as the Tasks page:
  - **Card**: the first view. Since `feature/my-work-cards` (owner: "In Card view cards should look like same as task with sections"), each card is the Tasks page's card: the task as its title, then Project, For, Priority, Due, Hours, Status (the menu) and Time (Version for a waiting task). The cards sit in the same grid as on the Tasks page, under each section. Notes and Submit for review go under a line at the bottom. The card is one component now, `modules/directory/RecordCard`, which `DirectoryListPage` also draws.
  - **Sorting**, as on the Tasks page (owner: "Also add the sorting like task"). Card and Board views have Sort by (Default order, Task, Priority, Due) and a direction button. The Table's Task, Priority and Due headers sort: ascending, then descending, then the default. The table gained a Priority column for this. Every section asks the server with `ordering`. The default is still the due date. Status is not offered, because each section holds one status.
  - **Table**: the same sections (Fix first, Working on, Up next, Waiting for review), one row per task with project, link, due date, status menu, timer and Submit for review. A waiting task shows its version instead of the timer.
  - **Board**: the same sections as lanes (owner, 2026-12-10: "in kanban view make the same headers like table view … reject and approve is not for artist"), drawn by `TaskBoardLanes`, which now takes `lanes` and a card `footer`.
    - A card dropped on Working on, Up next or Waiting for review takes In Progress, Not Started or Pending Review, as far as CR-81 and the status flow allow.
    - Nothing is dropped on Fix first, not even by a lead who holds `version.update`. There is no Approved lane.
    - Each card has Submit for review, as in the other views.
    - When a section holds more than the 50 tasks it fetches, the board says how many it shows.
  - The choice is kept per browser (`studiohub.listView:/my-work`).
- **Shared pieces:**
  - The switch is now one component, `modules/directory/ListViewToggle`, used by `DirectoryListPage` and My Work. It is listed in `docs/frontend/CANONICAL_COMPONENTS.md`.
  - `useListViewMode(screen, fallback)` lets a screen start on another view. A saved choice still wins.

## Tests

- New in `myWork.test.tsx`:
  - the search reaches all four requests, trimmed, and an empty result says so;
  - Card is the first view, and Table keeps the sections, status menu and Submit;
  - the board's lanes are the four sections, with no Approved or Retake lane, Submit on the cards, and the choice remembered;
  - a drop takes the lane's status, and nothing drops on Fix first, for an artist or for a lead;
  - the board says when it shows only some tasks.
- New in `listViewMode.test.tsx`: a screen's own first view, a saved choice winning, and a stray saved value.
- Mutation-checked: 11 changes. One survived at first (a saved "table" was ignored on a screen that starts on cards), and the hook test was added for it.
- Cards and sorting: new tests for the card's fields and grid, Sort by and its direction, the headers' three clicks and `aria-sort`, and every section's `ordering`. Mutation-checked: 9 changes, all caught.
- Board lanes, mutation-checked: 7 changes. One survived at first (Fix first accepting a drop, which only a lead could use), and the lead test was added for it.
- Checks: typecheck, Biome (0 errors), 2,461 tests in 217 files, build. The unreachable check lists only the known `openapiBridge`, `openapiTypeChecks` and `permissionCatalog`.
- Browser, real backend: `e2e/live/my-work.smoke.spec.ts` now also searches (by title, and with no match), opens the table and the board, checks that the board has no Approved lane, moves a card by its arrow from Up next to Working on, sorts the table by Task through the server, and takes screenshots (`my-work-cards.png` too) (`my-work-table.png`, `my-work-board.png`). Both My Work tests pass.

## Known limits

- The table's columns are sized per section, so they do not line up from one section to the next.
- The board shows at most 50 tasks per status, as the sections do. The rest are in Tasks.
