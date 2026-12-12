# CR-94: review routing by department and by asset or shot: verification

Branch `feature/review-routing` (from `develop` a85f2169). Step 2 of the review routing the owner asked for on 2026-12-11; step 1 was CR-93 (My Reviews). Approved on 2026-12-12:
- Q-94-1 = A: one new field, `cg_supervisor`; `supervisor` is the VFX supervisor;
- Q-94-2 = A: a default-reviewer rule may name a department;
- Q-94-3 = A: the coordinator, CG supervisor and supervisor are told when a submit finds no reviewer.

Decision D-70, contract C-126.

## Why

A project had one supervisor, so an asset and a shot went to the same person. A lead per department took one rule per task type (Layout has 4 types on MUS, the seeded Compositing department 3). Nobody could set the supervisor from the app, so on the development stack neither project has one. And a submit that found no reviewer told nobody: on 2026-12-11, 70 of the 73 versions waiting for review had a task with no reviewer.

## What changed

**Backend:**
- **Models** (migration `production.0027`):
  - `Project.cg_supervisor`, a nullable user;
  - `ProjectDefaultReviewer.department`, blank by default.

  The rule for "every other task" is now unique only with no task type and no department. A department's rule is unique per project, case ignored (`Lower`). A check constraint refuses a task type with a department.
- **The picker** (`selectors/default_reviewer.py`), in this order:
  1. the rule for the task's type;
  2. the rule for its department;
  3. the rule for every other task;
  4. for an asset's task (`asset=True`), the CG supervisor;
  5. the supervisor.

  Task create, submit (`fill`) and `apply` pass whether the task is on an asset. `supervisor("cg_supervisor")` answers who may stand in.
- **The rules service:** takes `department`. A rule with a task type and a department is 400 "not both". A second rule for the same department is 400, case ignored. A department rule's reviewer must cover the whole project or be narrowed to that department.
- **Pass to supervisor** (`services/version_check.py`): an asset's task goes to `cg_supervisor` when set, otherwise to `supervisor`. With nobody to receive it, the 400 names both supervisors on an asset's task.
- **Submit** (`services/submission.py`): when `fill` leaves the task without a reviewer, it publishes `ReviewUnrouted` with the coordinator, CG supervisor and supervisor. The new handler writes `review_unrouted` rows through the fan-out, which drops the artist, inactive people, muted kinds and anyone who can't open the version. Migration `notifications.0008` adds the kind to the choices.
- **API:**
  - projects read `cg_supervisor_id` and `cg_supervisor_name`, hidden from external members like the supervisor, and take `cg_supervisor` on create and update. The list joins the CG supervisor's profile;
  - the rules read and take `department`;
  - `GET default-reviewers/` adds `cg_supervisor`;
  - the admin shows both new fields.

**Frontend:**
- **Types and row keys:** `cg_supervisor_id`, `cg_supervisor_name`, `department` on a rule, and `cg_supervisor` on the rules' answer. `ProjectInput` takes `supervisor`, `cg_supervisor` and `coordinator`.
- **Notifications:** `review_unrouted` is in the kinds, the inbox's sentence and the preferences' labels ("Work with no reviewer").
- **The Reviewers tab** (`ProjectReviewersTab.tsx`):
  - **Who approves:** VFX supervisor, CG supervisor and Coordinator pickers, from the project's members, saved together with `PATCH projects/{id}/`. Read only, it lists the three. It warns when a named supervisor can't stand in.
  - **Default reviewers:** an "Applies to" column: every other task, a department, or a task type. The departments come from the task types, the members and the rules.
  - **The stand-ins:** the tab names who stands in, the CG supervisor for an asset's task and the VFX supervisor for the rest.
- **Pass to supervisor** (`VersionDecision.tsx`, `passReceiver`) names the receiver, for example "Pass to Mei Example (CG supervisor)", from the version's `asset_id` and the project. Without a name it keeps "Pass to supervisor".

## Evidence

`docs/sync/tools/test_capture_review_routing.py` → `docs/sync/samples/production/_review_routing_flow.json`, on the test database, rolled back. Project RTE's people:
- Sam, the supervisor; Mei, the CG supervisor; Cora, the coordinator;
- Tia, the Texturing lead; Leo, a whole-project lead;
- Ana (Texturing) and Ben (Lighting).

