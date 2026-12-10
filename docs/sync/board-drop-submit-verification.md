# My Work's board: Waiting for review means submitting: verification

Branch `feature/board-drop-submit` (from `develop` 71b94ad1). A follow-up from the My Work board lanes (`my-work-views-verification.md`), asked for with "next" on 2026-12-10. Frontend only.

## Why

On My Work's board a card could be dropped on Waiting for review (or moved there by its arrow or status menu), which only changed the task's status: the supervisor then found a task waiting with no version to look at. Submit for review (`POST tasks/{id}/submit/`, CR-72/CR-77) makes the version and moves the task together.

## What changed

- `work/TaskBoard.tsx`: `TaskBoardLanes` takes `takeOver(task, to)`, asked before every move it would make (drop, arrow, the card's status menu); when it answers true the board changes nothing. The Tasks page's board passes none and works as before.
- `work/MyWorkPage.tsx`: its board answers true for Pending Review and opens Submit for review for that task (`SubmitReviewDialog`, now exported from `SubmitReview.tsx`). Sending it makes the version and moves the task; cancelling leaves the task where it was. Every other lane moves the task as before.

## Tests

- `myWork.test.tsx`: a drop on Waiting for review is allowed, opens the dialog for that task and sends nothing, and cancelling sends nothing either; the arrow and the status menu to Pending Review open it too. The existing board tests (a drop on Up next changes the status; nothing is dropped on Fix first) still pass.
- Mutation-checked: 5 changes (drop and arrow ignoring `takeOver`, the status menu ignoring it, every move opening the dialog, no dialog, cancel not closing it), every one caught.
- Gates from `frontend/`: `pnpm typecheck`, `biome check src` (0 errors), `pnpm test` (219 files, 2496 tests), `pnpm build`, `unreachable.mjs` (nothing new).
- Not run: the browser smoke (the My Work smoke moves a card by its arrow to Up next, not to Waiting).
