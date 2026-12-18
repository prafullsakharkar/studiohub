# Production API contract changes

Every change to a URL, field, status code or permission that a client can observe is recorded here, per phase of `PLAN.md` §4. Same pattern as `docs/identity/CONTRACTS.md`. Branch: `feature/production-hardening`.

## Phase 1 — authorization hot fixes (WP A1, A5, A7)

| ID | Endpoint | Before | After | Client impact |
|---|---|---|---|---|
| C-01 | `GET/POST /api/v1/automations/rules/`, `GET/PATCH/PUT/DELETE /api/v1/automations/rules/{id}/`, `GET /api/v1/automations/audit-logs/` | Any authenticated user could read, create, change and delete every project's rules and read every execution log (F-C1). | Needs `automation.view` (GET), `automation.create` (POST), `automation.update` (PATCH/PUT), `automation.delete` (DELETE) **and** an active membership of the rule's project. A rule outside the caller's projects answers **404**, exactly like an unknown id. Rules without a project (platform-global) are visible and writable by platform admins only. | A user without the codes gets 403 (was 200). Lists shrink to member projects. |
| C-01a | `POST /api/v1/automations/rules/` | `project` came only from `workflow_id`. | New optional body field `project_id` (UUID, code or mock id). A project is **required** unless the caller is a platform admin or `workflow_id` resolves to a workflow that has one. A project the caller cannot use and an unknown project give the same **400** `{"project_id": ["Unknown project."]}`; a missing project gives `{"project_id": ["A project is required."]}`. | Clients that created rules without a project must send `project_id`. |
| C-01b | `workflow_id` on rules | Resolved globally; any workflow could be linked. | Resolved inside the caller's projects and, when the rule has a project, inside that project. Unknown, foreign and wrong-project workflows give **400** `{"workflow_id": ["Unknown workflow."]}`. Non-UUID values (`wf-001`) are still ignored, as before. | none for valid input |
| C-02 | `/api/organizations/projects/{project}/{members,summary,dashboard,sequences,shots,tasks,assets,versions,reviews,editorial,notes,deliveries,schedule,resources,pipeline,files,activity}` | Membership only. A non-member got **403**, an unknown project 404, which confirmed that a project exists (F-M12). | Needs the permission code of the matching flat endpoint (below) **and** membership. The code is checked first and does not depend on the project. A non-member and an unknown project both answer **404**. | Non-member 403 → 404. Callers without a code get 403 (was 200). |
| C-02a | `POST .../notes` | Any member. | Needs `note.create`. | |
| C-02b | `POST .../members` | Platform admin only. | Unchanged, plus the `project.update` code. | none for admins |
| C-03 | Role catalog (`manage.py init_platform`) | `sequence.view`, `version.view`, `media.view` were enforced by the flat endpoints but granted to no seeded role. | Added to the catalog and granted to every seeded production role. New: `automation.{view,create,update,delete}` (production-admin, vfx-supervisor, org-admin) and `note.create` (all production roles). | **Run `uv run python manage.py init_platform` on every database after deploying.** It only adds missing rows; role edits made since are kept. Until then non-admin users get 403 on automation and notes. |
| C-04 | `GET /api/v1/analytics/kpis/`, `GET /api/v1/analytics/departments/` | Counted every project for any authenticated user (F-M13). | Counts only the caller's member projects. Platform admins and superusers still count everything. | Dashboards of non-admins show smaller numbers. No permission code is added (`analytics.view` is not seeded). |
| C-05 | `episode_id` on shot create/update | Resolved by code across **all** projects, so `EP101` could match another project's episode (F-H6). | Resolved inside the shot's project. A foreign or unknown episode gives the same **400** `{"episode_id": ["Unknown episode."]}` (the message "Episode does not belong to the selected project." is gone). | none for valid input |
| C-05a | `GET /api/v1/shots/?episode_id=` | Resolved to one global episode, then filtered. | Matches by id or code (case-insensitive, mock id `ep-101` supported) among the shots the caller can see. `EP101` returns one shot set per visible project; combine with `project_id` to narrow. Unknown values return an empty list. | Lists without `project_id` now include every visible project's `EP101`. |

### Permission code per nested route (GET)

| Route | Code | Route | Code |
|---|---|---|---|
| members, summary (its delivery count also needs `delivery.view`, C-68), dashboard (its delivery figures also need `delivery.view`, C-67), pipeline, notes | `project.view` | sequences | `sequence.view` |
| shots | `shot.view` | tasks, resources | `task.view` |
| assets | `asset.view` | versions | `version.view` |
| reviews | `review.view` | editorial | `track.view` |
| deliveries | `delivery.view` | files | `media.view` |
| activity | `audit.view` | schedule | `schedule.view` |

### Frontend change list

1. Send `project_id` when creating an automation rule.
2. Treat 404 on `/api/organizations/projects/{project}/...` as "no access or unknown" (it used to be 403 for non-members).
3. Expect smaller analytics numbers for non-admin users.

## Phase 2 — write-path integrity (WP A2, A3, A8, G2)

Decisions behind this phase: Q13 = **400** for fields that now have a dedicated action. For `status` and `pipeline` the plan locked the field, but no action exists yet to move a shot or version through its non-approval statuses (that is P3/D4). The owner chose to **guard the privileged value instead of locking the field**, so no frontend flow breaks before P3. `client_approved` is guarded the same way because it has no action either.

| ID | Endpoint | Before | After | Client impact |
|---|---|---|---|---|
| C-06 | Create/update of Shot, Version, Review, Task (and bulk-update) | `supervisor_approved`, `is_published`, `is_hero`, `supervisor_verdict`, `is_archived`, `logged_hours` could be written by anyone holding `*.update`/`*.create` (F-H1). | Sending one with a value different from the stored one (on create: different from the default) is **400** `{"<field>": ["Cannot be set directly. <hint>"]}`. Echoing the stored value, as a full PUT does, is accepted and ignored. Fields stay in responses. Dedicated paths: shot `approve`; version `publish`/`unpublish`/`promote`; review `verdict`; task `archive`/`restore`; `logged_hours` has none until the timelog rollup (P3/F2). | Clients that PATCH these fields get 400; use the action. |
| C-07 | Create/update of Shot, Version, Review, Timelog (and bulk-update) | `status` and Shot `pipeline`/`client_approved` writable by anyone holding `*.update`. | Setting, or moving away from, a privileged value needs its code on top of `*.update`/`*.create`; otherwise **403** `Changing <field> to or from '<value>' requires <code>.` Shot `status`/`pipeline` step `Approved` and `client_approved=true`: `shot.approve`. Version `status=Approved`: `version.publish`. Review `status` in Approved, Rejected, Changes Requested, Retake: `review.approve`. Timelog `status` in Approved, Rejected: `timelog.approve`. In bulk-update the item reports `invalid` with `{"detail": ...}`. | Ordinary status changes still work. Approvals need the approve code. |
| C-08 | `POST /versions/` | `shot`, `asset`, `task`, `artist` accepted any record (F-H2). | The record must belong to the version's project (artist: active member). Unknown, foreign and cross-project ids give the same **400** `{"<field>": ["Unknown <label>."]}`. | none for valid input |
| C-08a | `POST /timelogs/` | Task resolved among all projects, including by `task_code`; `person` could be anyone (F-H4). | Tasks resolve only among the caller's member projects and the project comes from the task. `person` must be the caller unless the caller holds the new `timelog.manage` (**403**), and then must be a project member (**400**). | Logging for others needs `timelog.manage`. |
| C-08b | `POST /timelogs/{id}/approve/`, `/reject/` | Anyone with `timelog.approve`, including on their own log. | **403** when the caller is the timelog's person (superusers excepted). | A second approver is needed. |
| C-08c | `POST /versions/{id}/add-to-playlist/` | `Playlist.objects.get` unscoped, errors swallowed (F-H8). | Needs `version.update` **and** `playlist.update`. The playlist must belong to the version's project, else **400** `{"playlist_id": ["Unknown playlist."]}`. Both JSON writes happen in one transaction and nothing is swallowed. | none for valid input |
| C-08d | `POST /playlists/{id}/add-entry/`, `/reorder/` | Entries stored as sent, including `id`/`item_order` and any `version_id`. | `version_id` must be a version of the playlist's project (**400**). `id` and `item_order` are assigned by the server. `reorder` only arranges entries the playlist already has (**400** `{"entries": ["Unknown entry."]}` otherwise) and renumbers `item_order`; other keys sent in `entries` are ignored. | Clients must not use reorder to edit entries. |
| C-08e | Task create/update, `POST /tasks/bulk-assign/` | `assignee`/`reviewer` any user; bulk-assign checked the wrong project set (F-M3). | Assignee and reviewer must be active members of the task's project (platform admins pass). Bulk-assign checks the assignee against the project of every selected task and changes nothing otherwise (**400**). | none for valid input |
| C-09 | Bodies of custom actions (G2): task `bulk-assign`, `bulk-status`, `bulk-delete`; version `publish`, `add-to-playlist`; timelog `reject`; playlist `add-entry`, `remove-entry`, `reorder`, `share`; review `submit`, `start-review`, `approve`, `reject`, `request-changes`, `close`, `verdict`, `annotations`, `comments`, `notes`, `participant-verdict`; `POST /scheduling/resolve-overbooking/` | Read with `request.data.get(...)`; unknown keys merged into stored JSON or ignored. | Validated by `api/serializers/actions.py` and shown in OpenAPI. Closed bodies reject undeclared keys with **400** `{"<key>": ["Unknown field."]}`. Free-form blobs (publishing info, playlist entries, share settings) type their known keys and keep the rest. `task_ids`/`assignee_id`/`team_id`/`playlist_id` must be UUIDs. A missing `status` on `bulk-status` is now `{"status": ["This field is required."]}` (was `{"detail": "status is required."}`). | Clients sending extra keys to these actions get 400. |
| C-10 | `POST .../bulk-update/` on shots, assets, tasks, sequences, episodes | Items validated by the update serializer only. | Items also pass the reference checks and privileged-value guard of C-06 to C-08; a rejected item reports `invalid`. | none for valid input |

Other changes with no client-visible effect: the unrouted scheduling stub views (events, resources, holidays, leaves) are deleted; `DummySerializer` is gone; `BulkOperationService.bulk_update` takes a `validate` callable instead of importing API serializers; the unused `ProductionEntityModel` base class is deleted (`Project` extends `EntityModel`; no migration).

### Seed (extends C-03)

`timelog.manage` is added to the catalog and to production-admin, vfx-supervisor and org-admin. Re-run `uv run python manage.py init_platform`. The other `timelog.*` codes are still not seeded to any role (see the open note in the P2 report).

### Frontend change list (adds to Phase 1)

4. Stop sending `supervisor_approved`, `is_published`, `is_hero`, `supervisor_verdict`, `is_archived`, `logged_hours` on create/update; call the action. A full PUT that echoes stored values is fine.
5. Approvals (`status: "Approved"`, `client_approved`) through PATCH now need the approve code; show the 403 message.
6. Do not rely on `playlists/{id}/reorder/` to edit entries.
7. Remove unknown keys from the action bodies listed in C-09.

## Phase 3 — services first (WP A4, A6, D4, D5, F2)