The tool asserts:
- **Writing the people:** `PATCH projects/{id}/` with the three people is 200. The read names Sam, Mei and Cora.
- **Rules:**
  - `PUT default-reviewers/` with Texturing → Tia is 200;
  - a type with a department is 400;
  - Texturing twice in different case is 400;
  - the read gives `department: "Texturing"` and `cg_supervisor` Mei.
- **New tasks:** an asset's Texture and Look Dev tasks get Tia (one department rule, two types). Its Rigging task gets Mei. A shot's Lighting task gets Sam.
- **Pass:**
  - Tia passes Ana's texture version without naming anyone, and it reaches Mei's Passed to me;
  - Leo passes Ben's shot version, and it reaches Sam's.
- **No route:** with the supervisor taken off, Ben submits a shot's Lighting task, and the task stays without a reviewer. Cora's and Mei's inboxes get `review_unrouted` on that version; Ben's gets none. The rules' `supervisor` is then `null`.

Samples captured again with their own tools, for the new fields:
- **Projects and rules:**
  - `_review_colour_flow.json`, `_review_download_flow.json`, `_review_folder_flow.json`, `_review_sequence_flow.json`, `_review_slates_flow.json`;
  - `_rollup_flow.json`, `_shot_grades_flow.json`, `_work_folder_flow.json`;
  - `_default_reviewers_flow.json`.
- **The kinds a person may mute:**
  - `notifications/_review_notifications_flow.json`;
  - `_copy_to_review_flow.json`, `_version_check_flow.json`, `_lead_roadmap_flow.json`.

The Needs attention test now takes its day from the roadmap sample's milestone, which the capture puts four days on. A later capture therefore can't break it, as the fixed date did on 2026-12-12.

## Tests

**Backend**, `production/tests/test_cr94_review_routing.py`: 30 tests.
- **The order** (through `POST tasks/`):
  - the five steps, with a type rule winning over a department rule matched in any case;
  - one department rule covering two types;
  - a task without a type matched by its own department;
  - the assignee skipped at each step;
  - a reviewer narrowed elsewhere, and a CG supervisor without a membership, skipped;
  - a project with neither routing as before;
  - `apply` filling by department, by asset and by shot.
- **Rules:**
  - saved and read with `department`, the spaces stripped;
  - a rule without `department` keeping its meaning;
  - a type with a department, and a second department in any case, are 400;
  - the reviewer must see the department;
  - a CG supervisor who can't stand in reads as `null`;
  - the database refusing both the type with a department and a second department.
- **Pass:**
  - an asset's task reaches the CG supervisor, a shot's the supervisor;
  - without a CG supervisor an asset reaches the supervisor;
  - a CG supervisor without `task.approve` is 400, and the task keeps its reviewer;
  - nobody to receive it names what is missing;
  - a named receiver wins.
- **Submit:** an asset's task without a reviewer reaches the CG supervisor's queue.
- **No route:**
  - the coordinator and CG supervisor are told once, on the version;
  - the artist, and a supervisor who can't open the version, are not told;
  - with a route, or a reviewer already set, nobody is told;
  - the kind can be muted, and a muted coordinator gets nothing.
- **Projects:**
  - `cg_supervisor` is written, read and cleared;
  - an external member doesn't read it;
  - the list costs the same with 4 projects as with 1.

Changed elsewhere:
- `test_rp11_review_notifications.py` lists the new mutable kind;
- `test_bootstrap.py` raises the migration limits (production 27, notifications 8) and says why.

Targeted set: **961 passed** (824, then 137 more).
- **The suites this change touches:** `test_cr94`, `test_cr75`, `test_cr86`, `test_cr72`, `test_cr77`, `test_cr93`;
- **Projects and members:** `test_cr43_project_list_queries`, `test_cr60`, `test_cr78`, `test_cr81`, `test_project_creator`, `test_project_membership_canonical`, `test_project_scoping`;
- **Review lists and statuses:** `test_rp24`, `test_rp26`, `test_review_rows`, `test_status_workflow`;
- **Whole folders:** `production/tests/security/`, all of `notifications/tests/`, `core/tests/test_bootstrap.py`, and the deliveries access matrix.

