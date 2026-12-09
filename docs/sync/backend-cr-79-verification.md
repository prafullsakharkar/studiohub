# CR-79 verification: approving a task closes its open notes

Branch `feature/close-notes-on-approval` (from `develop` cd7e9171). Approved by the owner on 2026-12-09, Q-79-1 = A, Q-79-2 = A, Q-79-3 = A. Entry: `docs/sync/backend-change-requests.md` CR-79. Decision D-55 (`docs/production/DECISIONS.md`), contract C-111 (`docs/production/CONTRACTS.md`).

## Deploying

No migration, setting, dependency or permission code, and `init_platform` is not needed. Rebuild the django images (web, workers, beat, `celery-media`) and the nginx image (the frontend). Notes already open on approved tasks stay open: the rule acts on the next approval only.

## What changed

**Backend**
- `StatusService.transition_status`: after a task's move, `StatusFollowService.approves` (to Approved, from a status other than Approved or Archived) calls `StatusFollowService.task_approved`, beside CR-76's `task_reopened`. Every route that approves a task goes through it: the Dailies decision, the version menu, `PATCH`, bulk update and bulk status.
- `ProjectNoteService.close_for_approved_task`: one `UPDATE` of the task's live threads (`parent` null, not deleted) that are Open or Addressed to Closed, with `updated_at` and `updated_by` (the approver). `addressed_by` and `addressed_at` stay. No `NoteStatusChanged`, so no `note_status` notice.

**Frontend**
- The decision panel (Dailies and the version page) says "Approving closes the task's open notes." next to Approve, for whoever may approve a version that has a task.
- After a decision, the panel also reloads the project's notes (`noteKeys.project`), so the Notes board does not show the closed threads as open. My Work and Dailies read their notes under the task and version keys, which it already reloaded.

## Tests

- `apps/production/tests/test_cr79_close_notes.py` (13 tests):
  - **every route closes:** the Dailies decision, the version menu, `PATCH`, bulk status and bulk update;
  - **what is closed:** every category; `addressed_by` kept and `updated_by` the approver; left alone: a reply, a deleted thread, a closed one, a part's note and a thread that only links the version; no note notice (the assignee gets only the task's status notice);
  - **nothing closes:** for a refused approval (separation of duties, a lead without `task.approve`), a working move, a task already Approved, or a restore from Archived to Approved;
  - **reopening:** the closed notes stay closed, and a note written after the reopen is closed by the next approval.
- `apps/production`, `apps/notifications` and `apps/core/tests/test_bootstrap.py`: **2,835 passed**.
- Ruff check and format clean on the changed and new files (`project_note.py` was not formatted at HEAD and is not reformatted). basedpyright: no new error; the one it reports, an import cycle between `status.py` and `status_follow.py`, is the same on `develop` (from CR-76).
- **Mutation checks**, backend, 8 of 8 caught: no hook; a restore closes; replies closed; deleted threads closed; Addressed left open; no `updated_by`; the whole project's notes closed; Addressed instead of Closed.
- **Frontend:** typecheck, Biome (0 errors), build; **2,418 tests** in 216 files, one new in `review/__tests__/dailies.test.tsx` (the sentence for an approver only, not for a lead, the version's artist, or a version without a task; the notes are reloaded after a decision). Mutation checks, 3 of 3 caught: no sentence, the sentence for everyone, no notes reload.
- **Sample:** `docs/sync/samples/production/_close_notes_flow.json` (`docs/sync/tools/test_capture_close_notes.py`): a retake with a note, a lead's thread on the task marked Addressed by the artist, a lead's thread on the version only, a second round approved, then the task's two threads Closed, the version's still Open, none open for the task, and both still Closed after a reopen. `_dailies_flow.json` was captured again: only the CR-78 fields (`split_from_id`, `split_from_code`, `parts_count`) and new ids differ.
- **Live** (`src/test/live/closeNotes.live.test.tsx`, a throwaway backend on the pytest test database): the artist makes a version, the manager puts it in review, writes a note on the task, one marked Addressed and one on the version only, then approves from the decision panel. The task is Approved, its two notes Closed, the version's note Open, and a reopen leaves them Closed. **1 passed.**

## Found while testing, older than this change

- The decision panel offers Approve to whoever is not the version's artist, but the server refuses "You cannot approve a version you produced." to the person who created it too. A supervisor who creates a version for an artist sees the button and gets the refusal. Not fixed here.

## Known limits

- Notes left open on tasks approved before this change stay open; close them on the Notes board.
- A thread about one of the task's versions that does not name the task is not closed (Q-79-2): it may be about other work.
- Closing is quiet, so a note's author who is not the assignee is not told; the board shows the thread as Closed.
