# CR-82: a task names the folder its artist works in: verification

Branch `feature/task-context` (after A3 Phase 1, bd9921d3). Proposed with What you need (A3) on 2026-12-10, approved the same day with the recommended answers (Q-82-1 = A: a pattern per project; Q-82-2 = A: one pattern, `{department}` and `{task}` tell tasks apart; Q-82-3 = A: versions left as they are). D-58, C-114.

## What changed

**Backend:**
- `apps/production/models/project.py`: `work_root` (CharField 50) and `work_folder` (CharField 512), blank by default = off. Migration `production.0023_cr82_project_work_folder` (two blank columns, no data change).
- `apps/publishing/providers.py` (new), registered in `PublishingConfig.ready()`: the provider `publishing.work_paths`. `root_errors` (an active, undeleted storage root), `pattern_errors` (the pattern language's own checks, then code tokens only, then a safe relative folder once filled with sample values), `root_paths` and `fill`. Production never imports publishing.
- `apps/production/validators/work_folder.py` (new): `clean_work_folder` (upper-cases the root, trims spaces and outer `/`; one field without the other is refused; a root is checked only when written), `task_values` (the task's codes, as publishing's `version_values` fills a version's), `task_work_path` (the root's path per OS joined with the filled folder, `\` on Windows, `""` where the root names none).
- `api/serializers/project/`: `work_root`/`work_folder` on the read and update serializers (`ProjectWorkFolderMixin`), and among the fields an external member does not read.
- `api/serializers/task/detail.py`: `work_path` (`WorkPathSerializer` in the schema), only when the view's action is `retrieve` (the field is removed otherwise, so writes, `reopen` and the bulk routes, which answer with this serializer, never compute it); `null` for an external member.

**Frontend:**
- `api/production/structure.ts`: `Project.work_root`/`work_folder` and the input fields; `structureRowKeys.ts` pins them.
- `api/production/work.ts`: `WorkPath`, `TaskDetail` (a task and `work_path`), `tasksApi.get` answers a `TaskDetail`; `workRowKeys.ts` adds `TASKDETAIL_KEYS` and `WORKPATH_KEYS`.
- `modules/production/structure/WorkRootSelect.tsx` (new) and two fields on the project form, on edit only, with `project.update`: the root (the active storage roots; a retired stored one stays chosen and is marked) and the folder pattern, with the tokens in the hint.
- `modules/production/work/TaskContext.tsx`: What you need starts with a **Work folder** block when the task has one: this computer's folder first (from the browser's platform, Linux when it cannot tell), the others under it, each with a copy button that says when it copied or could not. A task on no shot or asset shows the block too (a pattern of `{department}`/`{task}` fits it).

**Differences from the proposal:** external (vendor and client) members read neither the project's pattern nor a task's `work_path`: the folder is on the studio's storage, they work on their own. One field without the other is refused (the proposal did not say). A root is checked only when it is written, so a root retired later does not block other project edits; the tasks show no folder until another is chosen. The 512-character limit is the column's (DRF's own message).

## Evidence

- Before: `docs/sync/tools/test_capture_work_path.py` → `docs/sync/samples/production/_work_path_cr82.json` (kept as the request's evidence; its assert now accepts the `work_path` key, null while the project has none).
- After: `docs/sync/tools/test_capture_work_folder.py` → `docs/sync/samples/production/_work_folder_flow.json` (test database).

| Request | Before (`_work_path_cr82.json`) | After (`_work_folder_flow.json`) |
|---|---|---|
| artist: `GET tasks/{id}/` (Compositing task on `WRK_SH0010`) | 200, no folder | 200, `work_path` `/mnt/projects/WRK/WRK_SQ010/WRK_SH0010/Compositing`, `P:\WRK\WRK_SQ010\WRK_SH0010\Compositing`, `/Volumes/projects/WRK/WRK_SQ010/WRK_SH0010/Compositing` |
| artist: the asset's task under a pattern naming `{shot}` | (not captured) | 200, `work_path` `null` |
| artist: the task list | (not captured) | 200, no `work_path` on any row |
| artist: `GET projects/{id}/` | review folder left out | `work_root` `PROJECTS`, `work_folder` `{project}/{sequence}/{shot}/{department}` (the review folder still left out) |
| admin: `PATCH projects/{id}/` with `projects` and `/{pattern}/` | (no such field) | 200, stored as `PROJECTS` and the pattern without outer `/` |
| admin: unknown token, `{version:03}`, `..`; folder without root; unknown root; retired root | (no such field) | 400 on `work_folder` ×3, 400 on `work_root` ×3 |
| artist: `PATCH projects/{id}/` naming `work_root` | (no such field) | 403 |
| root with a Linux path only, `{project}/{department}/{task}`, a task on no shot or asset | (not captured) | `{"linux": "/mnt/linux/WRK/Editorial/WRK_EDIT", "windows": "", "mac": ""}` |
| admin: both blank | (no such field) | 200, both `""`; the task's `work_path` `null` |

**Recaptured** because their project responses gained the two keys: `_review_colour_flow`, `_review_download_flow`, `_review_folder_flow`, `_review_sequence_flow`, `_review_slates_flow`, `_rollup_flow`, `_shot_grades_flow`, and `_task_context_flow` (its task details now carry `work_path: null`). The diffs are the new keys, ids and times, and `parts_count`/`split_from_code`/`reason` that CR-78 and CR-71 added after the earlier captures. **`test_capture_production_rollup.py` changed:** since CR-76 a `PATCH` of a task's newest Pending Review version is the Dailies decision and moves the task whatever the RP-15 switch says, so the recapture showed the task approved with the switch off. The tool now gives each task a newer version (v002), as CR-76 did in `test_rp3_approval_rollup.py`, so approving v001 is the roll-up's case again; the sample pins RP-15 as before (switch on: Approved with "Version … approved"; off: left alone).

## Tests

- **Backend:** `apps/production/tests/test_cr82_work_folder.py`, 22 tests: the folder per OS; an OS the root names none for; episode, asset and task codes; `null` when off, when a code is missing, when the root is retired or deleted, for a vendor member; only the detail carries it (list, `PATCH`, `bulk-update`); setting it (upper-cased and trimmed; both blank off; ten refusals, each with its reason and field; a retired root cannot be chosen but survives other writes; 403 without `project.update`; a vendor member reads neither field).
  - Mutation-checked: 13 changes. 12 were caught; the one that survived was a per-request cache of the root, never used (a request reads one task), so it was removed.
  - `apps/production`, `apps/publishing`, `apps/core/tests/test_bootstrap.py`, `apps/core/tests/test_contract.py`: 3383 passed; the one failure was the bootstrap test's per-app migration limit, raised to 23 for production (31 passed after). `ruff check .`, `manage.py check`, `makemigrations --check` clean; basedpyright adds no error (the one error in `project/update.py`, unsafe multiple inheritance, is at HEAD too).
- **Frontend:** `work/__tests__/workFolder.test.tsx`, 13 tests against `_work_folder_flow.json`: the detail's keys are the list row's and `work_path`, the list's are the row's; the project's keys and values; every refusal on its field and the 403; `null` cases; which system comes first; the block (this computer's folder first, the others, copy and its notice, a failed copy, a task on no shot or asset, no block when off); the project form (active roots only, the stored values, only the change sent, the server's sentence under the field, no fields on a new project).
  - Mutation-checked: 10 changes (system detection, blank OS shown, order, the copied folder, a silent failed copy, the general task's block, a block without a path, a retired root offered, the fields on create, a wrong field name), every one caught.
  - Gates: `pnpm typecheck`, `biome check src` (0 errors), `pnpm test` (219 files, 2485 tests), `pnpm build`, `unreachable.mjs` (only tests, row keys, helpers and the three known files).
- Not run: the browser role smoke (it needs a live backend; the My Work smoke opens What you need, but its project has no work folder).

## Not done here

- The server does not look at, make or list the folder on disk; DCC tools do that.
- The pre-deploy checklist line comes with the release: **one migration, `production.0023`** (two blank columns), no setting, permission code or `init_platform`; rebuild the django images and nginx together.
- The OpenAPI schema in `frontend/src/core/api/generated/` was not regenerated (as for every CR since CR-61); the typed modules carry the fields.