Static checks:
- `ruff check` is clean. `ruff format` was applied to the changed files that were formatted at the base, and to the new test file;
- `manage.py check` is clean, and `makemigrations --check` finds no changes;
- basedpyright: no new errors. The new test file has none. The errors in `test_bootstrap.py` and the project create and update serializers are on lines this change doesn't touch, and they were there at the base.

**Mutation checks**, backend: **25 of 25** caught.
- **The picker:**
  - the department rule ignored, or read as every other task;
  - the CG supervisor ignored, or used for every task;
  - the department rule before the type rule;
  - the department matched in its own case;
  - the stand-in not checked.
- **The rules:**
  - both a type and a department allowed;
  - a second department in another case allowed;
  - a department rule needing the whole project.
- **Whether a task is on an asset:** ignored by `fill`, by `apply` and by task create.
- **Pass:** the CG supervisor ignored; the message always naming the supervisor.
- **The notice:**
  - sent always, or never;
  - the coordinator or the CG supervisor left out;
  - the wrong kind.
- **The answers:**
  - the rule's `department` missing;
  - the CG stand-in read from the supervisor;
  - the external member reading the CG supervisor;
  - the CG supervisor's profile not joined;
  - `cg_supervisor` not writable.

Two first survived:
- the service's own `.strip()` of the department, which the field already does. It was removed;
- `fill` not passing whether the task is on an asset. That was a missing test: a submit of an asset's task now covers it.

**Frontend:**
- `project-tabs/__tests__/projectReviewersTab.test.tsx`: 11 tests (5 new, and 6 from CR-75 with the new labels).
  - a department rule shown, offered from the members and the rules, and saved by name;
  - both stand-ins named, and the CG supervisor alone;
  - the three people written in one `PATCH`, empty as `null`, with Save off until something changes;
  - the warning for named supervisors who can't stand in;
  - read only, the three people and a rule's department.
- `review/__tests__/versionCheck.test.tsx`, 4 more:
  - the button names Mei for an asset and Sam for a shot, with the hint;
  - `passReceiver` with and without a CG supervisor, and with nobody;
  - the coordinator's `review_unrouted` sentence, and none for the artist;
  - the captured passes reaching Mei and Sam.
- `notificationsContracts.test.ts` takes the captured `review_unrouted` row, so every kind listed was captured. `defaultReviewersContracts.test.ts` pins `cg_supervisor`.
- **Mutation checks**, frontend: **23 of 23** caught.
  - **The rules:**
    - a rule's scope read or sent wrongly: the department dropped, or the type id cut wrong;
    - the members' or the rules' departments not offered.
  - **The stand-in sentences:** swapped, or the CG-only case lost.
  - **The people:**
    - the CG supervisor not saved, or empty sent as a blank;
    - Save never enabled;
    - no warning;
    - read only showing ids.
  - **The read-only table:** a department rule unnamed.
  - **The receiver:**
    - asset, shot, or the CG supervisor's name ignored;
    - the plain label or hint;
    - the project never read.
  - **Notifications:** the notice's sentence wrong; the kind not listed.
  - **Needs attention:** the test's day off by one.
- **Gates:**
  - `pnpm typecheck` is clean;
  - `biome check src --diagnostic-level=error` shows 0 errors;
  - `pnpm test`: 228 files, **2,620 tests**;
  - `pnpm build` is clean;
  - `unreachable.mjs` lists only tests, row keys, helpers, the generated OpenAPI bridge and `permissionCatalog.ts`, as on `main`.

## Deploying

- **Two migrations:** `production.0027` (two blank columns and the rules' constraints; existing rules keep their meaning) and `notifications.0008` (the kind in the choices). Run `manage.py migrate`. `init_platform` is not needed.
- No setting, permission code or beat change.
- Rebuild the django images and the nginx image together.
- **Behaviour:**
  - On a project that names a CG supervisor or a department rule, **new** tasks and submits route by them, and Pass to supervisor on an asset's task reaches the CG supervisor.
  - Tasks that already have a reviewer keep them: `apply` fills only empty ones.
  - Coordinators and supervisors get the new `review_unrouted` notice when a submit finds nobody. It can be muted on the notifications page.

## Not done here

- **No browser role smoke:** the tab and the button were checked through captured answers.
- **The project's edit form** doesn't offer the three people. They're on the Reviewers tab (see the CR's "Settled while building").
- **On the development stack, MUS still needs its people and rules set**, then "Fill empty reviewers…" for the open tasks with none.
