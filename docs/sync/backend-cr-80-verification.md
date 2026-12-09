# CR-80 verification: deleting a project frees the people booked on it

Branch `feature/release-deleted-project-bookings` (from `develop` cd7e9171). Approved by the owner on 2026-12-09, Q-80-1 = A, Q-80-2 = A. Entry: `docs/sync/backend-change-requests.md` CR-80. Decision D-56 (`docs/production/DECISIONS.md`), contract C-112 (`docs/production/CONTRACTS.md`). D-56 and C-112 are numbered after CR-79 (D-55, C-111), which is on its own branch.

## Deploying

**One migration**, `scheduling.0002`: a nullable, indexed `released_with_project` column on `scheduling_resource_schedule`. Run `manage.py migrate`. No setting, dependency or permission code, and `init_platform` is not needed. Rebuild the django images (web, workers, beat, `celery-media`) and the nginx image (the frontend). Projects deleted before this change keep their bookings: only a delete made after it releases them.

## What changed

**Backend**
- `ResourceSchedule.released_with_project` (UUID, null, indexed, not editable), migration `scheduling.0002`.
- `scheduling/services/project_bookings.py`, `ProjectBookingService`:
  - `release(project_id, at=, user=)`: the live bookings whose task or event belongs to the project and that end after `at` (the project's `deleted_at`) are tagged and soft-deleted, one by one, so the change log records each;
  - `restore(project_id)`: the tagged, deleted bookings come back in time order, under a lock on their resources (the same order as `BookingService`), unless a live Booked, Blocked or Overbooked booking now occupies their time or their resource is gone; those stay released, keep the tag, and are logged as `project_bookings_not_restored` with their ids;
  - `purge(project_id)`: the tagged bookings are deleted for good.
- `scheduling/providers.py` registers it as `scheduling.project_bookings`.
- `production/services/project.py`: `ProjectLifecycle` (`deleted`, `restored`, `purged`) reaches it through the provider; `ProjectService.after_delete` and `after_restore` call it. Every delete and restore route of a project goes through `ProjectService`: `DELETE` (`ServiceMixin.perform_destroy`), the `archive` action, `restore`, and Settings → Archived items' restore. So the proposal's separate hook on the `DELETE` route was not needed.
- `ArchiveAdminService.purge` of a project purges its released bookings first and adds them to the counts as `scheduling.ResourceSchedule` (a dry run counts them and deletes nothing).

**Frontend**
- The archive confirmations of a project, on the project list and on the project's page, add: "Its bookings from now on are released, so the people booked on it are free again. Restoring it brings them back, unless their time was booked meanwhile." (`PROJECT_ARCHIVE_NOTE`, `structure/configs.tsx`).

## Tests

- `apps/scheduling/tests/test_cr80_project_bookings.py` (9 tests):
  - **the delete releases** future and running bookings, by task and by event, and leaves past ones, another project's and studio-wide ones; the `archive` action does the same and names who released them; capacity and overbooking drop them and the freed time is booked through the API (201); a failure in the release rolls the delete back (500, project and booking unchanged);
  - **the restore brings them back** untagged; one whose time was taken stays released with its tag and is logged once with its id, while an Available booking in a taken time comes back; a booking deleted on its own before stays deleted; Settings → Archived items' restore does it too;
  - **the purge** deletes the released bookings, counts them the same in its dry run, and leaves past live ones.
- `apps/scheduling`, `apps/production` and `apps/core/tests/test_bootstrap.py`: **3,280 passed**. The bootstrap test's per-app migration limit was not changed: the default allows scheduling's two.
- Ruff check and format clean on the changed and new files (`scheduling/models/__init__.py` was not formatted at HEAD and is not reformatted). basedpyright: 0 errors in the changed files.
- **Mutation checks**, backend, 11 of 11 caught: past bookings released; only tasks, not events; no overlap check on restore; an Available booking treated as blocking; the tag kept on restore; any deleted booking restored; no tag on release; no release; no restore; no purge; no log.
- **Frontend:** typecheck, Biome (0 errors), build; **2,417 tests** in 216 files, with the sentence checked in the project list's archive dialog (`structure.test.tsx`) and on the project page (`projectWorkspace.test.tsx`). Mutation checks, 2 of 2 caught: the sentence removed from each.
- **Sample:** `docs/sync/samples/scheduling/_project_bookings_flow.json` (`docs/sync/tools/test_capture_project_bookings.py`): three bookings of one person on a show (yesterday, tomorrow, the day after); a booking on another show tomorrow is 409; the show is deleted, leaving yesterday's only; the other show's booking tomorrow is then 201; the show is restored, and the day after comes back while tomorrow's stays out.
- **Live** (`src/test/live/projectBookings.live.test.tsx`, a throwaway backend on the pytest test database): the manager books a person on a show tomorrow and the day after (another show's booking tomorrow is refused), archives the show from the project list (the dialog shows the sentence), finds the person free and books them on the other show, then restores the show: the day after comes back, tomorrow's stays out. **1 passed.**

## Known limits

- Projects deleted before this change keep their bookings until they are restored and deleted again.
- A booking left out by a restore is only logged; the planner rebooks it by hand if wanted.
- A booking that had started is released whole, its past hours included, so the current week's figures lose them.
- A task archived on its own (D-44) still keeps its bookings, as before.
