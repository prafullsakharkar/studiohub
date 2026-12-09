# My Work and Submit for review: verification

Branch `feature/my-work` (from local `develop` 0981a950, which holds CR-71). Chosen by the owner on 2026-12-08. **No backend change**: the seeded artist's rights were enough (`docs/sync/samples/production/_submit_review_flow.json`, captured by `docs/sync/tools/test_capture_submit_review.py`).

## What it does

- **Where people start** (`src/routes/HomeRedirect.tsx`, the route `/`): My Work for whoever may update tasks and create versions but not update projects (the seeded artist and lead-artist), the dashboard for everyone else. Sign-in, the MFA setup page and the breadcrumb's Studio link all go to `/`.
- **My Work** (`/my-work`, `task.view`): the caller's open tasks in every project, by due date, as Fix first (Retake), Working on, Up next and Waiting for review. A task still in Pending Review whose newest version is in Retake is under Fix first.
- **Notes on a task** (`work/feedback.ts`): the reason of the last move to Retake, open review comments, annotations and decision notes about the newest version, and open project notes on the task or that version. Not the caller's own.
- **Submit for review** (`work/SubmitReview.tsx`, on My Work and the task page, for the assignee until the task is approved): a movie or image is required, a note is not. It creates the version (the caller as artist, Pending Review), uploads the file, then moves the task to Pending Review. After a failed upload the next submit finishes the same version.

## Tests

- `work/__tests__/myWork.test.tsx` (21), on the captured responses. Gates: typecheck, Biome (0 errors), 2,363 tests in 210 files, build.
- Mutation-checked: 13 changes; one survived (`version.create` in `homePath`), and a test was added for it.
- Browser, real backend with ffmpeg: `e2e/live/my-work.smoke.spec.ts` (an artist submits, the supervisor's queue shows it, the version is sent back, the artist reads why). Run with the installed Chrome. The role smoke has `/my-work` added and was not run.

## Known limits

CR-72 (`docs/sync/backend-cr-72-verification.md`) closed the first and the last of these.

- The version must exist before its movie can be sent. If the upload fails and the artist gives up, a version without a movie stays in the reviewer's queue until they submit again. Closing that gap needs a backend route that does both at once. With `REVIEW_MEDIA_ENABLED` off, every first submit ends this way.
- One file per submit. Image sequences and renders on studio storage are still added on the version's page.
- A task without a reviewer tells nobody; the dialog says so.
- The New version form still does not name the artist.
