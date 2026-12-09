# CR-78 verification: the parts of a split task point to the task they came from

Branch `feature/split-task-parts` (from `develop` 5633f70a). Approved by the owner on 2026-12-09, Q-78-1 = A, Q-78-2 = A. Entry: `docs/sync/backend-change-requests.md` CR-78. Decision D-54 (`docs/production/DECISIONS.md`), contracts C-108 to C-110 (`docs/production/CONTRACTS.md`).

## Deploying

**One migration**, `production.0022`: a nullable `split_from_id` column and index on `production_task`, then the links of the parts split before it (point 6 of the CR). Run `manage.py migrate`. No setting, dependency or permission code, and `init_platform` is not needed. Rebuild the django images (web, workers, beat, `celery-media`) and the nginx image (the frontend), together. Against an older backend, the new Split dialog's `split_from` is ignored by the serializer, and the task page shows no parts.

## What changed

**Backend**
- `Task.split_from` (`related_name="parts"`, `SET_NULL`), migration `production.0022` with the link-up of older parts (`plan_links`).
- `validators/split.py`: the rules of point 2, one message per cause.
- `TaskViewSet._resolve_split_from`, called from `validate_references`, so single create, `bulk-create` and update all check it. The named task is looked up through `bulk_scope`: a task the caller cannot open is "Unknown task.". A task with parts keeps its type and its shot, asset or sequence; a part whose own type or link changes is checked again. `bulk-update` refuses the field, as it is not in `bulk_update_fields`.
- `serializers/task/split.py`: `split_from_id`, `split_from_code` and `parts_count` on every task response, and the write-only `split_from` on create and update.
- `TaskSelector.get_queryset` annotates `parts_count` with one subquery scoped like the list, and joins `split_from`.
- `TaskFilterSet.split_from`.
- `TaskTypeStatusSelector.for_entities`: a typeless task joins its main task's group; entries add `group_task_id` and `group_name`.

**Frontend**
- `Task` gains `split_from_id`, `split_from_code` and `parts_count`, `TaskInput` gains `split_from`, and `TaskTypeStatus` gains `group_task_id` and `group_name`. `TASK_KEYS` lists the new fields.
- `splitRows` sends `split_from: task.id` for every part.
- **Task page:**
  - a part says "Part of <code>", linked to its main task, and is not offered Split task;
  - a task with parts lists them (task, artist, status, hours) under "Parts", with "n of m approved".
- **Badges:** a typeless group is named after its main task (`group_name`).

## Additions to the CR

- `type-status` entries also carry `group_name`, so the badge needs no second request.
- A task with parts cannot change its type or its shot, asset or sequence (400 on `task_type_id` or `entity_id`), and a part is checked against its main task again when its own change. Otherwise an edit could undo what point 2 checks.

- **After the merge (2026-12-09):** the migration leaves a code whose suffix is digits only (`_2`, `_3`) unlinked. On the development database the first version linked 267 tasks of the ATOM-imported MUS project, all `<code>_2` (one `_3`): the import (`scripts/atom/run.py`) numbers a second ATOM step of the same type on one asset that way, and the Split dialog names a part after its name, never a bare number. Those 267 links were cleared on the development database (a Django shell update of the links whose suffix was digits only in MUS, after checking no other link existed: 267 cleared, 0 left); another deployment runs the corrected migration. A part someone named only with a number (`2`) before this change stays unlinked; set its `split_from` by hand.

The first two are recorded in the CR entry, D-54 and C-108/C-110; the third in the CR entry and D-54.

## Tests

**Backend**
- `apps/production/tests/test_cr78_split_parts.py` (26 tests):
  - **linking:** a split through `bulk-create` links every part, and the main task's `parts_count`, the list and `?split_from=` show them. A single create answers the link. Refused: a malformed or unknown id; another shot, type or project; a General task of another project; an archived main task; a part; the task itself; a task with parts becoming a part; and a task the caller cannot open (the same "Unknown task."). An update links and clears, and an unrelated edit keeps the link. A part and its main task keep their shot and type. `bulk-update` cannot set the field.
  - **archive and delete:** archiving the main task leaves its parts live and linked; an archived part is not counted; a permanent delete (D-44) clears the link.
  - **counting:** a vendor member counts only the parts they can open, in the list, the detail and an update's answer; the list's query count does not grow with parts.
  - **badges:** each typeless main task has its own entry, named after it; a part whose main task the caller cannot see keeps its main task's name.
  - **migration:** parts by code (case ignored); the longest code wins; a chain stays one level; another type, shot or project, a code that only looks alike, a bare `_`, a numbered code (`_2`), and an empty code are not linked; the migration function links live tasks only.
- `apps/production`, `apps/notifications` and `apps/core/tests/test_bootstrap.py`: **2,819 passed** (before the last two tests and a refactor for basedpyright). After them, the task suites (CR-71 to CR-78, task entities, templates and bulk authorization): **281 passed**. After the numbered-code fix, `test_cr78_split_parts.py`: **26 passed**; removing the digit check fails the new test.
- **Mutation-checked:** 17 changes, 16 caught. The first run left two uncaught: the project check, which a General task now isolates, and the scoped count in an answer. The second survives as equivalent: every route that answers an existing task reads it through the annotated list query, so the fallback count only runs for a new task, which has no parts. It stays scoped as a safeguard.
- ruff check is clean, and the new files are formatted, as is `serializers/task/update.py`, which was clean at HEAD. basedpyright reports no error in the changed files.

**Captured samples**
- `docs/sync/samples/production/_split_parts_flow.json`, made by `docs/sync/tools/test_capture_split_parts.py`. It covers:
  - the split (`bulk-create`), and a part of a part refused in the batch (200, `committed: false`);
  - the main task, a part, the parts list, and a malformed `split_from`;
  - a part on another shot and an unknown id (400);
  - a typeless part, and an update naming a task of another shot (400);
  - a type change of a task with parts (400);
  - clearing and setting the link;
  - the badges.
- `_work_flow.json` and `_review_queue_flow.json` were captured again, for the three new task fields.

**Frontend**
- `modules/production/work/__tests__/splitParts.test.tsx` (9) covers:
  - the captured split and its refusals;
  - `splitRows` and the dialog sending `split_from`;
  - Split task not offered on a part;
  - "Part of" and its link;
  - the Parts list with its links, "n of m approved" and the `split_from` request;
  - no parts request for a task without parts;
  - the badge named after a typeless main task.
- **Mutation-checked:** 11 changes, all caught.
- **Gates:**
  - `pnpm typecheck`, biome at error level (0 errors) and `pnpm build` are clean;
  - `pnpm test` passes 216 files, 2,417 tests;
  - `unreachable.mjs` reports only tests and helpers.
- **Live run:** `src/test/live/splitParts.live.test.tsx` with `docs/sync/tools/run_role_smoke.sh --vitest`, on a throwaway seeded backend. All 3 tests passed:
  - the manager split a typeless task from its page, and the part pointed to it;
  - the main task's page listed the part, with "0 of 1 approved", and the part's page linked back with no Split task;
  - `type-status` gave the task and its part one entry named after it.

## Known limits

- Splitting a part is not offered; to add a part, split the main task again.
- A part whose main task was permanently deleted is a plain task.
- Tasks with a type still share one badge per type: two Comp tasks split separately on one shot show as one Comp status, as before (D-47).
- The Tasks list has no "Part of" column; the task page shows it.
