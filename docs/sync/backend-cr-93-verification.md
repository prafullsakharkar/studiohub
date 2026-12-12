# CR-93: My Reviews: verification

Branch `feature/my-reviews` (from `develop` 24b9e97c). Step 1 of the review routing the owner asked for on 2026-12-11. Approved the same day:
- Q-93-1 = B: My department lists everything waiting in the department, passed on or not;
- Q-93-2 = A: the No reviewer queue is shown to holders of `task.approve` or `project.update`;
- Q-93-3 = A: a whole-project lead picks from the members' departments and those of the waiting work.

Decision D-69, contract C-125.

## Why

On the development stack, 70 of the 73 versions in Pending Review had a task with no reviewer. They were on nobody's Dailies, because Dailies lists only versions whose task names the caller as reviewer. Project MUS has no supervisor and no default reviewer, so submitting filled in nobody. A whole-project lead could not ask for their department's waiting work either: the version list's `department` filter reads the version's own field, which Submit for review leaves empty.

## What changed

**Backend** (read-only; no model, migration or permission change):
- `production/api/filtersets/version.py`:
  - `to_review` takes `none` as well as `mine`: Pending Review versions on a live, not archived task with no reviewer;
  - a new `task_department` filter: the task's department, case ignored.
- `production/api/serializers/version/base.py`: `task_department`, `task_reviewer_id` and `task_reviewer_name`, through `readable_task`, the rule `task_code` already follows (C-RP-61).
- `production/selectors/version.py`: the list joins `task__reviewer` and its profile, so the reviewer's name costs no query per row.

**Frontend:**
- `api/production/review.ts` and `reviewRowKeys.ts`: the three fields.
- `modules/production/review/reviewQueues.ts` (new): each queue's request, the Dailies link, the department choices and the days waiting.
- `modules/production/review/MyReviewsPage.tsx` (new), at `/my-reviews`, for holders of `version.view` and `version.update`:
  - **tabs:** Assigned to me (`to_review=mine&checked=false`), Passed to me (`checked=true`), My department (`status=Pending Review&task_department=`, for `task.create`), No reviewer (`to_review=none`, for `task.approve` or `project.update`);
  - each tab shows its count, from a one-row request;
  - **picking:** a project picker (all projects by default). My department uses the membership's department; without one, the lead picks from the members' departments and the waiting work's (`task_department`);
  - **each row:** a thumbnail, the version, its task with its department, the artist, the reviewer ("No reviewer" when there is none), the lead's check and the days waiting. A row waiting more than three days is marked;
  - **actions:** Review opens Dailies on the same queue at that version. On No reviewer, a holder of `task.update` sets the task's reviewer from the row (`PATCH tasks/{id}/`), and the queue is read again.
- `DailiesPage.tsx`: with `?queue=` it plays that queue, and with `?start=` it begins at that version; a queue it does not know falls back to its own. Its title says what it plays.
- The sidebar (after My Team), the route and the permission registry.
- `modules/directory/pickers.tsx`: `PickerProps` takes a `placeholder`, so the project picker can say "All projects".

## Evidence

`docs/sync/tools/test_capture_my_reviews.py` → `docs/sync/samples/production/_my_reviews_flow.json`, on the test database, rolled back. Project REV has no supervisor and no default reviewer. The people are Sam (VFX supervisor), Lia (Texturing lead, her membership names Texturing), Leo (a lead of the whole project), Ana (Texturing) and Ben (Lighting). Five versions are submitted through `POST tasks/{id}/submit/`, and Lia passes one to Sam (`POST versions/{id}/check/`). The tool asserts:
- **Sam:**
  - Assigned to me is SH020 Lighting;
  - Passed to me is SH020 Texturing, with `task_reviewer_name` "Sam Example" and `checked_by_name` "Lia Example";
  - No reviewer is SH010 Lighting and SH030 Texturing.
- **Lia:**
  - Assigned to me is SH010 Texturing;
  - No reviewer is only SH030 Texturing (her narrowing);
  - My department is all three Texturing versions.
- **Leo:** `task_department=texturing` (any case) and `=Lighting` give three and two. The waiting list's `task_department` values are Lighting and Texturing.
- **Submitted versions:** their own `department` is `""`. `task_department` is the task's.

The samples that pin the version's fields were captured again with the same tools, because every version now carries the three fields:
- `_review_queue_flow.json`;
- `_review_media_flow.json`;
- `_version_check_flow.json`;
- `_version_task_list_flow.json`.

