# CR-88 to CR-91: the lead and supervisor roadmap's backend steps: verification

Branch `feature/lead-roadmap`, stacked on `feature/signoff-workload` (S3, L4), which is stacked on `feature/lead-check` (CR-86, CR-87). Steps L3, S1, S2 and R2 of the lead and supervisor workflow. Approved by the owner on 2026-12-11 with the recommended answers (Q-88/89/90/91-1, -2, -3 = A). Decisions D-64 to D-67, contracts C-120 to C-123.

## What changed

**CR-88, approving time in one action (L3, D-64, C-120).**
- `POST timelogs/bulk-approve/ {"ids"}` (1 to 500 distinct ids; `timelog.approve`). Each log goes through `TimelogService.approve` in a savepoint, so a single approval's rules hold. Logs out of the caller's reach (`bulk_scope`) are `not_found`.
- The answer: `{"approved", "skipped": [{"id", "reason": "own_time" | "not_submitted" | "not_found"}]}`.
- `TimeApproved`, one per person and project of the action, gives the person one `time_approved` row (count, hours, the newest log's task). It can be muted.
- Frontend: the Time logs page's bulk **Approve** (with `timelog.approve`), which says what was skipped and why; a **Logged from** filter (This week, Since last week); the inbox sentence "Lead approved 3 of your time logs (24 h)", which opens Time logs.

**CR-89, needs attention (S1, D-65, C-121).**
- `GET projects/{id}/attention/?waiting_days=&retakes=` (1 to 30, default 3). It needs `project.view`, `task.view` and `version.view`, so artists may read it too, in their reach (the CR: "anyone who may read the project's tasks").
- The answer:
  - versions waiting for review longer than the limit, read from the status history;
  - tasks sent to Retake at least that often (a restore from Archived is not counted);
  - overdue tasks in a working status;
  - each list at most 50 rows with a total;
  - the next milestone.
- Frontend: **Needs attention** (`/attention`, sidebar after Shot sign-off), with the project picker and the two limits.

**CR-90, one summary per Dailies session (S2, D-66, C-122).**
- A decision with `playlist_id` (a playlist in reach that lists the version) holds its notices in `production.SessionDecision` (migration `production.0026`). A second decision on the same version replaces the first.
- `POST playlists/{id}/send-notes/` (by whoever decided in the session, or a holder of `playlist.update`) tells each person once, with an unmutable `dailies_notes` row listing their decisions. Beat `production.send_session_notes` (every 15 minutes) sends sessions idle for an hour. The playlist's detail carries `notes_waiting`.
- Frontend:
  - Dailies played from a playlist sends `playlist_id` and shows **Send notes to artists (N)**;
  - the inbox row lists the decisions;
  - desktop notices announce it.

**CR-91, the summary for leads and reviewers (R2, D-67, C-123).**
- `GET notifications/summary/` adds:
  - `team_overdue`: the late tasks of the people the caller leads, as My Team, with `task.create`;
  - `review_waiting`: the age of the review queue.
- The e-mail adds "Late in your team" with codes only, and the queue's age.
- Frontend: the Today card shows the count chip, the queue line and the team list with names.

Migrations: `production.0026`, `notifications.0007` (the two kinds). New beat entry: `production-send-session-notes`. No setting or permission code.

## Evidence

**Before** (`docs/sync/tools/test_capture_lead_roadmap.py` → `samples/production/_lead_roadmap_cr88_91.json`, committed with the CRs):
- `POST timelogs/bulk-approve/` answered 405;
- an artist was not told when their time was approved;
- a session of 3 decisions wrote 3 `version_status` rows;
- the summary had no team or queue age.

**After** (`docs/sync/tools/test_capture_lead_roadmap_flow.py` → `samples/production/_lead_roadmap_flow.json`, pytest test database, rolled back):
- **CR-88:** the lead approves 7 logs and 6 are approved; their own is skipped as `own_time`. A repeated id is 400, and an artist is 403. Ana gets one `time_approved` row, `{"count": 3, "hours": "24.00"}`.
- **CR-89:** after three retakes, a fourth take waits 5 days, and Ben's task is 3 days late. The answer lists them in the three lists with Turnover in 4 days. With `retakes=4` the retakes list is empty; `waiting_days=31` is 400. The artist gets 200, limited to their own reach.
- **CR-90:**
  - three decisions with `playlist_id` leave Ana's inbox empty while the playlist says `notes_waiting: 3`;
  - a playlist that doesn't list the version is 400;
  - Ana's send is 403; the supervisor's answers `{"decisions": 3, "people": 1}`; sending again answers `{0, 0}`;
  - Ana then has one `dailies_notes` row listing the three decisions (Retake with its note at frame 1012, Approved, Keep going with its note);
  - muting it is 400.
- **CR-91:** the lead's summary has Ben's late task with their name. The supervisor's has `review_waiting.over_days: 1`. Ana's has an empty team section.
- **Found by this capture:** the inbox API exposes `data` per kind from a whitelist (`NotificationSerializer.get_data`), and the two new kinds were missing from it, so their rows came out with `{}`. The backend tests had read the rows from the database. Fixed, with an API assertion added to the CR-88 and CR-90 tests.
- **Recaptured** because `mutable_kinds` or the summary's shape changed: `_review_notifications_flow.json`, `_version_check_flow.json`, `_copy_to_review_flow.json`, `_daily_summary_flow.json`. Besides ids and times, they now also carry fields added since they were captured (`download_url`, `daily_summary`, `split_from_*`), which is the server's current answer.

## Tests and gates

**Backend:**
- New tests: `test_cr88_bulk_time_approval.py` (12), `test_cr89_attention.py` (17), `test_cr90_session_notes.py` (18), `test_cr91_lead_summary.py` (13).
- Updated tests: `test_cr85_daily_summary.py` (the new sections), `test_rp11_review_notifications.py` (`time_approved` can be muted), `test_bootstrap.py` (production 26, notifications 7).
- Suites `apps/production apps/notifications apps/core apps/scheduling`: 4082 passed, 1 failed. The failure was the admin registry, which needs every model registered; `SessionDecisionAdmin` (read-only) was added, and the registry test passes.
- After formatting, the targeted set passes (335).
- `ruff check` is clean on every changed file. `ruff format` was applied to new files and to changed files that were formatted at HEAD; five changed files unformatted at HEAD were left as they were.
- `manage.py check` is clean, and `makemigrations --check` finds no changes.
- basedpyright: no new error in changed files (`test_bootstrap.py`'s 13 are at HEAD too).

**Mutation checks (backend):**
- 37 mutations, 36 caught.
- Two survivors were caught after new tests: a decision the person can no longer open leaking into the row's items, and a frame kept without a note.
- One survivor is equivalent: dropping `bulk_approve`'s early "not Submitted" check. `approve()` refuses the same logs with `StatusConflict`, which is also `not_submitted`; the check only saves a savepoint per row.

**Frontend:**
- New tests: `work/__tests__/leadRoadmap.test.tsx` (CR-88 sentence, action, offer and filter; CR-89 page, limits, empty and cut-short lists, milestone line; CR-91 Today card) and `review/__tests__/sessionNotes.test.tsx` (CR-90 `playlist_id`, Send notes, the artist not asked; the inbox row, desktop notice and time-approved sentence), all mocks from the sample.
- `notificationsContracts.test.ts`: the new rows count toward "every kind was captured", and `dailies_notes` cannot be muted.
- Gates: `pnpm typecheck` is clean; `biome check src --diagnostic-level=error` shows 0 errors; `pnpm test` has 226 files and 2572 tests passing; `pnpm build` is clean; `unreachable.mjs` lists only tests, `*RowKeys.ts`, helpers and the generated OpenAPI bridge.
- 13 frontend mutations, all caught.
- Role smoke spec: `/attention` is shown for every role. Run on develop on 2026-12-11 with the rest of the smoke: all 20 tests passed (the Dailies and My Work flows need `SYNC_LIVE_MEDIA=1`; the task split spec now expects CR-78's "Animation: Retake 0/3", where it still read "No type").

## Deploying

- `migrate` applies `production.0026` and `notifications.0007`.
- Restart Celery beat to load `production-send-session-notes`.
- No `init_platform` is needed: no permission code changed.

## When the branches met

Done on `feature/lead-followups` (from develop 67247055, frontend only), after all four branches were merged into develop:
- **My Team links to Needs attention** for the same project: `/attention?project=`. Needs attention now opens the project it is given, ahead of the header's active project.
- **R1's desktop notices also announce CR-86's `version_checked` row** ("To review: …"), as well as RP-19's ready copy: a lead passing checked work on tells the supervisor on the desktop.
- **Tests and gates:**
  - tests: from the captured samples (`_version_check_flow.json`'s supervisor inbox; My Team's and the roadmap's samples);
  - mutation checks: 3, all caught;
  - frontend gates: 2590 tests pass; typecheck, biome and the build are clean; `unreachable.mjs` lists only allowed files.
