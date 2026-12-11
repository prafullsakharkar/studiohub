# Shot sign-off (S3) and the workload beside the assignee (L4): verification

Branch `feature/signoff-workload` (from `feature/lead-check` d54d5405, because S3 follows CR-87's rule). Step 3 of the lead and supervisor workflow. **Frontend only:** no backend file changed, and every route used is read from the backend and captured.

## What changed

**S3, Shot sign-off (`/sign-off`):** for holders of `shot.view` and `shot.approve`, which means the supervisor and the admin roles, not leads or artists. It is in the sidebar beside Dailies.
- **Choosing what to show:**
  - the project defaults to the header's active project, and a picker changes it;
  - the sequence defaults to the project's first;
  - "Only ready to approve" narrows the list.
- **The table:** one row per shot of the sequence. The columns are:
  - its status;
  - one column per task type, or the task's title when it has no type, with each live task's status, linked to the task;
  - its newest version, linked;
  - the sign-off cell.
- **Where a shot stands** (`signOff.ts`, the same rule as the server's, CR-87 and D-63):
  - **Approved**;
  - **Waiting for** up to three open task codes, "and N more";
  - **Approve**, once every live task is approved. An archived task doesn't count, and an archived shot isn't offered.
- **Approving:** if the shot isn't in Pending Review, it's moved there first with `PATCH shots/{id}/`, because the server approves only from Pending Review. A refusal shows the server's sentence.
- **The summary line:** shots, ready to approve, approved, waiting for tasks.
- **Requests:** the shots come from one `GET shots/?project&sequence_id&ordering=code`. The tasks come from one `GET tasks/?shot_id=` per shot. A task links to only one of shot, asset or sequence, so no single request covers a sequence. A backend filter would need a CR.

**L4, workload in the assignee picker:** `MemberSelect` takes a new prop, `workload`. Three pickers turn it on: the task form's Assignee, the tasks list's bulk Assign, and the split dialog's Assignee.
- **Beside each person:** "2 open · 12 h of 40 h".
- **Under the field, for the chosen person:** "Ana has 2 open tasks on this project and 12 h booked this week, of 40 h."
- **Open tasks:** the project's Not Started, In Progress and Retake tasks per assignee, one request per status.
- **Hours:** read from the resource planner, and only with `schedule.view`. Without it the picker shows just the open tasks, and the planner isn't asked.
  - The person's resources: their weekly capacity.
  - The bookings overlapping this week, Monday 00:00 to Monday in the browser's time. Booked, Blocked and Overbooked count, cut to the week; Available books nothing.
  - Bookings on other projects count too, as the planner lists them.
- Pickers without `workload` ask for nothing more.

Files:
- new: `modules/production/review/signOff.ts`, `SignOffPage.tsx`, `modules/production/work/workload.ts`;
- changed: `pickers.tsx`, `tasks.tsx`, `TaskDialogs.tsx`, `modules/reviews/index.ts`, `routes/AppRoutes.tsx`, `routePermissionsRegistry.ts`, `layouts/Sidebar.tsx`;
- `e2e/live/roles.smoke.spec.ts`: `/sign-off` is shown for the manager, the producer and the supervisor, and refused for the lead and the artist.

## Evidence

`docs/sync/tools/test_capture_signoff_workload.py` → `docs/sync/samples/production/_signoff_workload_flow.json`, on the pytest test database.

The shots:
- `SGN_SH010` is ready and approved (200);
- `SGN_SH020` has open tasks: its approval is 409 `tasks_open`, "Approve these tasks first: SGN_OPEN_1, SGN_OPEN_2, SGN_SH020_COMP.";
- `SGN_SH030` is ready, with an archived Lighting task that the shot's task list leaves out. It moved to Pending Review (200) and was approved (200);
- `SGN_SH040` was already approved;
- the lead's approval is 403.

For the workload:
- the project's members, and its open tasks by status;
- the resources: Ana 40 h, Ben 32 h;
- the week's bookings: Ana 4 + 8 h plus an Available day; Ben 6 h, of which 2 h fall after the week.

Lists are stored whole, because `call` keeps three rows.

## Tests

- `signOff.test.tsx` (9): the rules; the columns; the server's 409; the page's rows, summary and request; approving from Pending Review; approving from elsewhere, which moves the shot first; "only ready"; an archived shot; the lead.
- `workload.test.tsx` (7), with the clock on 2026-12-16:
  - the week and the hours cut to it, a booking over the week's start included;
  - the load per person, and without the planner;
  - the label and sentence;
  - the picker with and without `schedule.view`, and without `workload`.
- **Mutation checks:** 18 of 18 caught. They cover:
  - archived tasks, what counts as approved, type before title, Pending Review first, archived shots not offered, the approved state;
  - `shot.approve` for the button, the "only ready" filter, the waiting codes;
  - Available, the cut at the week's start and end, the count per assignee, the capacity;
  - the planner gated on `schedule.view`, nothing asked unless wanted, Monday as the week's start, the plural.

  Three survived at first (a typed task, an archived shot, a booking over the week's start); each now has a test.
- **Gates:** `pnpm typecheck`, `biome check src --diagnostic-level=error` (0 errors), `pnpm test` (224 files, **2,552 tests**) and `pnpm build` all pass. The unreachable check lists only tests, `*RowKeys.ts` files and the existing helpers.

## Not checked here

- The browser role smoke with `/sign-off`: since run on develop (2026-12-11, after every lead and supervisor branch was merged), all 20 tests passed; `/sign-off` opens for the manager, the producer and the supervisor and is refused for the lead and the artist.
- A sequence of many shots: the page makes one task request per shot. If that's slow, a CR could add a task filter by the shot's sequence.
