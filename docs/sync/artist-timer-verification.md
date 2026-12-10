# Artist timer flow: verification

Branch `feature/artist-timer-flow` (from local `develop` 5c9864cb). Chosen by the owner on 2026-12-10 as the first step towards an effortless artist workflow: no status set by hand, no separate timesheet chore. **No backend change.** The seeded artist's rights were enough (`docs/sync/samples/production/_artist_timer_flow.json`, captured by `docs/sync/tools/test_capture_artist_timer.py`).

## What it does

- **Starting the timer starts the task** (`work/TaskTimeCell.tsx`, on My Work, the task lists, the board and the task page). Starting the stopwatch on a task that is assigned to you and still Not Started also moves it to In Progress (`task.update`). On My Work the task moves from Up next to Working on. Retake, Pending Review and other people's tasks keep their status. If the move is refused, the timer keeps running and a message says the task is still Not Started, with the server's reason.
- **The timed row shows the running time** (`Timer running 00:12:40`, or `Timer paused …`) instead of a bare badge. The row and the banner share one clock-based hook (`useTimerSeconds`).
- **Submit for review logs the time** (`work/SubmitReview.tsx`, needs `timelog.create`). The dialog has a Time section:
  - When the stopwatch runs on the task, "Log the timer's time and stop it" is ticked and the hours follow the stopwatch.
  - Otherwise "Also log time on this task" takes typed hours.
  - The log is for today, starts Submitted, and carries the submit note, or "`<version>` submitted for review" when there is none. It uses the stopwatch's billable flag.
  - The time is logged only after the whole submit worked, and the stopwatch stops only once the log is saved. A refused log leaves the version submitted and the stopwatch running, and says so. A refused submit logs nothing. Empty or zero hours are refused before anything is sent.
- **One rule for the stopwatch's hours** (`timerHours`: two decimals, at least 0.25 h). The banner, `stopTimer` and the dialog all use it. Before, the store's floor was 0.1 h and the banner's was 0.25 h.
- **The stopwatch belongs to whoever started it** (fix). The store is kept in localStorage, and a session's end does not clear it, so an expired session does not lose the time. That meant the next person to sign in on a shared machine found the last person's running stopwatch, in the banner and on the task's row, and could log those hours as their own. The store now records `ownerId`. The banner, the row and the dialog show and log only the signed-in person's stopwatch (`isOwnTimer`, `ownTimerTaskId`). Starting a stopwatch replaces another person's without asking about it, so their task is not named. A stopwatch started before this change has no owner and stays visible until it is stopped.

## Backend facts, captured

- An artist may move their own task from Not Started to In Progress (200). Both are working states (`production/constants/workflow.py`).
- An artist may also move **another member's** task (200, `other_task_to_in_progress`): `task.update` is not limited to one's own tasks. The frontend therefore moves only the caller's own task. Whether the backend should refuse it is a separate question for the owner (no change request written).
- `PATCH tasks/{id}/` answers with the write shape, which has no `id`. The lists are read again after the move.
- `POST timelogs/` is 201 with the hours as a string. Zero hours are 400 ("Hours must be greater than zero.").

## Tests

- `modules/tasks/__tests__/activeTimer.test.tsx` and `modules/production/work/__tests__/myWork.test.tsx`, on the captured responses. Together, 59 tests.
- Mutation-checked: 26 changes across A1, A2 and the owner fix. One survived: without `timelog.create`, a hidden ticked box would still have logged. A test now submits without the permission and expects no log.
- Gates from `frontend/`: typecheck, Biome (0 errors, no new warnings in the changed files), 2,439 tests in 216 files, build. The unreachable check lists only tests, helpers and the existing `openapiBridge`, `openapiTypeChecks` and `permissionCatalog`.
- Browser, real backend (`SYNC_LIVE_MEDIA=1 docs/sync/tools/run_role_smoke.sh --grep "My Work"`): `e2e/live/my-work.smoke.spec.ts` gained "the timer starts the task, and the submit logs its time". The artist starts the timer on an Up next task, and the task moves to Working on and is In Progress on the server. The artist then submits with 1.5 h, the banner goes, and the server holds one Submitted 1.5 h log with the note. Both My Work smoke tests pass. The run showed the row's badge losing the space before the time (the badge is a flex box); fixed, then checked again in the browser.

## Known limits

- The row and the banner tick on their own one-second clocks, so they can differ by a second.
- Switching the stopwatch to another task still asks before discarding the running time. It does not offer to log it first.
- Only a Not Started task is started by the timer. A Retake task stays in Fix first until it is submitted again.
