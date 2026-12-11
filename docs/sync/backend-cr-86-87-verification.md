# CR-86 and CR-87: a lead's check on the version, and shot approval after its tasks: verification

Branch `feature/lead-check` (from `develop` 058d7618; proposed in 4d03b377). Step L2 of the lead and supervisor workflow (`docs/sync/backend-change-requests.md`).

- **CR-86** was approved by the owner on 2026-12-11 with the recommended answers:
  - Q-86-1 = A: the project's supervisor receives the work, unless the lead names another approver;
  - Q-86-2 = A: the lead's note is an open project note on the task;
  - Q-86-3 = A: the check is information, and a supervisor may still approve unchecked work.
- **CR-87** was approved by the owner on 2026-12-11.

Decisions D-62 and D-63; contracts C-118 and C-119.

## Deploying

- Two migrations, both new columns or choices only, with no data change:
  - `production.0025`: `checked_by` and `checked_at` on versions;
  - `notifications.0006`: the `version_checked` kind in the choices.
- Run `manage.py migrate`, then **`manage.py init_platform`**. The second step takes `shot.approve` from the seeded lead-artist role, and the holders' cached permissions are cleared with it.
- No setting, dependency or beat change.
- Rebuild the django images and the nginx image together, as for every release.

**Behaviour:**
- Leads no longer approve or reopen shots.
- A shot is approved only once every live task of it is approved.

## What changed