Decisions behind this phase: Q17 = **yes** (the generic bulk whitelist in `apps/core` and change tracking in `apps/audit` may change). Q7 (fixed maps or per-project status lists) and Q14 (creator's role) are unanswered; this phase uses the plan's MVP defaults and says so below.

| ID | Endpoint | Before | After | Client impact |
|---|---|---|---|---|
| C-11 | Any change of `status` on Shot, Task, Version, Review, Timelog: `PATCH`/`PUT`, bulk-update, the actions (`approve`, `promote`, review actions, timelog `approve`/`reject`), `archive`/`restore` | Written directly, many places, no record (F-M5). | One service, `StatusService.transition_status`: the move must be allowed by `constants/workflow.py` (**400** `{"status": ["A shot cannot move from 'X' to 'Y'."]}`, or `Unknown status`), the caller needs the code for entering/leaving Approved etc. (**403**), a row is appended to `StatusHistory` and `StatusChanged` is published. Moving to the current status is a no-op. In bulk-update an item that fails reports `invalid`. | Illegal moves now fail (see below). |
| C-11a | `GET /{shots,tasks,versions,reviews,timelogs}/{id}/status-history/` (new) | none | The record's status changes, newest first: `from_status`, `to_status`, `reason`, `actor_id`, `actor_name`, `changed_at`. Needs the entity's `*.view` code and membership. | New endpoint. |
| C-11b | `POST /timelogs/{id}/approve/`, `/reject/` | Any current status. | Approve and reject only from `Submitted` (from `Draft`, `Rejected` or `Approved` they are 400); `Approved` is final. | A second decision on an approved timelog is 400. |
| C-11c | Review actions | Any status to any status. | `Closed` is final; the rest may move among the open statuses and to `Closed`. | Reopening a closed review is 400. |
| C-12 | Every create and update through the API | `created_by`/`updated_by` stayed empty (F-M6). | The services receive the user, so both are set. | none |
| C-12a | `POST /projects/` | Not atomic; the creator was not a member and could not see the project (F-M9). | One transaction: project, the creator's membership (role `Production Admin`, linked to the `production-admin` role when it exists; platform admins got none until CR-100, C-128) and, for episodic projects, `EP101`. A failure leaves nothing. | The creator sees the new project. |
| C-13 | `POST .../bulk-create/` on shots, assets, tasks, sequences, episodes | Items went to `create()` unchecked; the form path accepted every model field (`is_deleted`, `created_by_id` ...); errors returned `str(exc)` (F-H5). | Every item is validated by the entity's create serializer and by the same checks as a single create (episode/sequence chain, same-project references, locked fields, privileged status). The form path only accepts the serializer's writable fields. A rejected item reports `invalid` with the serializer errors. Unexpected failures report `The item could not be created.`; the reason is only logged. | Items that were silently accepted may now be `invalid`. |
| C-14 | `POST /tasks/bulk-status/` | `queryset.update`, no history, always `success: true`. | One transition per task. Response keeps `success` and `updated_count`, adds `failed_count` and `results[]` (`id`, `status` = `updated` / `not_found` / `invalid`, `error`). `success` is `false` when any item failed. | Read `results`. |
| C-14a | `POST /tasks/bulk-assign/` | Looped inline. | Same checks as before (P2), written through `TaskService.assign_task`; response adds `results[]`. | none |
| C-15 | Change log (`apps/audit`) | Shot, Sequence, Asset, Task, Version, Project; foreign-key swaps untracked; JSON columns (e.g. a shot's `pipeline`) showed as changed on every save. | Also Episode, Review, Timelog, ProjectMembership. For production models a changed foreign key (`episode_id`, `assignee_id`, `reviewer_id` ...) appears in `changed_fields`; `created_by`/`updated_by` never do. JSON columns compare in one text form, so unchanged ones no longer log. Other apps are unchanged. | Fewer, more accurate change-log rows. |

### Transition maps (`apps/production/constants/workflow.py`)

* **Shot:** live statuses move freely except the listed restrictions: `Approved` may be entered from any live status and left only to `In Progress`, `Retake`, `On Hold`, `Archived`; `Archived` leaves only to `Not Started` or `In Progress`.
* **Task, Version:** any live status to any other and to `Archived`; `Archived` to `Not Started` or `In Progress`.
* **Review:** open statuses to each other and to `Closed`/`Archived`; `Closed` is final.
* **Timelog:** `Draft` to `Submitted`; `Submitted` to `Approved`, `Rejected` or `Draft`; `Rejected` to `Submitted` or `Draft`; `Approved` is final.
* **Permissions on top of `*.update`:** entering or leaving Approved needs `shot.approve` (shot) or `version.publish` (version); entering Approved, Rejected, Changes Requested, Retake needs `review.approve`; entering Approved or Rejected needs `timelog.approve`.
* The maps are deliberately loose for tasks, versions and live shots until Q7 is answered; tightening them is a change to this one file. Separation of duties (an approver who is also the artist) is **not** enforced yet.

### Frontend change list (adds to Phase 2)

8. Handle `400 {"status": [...]}` for an illegal move and `403` for a missing approve/publish code on status changes.
9. `bulk-status`: read `results` and `failed_count`; `success` can now be `false`.
10. `GET .../status-history/` is available for the five entities.
11. `POST /projects/` makes the caller a member; do not add them again.


## Phase 3 follow-up — workflow fences, separation of duties, timelog rules, role matrix

Decisions: `DECISIONS.md` D-03 to D-08. Migration `0024` (additive): `StatusHistory.override_kind`, `Timelog.adjustment_of`.

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-16 | Status moves (all paths) | Loose maps (P3). | Fenced maps: Approved from Pending Review only and left only to Archived; Archived, Closed (review), Approved (timelog) final; published version frozen; **400** `{"status": [...]}`. `production.status.override` + `override_reason` crosses a fence (400 `override_reason` when the reason is missing); recorded. Bulk never overrides. |
| C-16a | `POST .../{id}/restore/` | Left status "Archived". | Returns the record to the status it had before archiving. |
| C-17 | Approvals of timelogs, reviews, versions | Anyone with the approve code (timelogs: not on own log, superuser excepted). | **403** `separation_of_duties` when the actor produced the work; every path; `production.sod.override` + `override_reason` is the only way through (superuser does not imply it). Actions accept an optional `override_reason` body field. |
| C-17a | `approve` / `reject` actions | A repeated decision was a no-op or an invalid move. | The same status again is **409** (someone else decided first); exactly one history row. |
| C-18 | `POST /timelogs/{id}/reject/` | Reason optional. | `rejection_reason` required (400). |
| C-18a | `PATCH`, `DELETE`, `archive` of an Approved timelog | Allowed. | **409**; correct with a new entry. |
| C-18b | `POST /timelogs/` | none | Optional `adjustment_of` (an approved timelog of the same project and person; non-zero, possibly negative hours). `adjustment_of` appears in timelog responses. |
| C-18c | `GET /timelogs/` and every timelog action | Whole project for `timelog.view`. | Own timelogs for `timelog.view`; the project's with the new `timelog.view_all`. Others' logs are 404. |
| C-19 | `POST /tasks/bulk-status/` | 200, `success`, `updated_count`, `failed_count`, `results[]` with `status`. | 1 to 100 ids; **200** all ok / **207** partial; `results[]` is `id`, `ok`, `error` (`null` / `not_found` / `invalid_transition`); a task the caller cannot reach is `not_found`, like a missing one. |
| C-20 | Role catalog (`init_platform`) | Many enforced codes granted to no role. | See DECISIONS D-07. New codes: `timelog.view_all`, `production.status.override`, `production.sod.override` (the last two granted to nobody). **Re-run `init_platform`.** Existing extra grants are kept. |

Frontend: read `failed_count` / `results` from `bulk-status` and handle 207; the shot and version status selectors must offer only legal moves (see DECISIONS D-03 for the call sites); show 403 `separation_of_duties`; stop editing approved timelogs; use `adjustment_of`.


## Scheduling endpoints (D-09)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-21 | `GET /api/v1/scheduling/capacity/`, `GET /api/v1/scheduling/overbooking/` | Any authenticated user. | Needs `schedule.view` (**403** without). |
| C-21a | `POST /api/v1/scheduling/resolve-overbooking/` | Any authenticated user flagged any resource's bookings. | Needs `schedule.update` (**403**). Flags only bookings of the caller's projects and studio-wide ones. |
| C-21b | `conflicting_events` of an overbooking alert | Titles and project codes of every project's bookings. | Other projects' bookings are listed anonymously (`title` "Booked on another project", `project_code` null); hours and the excess are unchanged. |

Frontend: users without `schedule.view` now get 403 on the scheduling board; the seeded lead-artist and artist roles hold it (re-run `init_platform` on older databases that predate it).

## Codes, frame ranges and shot sequences (D-10, D-11)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-22 | `code` on episode, sequence, shot, asset, task, version (create, update, bulk import) | Any string, unique per project by exact case. | Trimmed and **upper-cased**; unique per project **ignoring case**; whitespace or `/` is a **400**. A duplicate is the same 400 as before. |
| C-22a | `PATCH` shot or asset `code` after the entity has a version | Accepted. | **400** "frozen once a version exists. Use the rename-code action." |
| C-22b | `POST /api/v1/shots/{id}/rename-code/`, `POST /api/v1/assets/{id}/rename-code/` | Did not exist. | Body `{"code": "..."}`; needs `production.code.rename` (**403** without; seeded to production-admin only). Returns the entity. Copies of the code on tasks, versions and reviews follow. |
| C-23 | `frame_in` / `frame_out` (episode, sequence, shot), `start_frame` / `end_frame` (version) | Any numbers. | `out < in` is a **400** on the field. A database check also holds. |
| C-24 | `sequence_code` on shot create/update | Free text. | Read-only: sending it is a **400** ("Use sequence_id."). Still returned. |
| C-24a | `sequence_id` on shot create/update | Did not exist. | Optional; an id or a code of the shot's project (any case); null or "" clears it; an unknown one is a **400**. |
| C-24b | Shot responses | `sequence_code` only. | Also `sequence_id` (null when the shot has no sequence). |
| C-24c | `GET /api/v1/shots/?sequence_id=` | Did not exist. | Filters by id or by code. The existing `sequence_code` filter keeps working. |
| C-24d | `shots_count` on a sequence | Counted by text. | Counts the sequence's live shots by foreign key. |

Frontend change list: send `sequence_id`, never `sequence_code`; expect codes in upper case in every response and form; a rename of a shot/asset code after its first version goes through the rename action; show the field error for out-of-order frame ranges.

Deploy: run `manage.py report_production_data` on each shared database before migrating (0025 refuses on conflicts and says which rows), then `init_platform` to seed `production.code.rename`.

## Sequence episode, archive guard, creator (D-12, D-13, D-14)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-25 | `episode_id` on sequence create/update | Did not exist. | Optional write alias (id or code of an episode of the project). Episodic project: required on create, cannot be cleared; unknown or other-project episode is a **400** "Unknown episode.". Standard project: a non-empty value is a **400**; empty is accepted. |
| C-25a | Sequence responses | No episode. | Also `episode_id` (null on older rows and standard projects). |
| C-25b | `GET /api/v1/sequences/?episode_id=` | Did not exist. | Filters by id or by episode code. |
| C-25c | Shot create/update `episode_id` with a `sequence_id` whose sequence has an episode | Any episode of the project. | A different episode is a **400** ("The episode must be the episode of the sequence."); omitted takes the sequence's. Moving the shot to another sequence moves its episode. |
| C-25d | `PATCH` a sequence's `episode_id` | n/a | Its shots (archived ones too) move to the new episode. |
| C-26 | `DELETE /sequences/{id}/`, `POST /sequences/{id}/archive/`, `/episodes/{id}/` the same | Archived whatever was inside. | **400** while it has live shots (episodes: live sequences or shots), naming them. The row is left unchanged. **Superseded by C-79 (CR-68).** |
| C-26a | `POST /sequences/bulk-archive/`, `/episodes/bulk-archive/` | Every found id archived. | An item with live children reports status `has_children` and counts as failed (`partial_success` true); the other items are archived. **Superseded by C-79 (CR-68).** |
| C-27 | `POST /organizations/projects/{id}/members/` | Platform admins only. | Also the person who created that project, when their role holds `project.update`. Message for others: "Only platform admins or the project's creator may manage project members." (**403**). |

Frontend change list: send `episode_id` when creating a sequence on an episodic project and pick it in the sequence form; read `episode_id` from sequence responses; archive shots before their sequence and sequences before their episode (or handle the 400 / `has_children`); do not send an episode for a sequence of a standard project.

Deploy: run `manage.py report_production_data` after migrating: it now also lists sequences of episodic projects with no episode and shots whose episode differs from their sequence's. Migrations 0028 (column) and 0029 (fill) change no existing shot.

## Derived hours and current version (D-15, D-16)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-28 | `logged_hours` on every task response | A stored number nothing maintained (0 unless seeded or typed before P2). | The sum of the task's **approved** timelogs, two decimals as text as before. |
| C-28a | `pending_hours` on every task response | Did not exist. | The sum of the task's **submitted** timelogs. Read-only. |
| C-28b | `logged_hours` sent on task create/update | **400** when different from the stored value. | **400** when different from the derived value; echoing it is accepted. |
| C-28c | `GET /organizations/projects/{id}/resources` `hours_logged` | Sum of the stored numbers. | Sum of approved timelogs. |
| C-29 | `current_version` on every shot response | A stored text, default "v001", writable. | The latest published version's number, else the latest version's, else "". Read-only. |
| C-29a | `current_version_id` on every shot response | Did not exist. | The id of that version, or null. |
| C-29b | `current_version` sent on shot create/update | Stored as typed. | **400** when different from the derived value; on create "" and "v001" are accepted and ignored. |
| C-29c | `recent_shots[].current_version` of the project dashboard | The stored text. | The derived value; omitted when empty (as before). |

Frontend change list: show `pending_hours` next to `logged_hours` (hours awaiting approval); stop sending `logged_hours` and `current_version`; treat an empty `current_version` as "no versions yet" instead of "v001"; read `current_version_id` to link to the version.

Deploy: run `manage.py report_production_data` and look at "Tasks whose stored hours differ": those numbers will no longer be shown. Nothing is changed in the database by this phase (no migration).

## Scheduling leave requests (D-20)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-30 | `POST /api/v1/scheduling/leaves/` | `status`, `approved_by`, `approved_at`, `total_days` were accepted as sent. | Always Pending; `total_days` computed (inclusive); any decision field or a different `total_days` is a **400**; `end_date` before `start_date` is a **400**. |
| C-30a | `PATCH`/`PUT /leaves/{id}/` | Any field, any state. | **400** unless the leave is Pending; decision fields as above. |
| C-30b | `POST /leaves/{id}/approve/` | Any state, any approver; `approved_at` was the row's last update time. | Pending only (**400** otherwise); the leave's own person gets **403**; `approved_by` / `approved_at` are the actor and now. |
| C-30c | `POST /leaves/{id}/reject/` | Any state; nobody recorded. | Pending only (**400**); own leave **403**; reason required (**400**); records `rejected_by` and `rejected_at`. |
| C-30d | Leave responses | Everyone with `schedule.view` saw `reason`. | Also `rejected_by`, `rejected_at`. `reason` and `rejection_reason` are "" unless the caller is the person it is for, holds `schedule.update`, or is a superuser. |

Frontend change list: treat `status`, the decision fields and `total_days` as read-only on the leave form; do not send them; show the reason only when it comes back non-empty; handle the 403 when a manager decides their own leave and the 400 when a leave was already decided.

## Scheduling visibility (D-21)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-31 | `GET/PATCH/DELETE /api/v1/scheduling/events/...`, `POST .../update-status/` | Every event for any `schedule.view` holder. | Only events the caller may see by `visibility` and project membership; others are a **404**. Lists are narrower. |
| C-31a | `event_title`, `task_title`, `notes` on `/scheduling/schedules/` | Always the real values. | "Booked on another project" and "" when the linked event or task is out of the caller's scope. |
| C-31b | `hourly_rate_usd`, `user_email` on `/scheduling/resources/` (list and detail) | Real values for every `schedule.view` holder. | `null` and "" unless the caller holds `schedule.view_rates`, is a superuser, or is that person. |
| C-31c | New permission code `schedule.view_rates` | n/a | In the catalog; granted to production-admin, vfx-supervisor, org-admin. Run `init_platform`. |

Frontend change list: expect fewer events in the calendar for non-members; show a placeholder when a rate is `null`; hide the cost columns of the resource planner for roles without the code; do not treat "Booked on another project" as a real title.

## Scheduling write checks (D-22)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-32 | `PATCH`/`PUT /scheduling/events/{id}/`, `/scheduling/resources/{id}/` | **500**. | Work; answer with the detail shape. |
| C-32a | `POST /scheduling/events/` | Any `project_id`; an unknown one ignored. | Project must be the caller's (**400** "Unknown project."); end before start is a **400**. |
| C-32b | `POST .../events/{id}/update-status/`, `status` in a `PATCH` | Any text; any move. | Known statuses only; Completed and Cancelled cannot change (**400**). |
| C-32c | `event` / `task` on `/scheduling/schedules/` and `event_id` / `task_id` on `.../resources/{id}/book/` | Any id; titles of foreign tasks came back. | **400** "Unknown event." / "Unknown task." for missing, malformed and out-of-scope alike. |
| C-32d | `POST .../resources/{id}/book/`, `.../block/` | Free-text status; end before start; bad times sometimes a 500. | Status from the booking statuses; end before start and unparseable times are a **400**; nothing stored. |
| C-32e | `POST /scheduling/resources/` | A duplicate code was a **500**; unknown `user_id` / `department_id` / `team_id` were dropped. | Duplicate code **400** (any case); unknown links **400**. |

Frontend change list: edit forms for events and resources can be used; offer only the project the user belongs to; disable status changes out of Completed or Cancelled; show field errors for the new 400s.

## Numbered codes, episode codes, protected history (D-23, D-24)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-33 | `POST /api/v1/<entity>/bulk-create/` items | A missing `code` was "Code is required." | An item with `code_prefix` instead of `code` gets the next number (`SH0010`, `SH0020`, ...) of that series in its project; a bad prefix reports `invalid` for that item only. |
| C-33a | `code` derived on `POST /episodes/` without a code | `EP{season}{episode:02d}`, ambiguous above season 9 or episode 99. | Same for season 0 to 9 and episode 0 to 99; otherwise `EP{season:02d}{episode:03d}`; out of range is a **400** "code is required". |
| C-34 | Deleting a project (hard) with tasks, versions, time logs, reviews or notes; deleting a person with time logged | Everything went with it. | Refused (not reachable through the API, which only archives); the Django admin offers no delete for production rows. |

Frontend change list: bulk import can send `code_prefix` instead of `code`; the episode form may show the 7-character code for seasons above 9; nothing else changes.

## One archive marker (D-25)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-35 | `is_archived` in task, asset, version, playlist and workflow responses | A stored flag. | Derived: true exactly when the row is archived (soft-deleted). Read-only. |
| C-35a | `is_archived` sent on create/update (asset, version, playlist, task) | Accepted as typed (task: 400 when changed). | **400** "Cannot be set directly. Use the archive and restore actions." when different from the current value; echoing it is fine. |
| C-35b | `POST /versions/{id}/archive/`, `POST /workflows/{id}/archive/`, `POST /playlists/{id}/archive/` | Set the flag only; the row stayed in lists. | Soft-delete the row (it leaves default lists). `POST .../restore/` brings it back (a workflow stays inactive; a playlist is "Active"). |
| C-35c | `GET .../?is_archived=true` / `false` (all five lists) | Tasks and versions: filter on the flag. Others: ignored. | Archived / live rows by the soft delete. `true` needs the delete grant for that resource, otherwise empty. |
| C-35d | Existing rows with the flag set and not soft-deleted | Visible in lists. | Soft-deleted by migration 0031: gone from default lists, shown with `is_archived=true`. |

Frontend change list: stop sending `is_archived`; use the archive and restore actions for versions, playlists and workflows; show archived items from `?is_archived=true`; expect archived versions, playlists and workflows to leave the default lists.

## Shot to asset links (D-26)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-36 | `GET /api/v1/shots/{id}/assets/` | Did not exist. | The shot's live asset links: `id`, `shot_id`, `asset_id`, `asset_code`, `asset_name`, `asset_category`, `asset_status`, `thumbnail_url`, `quantity`, `notes`, `created_at`; by asset code, bare array. Needs `shot.view` and `asset.view`. |
| C-36a | `POST /api/v1/shots/{id}/assets/` | Did not exist. | Body `{"asset_id": <id or code>, "quantity": 1, "notes": ""}`; **201** with the link; **400** for an unknown, foreign or archived asset ("Unknown asset."), a repeat link ("already linked"), `quantity` below 1 or an unknown key. Needs `shot.update` and `asset.view`. |
| C-36b | `PATCH`, `DELETE /api/v1/shots/{id}/assets/{asset id or code}/` | Did not exist. | Change quantity or note (200) / unlink (204); **404** if not linked. Needs `shot.update`. |
| C-36c | `GET /api/v1/assets/{id}/shots/` | Did not exist. | The shots using the asset: `id`, `asset_id`, `shot_id`, `shot_code`, `shot_name`, `shot_status`, `quantity`, `notes`, `created_at`. Needs `asset.view` and `shot.view`. |

Frontend change list: a "Assets" tab on the shot and a "Used in" list on the asset can now be built on these; offer only assets of the shot's project; show 400 messages for duplicates and unknown assets; hide the link controls for roles without `shot.update`.

## Task types, templates, asset types, parent assets (D-27)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-37 | `task_type_id` on task create/update; `task_type_id`, `task_type_code`, `task_type_name` in task responses | Did not exist. | Optional catalog task type by id or code (**400** "Unknown task type." for missing or archived; `""` clears). A blank `department` is filled from the type. `null` / `""` on tasks that have none. |
| C-37a | `asset_type_id` on asset create/update; `asset_type_id`, `asset_type_code`, `asset_type_name` in asset responses | Did not exist. | Same pattern ("Unknown asset type."). `category` is unchanged. |
| C-37b | `parent_asset` on asset create/update | Any asset id, even of another project or a loop. | Same project only (**400** "Unknown parent asset."); an asset as its own ancestor is a **400**. |
| C-38 | `GET/POST /api/v1/task-templates/`, `GET/PATCH/PUT/DELETE /api/v1/task-templates/{id}/` | Did not exist. | Template with `scope` ("studio" or "project"), `items[]`; filters `entity_type`, `is_active`, `project_id`, `studio`; paginated like other lists. Studio-wide writes need `tasktemplate.manage_studio` (**403**); a project the caller is not in is a **400** "Unknown project."; a clashing name, unknown or archived task type, a repeated item, a negative bid or an unknown key is a **400**. `DELETE` archives. |
| C-38a | `POST /api/v1/task-templates/{id}/apply/` body `{"project_id"?, "entity_id"}` | Did not exist. | `{"created": [...], "existing": [...]}`; **201** when tasks were created else **200**. **400** for an entity that is missing, archived, of another project or the other kind; a switched-off template; a project other than the template's. Needs `tasktemplate.view` and `task.create`. |
| C-38b | `POST /api/v1/task-templates/{id}/copy-to-project/` body `{"project_id", "name"?}` | Did not exist. | **201** with the copy; **400** on a name clash in the target. Needs `tasktemplate.create`. |
| C-39 | Permission codes `tasktemplate.view|create|update|delete|manage_studio` | Did not exist. | In the catalog; full roles hold all, lead-artist and artist `view`. Run `init_platform`. |

Frontend change list: a task-type picker on the task form (from the masterdata task type catalog) and an asset-type picker on the asset form; a templates screen with studio and project scopes and an "Apply template" button on shots and assets; a "Copy to project" action on studio templates; show the new 400 messages; do not offer a parent from another project.

## What a task is about (D-28)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-40 | `entity_type`, `entity_id` on task create/update (single and bulk) | Free text; anything accepted. | `entity_id` is an id or code of a live shot, asset or sequence of the task's project (**400** "Unknown shot." / "asset" / "sequence" otherwise); unknown `entity_type` is a **400**; an empty `entity_id` makes it a General task. An id with no type means a shot. |
| C-40a | `entity_code`, `entity_name` on task create/update | Free text. | Derived from the linked record; **400** if they disagree with it; ignored when equal. |
| C-40b | `shot_id`, `asset_id`, `sequence_id` in task responses | Did not exist. | The link (null when none, and on older tasks that could not be matched). |
| C-40c | `GET /api/v1/tasks/?shot_id=`, `asset_id=`, `sequence_id=` | Did not exist. | By id or code of the record. |
| C-40d | Existing tasks | Free text only. | Linked by migration 0036 where the text provably names a record of the task's project; the rest unchanged and listed by `report_production_data`. |

Frontend change list: the task form's entity picker must send a real shot, asset or sequence of the task's project (id or code), or nothing for a project-level task; do not send `entity_code` / `entity_name` (or send the record's own); handle the new 400s; read `shot_id` / `asset_id` / `sequence_id` to link to the record; tasks from before may show no link until fixed by hand.

## Versions (D-29)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-41 | `POST /api/v1/versions/` | `version_number` and `code` typed by the client; `version_index` stayed 1. | `version_number` / `version_index` assigned by the server inside the task's (or shot's, or asset's) series, any `version_number` sent is ignored; `code` optional (derived `<entity>_<step>_V###`). A shot and an asset together, or a shot or asset that disagrees with the task's, is a **400**; `entity_*` text that disagrees with the shot or asset is a **400**. A task alone gives the version its shot or asset. |
| C-41a | `version_number` on update | Writable. | Read-only: **400** if changed. |
| C-41b | `POST /versions/{id}/publish/` | Any status; the body's `published_at` was kept. | **400** unless the version is Approved or if already published; sets `published_at` (server time) and `published_by`; both in responses (`published_at`, `published_by_id`). |
| C-41c | `POST /versions/{id}/unpublish/` | Always 200. | **400** if not published; clears `published_at` / `published_by`. |
| C-41d | `PATCH`/`PUT /versions/{id}/` of a published version | Any field. | Only `notes` and `tags` may change (**400** with the field names); echoing current values is accepted. |
| C-41e | `POST /versions/{id}/archive/`, `DELETE /versions/{id}/` of a published version | Allowed. | **400** "Unpublish it first." |
| C-41f | `POST /versions/{id}/promote/` | Set `is_hero`, left the previous hero set. | Demotes the shot's or asset's previous hero in the same transaction; **400** for a version of neither. |
| C-41g | Existing versions | Free numbers. | Migration 0038/0039: numbered per series, project required; refused with a list if it finds a version with both shot and asset, several live heroes on one shot or asset, or no derivable project. |

Frontend change list: stop sending `version_number` (show the server's) and let `code` be blank; handle the new 400s on publish (only approved versions), edit (published versions: notes and tags only) and archive; show `published_at` / `published_by_id`; demote the old hero in the UI after a promote (the server already has).

## Reviews (D-30)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-42 | `GET /api/v1/reviews/`, `/reviews/{id}/` : `versions`, `reviewers`, `comments`, `notes`, `annotations`, `activity` | Stored JSON lists. | Built from rows with the same keys; each entry also has `id`, and comments `author_id`, `parent_id`, `is_resolved`, `resolved_at`, `resolved_by_id`, nested `replies`; participants `legacy_id`; versions `item_id`, `order`, `status`, `code`, `version_number`. |
| C-42a | `POST /reviews/{id}/comments/`, `/notes/`, `/annotations/` | The body named the author. | `author`, `author_name`, `author_role` are **ignored**; the author is the caller, a note's role comes from the membership. Responses carry `author_id`. |
| C-42b | `POST /reviews/{id}/comments/` | No replies. | Optional `parent_id` makes a reply (**400** to a reply, **404** for a comment of another review). |
| C-42c | `POST /reviews/{id}/comments/{cid}/resolve/`, `/reopen/` | Flag on the JSON entry. | Records `resolved_by` and `resolved_at`; **404** for a comment of another review. |
| C-42d | `POST /reviews/{id}/participant-verdict/` | Anyone with `review.update` could record anyone's verdict. | **403** unless the caller is the participant; a participant with no account is answered by a holder of `review.approve`. `participant_id` is the row's id or the old list's id. |
| C-42e | `POST /reviews/{id}/participants/`, `DELETE /reviews/{id}/participants/{pid}/` | Did not exist (the list was filled by seeds only). | Add (`user_id`, `role`) / remove; **400** for a non-member or unknown user (same message) or a repeat. |
| C-42f | `POST /reviews/{id}/versions/`, `DELETE /reviews/{id}/versions/{version_id}/` | Did not exist. | Add (`version_id`: id or code in the review's project) / remove; **400** for an unknown or repeated version. |
| C-42g | `POST /projects/{id}/notes/` | `author_name`, `author_role`, `author_avatar` taken from the body. | The caller's own name and membership role; avatar cleared. |
| C-42h | Existing reviews | JSON lists. | Converted by migration 0041 (entries it cannot read are skipped and printed; the JSON stays). |

Frontend change list: stop sending author names and roles; offer participants and versions from the new endpoints; a participant's verdict button belongs to that participant only; show who resolved a comment; read `reviewers[].id` as the row id (the old string id is in `legacy_id` and still accepted).

## Asset archive and playlists (D-31)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-43 | `DELETE /assets/{id}/`, `POST /assets/{id}/archive/`, `POST /assets/bulk-archive/` | Archived an asset whatever used it. | **400** while live shots use it ("... is still used by N shots. Unlink it from them first."); bulk reports `has_children` for that item. |
| C-43a | `entries` in playlist responses | Stored JSON. | Built from rows: `id`, `version_id`, `version_number`, `item_order`, the client's extra keys, and `legacy_id`. |
| C-43b | `POST /playlists/` with `entries` | Stored as sent. | Each entry's `version_id` must be a version of the playlist's project (**400** and nothing created otherwise). |
| C-43c | `PATCH`/`PUT /playlists/{id}/` with `entries` | Replaced the list. | **400** unless it equals the stored list; use `add-entry`, `remove-entry`, `reorder`. |
| C-43d | `POST /playlists/{id}/reorder/` | Replaced the list with the listed entries (unlisted ones were deleted). | Listed first, unlisted follow; **400** for an unknown, foreign or repeated id. |
| C-43e | `entry_id` / entry `id` in `remove-entry` and `reorder` | The JSON entry's id. | The row id, or the old id (`legacy_id`). |
| C-43f | `share_settings` on playlist create/update | Any JSON. | Known keys typed (**400** on a wrong type); other keys pass through. |
| C-43g | Existing playlists | JSON entries. | Converted by migration 0043 (entries it cannot read are skipped and printed; the JSON stays). |

Frontend change list: handle the new 400 when archiving an asset that shots use (offer to unlink); stop sending `entries` on playlist `PATCH`; do not rely on reorder to remove entries (use `remove-entry`); entry ids are now row ids (the old string still works).

## Contract phase (D-32)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-44 | All responses and filters naming `sequence_code`, `current_version`, `logged_hours`, `is_archived`, review `versions` / `reviewers` / `comments` / `notes` / `annotations` / `activity`, playlist `entries` | Read from legacy columns or JSON (already derived since D-15, D-16, D-25, D-30, D-31). | **Unchanged** for clients: the same fields, read from the sequence, the timelogs, the versions, the soft delete and the row tables. Shots with no sequence show `sequence_code: ""`; a shot whose old `sequence_code` text matched no sequence is refused by migration 0044 until fixed. |

## Frontend sync follow-up (CR-13, CR-14)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-45 | `POST /projects/{id}/archive/`, `POST /shows/{id}/archive/` | **403 for everyone**, superusers included: `archive` was missing from the viewsets' `permission_map`, so `HasPermission` failed closed. `DELETE` already archived. | Needs `project.delete` / `show.delete`, the same as `DELETE` and as episodes and sequences. `check-existence` / `existence-check` on projects and shows stay unmapped (403): the viewsets do not implement them, and mapping them would answer 500. |
| C-46 | `POST /timelogs/`, `PATCH /timelogs/{id}/` (`duration_hours`) | An ordinary entry accepted zero or negative hours. | **400** unless the entry is an adjustment (`adjustment_of` set): an ordinary entry's hours must be greater than zero (also when omitted on create); an adjustment may be negative but never zero (also on update). |
| C-47 | `POST /media/{id}/archive/`, `POST /reviews/{id}/archive/` | **403 for everyone** (CR-15): `archive` was missing from both viewsets' `permission_map`. `DELETE` already archived. | Media needs `media.update` (as versions and playlists); reviews need `review.delete` (as `DELETE`). |
| C-48 | `POST /reviews/` (`status`) | Any text was stored as the status of a new review. | **400** unless `Pending Review` (or omitted): a review moves through the workflow by its actions. |
| C-49 | `POST /reviews/{id}/comments/` | An empty comment was stored. | **400** `{"text": ["A comment needs some text."]}` when neither `text` nor `comment` (blank counts as empty) says anything. Comments on a Closed review are still accepted (D-30). |
| C-50 | `POST /reviews/{id}/verdict/`, `POST /reviews/{id}/participant-verdict/` (`verdict`) | Any text was stored as a verdict. | **400** unless one of `Pending Review`, `Approved`, `Rejected`, `Changes Requested`, `Retake`. |

Frontend change list: none required by this phase. (Earlier phases' lists still apply.)

## Frontend sync follow-up (CR-34)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-51 | `POST` / `PATCH` / `PUT /shots/`, `/assets/` and their `bulk-create` and `bulk-update` items (`assigned_artist`) | Any existing user was accepted as the assigned artist, a member of the project or not. A task's assignee already had to be a member. | **400** `{"assigned_artist": ["Unknown user."]}` unless the user is an active member of the record's project (platform administrators pass, as for tasks). Only a **new** artist is checked: a write that leaves the stored artist alone, or sends them back, still goes through, so a record whose artist has left the project can still be edited; `null` unassigns. |

Frontend change list: none required (the screens already offer project members only).

## Frontend sync follow-up (CR-35)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-52 | `POST` / `PATCH /shots/bulk-update/`, and the assets, episodes and sequences routes (each item) | An item `{"id": X, "data": {...}}` was answered `updated` and **changed nothing** (only fields written beside the id were read). An item with no field the entity could change was also answered `updated`. | The fields are read from beside the id **and** from `data` (the wrapped ones win). An item with nothing to change is `invalid`: `{"non_field_errors": ["The item has no field that can be updated."]}`. |

Frontend change list: none required (the typed `bulkUpdate` already sends fields beside the id).


## Phase 25 — a member bound to a show (CR-36)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-53 | `POST /api/organizations/projects/{id}/members/` (`show`) | A `show` or `show_id` in the body was **ignored without an error**: the membership could not be bound to a show through the API (only the `assign_shows` command could). | `show` is accepted. Omitted: the member's binding is left as it is (a new member belongs to the whole project). `null`: released to the whole project (`scope` back to `PROJECT`). A show id: bound to that show (`scope: "SHOW"`). An id that is not a live show **of this project** (unknown, deleted, or another project's, or not an id) is **400** `{"show": ["Unknown show."]}` and nothing changes. Applies on create, on re-adding an existing member and on restoring a deleted one (a restored member without a `show` comes back to the whole project). |
| C-53 | `GET` / `POST /api/organizations/projects/{id}/members/` (rows) | The rows carried `scope` but not the show. | Rows add read-only `show_id` (null for the whole project) and `show_code` (`""` for the whole project). `/auth/me` already returned `show_id` and `scope`. |

Unchanged and relied on: the members routes need **full** project access (`ProjectScopedAPIView._has_access`), so a member bound to a show (or a department) gets 404 on them: they can neither list members nor widen anyone's binding or their own. Managing members is still limited to superusers, global admins and the project's creator.

Frontend change list: `ProjectMember` type gains `show_id` and `show_code`; `addMember` accepts `show`; the members panel gets a Show picker and column.

## Phase 26 — a member by id (CR-37)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-54 | `PATCH /api/organizations/projects/{id}/members/{member_id}/` | No such route (404). A member could only be changed by adding them again, which also wrote `status` (default `active`) and replaced `roles` with the one `role`. | **New.** Body, every field optional and only what is sent changes: `role`, `roles`, `role_id`, `status` (`active`, `on_leave`, `terminated`, `suspended`; case-insensitive), `show` (`null` releases to the whole project, an id binds; another project's or a deleted show is `400 {"show": ["Unknown show."]}`), `department` and `department_id` (text a task's department is matched against, case-insensitively; blank clears). A `role` without `roles` also sets `roles` to `[role]`, so the change shows; an unknown `role_id` is `400 {"role_id": ["Unknown role."]}`. An empty body, or only fields that are not editable (`user`, `project`, `vendor_id`, `client_id`), is `400 {"non_field_errors": ["Nothing to update."]}`. Answers `200` with the member row. |
| C-54 | `DELETE /api/organizations/projects/{id}/members/{member_id}/` | No such route (404). A member could not be removed. | **New.** `204`, a soft delete: the member loses the project at once (access needs `status = active` and not deleted) and is no longer listed; adding the user again restores the same row. What they were assigned (shots, assets, tasks) is left as it was. |
| C-54 | both | | `{member_id}` is the membership `id` that the member rows carry. A member of another project, an unknown id and a removed member are `404`. Same privilege as adding: superuser, global admin, or the project's creator (`403` otherwise). A member narrowed to a show or a department gets `404` (full project access is required), as on every members route. Any other method is refused by the permission layer (`403`, CR-06). |
| C-54 | both (own membership) | | Nobody may take **their own** membership off the project: `DELETE`, or a `PATCH` setting `status` to anything but `active`, is `400 {"detail": "You cannot take your own membership off the project."}` (for a platform administrator too). Their other fields, and `status: "active"`, are allowed. |
| C-54 | `POST …/members/` | (unchanged) | Unchanged: it still adds, or re-adds with the side effects above. Use `PATCH` to edit. |

Frontend change list: the members panel gets a status select, a Remove action and a Department field; the show picker moves from "add again with the member's own values" to `PATCH`, which deletes `setMemberShow`'s workaround.

## CR-38 — adding a member who is already one

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-55 | `POST /api/organizations/projects/{id}/members/` (person already a member) | What the request left out was overwritten by a default: `status` became `active` (a suspended, on-leave or terminated member could open the project again), `role` became `Artist` and `roles` became `[role]` (a Lead was demoted), `scope` became `PROJECT`. | Only what the request names changes. A body with only the person (`user_id`, `userId` or `email`) changes nothing and answers `200` with the member as they are. A `role` replaces the role and the roles (as before); `roles` replace the roles; a `status` sets the status; a `scope` sets the scope; a `show` is as in C-53. |
| C-55 | the same (new person) | `active`, `Artist`, `["Artist"]`, `PROJECT` by default. | Unchanged: the defaults are applied when the row is made (`201`). |
| C-55 | the same (removed person added again) | The row was restored fresh. | Unchanged: restored as an active `Artist` unless the request names more. |
| C-55 | the same (a blank `role`, `status` or `scope`) | Counted as the default. | Counts as not named. |

A caller that relied on "add again reactivates them" must send `"status": "active"`, or use `PATCH …/members/{member_id}/` (C-54).

## CR-42 — a project's vendors

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-56 | `POST /api/v1/projects/`, `PATCH`/`PUT /api/v1/projects/{id}/` (`vendor_ids`) | Any JSON was stored as sent: ids that name no vendor, objects, numbers, the same id twice. | A list of vendor UUIDs, each a vendor that exists and is not deleted, each once, stored as strings in the order given; an empty list clears them. Otherwise `400` with one message per bad id under `vendor_ids` (`Unknown vendor: <id>`, `Vendor listed twice: <id>`; a value that is not a UUID gets DRF's per-index `{"0": ["Must be a valid UUID."]}`) and nothing is stored. |
| C-56 | the same (`vendor_names`) | Stored as sent; it did not follow the ids. | Read-only: ignored on write (no error). |
| C-56 | every project read (list, detail, write responses) | `vendor_names` was what the last client wrote. | The names of the vendors in `vendor_ids`, in that order, read from the vendors: a rename shows at once; a deleted vendor, or an older stored id that is not a vendor, is skipped (its id stays in `vendor_ids` until the next write). A page of projects reads all its vendors in one query. External members still see neither field (`EXTERNAL_HIDDEN_FIELDS`). |

A client that edits the vendors of a project whose list holds a vendor deleted since must send the list without it (the old id is refused like any unknown one). Evidence: `docs/sync/samples/production/_vendor_ids_flow.json` (before) and `_vendor_ids_cr42_flow.json` (after).


## CR-46 to CR-48 — episodic gating and bulk create/update

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-57 | `POST .../bulk-update/`, `bulk-archive/`, `bulk-restore/`, `bulk-create/` (`action: recover`), `check-existence/` on episodes, sequences, shots, assets, tasks (CR-46) | Rows resolved by project membership only: a member narrowed to a show or department, or an external member, could update, archive, restore or recover rows the single routes answer 404 for; bulk update skipped the show and episode checks (a 500 on some inputs); an existence answer gave the id of an unseen row. | Rows resolve inside the single route's queryset: an out-of-reach id is `not_found` and the row is unchanged. Bulk update runs the single update's checks (a bad show or episode is a per-row `invalid`, not a 500). Bulk create files rows under the caller's show like a single create. `exists` / `soft_deleted` answers keep the code but drop `id` and `deleted_at` for a row the caller cannot see. |
| C-58 | `GET/PATCH/PUT /api/v1/episodes/{id}/`, `GET /api/v1/episodes/`, `archive/`, `restore/`, `archived/`, the bulk routes (CR-47) | A standard project's episodes were listed and editable. | Only episodes of episodic projects are served: a standard project's episode is **404** (`not_found` in bulk) and absent from lists. `POST /api/v1/episodes/` on a standard project stays **400** `{"project": ["Episodes can only be created on episodic projects."]}`. No row is deleted (`report_production_data` lists them). |
| C-59 | Shot create/update, single and bulk (CR-47) | A shot of a standard project could be given an episode. | **400** `{"episode_id": ["Episodes are not used on standard projects."]}` (bulk: the row is `invalid`); an empty value clears it. Sequences already had this rule. |
| C-60 | `POST .../bulk-create/`, `POST/PATCH .../bulk-update/` on episodes, sequences, shots, assets, tasks (CR-48) | No dry run; always per-row partial success; no limit. | Body flags `dry_run` and `atomic` (booleans, default false; anything else **400** `{"<flag>": ["Must be true or false."]}`). `dry_run: true` runs every check and write and rolls them back. `atomic: true` stores nothing when any row fails. The answer keeps every key and adds `dry_run`, `atomic`, `committed` (false for a dry run or a rolled-back batch; then a created row has `id: null` and no `entity`) and `errors: [{row, field, message}]`, one entry per message of each refused row (`row` = the item's `index`; `field` null for a whole-row reason; the row's `error` is unchanged). More than **500** items is **400** `{"items": ["At most 500 items per request."]}` whatever the flags. |
| C-61 | `POST/PATCH .../bulk-update/` (CR-48) | Items named their row by `id`; any writable field of the update serializer could be sent. | An item names its row by `id` or by `code` within `project_id` (the item's or the body's; id or code of the project). A code with no project is `invalid` `{"project_id": ["Needed to match a row by code."]}`; an unknown project, code or out-of-reach row is `not_found`; an id with a code of another row is `invalid` `{"code": ["The id and the code name different rows."]}`; an id outside the named project is `not_found`. `code` and `project_id` are keys, not changes. A writable field outside the viewset's `bulk_update_fields` refuses the row: `{"<field>": ["This field cannot be changed in bulk."]}` (e.g. `show_id`, `client_approved`, `vendor_id`, `entity_id`, `metadata`, a `code` inside `data`). Episodes: name, description, status, season and episode number, frames, air and delivery date. Sequences: name, description, status, episode, frames, department, tags. Shots: name, description, status, sequence, episode, frames, handles, assigned artist. Assets: name, description, status, asset type, category, department, team, assigned artist, software, file format, tags. Tasks: title, description, status, assignee, reviewer, due date, priority, estimated hours, department, task type, team, software, tags. |
| C-62 | the bulk-create / bulk-update routes (CR-48) | Per-row `ChangeLog` only. | Also one `AuditLog` per committed batch that stored at least one row: `action` `import` (create) or `update`, `target_type` the entity, `target_id` the `operation_id`, `project_id` when the batch touched one project, `metadata` `{operation, operation_id, atomic, project_ids, counts}`. None for a dry run or a rolled-back batch. |

Clients that renamed rows or moved them to another show through `bulk-update` get a per-row 400 and use the single routes (`rename-code`, `PATCH`). Evidence: `docs/sync/samples/production/_bulk_cr48_flow.json`, captured by `docs/sync/tools/test_capture_bulk_cr48.py`; tests `apps/production/tests/security/test_bulk_scope_parity.py`, `test_cr47_episodic_gating.py`, `test_cr48_bulk_operations.py`.

## CR-49 — new codes start with the project code; a new shot needs a sequence

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-63 | `POST /api/v1/{episodes,sequences,shots,assets,tasks}/` and the same routes' `bulk-create/` (single and bulk items alike; `dry_run` and `atomic` report it too) | Any code without spaces or slashes. | The code must start with the project's code and an underscore, any case (stored upper case): in project `TST`, `TST_SQ0010`. Otherwise **400** `{"code": ["Codes in project TST start with TST_."]}` (bulk: the row is `invalid`, `errors` carries `{row, field: "code", message}`). The prefix alone is refused. The prefix counts towards the model's code length (the serializer's own limit, e.g. a shot's 30 characters: too long is **400** `{"code": ["Ensure this field has no more than 30 characters."]}`). Not checked: update (`PATCH`/`PUT`), `rename-code`, bulk update by code, recovery (`action: recover`), `check-existence`, versions, and records made by services (a task from a template, seeds). |
| C-64 | an episode left without `code` (made from season and episode number); bulk create with `code_prefix` | `EP101`; `SH0010`, `SH0020`, … | The server-made code carries the prefix too: `TST_EP101`; `TST_SH0010`, `TST_SH0020`, … (the series is counted on the full `TST_SH`; a `code_prefix` given with the project's already, `TST_SH`, is not doubled). |
| C-65 | `POST /api/v1/shots/` and `shots/bulk-create/` (D-11 / Q3 superseded for create) | A shot could be created without a sequence. | **400** `{"sequence_id": ["A shot needs a sequence."]}` when none is given (or `""`); reported together with the episode errors of the chain (a new shot with neither lists both). An unknown or foreign sequence keeps its own 400 (`Unknown sequence for the selected project.`). Update is unchanged: a shot without a sequence can be edited, and `sequence_id: ""` still clears one. |

Clients that created records with bare codes or sequence-less shots (scripts, importers, the old Bulk screens) now get these 400s. The React app already sends prefixed codes and a sequence (`frontend/src/modules/production/codePrefix.ts`). `report_production_data` lists, as information, how many live records have the prefix and which shots have no sequence. Evidence: `docs/sync/backend-cr-49-verification.md`.

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-66 | `GET /api/v1/shots/`, `archived/` (CR-50) | No way to list the shots that belong to no sequence. | Optional query parameter `has_sequence`: `false` lists shots with no sequence, `true` the ones that have one; absent, empty or not a boolean is no filter. It combines with every other filter and keeps the list's own narrowing; nothing is written. |
| C-67 | `GET /api/v1/projects/{id}/dashboard/` and `GET /api/organizations/projects/{project}/dashboard` (CR-53) | Every delivery figure for anyone who may read the project (`project.view`), including the delivery cards with the client's name (`recipient`). | The delivery figures follow `delivery.view`, the code of the nested deliveries route. Without it: `deliveries` = `{total: 0, upcoming: 0, delivered: 0, late: 0, items: []}`, `summary.{total,upcoming,delivered,late}_deliveries` = 0, `schedule.next_deadline` is never a delivery, `schedule.is_delayed` does not count late deliveries, and `activity` has no `DeliveryPackage` rows. The shape is unchanged; `project.client_name` stays (it is the project's own field). Seeded roles: the artist has no `delivery.view` (D-07). |
| C-68 | `GET /api/v1/projects/{id}/statistics/` and `GET /api/organizations/projects/{project}/summary/` `counts` (CR-54) | `deliveries` counted the project's deliveries for anyone who may read the project (`project.view`). | `deliveries` follows `delivery.view`, as the dashboard does (C-67): without it the count is 0. Every other count and the shape are unchanged. |
| C-69 | Every project response: `GET /api/v1/projects/` and `{id}/`, the summary's `project`, both dashboards' `project`, and the answers to `POST /api/v1/projects/`, `PATCH`/`PUT {id}/` (CR-55) | `budget_usd` was returned to every internal member, and anyone with `project.create`/`project.update` could write it. | `budget_usd` is read and written only with `project.view_budget` (seeded: production-admin, org-admin; platform-admin holds the whole catalog). Without it the field is **left out** of every project response (never blanked), and a create or update that names `budget_usd`, whatever its value, is **403** `{"detail": "Setting budget_usd requires project.view_budget.", "error": {"code": "permission_denied", "request_id": …}}` and saves nothing. A write that leaves the field out is unchanged. External members never see it (unchanged). |

## Review pipeline RP-5 — review media (C-RP-19 to C-RP-22)

The full contracts are `docs/review-pipeline/CONTRACTS.md` C-RP-19 to C-RP-22; the decision record is `docs/adr/ADR-0040-review-media-processing.md`. Production's side:

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-70 | `POST /api/v1/versions/{id}/review-media/` (multipart `file`), `GET` the same | — | Upload a movie or still (`version.update`, or the version's artist holding `version.create` since RP-10, C-RP-26; the version in reach): 202 with the queued row; 409 `review_media_disabled` while `REVIEW_MEDIA_ENABLED` is off, 409 `review_media_busy` while a job of the version is in flight, 400 on `file` for a refused file. `GET` lists the version's rows, newest first, as a bare array (`version.view`). |
| C-71 | `POST /api/v1/review-media/{id}/retry/`, `DELETE /api/v1/review-media/{id}/` | — | Retry a `failed` row with fewer than 3 attempts (202); remove a `ready` row (204, files deleted, row kept as `removed`). Both `version.update`, or the version's artist holding `version.create` (RP-10, C-RP-26); a row of a version out of reach is a 404. |
| C-72 | Every version response (`GET versions/`, `{id}/`, the project-scoped versions list, and the answers of `publish`, `unpublish`, `promote`, `add-to-playlist`) | — | Two more keys: `review_media` (the ready row with signed links, or `null`) and `review_media_job` (the newest queued, processing or failed row, or `null`). |
| C-73 | `GET /api/v1/review-media/{id}/{proxy,thumbnail,filmstrip}/?token=` | — | No header needed: the signed token names the user, the row and the output. 404 for anything that is not a live link of an active user who still reads the version and a `ready` row. Fixed content type, `nosniff`, a CSP sandbox, `no-store`, a single `Range`. |

Evidence: `docs/sync/samples/production/_review_media_flow.json` (captured with a real ffmpeg by `docs/sync/tools/test_capture_review_media.py`), `docs/review-pipeline/rp-5-verification.md`.

Later review-pipeline phases extend these routes in `docs/review-pipeline/CONTRACTS.md`: image sequences and burn-ins (RP-12, C-RP-31 to C-RP-33), and remaking a copy, `POST review-media/{id}/remake/`, with a project's `GET projects/{id}/review-copies/` and `POST projects/{id}/review-copies/remake/` (RP-14, C-RP-37, C-RP-38; every review-media row gains `remake_of`), and colour management (RP-15, C-RP-39, C-RP-40: the project's `review_view` and `review_look`, a checked `color_space`, `GET review-media/colour/`, an upload's `color_space`, the probe's `ocio` and `colour_skipped`, the copies count's `colour_out_of_date`; [ADR-0041](../adr/ADR-0041-review-colour-management.md)).

## CR-60 — a project's client and vendors, and only those on its records

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-74 | `POST /api/v1/projects/`, `PATCH`/`PUT /api/v1/projects/{id}/` (`client_id`, `client_name`) | `client_id` was any text up to 50 characters (a code, a UUID, anything); `client_name` was written as sent, and in practice left blank. | `client_id` is a live client's UUID, or blank for none: otherwise **400** `{"client_id": ["Unknown client."]}` (a code included) and nothing is stored. `client_name` is read-only, the client's name written by the server with the id (a value sent for it is ignored). Reads are unchanged in shape; external members still see neither (`EXTERNAL_HIDDEN_FIELDS`). |
| C-75 | `PATCH`/`PUT /api/v1/projects/{id}/` (changing `client_id`, dropping from `vendor_ids`) | Any change was stored. | Changing or clearing the client, or leaving a vendor out of `vendor_ids`, is **400** while a live record of the project still names the old one: `{"client_id": ["<client> is still the client of N deliveries and M members."]}`, `{"vendor_ids": ["<vendor> is still the vendor of N tasks and M members."]}` (one message per vendor). A record names it by UUID or by code, ignoring case. Records are never rewritten. |
| C-76 | `POST /api/v1/tasks/`, `PATCH`/`PUT /api/v1/tasks/{id}/`, `tasks/bulk-create/` (`vendor_id`, `vendor_name`, `vendor_code`) | All three were free text, stored as sent. | `vendor_id` must be one of the task's project's `vendor_ids` (its UUID): otherwise **400** `{"vendor_id": ["This vendor is not on the project."]}` (bulk: that item). The server then writes `vendor_name` and `vendor_code` from the vendor; what a client sends for those two is ignored. Blank clears all three. An update that leaves `vendor_id` out, or sends the stored value back, is not checked again, so a task whose vendor has left the project can still be edited. `bulk-update` still refuses `vendor_id` (C-61). |
| C-77 | `POST /api/organizations/projects/{id}/members/` (`client_id`, `vendor_id`) | Free text, stored as sent; it makes the member external (`selectors/external_scope.py`). | `client_id` must be the project's client and `vendor_id` one of its `vendor_ids` (UUIDs): otherwise **400** `{"client_id": ["This client is not the project's client."]}` or `{"vendor_id": ["This vendor is not on the project."]}` and nobody is added. Stored as the UUID. Blank names nothing (as before, an add never clears). |
| C-78 | `PATCH /api/organizations/projects/{id}/members/{member_id}/` (`client_id`, `vendor_id`) | Not editable (C-54: "Nothing to update."). | Editable, with the C-77 checks. Blank clears, which makes the member internal again. |

Migration `production.0019_cr60_project_partners` (data only, not reversed): each project's `client_id` is resolved by UUID or code to a live client and stored as its UUID with `client_name`; a project with no client takes the one client its deliveries and members all name (several different ones: left blank and counted); `vendor_ids` gains the live vendors its tasks and members name, after the ones already listed. Values that name nothing live are left as they are and counted in the migration's output. Evidence: `docs/sync/samples/production/_project_partners_cr60_flow.json` (`docs/sync/tools/test_capture_project_partners_cr60.py`); tests `apps/production/tests/test_cr60_project_partners.py`.

## CR-68 — archiving takes everything under a record along; the Archived items page (D-44)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-79 | `DELETE` / `POST …/archive/` / `…/bulk-archive/` of episodes, sequences, shots, assets, tasks, versions | A sequence or episode with live children was a **400** (`has_children` in bulk); a shot, asset or task was archived alone. | **200** (204 for `DELETE`): the record and every live row under it are archived (D-44 lists the tree). Responses unchanged. An asset used by live shots and a published version on its own are still a **400**. |
| C-80 | `POST …/restore/` and `…/bulk-restore/` of the same | Restored the row alone. | Restores the row and what its archive took along, not rows archived on their own before. **400** `{"detail": ["Restore SQ010 first."]}` while its parent is archived (bulk: status `blocked`, counted as failed); **400** when a row archived with it clashes with a live one. |
| C-81 | `GET /api/v1/production/archive/` | Did not exist. | `production.purge`. Paginated rows `{type, id, code, name, project_id, project_code, project_name, deleted_at, deleted_by_name, archived_with: {type, id, code} \| null}`, newest first, every project. Filters `type` (project, episode, sequence, shot, asset, task), `project_id`, `search` (code or name), `archived_with` (`self`, default: archived on their own; `any`). **403** without the code. |
| C-82 | `POST /api/v1/production/archive/restore/` `{type, id}` | Did not exist. | `production.purge`. C-80's restore, then the status out of Archived. **200** `{type, id, code}`; **400** as C-80 or "This record is not archived."; **404** unknown. |
| C-83 | `POST /api/v1/production/archive/purge/` `{type, id, dry_run}` | Did not exist. | `production.purge`. Permanently deletes an archived record and everything under it (D-44). **200** `{dry_run, total, counts: {"production.Shot": 24, …}}`; with `dry_run` nothing is deleted and the counts are the same. **400** "Archive it first." for a live record; **404** unknown. |

`archive_batch_id` is not in any response (no production serializer lists all fields). Migration `production.0020_cr68_archive_batch` adds the nullable column; no data change. Permission `production.purge` (`init_platform`, platform-admin only).

## CR-69 — the dashboard's Velocity Trend

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-84 | `GET /api/v1/projects/{id}/dashboard/` and `GET /api/organizations/projects/{project}/dashboard` | No time series; the frontend's Velocity Trend tab said history was unavailable. | Adds `velocity: {weeks: [{week_start, completed}] × 12, since}`: per Monday week (server `TIME_ZONE`), the distinct live tasks moved to approved/completed/done in `production.StatusHistory`, not counting a move from `Archived` or from a finished status; `since` is the project's earliest task status change or `null`. Same permission as the rest of the dashboard (C-67); every other field unchanged. |

## CR-70 — an approved time log stays editable (D-45)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-85 | `PATCH`/`PUT /api/v1/timelogs/{id}/` of an Approved timelog (replaces C-18a for edits) | **409** "An approved timelog is final…" for everyone. | **200** for its person and for holders of `timelog.approve` (both also need `timelog.update`); **403** "Editing someone else's approved timelog requires timelog.approve." for anyone else. It stays Approved, with the same `approved_by_id` and `approved_at`; the task's `logged_hours` follow at once. A `status` other than Approved is still **400**, and the hours rules of CR-14 still hold. `DELETE` is still **409** (new text). |

## CR-52 — files on a record (D-46)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-86 | `GET /api/v1/core/attachments/` (and the bare-array `/api/v1/attachments/`) | The caller's own uploads. | The same without `entity_id`. With `?entity_type=&entity_id=` (`Version`, `Review`, `Shot`, `Asset`, `Task`): every file of that record, if the caller may open it, else an empty list. Rows gain `entity_type`, `entity_id` and `created_by_name`. |
| C-87 | `POST /api/v1/core/attachments/`, `PATCH`/`PUT …/{id}/` | No record. | Optional `entity_type` + `entity_id`, together. A record that does not exist, is archived or is out of reach: **400** `{"entity_id": ["Unknown shot."]}`. `PATCH`/`PUT` of a file the caller sees but did not upload: **403**. |
| C-88 | `GET`/`DELETE …/{id}/`, `GET …/{id}/download/` | The uploader only (404 for others). | Whoever may open the record reads and downloads; `DELETE` needs to be the uploader or hold `file.delete` (**403**). Not in reach: **404**, the uploader included. |

Superusers see, edit and delete every file, as before. Migration `core.0003_cr52_attachment_record` adds the two columns and an index; no data change. Permission `file.delete` (`init_platform`).

## CR-71 — approving, reopening and grouping tasks (D-47)

| ID | Endpoint | Before | After |
|---|---|---|---|
| C-89 | A task moving to, or created as, `Approved` (`PATCH`/`PUT`, `bulk-update`, `POST`, `bulk-create`) | `task.update` (or `task.create`). | Also `task.approve`, else **403** `transition_not_permitted`; **403** `separation_of_duties` for someone who worked on it (a move, not a create). Per row in the bulk routes. |
| C-90 | `POST /api/v1/tasks/bulk-status/` | `error` is `not_found` or `invalid_transition`. | Also `not_permitted`: the caller sees the task and may not approve it. |
| C-91 | `POST /api/v1/tasks/{id}/reopen/` `{reason}` | 404. | **200**, the task, now `Retake`. `task.approve` (**403**); `reason` required, 500 characters, no other key (**400**); a task that is not `Approved` is **400** `invalid_transition`. |
| C-92 | `POST /api/v1/tasks/{id}/restore/` | The task came back `In Progress`. | It comes back with the status it had; `Not Started` when that is not known. |
| C-93 | `GET /api/v1/tasks/type-status/?entity_type=Shot\|Asset&entity_ids=a,b` | 404. | `{results: [{entity_id, types: [{task_type_id, task_type_code, task_type_name, status, total, approved}]}]}`, 1 to 100 ids, `task.view`. Rows in the order asked; no row for an id without a task the caller can open. Types by name, tasks without a type last (null type fields). `status` is the first that fits: any Retake → Retake; all Approved → Approved; all Approved or Pending Review → Pending Review; all Not Started → Not Started; else In Progress. |

The approval roll-up: `docs/review-pipeline/CONTRACTS.md`, C-RP-15. Permission `task.approve` (`init_platform`). No migration.

## CR-72: dailies (D-48)

| ID | Route | Before | After |
|---|---|---|---|
| C-94 | `POST /api/v1/versions/{id}/decision/` `{decision, note, frame_number, parts}` | 404. | **200** `{version, tasks: [{id, code, status, moved}], note_ids}`. `decision` is `approve`, `retake` or `keep_going`; `note` up to 5,000 characters, required for a retake; `parts` up to 20 task ids, retake of the task's newest version only; no other key (**400**). **409** `status_conflict` when the version is not in Pending Review. **403** without the codes of D-48, for one's own work, for a note without `note.create`, or when the caller cannot open the version's task. A part that is not a task of the same shot or asset and type is a **400** on `parts`. Nothing changes on any refusal. |
| C-95 | `POST /api/v1/tasks/{id}/submit/` (multipart `file`, `notes`, `color_space`) | 404. | **202**, the new version: Pending Review, the caller as artist, its review copy queued; the task is in Pending Review. `task.update` and `version.create`, the task's assignee only (**403**); a refused file is a **400** on `file`; an approved task is **400** `invalid_transition`; **409** `review_media_disabled`. Nothing is left behind on any refusal. |
| C-96 | Events `StatusChanged`, `NoteCreated` | | `quiet`: true when nobody is to be notified of that move or note. |

No migration or permission code. nginx's large-upload location also covers `tasks/{id}/submit/`.

## CR-73: a deleted project's records (D-49)

| ID | Route | Before | After |
|---|---|---|---|
| C-97 | Every production list, detail, edit and bulk route, except projects and time logs | Records of a deleted project were listed, opened and changed. | They are not listed and answer **404** (`not_found` in a bulk answer), for administrators too, until the project is restored. |

## CR-74: a deleted project's deliveries, files and schedules (D-50)

| ID | Route | Before | After |
|---|---|---|---|
| C-98 | `deliveries/`, `scheduling/milestones/`, `publishing/` (jobs), `publishing/files/`, `publishing/path-templates/`, `task-templates/`, `scheduling/events/`, and their detail, edit and action routes; the inbox | Records of a deleted project were listed, opened and changed, by members and administrators. | They are not listed and answer **404**, for administrators too, until the project is restored; their notifications leave the inbox. Registering a file or creating a job on a deleted project's version is **400** `version_id`. |

No migration, setting or permission code.

## CR-75: a default reviewer per task type (D-51)

| ID | Route | Before | After |
|---|---|---|---|
| C-99 | `GET projects/{id}/default-reviewers/` | Did not exist. | `{rules: [{id, task_type_id, task_type_name, reviewer: {id, name}}], supervisor: {id, name} \| null}` for anyone who may open the project (`project.view`); `task_type_id` null is the rule for every other type; `supervisor` is the project's supervisor only when they would fit. **404** for an external (vendor, client) member and on a deleted project. |
| C-100 | `PUT projects/{id}/default-reviewers/` | Did not exist. | Body `{rules: [{task_type_id: id or code or null, reviewer_id}]}`, at most 200; replaces every rule and answers as C-99. Needs `project.update` (**403**). A refused rule is **400** `rules: {index: [message]}` (unknown task type, a second rule for one type, a reviewer who does not fit) and nothing changes. |
| C-101 | `POST projects/{id}/default-reviewers/apply/` | Did not exist. | Body `{dry_run: bool}` (default false). Fills the empty reviewer of the project's live tasks that are not approved or archived; answers `{dry_run, updated, left_empty, by_reviewer: [{reviewer: {id, name}, tasks}]}`. Needs `project.update`. |
| C-102 | `POST tasks/`, Bulk add, applying a task template; `POST tasks/{id}/submit/` | A task's `reviewer` stayed empty unless sent. | An empty reviewer is filled from C-99's rules, then the supervisor; the assignee is never their own reviewer. A sent reviewer wins. |

Migration `production.0021`. No setting or permission code.

## CR-76: statuses stay in step (D-52)

| ID | Route | Before | After |
|---|---|---|---|
| C-103 | `POST shots/{id}/reopen/` `{reason}` | 404. | **200** the shot (detail), now **Retake**, `supervisor_approved` false; the reason is in its status history. Needs `shot.approve` (**403**). **400** on `status` when the shot is not approved; **400** on `reason` when it is missing or blank (up to 500 characters). Its tasks and versions keep their status. |
| C-104 | Every move of a task out of Approved to a working status (`tasks/{id}/reopen/`, `versions/{id}/decision/` `parts`, a `PATCH` with `override_reason`) | The task's approved shot or asset stayed Approved. | The approved shot and asset are **Retake** in the same transaction, with a status-history row "Task {code} reopened"; a shot's `supervisor_approved` is false. |
| C-105 | `PATCH versions/{id}/` `{status}` on a task's newest version in Pending Review, to `Approved`, `Retake` or `In Progress` | The version moved alone (the roll-up approved the task only with the project's switch on and `task.approve`). | Made as C-94's `approve`, `retake` or `keep_going` without a note: the task moves with it. Approving needs `task.approve` (**403** "Approving a version with a task requires task.approve."), and a version one produced is **403**. Sending back needs `task.update`. Answers the version as before. Other versions, statuses and bulk updates are unchanged. |

No migration, setting or permission code.


## CR-77: submit a sequence or a render on studio storage (D-53)

| ID | Route | Before | After |
|---|---|---|---|
| C-106 | `POST tasks/{id}/submit/` (multipart or JSON) | `file` required (400 on `file` without it). | Exactly one source: `file`; or `name`, `extension`, `first_frame`, `last_frame` (a sequence); or `path` with `first_frame` and `last_frame` for a frame pattern (a render in the project's review folder). None or more than one: **400** `detail` "Give a file, a sequence, or a path in the project's review folder."; a file with a frame range: **400** on `first_frame`; a sequence missing a field: **400** on each missing field. `notes` and `color_space` apply to all three. **202** the version (detail) in Pending Review, with the task moved and an empty reviewer filled (C-97/CR-75). For a sequence, `review_media_job` is the opened row (`kind` `sequence`, `status` `uploading`): its frames go to `POST review-media/{id}/frames/` and `POST review-media/{id}/complete/` (C-RP-31). A refused sequence or path is a **400** on the field the version page's route names, with nothing made. |
| C-107 | `POST tasks/{id}/submit/` `{path, first_frame?, last_frame?}` | Not offered. | The copy is queued from the render in the project's review folder (C-RP-48): `review_media_job` has `source` `storage_path` and `status` `queued`. No answer names a directory. A project without a review folder: **400** on `path`. |

No migration, setting or permission code.

## CR-78: the parts of a split task (D-54)

| ID | Route | Before | After |
|---|---|---|---|
| C-108 | `POST tasks/`, `POST tasks/bulk-create/`, `PATCH`/`PUT tasks/{id}/` `{split_from}` | Not offered. | `split_from`: a task id, or `null` to clear it (update). **400** on `split_from` with "Unknown task." for a malformed id, or a task that does not exist or the caller cannot open; "That task is archived."; "That task is a part of another task. Name the task it was split from."; "A task cannot be a part of itself."; "This task has parts, so it cannot be a part of another task."; or, for another project, shot, asset, sequence or type, "A part must be in the same project, on the same shot, asset or sequence, and of the same task type as the task it was split from." A task with parts whose type or shot, asset or sequence changes: **400** on `task_type_id` or `entity_id`, "This task has parts: it keeps its shot, asset or sequence and its task type." `bulk-update` refuses the field (not bulk updatable). |
| C-109 | Every task response (list, detail, create, update, `reopen`) | — | Adds `split_from_id` (uuid or null), `split_from_code` (string or null) and `parts_count` (the live parts the caller can open). `GET tasks/?split_from=<id>` lists a task's parts; a malformed id gives none. |
| C-110 | `GET tasks/type-status/` | One entry per task type; every task without a type in one entry with the type fields null. | Each entry adds `group_task_id` and `group_name`: null for a typed entry; for tasks without a type, one entry per main task (a typeless task and its parts), named after it. Typed entries first, by name, then the typeless ones by name. |

Migration `production.0022` (the column, and the links of the parts split before it). No setting or permission code.

## CR-79: approving a task closes its open notes (D-55)

| ID | Route | Before | After |
|---|---|---|---|
| C-111 | Every route that moves a task to Approved: `POST versions/{id}/decision/` (`approve`), `PATCH versions/{id}/` (the version menu, C-105), `PATCH`/`PUT tasks/{id}/`, `POST tasks/bulk-update/`, `POST tasks/bulk-status/` | The task's notes kept their status. | The task's live threads (`GET …/notes/?task_id=<id>`) that were Open or Addressed answer `status: "Closed"`, with `addressed_by`/`addressed_at` unchanged. No `note_status` notice is sent for them. Responses of the routes themselves are unchanged. A restore to Approved and a task already Approved change no note. |

No migration, setting or permission code.

## CR-80: deleting a project frees the people booked on it (D-56)

| ID | Route | Before | After |
|---|---|---|---|
| C-112 | `DELETE projects/{id}/`, `POST projects/{id}/archive/`; `POST projects/{id}/restore/`, `POST production/archive/restore/` and `…/purge/` with `type: "project"` | The project's bookings stayed live: they counted in `scheduling/capacity/`, `scheduling/overbooking/` and the resource weeks, and a booking in their time was refused with 409 `booking_overlap`. | A delete takes out of `scheduling/schedules/` (and every capacity figure) the project's bookings that end after it, by task or event; their time can be booked. A restore brings them back, except one whose time is now taken (it stays out). The purge's counts add `scheduling.ResourceSchedule` for the bookings it deletes. Responses of the routes themselves are unchanged. |

Migration `scheduling.0002` (the column). No setting or permission code.

## CR-81: an artist changes only their own tasks, and never sends one back (D-57)

| ID | Route | Before | After |
|---|---|---|---|
| C-113 | `PATCH`/`PUT tasks/{id}/`, `POST tasks/bulk-update/`, `POST tasks/bulk-status/`, `POST tasks/{id}/archive/`, `…/restore/`, `tasks/bulk-archive/`, `tasks/bulk-restore/`, `tasks/bulk-assign/` | With `task.update` alone, any task the caller could open: every field, archive, restore, assign, and Retake. | Without `task.create`: another person's or an unassigned task is 403 `not_your_task` (`bulk-update`: that row's error; `bulk-status`: `not_permitted`); a field other than `status` on one's own task is 403 `status_only` with the fields named; archive, restore, bulk-archive, bulk-restore and bulk-assign are 403 `planning_only`. For everyone, a task's move into Retake needs `version.update` (403 `transition_not_permitted`, or `not_permitted` in `bulk-status`); creating a task in Retake likewise. |

No migration, setting or permission code.

## CR-82: a task names the folder its artist works in (D-58)

| ID | Route | Before | After |
|---|---|---|---|
| C-114 | `GET`/`PATCH`/`PUT projects/{id}/`, `GET tasks/{id}/` | A project named no work folder; a task's detail was its list row. | Projects carry `work_root` and `work_folder` (blank = off), read by every member but external ones, written with `project.update`: a root that is not an active storage root, a pattern with an unknown or non-code token or that makes no safe relative folder, or one field without the other, is 400 on that field. `GET tasks/{id}/` adds `work_path` (`{"linux", "windows", "mac"}`, `""` where the root names no path; `null` when off, the root is inactive or gone, a code is missing on the task, or for an external member); lists, writes and bulk routes leave it out. |

One migration (`production.0023`, two blank columns). No setting or permission code.

## CR-83: sorting by priority puts the most urgent first (D-59)

| ID | Route | Before | After |
|---|---|---|---|
| C-115 | `GET tasks/?ordering=priority`, `GET /api/organizations/projects/{id}/notes/?ordering=priority` | Ordered as text: Critical, High, Low, Medium (`-priority` the reverse). | Ordered by urgency: Critical, High, Medium, Low (`-priority` the reverse); another value last; ties follow the next term. Values, filtering and responses unchanged. |

No migration, setting or permission code.

## CR-84: Submit for review finds the newest render on studio storage (D-60)

| ID | Route | Before | After |
|---|---|---|---|
| C-116 | `GET`/`PATCH`/`PUT projects/{id}/`, `GET tasks/{id}/renders/` (new) | No route listed a folder on studio storage; the artist typed a render's path. | Projects carry `render_folder` (blank = off), a pattern of codes under the review folder, shown and written with the review folder (`project.update`; 400 on `render_folder` for a token other than a code or an unsafe folder). `GET tasks/{id}/renders/` (assignee with `task.update` and `version.create`; another caller 403 `not_your_task`): `{"available", "truncated", "renders": [{"path", "name", "kind": "movie"\|"still"\|"sequence", "first_frame", "last_frame", "frames", "missing", "modified_at"}]}`, the newest first, at most 10, `path` relative to the review folder (`%0Nd` for a sequence). |

One migration (`production.0024`, one blank column). No setting or permission code.

## CR-85: a daily summary of your work (D-61)

| ID | Route | Before | After |
|---|---|---|---|
| C-117 | `GET`/`PUT notifications/preferences/`, `GET notifications/summary/` (new) | Preferences were `{muted_kinds, mutable_kinds}` and a `PUT` replaced `muted_kinds`; nothing was sent outside StudioHub (Q-RP-7). | Preferences add `daily_summary` (false until set); a `PUT` takes `muted_kinds`, `daily_summary` or both, an empty one is 400. `GET notifications/summary/` (any signed-in user, their own): `{"date", "came_back": [{"type": "task"\|"version", "id", "code", "project_code", "status", "at"}], "notes", "due": [{"id", "code", "project_code", "due_date", "status"}], "to_review"}`. Beat `notifications.daily_summary` e-mails it to those who turned it on (D-61). |

One migration (`notifications.0005`, two columns on the preferences table). No setting or permission code; the beat entry is new.


## CR-86: a lead passes checked work on (D-62)

| ID | Route | Before | After |
|---|---|---|---|
| C-118 | `GET versions/`, `GET versions/{id}/`, `POST versions/{id}/check/` (new), `GET notifications/` | Nothing on a version said a lead had looked at it; handing the task to the supervisor was a plain reviewer change nobody was told about. | Versions carry `checked_by_id`, `checked_by_name`, `checked_at`; `?checked=true\|false` filters. `POST versions/{id}/check/ {note?, frame_number?, reviewer_id?}` (`version.update`) answers the version (as `GET versions/{id}/`): the task's reviewer becomes `reviewer_id` or the project's supervisor, the note an open project note on the task, and the receiver gets a `version_checked` row (not mutable). 400 `no_approver`/on `version`, 403 `own_work`, 409 `status_conflict`/`already_checked` (D-62). |

Two migrations (`production.0025`, two nullable columns on the versions table; `notifications.0006`, the new kind in the choices). No setting or permission code.

## CR-87: approving a shot is the supervisor's, after its tasks (D-63)

| ID | Route | Before | After |
|---|---|---|---|
| C-119 | `POST shots/{id}/approve/`, `POST shots/{id}/reopen/`, `PATCH shots/{id}/` (`status: Approved`), `init_platform` | The lead-artist role held `shot.approve`; a shot was approved whatever its tasks. | Lead-artist no longer holds `shot.approve` (withdrawn by `init_platform`): their approve and reopen are 403. Any move of a shot to Approved is 409 `tasks_open` while a live task of it is not Approved, naming up to 10 codes (D-63). |

No migration; run `init_platform` after deploying.

## CR-88: approving time in one action (D-64)

| ID | Route | Before | After |
|---|---|---|---|
| C-120 | `POST timelogs/bulk-approve/` (new), `GET notifications/` | Time was approved one log per request (`POST timelogs/{id}/approve/`), and the person was not told. | `{"ids": [...]}` (1 to 500, distinct; 400 otherwise), `timelog.approve`: answers `{"approved": [ids], "skipped": [{"id", "reason": "own_time"\|"not_submitted"\|"not_found"}]}`. One `time_approved` row per person and project (`data`: `count`, `hours`), mutable, target the newest log's task (D-64). |

One migration (`notifications.0007`, the kinds `time_approved` and `dailies_notes` in the choices). No setting or permission code.

## CR-89: needs attention (D-65)

| ID | Route | Before | After |
|---|---|---|---|
| C-121 | `GET projects/{id}/attention/` (new) | 404. | `project.view` + `task.view` + `version.view`; `?waiting_days=&retakes=` (1 to 30, default 3; 400 otherwise). Answers `{"waiting_days", "retakes_at_least", "waiting": {"total", "results": [{"id", "code", "task_id", "task_code", "reviewer_id", "reviewer_name", "artist_id", "artist_name", "waiting_since", "days"}]}, "retakes": {"total", "results": [{"id", "code", "status", "link_code", "assignee_id", "assignee_name", "count", "last_retake"}]}, "overdue": {"total", "results": [{"id", "code", "status", "link_code", "assignee_id", "assignee_name", "due_date", "days_late"}]}, "next_milestone": {"id", "name", "due_date"}\|null}`, 50 rows at most per list, in the caller's reach (D-65). |

No migration, setting or permission code.

## CR-90: one summary per Dailies session (D-66)

| ID | Route | Before | After |
|---|---|---|---|
| C-122 | `POST versions/{id}/decision/`, `POST playlists/{id}/send-notes/` (new), `GET playlists/{id}/`, `GET notifications/` | One notice per decision; a playlist kept nothing about a session. | The decision takes `playlist_id` (a playlist in reach listing the version; 400 on `playlist_id` otherwise): its per-decision notices are held. `send-notes` (`playlist.view` + `version.update`; who decided in it, or `playlist.update`; 403 otherwise) answers `{"decisions", "people"}` and writes one `dailies_notes` row per person (`data`: `playlist_id`, `playlist_name`, `items`: `[{"version_id", "version_code", "task_id", "task_code", "decision", "note", "frame_number"}]`), not mutable. The playlist's detail adds `notes_waiting`. Beat `production.send_session_notes` sends sessions idle for an hour (D-66). |

One migration (`production.0026`, the table `production_sessiondecision`). No setting or permission code; the beat entry is new.

## CR-91: the daily summary for leads and reviewers (D-67)

| ID | Route | Before | After |
|---|---|---|---|
| C-123 | `GET notifications/summary/`, the daily summary e-mail | The summary named the person's own work only, and the review queue as a count. | Adds `team_overdue: {"total", "results": [{"id", "code", "project_code", "assignee_id", "assignee_name", "due_date", "status"}]}` (10 at most) and `review_waiting: {"oldest_since", "over_days"}`. The e-mail adds "Late in your team" (codes, no names) and the queue's age (D-67). |

No migration, setting or permission code.

## CR-92: a narrowed member lists the members of their department (D-68)

| ID | Route | Before | After |
|---|---|---|---|
| C-124 | `GET projects/{id}/members/` (also `/api/organizations/projects/{id}/members/`) | 404 to every member whose membership names a department or a show, as for an unknown project. | 200 to such an internal member with `project.view`: `{"count", "results"}` with the same row fields, limited to the active, internal members sharing the caller's department (name in any case, or id) and show. Whole-project members, administrators: every member, as before. External, inactive and unknown callers: 404, as before. `POST` and the by-id routes: unchanged (whole-project access). |

No migration, setting or permission code.


## CR-93: My Reviews (D-69)

| ID | Route | Before | After |
|---|---|---|---|
| C-125 | `GET versions/` (list and detail) | `to_review` took only `mine`; no filter by the task's department; a version named its task's code and title only. | `to_review=none`: Pending Review versions on a live, not archived task with no reviewer, in the caller's reach (any other value is still 400 on the field). `task_department=<name>`: the task's department, case ignored; a version without a task never matches. Every version adds `task_department` (`""`), `task_reviewer_id` (`null`) and `task_reviewer_name` (`""`), empty without a task or reviewer and when the caller could not open the task (C-RP-61). |

No migration, setting or permission code.

## CR-94: review routing by department and by asset or shot (D-70)

| ID | Route | Before | After |
|---|---|---|---|
| C-126 | `GET`/`POST`/`PATCH projects/`, `GET`/`PUT projects/{id}/default-reviewers/`, `POST versions/{id}/check/`, `POST tasks/{id}/submit/` | One supervisor per project; a default-reviewer rule named a task type or none; Pass to supervisor always reached `supervisor`; a submit with no reviewer told nobody. | Projects read `cg_supervisor_id` and `cg_supervisor_name` (left out for external members, as the supervisor is) and take `cg_supervisor` on create and update. A rule reads `department` (`null` without one) and is written with `department`; naming a task type and a department is 400, a second rule for a department (any case) is 400. `GET default-reviewers/` adds `cg_supervisor` (the person, or `null` when they could not stand in). A task without a reviewer gets the rule for its type, its department, every other task, then for an asset's task the CG supervisor, then the supervisor. A check without `reviewer_id` on an asset's task reaches the CG supervisor when there is one. A submit that leaves the task without a reviewer gives the coordinator, CG supervisor and supervisor a mutable `review_unrouted` notice on the version. |

Migrations `production.0027` (two blank columns, the rules' constraints) and `notifications.0008` (the kind). No permission code.

## CR-95: the summary of one project (D-71)

| ID | Route | Before | After |
|---|---|---|---|
| C-127 | `GET notifications/summary/` | Every section covered every project the caller can reach. | Takes `project` (a UUID, optional): every section (`came_back`, `notes`, `due`, `to_review`, `review_waiting`, `team_overdue`) is of that project only. Left out or empty: as before. A project the caller can't see, or one that doesn't exist: the empty summary, 200. A value that isn't a UUID: 400 on `project`. The answer's keys are unchanged. The daily e-mail still covers every project. |

No migration, no permission code.

## CR-100: whoever creates a project is a member of it (D-72)

| ID | Route | Before | After |
|---|---|---|---|
| C-128 | `POST projects/` | The creator became a member, except a superuser or a holder of a role of ADMIN priority. | Every creator becomes a member ("Production Admin", `PROJECT`, `active`). The response is unchanged; `GET /auth/me/` then lists the membership. |

Migration `production.0028`, data only: the creators of existing projects who had no membership row there. No permission code.

## CR-101: administrators by role see every project (D-73)

| ID | Route | Before | After |
|---|---|---|---|
| C-129 | `GET`/`PATCH /auth/me/`, and `user` in the answers of `POST /auth/login/` and `POST /auth/mfa/challenge/` | Nothing told an administrator by role from anyone else. | `all_projects` (boolean): the person reaches every project without being a member. |

No migration, no permission code.

## CR-104: figures added up for a question (D-74)

| ID | Route | Before | After |
|---|---|---|---|
| C-130 | `GET analytics/query/` (new) | Hours and retakes could only be had by reading every row. | `measure` (required): `hours` (`timelog.view`), `retakes`, `completed_tasks` (`task.view`), `submitted_versions` (`version.view`). `group_by`: `none` (default), `department`, `person`, `sequence`, `project`, `week`. Filters, all optional: `project`, `person`, `sequence` (UUIDs), `department` (a name, case ignored), `start_date`, `end_date` (both included). By week without dates: the last 12 weeks; 53 at most. 200: `{"measure", "group_by", "unit": "hours"\|"count", "own_only", "filters", "time_zone", "as_of", "since", "total", "groups": [{"id", "label", "value"}], "more"}`; for hours also `pending`, on the answer and each group, and every figure is text with two decimals. Groups: highest first, 100 at most, `more` says how many were left out (still in `total`); weeks in order, empty ones as 0, `id` the Monday. `id` null: rows without a value for the grouping. A sequence's label starts with its project's code unless `project` is given. 400 naming the parameter: unknown, empty, repeated, or an id or department that doesn't exist or isn't in reach. 403: the permission is missing, or `person` is somebody else without `timelog.view_all`. |

No migration, no permission code.