## Tests

**Backend**, `production/tests/test_cr93_review_queues.py`: 10 tests.
- **`to_review=none`:**
  - only Pending Review versions on a live, not archived task with no reviewer;
  - not a version without a task, or one on a deleted or archived task;
  - inside the caller's reach: whole project, a department lead, a vendor's member, a stranger;
  - combined with `project`, `checked` and ordering;
  - another value is still a 400.
- **`task_department`:**
  - by the task's department in any case, and with spaces around it;
  - a submitted version with an empty `department` is found;
  - neither a version without a task nor a part of a name matches;
  - the old `department` filter is unchanged;
  - combined with `status` and `to_review`;
  - inside a department lead's reach.
- **Fields:**
  - the display name, else the e-mail;
  - empty without a reviewer, without a task, and when the caller cannot open the task;
  - the same in the detail;
  - no query per row (6 rows cost what 2 do).

Targeted set: **519 passed**.
- `test_cr93`, `test_rp24`, `test_rp26`, `test_cr86`, `test_cr72`, `test_cr73`, `test_cr74`, `test_cr75`, `test_cr77`;
- `test_version_rules`, `test_playlist_rows`;
- all of `production/tests/security/`.

Static checks:
- `ruff check` is clean. `ruff format` was applied to the new test file only; the three changed files were unformatted at the base and were left that way;
- `manage.py check` is clean, and `makemigrations --check` finds no changes;
- basedpyright: 0 errors. The warnings on the new lines are of the kinds these files already have: untyped `obj`, and `Any`.

**Mutation checks**, backend: **12 of 12** caught.
- `none` listing everything, or read as `mine`;
- deleted or archived tasks kept;
- the department matched case-sensitively, by part of the name, or by the version's field;
- the department, reviewer id or name read past `readable_task`;
- the name always the e-mail, or never;
- the reviewer join dropped.

Two more first survived and were equivalent: dropping `task__isnull=False`, and dropping `.strip()`. That code was removed.

**Frontend:**
- `review/__tests__/myReviews.test.tsx`: 15 tests, from the capture.
  - **The supervisor's view:**
    - the supervisor's Assigned to me, with each tab counted;
    - Passed to me, with the check;
    - No reviewer, setting a reviewer from the row (the `PATCH` and the queue read again);
    - Review opening Dailies on the queue.
  - **The leads' views:**
    - the department lead's My department, fixed, with no picker and no No reviewer tab, every version waiting included (Q-93-1 = B);
    - the whole-project lead's department picker, from the members, and from the waiting work when no member has a department (Q-93-3 = A);
    - a reviewer without `task.create` sees two tabs;
    - a project is asked for before a department.
  - **The waiting mark:** on at five days, off at three.
  - **The queue helpers:** the requests, the Dailies link, the department choices and the days.
- `review/__tests__/dailies.test.tsx`, 3 more tests:
  - a queue played from the clicked version;
  - a department queue by the task's department;
  - an unknown queue falling back to Dailies' own.
- **Mutation checks**, frontend: **17 of 17** caught.
  - each queue's request (none, assigned, department);
  - the department choices (members only, case);
  - the start in the link and in Dailies;
  - the queue in Dailies;
  - the three-day mark;
  - each tab's right;
  - the membership's department;
  - the reviewer `PATCH`'s field and the queue read again after it;
  - Set reviewer outside No reviewer;
  - the "No reviewer" label.
- **Gates:**
  - `pnpm typecheck` is clean;
  - `biome check src --diagnostic-level=error` shows 0 errors;
  - `pnpm test`: 228 files, **2,611 tests**;
  - `pnpm build` is clean;
  - `unreachable.mjs` lists only tests, helpers, the generated OpenAPI bridge and `permissionCatalog.ts`, as on `main`.

## Deploying

- No migration, setting, permission code or beat change, and `init_platform` is not needed.
- Rebuild the django images and the nginx image together.
- Behaviour: three more fields on every version, and two new list filters. Nothing anyone could read before changes.

## Not done here

- **No sidebar count:** the sidebar has no counts anywhere, so the page's tabs carry them.
- **No playlist from ticked rows:** Play in Dailies plays the whole queue instead.
- **No browser role smoke:** the page was checked through captured answers.
- **Step 2** (a lead per department, a CG and a VFX supervisor, routing by asset or shot) is a later CR, with a migration.
