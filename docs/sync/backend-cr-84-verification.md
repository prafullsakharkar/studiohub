# CR-84: Submit for review finds the newest render on studio storage: verification

Branch `feature/newest-render` (from `develop` ab3e35e0; proposed in d509fef6). Step B5 of the artist workflow, approved by the owner on 2026-12-10 with the recommended answers (Q-84-1 = A: a pattern of codes under the review folder; Q-84-2 = A: the latest modification time; Q-84-3 = A: the newest filled in, up to 9 more to pick). D-60, C-116.

## Deploying

One migration, `production.0024` (one blank column, `Project.render_folder`). No setting, dependency or permission code; `init_platform` is not needed. Rebuild the django images and the nginx image together. Nothing is listed until a producer sets the render folder on a project that has a review folder whose root is in `PUBLISHING_STORAGE_MOUNTS`, with `REVIEW_MEDIA_ENABLED` on.

## What changed

**Backend** (`apps/production`):
- `models/project.py`: `render_folder` CharField(512), blank = off; `migrations/0024_cr84_project_render_folder.py`.
- `validators/work_folder.py`: `clean_render_folder`, the work folder's pattern checks (`publishing.work_paths` `pattern_errors`: code tokens only, a safe relative folder), trimmed of spaces and slashes; called from `ProjectWorkFolderMixin.validate`.
- `api/serializers/project/`: `render_folder` in the read and update fields and in `REVIEW_FOLDER_FIELDS`, so it is left out for callers without `project.update` (Q-RP-86).
- `services/render_listing.py` (new): `list_renders(task)` fills the pattern with the task's codes, resolves the folder under the root's mount (`resolve_mount`), and walks it breadth first, sorted by name, at most `MAX_DEPTH` = 3 levels and `MAX_ENTRIES` = 2,000 entries (`truncated`). It keeps movies and stills by extension (`detect.CONTAINERS`) and numbered frames of the sequence formats, grouped per folder, stem, padding and extension (`%0Nd`, first and last frame, count, missing). It never enters a linked folder, keeps a linked file only when it resolves to a regular file inside the mount, opens no file, and answers the newest `MAX_RENDERS` = 10 by modification time (a sequence's is its newest frame's). The answer is `available: false` when review media is off, there is no review or render folder, the root is not read, or a code is missing.
- `api/serializers/task/renders.py` (new): the response schema.
- `api/viewsets/task.py`: `GET tasks/{id}/renders/`, with `task.update` + `version.create`; a caller who is not the assignee gets 403 `not_your_task`.
- `apps/core/tests/test_bootstrap.py`: production's migration limit raised to 24.

**Frontend:**
- `api/production/work.ts`: `TaskRender`, `TaskRenders`, `tasksApi.renders`. `api/production/structure.ts`: `Project`/`ProjectInput` `render_folder`. Row keys: `TASKRENDERS_KEYS`, `TASKRENDER_KEYS`, `PROJECT_KEYS.render_folder`.
- `modules/production/work/TaskRenders.tsx` (new): `TaskRenderList`, the renders, newest first, each a button (`aria-pressed` on the chosen one) with its kind, range, missing frames (amber) and time (`formatDateTime`); it says when the folder is empty, cut short or could not be listed, and shows nothing when the project has no render folder.
- `SubmitReview.tsx`: the On studio storage tab asks the route when it opens (not before) and fills in the newest render's path and range once, unless a path was typed first. Picking another render fills it in, and typing a path still works.
- `structure/configs.tsx`: the project form's **Review folder: renders of a task** field (edit only, `project.update`).

## Evidence

- Before: `docs/sync/tools/test_capture_newest_render.py` → `docs/sync/samples/production/_newest_render_cr84.json` (kept): `GET tasks/{id}/renders/` 404, the review folder left out for the artist.
- After: the same tool, now asserting the listing, → `_newest_render_flow.json`:
  - the artist's listing without a render folder: `available: false`;
  - a version token refused (400);
  - the producer sets `{sequence}/{shot}/{department}`; the artist does not see it on the project;
  - the artist's listing: the v002 EXR sequence (1001 to 1048, 48 frames), then the v001 movie;
  - another artist: 403 `not_your_task`;
  - no server path, and no review folder in what artists receive.
  - The frames' times are pinned, so a recapture keeps them.
- Recaptured because projects gained a key (checked: `render_folder` is the only key added, none removed): `_review_colour_flow`, `_review_download_flow`, `_review_folder_flow`, `_review_sequence_flow`, `_review_slates_flow`, `_rollup_flow`, `_shot_grades_flow`, `_work_folder_flow`.

## Tests

- `apps/production/tests/test_cr84_newest_render.py`, 22 tests:
  - the listing: newest first across movies, stills and sequences; missing frames, padding and separators; a sequence as new as its newest frame wherever it lies; numbered movies stay movies; unreadable files left out; at most 10; 3 levels; the entry limit; a missing folder; links out of the root;
  - unavailable: review media off; no render folder, no review folder, root not read; a code missing;
  - who: only the assignee; without submit's rights;
  - setting it: trimmed, hidden from artists and vendor members; a version token, an unknown token and `..` refused; blank switches it off.
  - Mutation-checked: 18 changes, every one caught (the three survivors of the first pass, the 10 cap, the sequence's time and numbered movies, got tests).
- `apps/production`, `apps/publishing` and the bootstrap test: 3411 passed; `apps/core/tests/test_contract.py`, the bootstrap, CR-82 and CR-84 tests: 77 passed. `ruff check .`, `manage.py check` and `makemigrations --check` are clean. basedpyright: no new error (the two in `project/create.py` and `project/update.py` were there before).
- Frontend: 6 tests in `myWork.test.tsx` (Submit for review → the newest render on studio storage):
  - the captured keys and gating;
  - filled in with the newest and asked only on the tab; picking the movie sends only its path;
  - a typed path kept; filled in once;
  - nothing without a render folder, and a refusal said;
  - empty, missing frames and a cut-short folder.
  - Mutation-checked: 12 changes, every one caught.
  - `reviewFolderContracts` and `workFolder` now expect `render_folder` hidden from artists.
- Frontend gates: `pnpm typecheck`, `pnpm test` (2502 passed), `pnpm build`, `biome check src` (0 errors), and the unreachable check (only test helpers).