**Backend:**
- `production/models/version.py`: `checked_by` (user, `SET_NULL`) and `checked_at`. Migration `0025_cr86_version_checked.py`.
- `production/services/version_check.py` (new), `VersionCheckService.check`, in one transaction:
  1. lock the version, then the task (only the task's row: `of=("self",)`, because the nullable supervisor join cannot be locked);
  2. check that the task is in the caller's reach, the version is Pending Review and not yet checked, it is the task's newest version, and the caller neither made it nor is assigned the task;
  3. pick the receiver: `reviewer_id`, or the project's supervisor. The person needs `task.approve`, `ReviewerPicker.fits` and must not be the assignee;
  4. record the check and set the task's reviewer;
  5. write the note as a project note on the task, with its frame;
  6. publish `VersionChecked`.
- `production/events/versions.py` (new): `VersionChecked`.
- `production/exceptions.py`: `OwnWork` (403), `AlreadyChecked` (409), `NoApprover` (400) and `TasksOpen` (409).
- `production/api/viewsets/version.py`: the `check` action (`version.update`).
- `production/api/serializers/actions.py`: `VersionCheckSerializer`.
- `production/api/serializers/version/base.py`: the fields `checked_by_id`, `checked_by_name` and `checked_at`.
- `production/selectors/version.py`: joins `checked_by` and its profile.
- `production/api/filtersets/version.py`: `checked`.
- `production/services/status.py`: `require_shot_tasks_approved`, called by `transition_status` on any checked move of a shot to Approved. The approve route, a `PATCH` and bulk updates all pass through it; a system move (`enforce=False`) does not. `services/shot.py`: the docstring says so.
- `core/management/commands/init_platform.py`: the lead role's codes are now `shot="view update"`, and `WITHDRAWN_GRANTS["lead-artist"] = ("shot.approve",)`.
- `notifications/constants.py`: `Kind.VERSION_CHECKED`, added to `UNMUTABLE_KINDS`. Migration `0006_cr86_version_checked_kind.py`.
- `notifications/events/handlers.py`: `VersionCheckedHandler`, subscribed in `events/__init__.py`.
- `core/tests/test_bootstrap.py`: the migration limits are raised to production 25 and notifications 6.
- `production/tests/test_cr76_status_sync.py`: a lead's reopen is now 403. It was 200 under CR-76, and CR-87 reverses that on purpose.

**Frontend:**
- `api/production/review.ts`:
  - `Version` has `checked_by_id`, `checked_by_name` and `checked_at`;
  - new `CheckInput` and `versionsApi.check`;
  - `VERSION_KEYS` follows.
- `modules/production/review/VersionDecision.tsx`:
  - **Pass to supervisor** is offered to someone who may decide but not approve, on a version with a task, on the task's newest version, not their own, and not yet checked. It sends the typed note, with its frame when the note is on one.
  - "Checked by …, <time>" is shown to everyone once a lead has passed the version on (`checkedLine`).
  - New type `Outcome` (a decision, or `check`).
- `DailiesPage.tsx`: a passed version counts as done ("Passed on"), and its header shows the check.
- `VersionWorkspace.tsx`: a "Checked by" fact on the overview.
- `versions.tsx`: a **Checked** badge, which says who in its title, and a "Checked by a lead" filter.
- Notifications:
  - `api/notifications/notifications.ts`: the kind `version_checked`;
  - `describe.ts`: "<who> checked <version> and passed it to you for approval";
  - `NotificationsPage.tsx`: the label "Checked work passed to me".
- `api/production/work.ts` and `ShotWorkspacePage.tsx`: the approve comment and the confirmation say the shot's tasks come first. A refused approval already showed the server's sentence (`notify.fromError`).

**Left for the merge with `feature/my-team`:** that branch's desktop notices (R1, `desktopNotices.ts` `toReview`) should also announce `version_checked`. It is one line, and this branch does not have that file yet.

## Evidence

- **Before:** `docs/sync/tools/test_capture_lead_check.py` → `docs/sync/samples/production/_lead_check_cr86_87.json`. It is kept, and its docstring now says that its assertions fail after the change.
- **After:** `docs/sync/tools/test_capture_version_check.py` → `docs/sync/samples/production/_version_check_flow.json`, on the same project. What it shows:
  - the lead reads the version unchecked (`checked_by_id` null, `checked_at` null, `checked_by_name` "");
  - the lead's approve decision is still 403;
  - passing the work to another lead is 400 `no_approver`;
  - the check with a note on frame 1012 is 200: the version names the lead and the time, and the task's `reviewer_id` is now the supervisor;
  - a second check is 409 `already_checked`;
  - the supervisor's `?to_review=mine&checked=true` lists exactly that version, and `checked=false` lists the rest;
  - the supervisor's inbox holds one `version_checked` row, and their `mutable_kinds` leave the kind out;
  - the note is on the task;
  - the lead's shot approval is 403;
  - the supervisor's shot approval is 409 `tasks_open`, "Approve these tasks first: LCK_SH010_ANIM, LCK_SH010_COMP.";
  - the supervisor approves the version (the check stays on it) and Compositing, then the shot is 200 with `supervisor_approved` true;
  - the lead's reopen is 403;
  - the lead's `/auth/me` has no `shot.approve` and no `task.approve`.
- **Captured again**, because a version gained three fields: `_review_queue_flow.json`, `_review_media_flow.json` and `_version_task_list_flow.json`. Apart from the new fields, the changes are new ids, new times and reordered keys; the key counts are unchanged. Two of the tools had stopped working since they were written, and are fixed:
  - `test_capture_version_task_list.py` stopped at CR-60 and CR-68. Its member's vendor and client are now a real vendor and client of the project, and its task is archived on its own, as before CR-68: archiving a task through the API now also archives its versions. That sample's tasks also pick up the fields later CRs added (`work_path`, `split_from_id`, `parts_count`).

## Tests

- **Backend:**
  - `test_cr86_version_check.py`: 23 tests.
  - `test_cr87_shot_approval.py`: 15 tests.
  - The withdrawn grant in `test_init_platform_withdrawn.py`, and `test_only_full_roles_approve_shots` in `test_permission_matrix.py`. That file's lead-artist codes now leave out `shot.approve`.
  - **3,711 passed** with 1 failure across production, notifications, core, the role matrices of deliveries, masterdata, publishing and scheduling, and the last-administrator guard. The failure was the pinned lead matrix, updated as expected: it now passes (14), and the touched files pass again after formatting (318).
  - `ruff check` and `manage.py check` are clean, and `makemigrations --check` detects no changes. The new files are formatted; the changed files were already unformatted at the base or still pass, as before.
  - `basedpyright` on the changed files: no new error. The one error is the import cycle between `status.py` and `status_follow.py`, which develop already had. There are more warnings, of the kind the files already had.
- **Mutation checks on the backend:** 17 of 17 caught. Each one disables a check in the service, the status guard, the seeding, the notification wiring or the filter:
  - own work; the receiver's `task.approve`; the receiver's reach; the newest version only; once only; the task's reach; `note.create` for the note; the assignee never receives the task;
  - the shot guard is called; archived tasks don't count; deleted tasks don't count; at most ten codes named;
  - the lead's withdrawn grant; the lead seeded without `shot.approve`;
  - the handler is subscribed; the kind can't be muted; the `checked` filter's direction.

  The task-reach check first survived. Its test now uses a version that is in reach through a review shared with the lead's department, on another department's task.
- **Frontend:**
  - `versionCheck.test.tsx`: 9 tests.
  - `dailies.test.tsx`: a lead's buttons now include Pass to supervisor.
  - `notificationsContracts.test.ts`: the new kind is among the captured ones, and the kinds that can't be muted include it.
  - `pnpm typecheck`, `biome check src --diagnostic-level=error` (0 errors), `pnpm test` (222 files, **2,536 tests**) and `pnpm build` all pass. The unreachable check lists only tests, `*RowKeys.ts` files and the existing helpers.
- **Mutation checks on the frontend:** 13 of 13 caught. They cover:
  - Pass offered to an approver, on one's own version, once checked, or with no task;
  - the note sent; the frame sent only with a note; the outcome reported to Dailies; the refusal shown;
  - the checked line and its fallback name; the Dailies word; the badge; the inbox sentence.

  "With no task" first survived, because a lead holds `version.publish`. Its test now uses someone without it.

## Not checked here

- In a browser against a running backend: the panel was checked through the captured answers only.
- A picker for another approver (`reviewer_id`): the route takes one, but the panel always sends the work to the project's supervisor.
