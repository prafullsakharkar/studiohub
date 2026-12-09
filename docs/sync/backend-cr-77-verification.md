# CR-77 verification: submit an image sequence or a render on studio storage

Branch `feature/submit-sequences` (from `develop` e3a786b2). Approved by the owner on 2026-12-09, Q-77-1 = A, Q-77-2 = A. Entry: `docs/sync/backend-change-requests.md` CR-77. Decision D-53 (`docs/production/DECISIONS.md`), contracts C-106 and C-107 (`docs/production/CONTRACTS.md`).

## Deploying

No migration, setting, dependency or permission code, and `init_platform` is not needed. Rebuild the django images (web, workers, beat, `celery-media`) and the nginx image (the frontend), together. Against an older backend, a sequence or a path sent by the new dialog is refused with 400 on `file`.

## What changed

**Backend**
- `TaskSubmitSerializer` takes exactly one source: `file`; `name`, `extension`, `first_frame`, `last_frame` (a sequence); or `path`, with the range for a frame pattern. None or more than one gives a 400 on `detail`. A file with a range gives a 400 on `first_frame`, and a sequence missing a field gives a 400 on each missing field.
- `SubmissionService.submit` takes `upload`, `sequence` or `storage`. In the same transaction as the version, the task's move and the reviewer fill, it calls the version page's `ReviewMediaService.upload`, `open_sequence` or `open_from_path`. Any refusal rolls everything back.
- `POST tasks/{id}/submit/` passes the chosen source through. For a sequence, the answer's `review_media_job` is the opened row, and the frames follow on `review-media/{id}/frames/` and `complete/`, which the assignee may already use as the version's artist.

**Frontend**
- `tasksApi.submit(id, source, notes)` with `SubmitSource` (`{file}`, `{sequence}` or `{storage}`).
- The **Submit for review** dialog has three tabs:
  - **File**, as before;
  - **Image sequence**: choose a folder or the frames, checked by `planSequence`, with progress "Sending frames 1–50 of 240…" and then complete;
  - **On studio storage**: a path relative to the review folder, with First and Last frame for a pattern, checked by `storageBody`.
- **When the frames stop:** the error names the version that was made ("v001 was made, but not every frame arrived: … Submit again to send them."). A version whose frames stopped counts as unfinished (`isUnfinished`). The next submit cancels the half-sent row (`DELETE review-media/{id}/`) and puts the chosen source, from any tab, on the same version. My Work says "not every frame arrived, submit it again".

## Deviation from the CR

The dialog shows **On studio storage** to everyone who may submit, whether or not the project has a review folder. Project responses leave the folder fields out for whoever may not change the project (Q-RP-86), so the browser cannot tell. On a project without a folder, the server's 400 says "This project has no review folder on studio storage." Showing the tab only where a folder exists would need a project flag such as `has_review_folder`, which is a separate change.

## Tests

**Backend**
- `apps/production/tests/test_cr77_submit_sources.py` (27 tests):
  - **sequence:** the version, the task's move, the default reviewer filled and the uploading row in the answer; the artist sends the frames and completes it; a bad extension, name, range, colour space or frame count, and missing fields, leave nothing; not the assignee and an approved task are refused;
  - **storage:** a movie and a frame pattern, the reviewer filled, no directory named; a path outside the folder, a pattern without its range, a range on a movie and a project without a folder leave nothing; switched off gives 409;
  - **one source:** none, notes only, or any two sources give 400 with nothing made; a file with a range is refused; a file alone behaves as before.
- CR-72 and CR-75 submit tests are unchanged and pass (88 with CR-77's).
- `apps/production` and `apps/notifications`: **2,765 passed**.
- Mutation-checked: 10 changes, all caught.
- ruff check is clean. The changed files that were formatted at HEAD still are. basedpyright reports one error in `review_media.py` at line 139 (`get_frames_until`), which is older than this change, and none in the new code. The OpenAPI schema still builds.

**Captured samples**
- `docs/sync/samples/production/_submit_sources_flow.json`, made by `docs/sync/tools/test_capture_submit_sources.py` on the pytest test database.
- It covers: no source and two sources (400); a sequence with a bad extension and with missing fields (400); a sequence submit (202, row uploading); the newest version while frames arrive; a part of frames; a frame sent twice (400); cancelling the row (204); opening the sequence again on the version (201); the frames and complete; the task after it; a path outside the folder and a pattern without its range (400); a storage submit (202); the task after it.

**Frontend**
- `api/production/__tests__/submitSourcesContracts.test.ts` (7) pins the capture.
- `modules/production/work/__tests__/myWork.test.tsx` (6 new):
  - a sequence sends its fields, then its frames on the row, then complete;
  - a folder with a gap is refused before anything is sent;
  - frames that stop name the version, and the next submit cancels the row and starts again on the same version;
  - a render on studio storage is sent by its path and range, with a local range check and the server's refusal shown;
  - an unfinished version is finished from studio storage;
  - My Work's text for frames that stopped.

  `isUnfinished` also counts an uploading row, and still does not count a queued one.
- Mutation-checked: 10 changes, all caught. The first run left two uncaught (My Work's text, and finishing from storage); the last two tests above were added for them.
- Gates: `pnpm typecheck`, biome at error level (0 errors) and `pnpm build` are clean. `pnpm test` passes 215 files, 2,408 tests. `unreachable.mjs` reports nothing new.
- **Live run:** `src/test/live/submitSources.live.test.tsx` with `SYNC_LIVE_MEDIA=1 docs/sync/tools/run_role_smoke.sh --vitest`, on a throwaway seeded backend whose thread makes the copies with the host's ffmpeg. Both tests passed:
  - the artist submitted a render from the review folder in the dialog's On studio storage tab; the task went to Pending Review and the sequence copy was made;
  - a sequence submit opened the row, the eight EXR frames followed, and the copy was made on the same version.

  The dialog's frame picker is not driven live: jsdom's File loses its bytes in Node's request, as the RP-12 live test notes. The jsdom tests cover it.

## Known limits

- One source per submit; a version has one review copy.
- The dialog has no colour space choice. EXR frames take the project's colour space, as on the version page by default; another is chosen on the version's page.
- A sequence's frames are sent from the open page: closing it stops them. The version waits with its row, and the next submit (or 24 hours) clears it.
- On studio storage is shown on projects without a review folder too (see the deviation above).
