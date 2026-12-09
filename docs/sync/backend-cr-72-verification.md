# CR-72 verification: Dailies, and submitting in one request

Branch `feature/dailies` (from `develop` 5edb8ab4). Approved by the owner on 2026-12-08, Q-72-1 to Q-72-3 = A. Entry: `docs/sync/backend-change-requests.md` CR-72. Decision D-48 (`docs/production/DECISIONS.md`), contracts C-94 to C-96 (`docs/production/CONTRACTS.md`).

## Deploying

No migration, setting, dependency or permission code. Rebuild the django and nginx images together: Submit for review calls the new route, and the production nginx allows large uploads on it. Submitting needs `REVIEW_MEDIA_ENABLED=true`, as before.

## What changed

| File | Change |
|---|---|
| `apps/production/services/version_decision.py` (new) | Approve, retake, keep going: the version, its task, the parts and the note in one transaction |
| `apps/production/services/submission.py` (new) | The version, its file and the task's move in one transaction |
| `apps/production/api/viewsets/{version,task}.py`, `serializers/{actions,review_media}.py` | `versions/{id}/decision/`, `tasks/{id}/submit/` |
| `services/{status,project_note}.py`, `apps/notifications/events/handlers.py` | `notify=False` marks an event `quiet`; nobody is told of it |
| `infrastructure/docker/nginx/default.conf` | The large-upload location covers `tasks/{id}/submit/` |
| `frontend/src/modules/production/review/DailiesPage.tsx` (new) | `/dailies`, in the sidebar above Reviews, and "Play in Dailies" on a playlist |
| `VersionDecision.tsx`, `decisionKeys.ts` (new) | The three buttons, also on the version page; A, R and K in Dailies |
| `ArtistSelect.tsx` (new) | New version names its artist: the caller, when they are a member |
| `work/SubmitReview.tsx`, `work/feedback.ts` | One request; a note that comes from several places is shown once |

## Tests

- Backend `test_cr72_dailies.py` (44, with the seeded roles and real concurrent requests). All of `apps/production`, `apps/notifications` and `apps/publishing` passed (3,324) before one more test was added. Not the full suite.
- Frontend: `dailies.test.tsx` (11) and `myWork.test.tsx` (22) against captured responses. Gates: typecheck, Biome (0 errors), 2,375 tests in 211 files, build.
- Mutation-checked: 20 backend and 12 frontend changes. All caught but one, which changes nothing a caller sees: without the early file check the transaction refuses the same file.
- Browser, real backend and ffmpeg: `e2e/live/dailies.smoke.spec.ts` (submit, retake with a note by keyboard, submit again, approve) and `my-work.smoke.spec.ts`. With a still image, using the installed Chrome. The role smoke spec lists `/dailies` but was not run.

## Samples

`docs/sync/samples/production/_dailies_flow.json` (`docs/sync/tools/test_capture_dailies.py`, pytest test database).

## Known limits

- Dailies lists versions whose task names the caller as reviewer. A task without a reviewer is in nobody's list; use a playlist.
- A plain status change, from the menu or by `PATCH`, still moves only the version. A lead who approves a version that way takes it out of the supervisor's list (Q-72-2).
- Old notes stay open until someone closes them.
- Seen while testing, and older than this change: My Work still lists a deleted project's tasks. Fixed by CR-73 (`docs/sync/backend-cr-73-verification.md`).
