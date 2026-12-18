# Production decisions

Answers and interim choices for the open questions of `ANALYSIS.md` / `PLAN.md`. Contract-visible effects are in `CONTRACTS.md`. Branch `feature/production-hardening`.

Status: **A** answered by the owner, **I** interim (a default used so work could continue, still open), **O** open.

| ID | Question | Status | Decision |
|---|---|---|---|
| D-01 | Q13: now read-only fields | A | **400** when sent. Echoing the stored value is accepted. Fields with no dedicated action yet (status, pipeline, `client_approved`) are guarded by the approve code instead of locked. |
| D-02 | Q17: touch `apps/core`, `apps/audit` | A | Yes. Done: serializer-based bulk whitelist and a service-kwargs hook in the core bulk mixin; change tracking for Episode, Review, Timelog, ProjectMembership and production foreign keys. |
| D-03 | Q7: status workflow | A (maps) | One table per entity in `apps/production/constants/workflow.py`, tested table-driven (`tests/test_workflow_table.py`). Working states move freely; only the meaningful states are fenced (below). Per-project configurable status lists stay out of scope. |
| D-04 | Separation of duties | A | Implemented in `StatusService` (below). |
| D-05 | Timelog flow | A | Below. |
| D-06 | Q14: creator's role in a new project | A | Decided, see D-14. The creator gets a membership labelled "Production Admin" (platform admins too since D-72); the label grants nothing. The creator may add members to the project they created, if their role holds `project.update`. |
| D-07 | Role-to-code matrix | proposed | Below; seeded by `init_platform`, pinned by `tests/test_permission_matrix.py`. Needs your approval. |
| D-08 | `bulk-status` contract | A | Below. |
| D-09 | Scheduling endpoints | I | Below. |

## D-03 Transition maps

* **Working states** (shot: Not Started, In Progress, Pending Review, Retake, On Hold; task and version: the same without On Hold) move freely among themselves.
* **Approved** is entered from Pending Review only and left only to Archived. Entering or leaving it needs `shot.approve` (shot) or `version.publish` (version).
* **Archived** is left only by the restore bookkeeping, which returns the record to the status it had before (from `StatusHistory`), or Not Started.
* **Review:** Pending Review to Submitted / In Review / Closed; In Review decides (Approved, Rejected, Changes Requested, Retake); Approved goes only to Closed; **Closed is final**. Decisions need `review.approve`.
* **Timelog:** Draft to Submitted; Submitted to Approved, Rejected or Draft; Rejected to Submitted or Draft; **Approved is final**.
* **Published version:** its status is frozen.
* **Corrections:** `production.status.override` plus an `override_reason` lets a caller cross those fences for shot, task, version and review. Never for a timelog. It does not replace the approve codes. It is granted to no seeded role (not even platform-admin), superuser does not imply it, and a scoped API key/token must list it. Every use is a `StatusHistory` row with `override_kind = "status"` and the reason. Bulk endpoints never override.
* **Frontend flows that assumed free movement** (read from `studiohub-react`, not run): the shot status dropdown on `ShotsPage` (`handleStatusChange` offers every status for any shot, so Not Started to Approved now fails); the version status select on `VersionWorkspacePage`; the bulk status action on `TasksPage` (any status for any selection, so Approved from a working state and anything out of Approved or Archived now report `invalid_transition`); the shot pipeline step selector (`handlePipelinePassChange`) is unchanged but approving a step still needs `shot.approve`. No drag-and-drop status change was found. The frontend only types `success` for the bulk endpoints (`TaskService.ts`) and never reads it; `TasksPage` shows its "updated N tasks" notice after any 2xx, so with 207 it will claim success for a partial result until it reads `failed_count` / `results`.

## D-04 Separation of duties

* Approving work you produced is refused with **403** `separation_of_duties` on every path, because the check is in `StatusService` (and in `ReviewService.guard_approval` for verdicts that move no status): the actions, a plain `PATCH` of `status`, `promote`, the review verdict and participant-verdict actions, bulk loops (no bulk endpoint reaches these entities; a test pins that and a service-level loop test covers the rest), and API keys / tokens (the credential acts as its owner).
* **Producers:** timelog: the person and whoever created the entry. Version: its artist, its creator, and the task's assignee now or at any earlier time (read from the change log, so handing the task over before approving does not help). Review: whoever moved it to Submitted, and the producers of what it reviews (version, shot artist, task). The review's creator is **not** a producer: the reviewer who sets a session up is the one who approves it.
* **Applies to:** timelog Approved/Rejected; review Approved (status, verdict, participant verdict); version Approved (status, promote, including promoting an already approved version). Not to shots (not requested).
* **Override:** `production.sod.override` plus an `override_reason`, recorded in `StatusHistory.override_kind = "self_approval"`. Off by default (granted to no role, superuser does not imply it, a scoped credential must list it).
* **Known limit:** the "ever assigned" check reads the change log, which is best effort by design; a task assignee who never appears in it is not caught.

## D-05 Timelogs

**Changed by D-45 (CR-70, 2026-12-07):** an approved log can be edited and stays Approved; the edit **409** below no longer applies.

Approve and reject only from Submitted; Approved is final (a second approval is **409**, an edit, delete or archive of an approved log is **409**); reject requires a reason (kept in the history row and `rejection_reason`); a correction is a new entry with `adjustment_of` pointing at the approved log (same person, same project, non-zero hours, may be negative), which goes through Submitted to Approved like any other.

## D-07 Role-to-code matrix (proposal, seeded)

Least privilege. `timelog.view` shows the caller's own timelogs; `timelog.view_all` shows the project's and is a separate code; `timelog.manage` logs time for others. Existing deployments keep any extra grants they already have: `init_platform` only adds.

| Resource | production-admin, vfx-supervisor, org-admin | lead-artist | artist |
|---|---|---|---|
| project | view create update delete | view | view |
| sequence, episode | view create update delete | view | view |
| shot | view create update delete approve | view update approve | view |
| asset | view create update delete | view create update | view |
| task | view create update delete approve (approve: CR-71, D-47) | view create update | view update (own tasks, status only: CR-81, D-57) |
| timelog | view view_all create update delete approve manage | view view_all create update approve | view create update |
| version | view create update delete publish | view create update publish | view create |
| review | view create update delete approve | view create update | view |
| playlist | view create update delete | view create update | view |
| media | view create update delete | view create update | view create |
| workflow | view create update delete | view | view |
| schedule, track, show, publishing | view create update delete | view | view |
| delivery | view create update delete (and the workflow codes, docs/deliveries/PLAN.md §6) | view | none (docs/sync CR-53) |
| automation | view create update delete | none | none |
| note | create | create | create |
| audit | view | view | none |
| `production.status.override`, `production.sod.override` | none | none | none |

`org-member` holds no production code. `platform-admin` holds the whole catalog except the two opt-in codes.

**CR-53 (2026-11-12, approved by the owner):** artists hold no delivery code; a delivery names the client and records its answer. `init_platform` withdraws `delivery.view` from an existing artist role (`WITHDRAWN_GRANTS`). The project dashboard follows the same code: without `delivery.view` its delivery figures are empty (zero counts, no cards, no delivery as the next deadline, no delivery rows in the activity) and keep their shape. Clients, vendors and contracts need `masterdata.partner.view`, held by production-admin, vfx-supervisor and org-admin, not by leads or artists. Not decided here: a narrower role than "full" for `vfx-supervisor`; deletes for leads; review decisions for leads.

**CR-54 and CR-55 (2026-11-12, approved by the owner):** the project's delivery count (`statistics`, `summary`) follows `delivery.view` as the dashboard does. The project budget (`budget_usd`) has its own code, `project.view_budget`, held by production-admin and org-admin and deliberately not part of the full production set, so the vfx-supervisor reads and writes a project without its budget, as they read contracts without their values (CR-53). It is checked inline (serializers, dashboard, project writes), not through a `permission_map`.

## D-08 `POST /tasks/bulk-status/`

1 to 100 distinct task ids and a `status` (anything else is a 400 for the whole request). **Partial, not all-or-nothing:** each task is its own transaction. **200** when every item succeeded, **207** when at least one did not (including all). `results[]`: `id`, `ok`, `error` (`null`, `not_found` or `invalid_transition`). A task the caller cannot see, may not touch or that does not exist all report the identical `not_found`. Same map as a single update; no override. `success`, `updated_count` and `failed_count` remain for older clients.

## Open

* Q10 of `ANALYSIS.md` / `PLAN.md` (ShotGrid features not wanted): nothing is built that needs it. Q5 and Q6 are decided in D-27. Q1 (hierarchy shape) is answered by what was built: explicit foreign keys per level plus a denormalized `project`. Decided: Q2 (D-12), Q3 and Q15 (D-11), Q4 (D-10), Q9 and Q14 (D-14), Q16 (D-13), Q18 (D-15), Q19 (D-16), Q8 and Q11 and Q12 (D-17 to D-19), Q20 and Q21 (process).
* **Fixed:** the production scheduling endpoints (`capacity`, `overbooking`, `resolve-overbooking`) used to need only a login. See D-09.
* Not looked at: the scheduling app's own viewsets (`/scheduling/events|resources|schedules|leaves|holidays/`) were out of scope; check whether they scope by project.

## D-09 Scheduling endpoints

* `GET /scheduling/capacity/` and `GET /scheduling/overbooking/` need `schedule.view`; `POST /scheduling/resolve-overbooking/` needs `schedule.update`. Any other method is denied.
* **Capacity** is a studio-wide aggregate per department (no names, projects or titles), so it is not narrowed by project.
* **Overbooking:** the excess always counts every booking, so it is true. The bookings listed under an alert are limited to the caller's projects and studio-wide ones (no project); other projects' bookings appear as "Booked on another project" with no project code. Platform admins see all.
* **Resolve** flags only the bookings the caller may see; others stay as they are but still count toward the excess.
* Interim choice: the cut is by project membership. Whether resource planners should see all projects' bookings (a separate code, like `timelog.view_all`) is open. Seeded roles: `schedule.view` for lead-artist and artist, `schedule.update` for the full roles only.

## D-10 Codes and frame ranges (Q4; WP B3, B7)

* **Unique per project, any case.** `sh010` and `SH010` are the same code. A database constraint on `upper(code)` per project backs the checks in the serializers, bulk import and the shot/asset viewset chain, on episode, sequence, shot, asset, task and version. Soft-deleted rows still hold their code.
* **Stored upper-case.** Writes are trimmed and upper-cased. A code containing whitespace or `/` is a 400. Length limits are unchanged. Nothing stricter is imposed (no pattern like `SH\d+`): studios differ, and that needs a decision of its own.
* **Updating a code to the same code in another case** is accepted and keeps the stored value.
* **Shot and asset codes freeze once the entity has a version.** Changing one through the normal update is a 400 ("frozen once a version exists. Use the rename-code action."). Sequences and episodes can be renamed freely; their shots keep pointing at them (see D-11).
* **`POST /shots/{id}/rename-code/` and `/assets/{id}/rename-code/`** need the opt-in code `production.code.rename` (seeded to production-admin only, not held by platform-admin by default). The service locks the row, checks uniqueness, updates the `entity_code` copy on that entity's tasks, versions and reviews, and records the change in the audit log. Renaming is the only way past the freeze.
* **Frame ranges:** `frame_out >= frame_in` for episode, sequence and shot, and `start_frame <= end_frame` (when both are set) for versions, as a database check and as a 400 from the serializers.
* **Existing data.** Migration 0025 refuses, changing nothing, when case-variant duplicates (soft-deleted included) or backwards ranges exist; its message lists them. Run `manage.py report_production_data` first; it reads only.

## D-11 Shot to sequence (Q3, Q15; WP B1)

* **`Shot.sequence` is a foreign key** to `Sequence` (`PROTECT`, nullable). A shot may have no sequence (Q3). A sequence with shots cannot be hard-deleted.
* **`sequence_code` stays** as a service-maintained text copy of `sequence.code` (column kept until the final cleanup; filters, search and the response shape need it). It is no longer writable: sending it is a 400 ("Use sequence_id."). `sequence_id` (an id, or a code of the shot's own project, any case) places a shot; `null` or empty clears it.
* **Renaming a sequence** re-syncs `sequence_code` on its shots in the same transaction.
* **Migration 0027** links each shot to the sequence of its project whose code equals the old text, ignoring case and including soft-deleted sequences. A shot whose text matches nothing keeps `sequence = NULL` and its text (Q15: reported, not failed). The step is idempotent and reversible (reverse does nothing; the text was never removed).
* **Not decided:** the Sequence to Episode link (B2) still waits on Q2.

## D-12 Sequence to episode (Q2; WP B2)

* **`Sequence.episode`** is a nullable foreign key (`PROTECT`). The per-project `workflow_type` switch stays.
* **Episodic project:** a new sequence needs an episode of that project (400 on `episode_id` otherwise; an unknown or other-project episode reads "Unknown episode."). An existing sequence that has none keeps working but cannot be cleared once set, and an update that does not mention the episode leaves it as it is.
* **Standard project:** no episode. Sending one is a 400; an empty value is accepted.
* **A shot follows its sequence's episode.** When the shot's sequence has an episode, an episode that differs is a 400, and an omitted one is taken from the sequence. Moving a shot to another sequence moves its episode. A shot without a sequence keeps its own episode, still required on episodic projects. A sequence with no episode (older rows) leaves the shot's episode alone.
* **Moving a sequence to another episode** moves all its shots (soft-deleted ones included) in the same transaction.
* **Migration 0029** files a sequence of an episodic project under an episode only when all its shots (soft-deleted included) agree on one. Sequences with no shots, with shots in several episodes, or in standard projects stay `NULL`; shots are never touched. `report_production_data` lists the sequences left without an episode, and the shots whose episode differs from their sequence's.
* **Seeds** still create sequences without an episode (the older shape).
* Deliberate departure from "never written directly": a shot's `episode_id` stays writable, because shots with no sequence need it. It is checked against the sequence instead.

## D-13 Archiving a parent (Q16)

**Replaced by D-44 (CR-68, 2026-12-04):** archiving a sequence or an episode is no longer refused; it archives everything inside it. The text below is the decision as it stood before.

* **A sequence with live shots, and an episode with live sequences or shots, cannot be archived.** Single delete and the `archive` action return a 400 naming what is left ("SQ010 still has 3 shots. Archive or move them first."); `bulk-archive` reports that item as `has_children`, counts it as failed and carries on with the rest.
* Archived children do not count. A restore brings back only what was archived: restoring a parent does not restore its children.
* The `archive` action now runs the status change and the delete as one unit, so a refusal no longer leaves the row with status "Archived".
* **Not covered:** archiving a project, shot, asset or task with live children; restoring a child whose parent is archived. Both stay as they were.

## D-14 Creator and project roles (Q9, Q14)

* **Authorization stays global role plus membership (Q9).** `ProjectMembership.role_ref` is still not consulted; no ADR is needed. Membership is visibility.
* **Creator (Q14):** keeps the "Production Admin" membership (display only). The creator, identified by the project's `created_by`, may add members to that project through `POST /organizations/projects/{id}/members/`, in addition to platform admins. The endpoint still needs `project.update`, so a creator whose role lacks it gets a 403. This is the only right the creator record adds; it does not apply to any other project, and it is not inferred from the membership role.
* The label is not varied by the creator's own role: nothing reads it.
* **Not decided:** removing or changing members, and whether a project owner should be a stored role.

## D-15 Task hours (Q18)

* **`logged_hours` is the sum of the task's approved timelogs.** Approved corrections count (they are approved entries, possibly negative). Draft, rejected and soft-deleted entries do not.
* **`pending_hours` (new)** is the sum of the task's submitted timelogs. Approving moves hours from pending to logged at once; there is nothing to refresh.
* Both are **derived on every read** (one subquery per list, no per-row queries); they are not stored. The dashboards that show hours per artist (`/organizations/projects/{id}/resources`) use the same figure.
* Sending `logged_hours` stays a 400 ("Cannot be set directly") unless it equals the derived value, as in D-01. `pending_hours` is read-only.
* **The old `Task.logged_hours` column is no longer read or written.** Before P2 clients could type into it and nothing ever filled it from timelogs, so any non-zero value in an existing database is either a hand-typed number or a seed. Those stop appearing. `report_production_data` lists tasks whose stored number differs from their approved sum, so you can see what will change. The column is dropped in the final cleanup, with `sequence_code`.

## D-16 Shot current version (Q19)

* **`current_version` is the number of the shot's latest published version; with none published, its latest version; with no versions, an empty string.** Archived (`is_archived`) and soft-deleted versions never count. A new `current_version_id` carries the version's id (null if none).
* **"Latest" is the most recently created**, not the highest number: `version_number` and `version_index` are typed by clients and `version_index` is not maintained. Unpublishing the current published version falls back to the next published one, else the latest.
* Derived on every read like D-15. Sending `current_version` is a 400 unless it equals the derived value; on create, an empty value and the old default `v001` are accepted and ignored.
* The project dashboard's recent shots use the same value.
* **Not done:** assets. `Asset.version` and the JSON `versions` list stay as they were; they need their own decision. The stored `Shot.current_version` column is no longer read and goes in the final cleanup.

## D-17 Shot status is set by people (Q8)

* A shot's status is changed by a person through the status workflow (D-03), never computed from its tasks. Nothing in the code sets a shot's status from task changes, and this phase adds nothing that does (checked by search; no test pins the absence).
* A rollup (a shot is "Approved" when its tasks are) needs its own rules: which tasks count, what an extra or cancelled task does, who may override. Decide that when the studio asks for it.

## D-18 JSON blobs on Version and Review are caches (Q11)

* `reviews`, `playlists`, `notes_list`, `activity`, `media_items` and `attachments` on a version, and the like on a review, stay as the frontend-contract shape. They appear in the read serializer only: version create and update accept none of them (verified in the field lists), so a client cannot write them through those endpoints.
* They are not a source of truth: the review, playlist, note and media records are. Do not build features on the blobs; replacing them with relations would change the response shape for no gain in security. Not checked in this phase: what fills them, or whether review serializers behave the same way.
* **Superseded for the version by review-pipeline RP-1** (`docs/review-pipeline/CONTRACTS.md` C-RP-01, C-RP-02): the six version lists are no longer served and `add-to-playlist` no longer writes `playlists`; the columns are dropped by migration 0004.

## D-19 Automation rules (Q12)

* **Project rules** need an `automation.*` code and membership of the rule's project; an out-of-scope rule answers 404 like an unknown id.
* **Global (project-less) rules** are created and seen by platform admins only. A member creating one is a 400. All of this is how the code already works (WP A1) and `tests/security/test_automation_authz.py` pins it.
* **Not added:** a separate permission code for global rules. It would only matter if a role other than platform admin should own them; add it then.

## D-20 Leave requests (scheduling app, `/scheduling/leaves/`)

Found in the review of the scheduling app's own viewsets (see the review notes below); this is the first of the fixes.

* **A request starts Pending and is decided once.** Status, `approved_by`, `approved_at`, `rejected_by`, `rejected_at`, `rejection_reason` and `total_days` cannot be sent: a different value is a 400 ("Cannot be set directly"); echoing the stored value is accepted (as D-01). `total_days` is computed from the dates (both days counted); an end date before the start date is a 400.
* **Edits only while Pending.** Changing a decided request is a 400.
* **Approve and reject** (`schedule.update`) work from Pending only (a 400 otherwise, so an approved leave can no longer be rejected afterwards, nor the reverse), take a row lock and re-read the status inside it (two racing decisions: one wins, the other gets the 400). They record who and when with the real time; rejecting records `rejected_by` / `rejected_at` (new columns, migration 0003) and requires a reason.
* **Nobody decides their own leave** (403), whether they hold the code or not and whatever their role. A resource with no user (a room, a studio) can be decided by anyone with the code. Consequence: a studio with a single manager cannot approve that manager's own leave; a second person with `schedule.update` is needed. There is no override as for timelogs (D-04); add one if that turns out to hurt.
* **Reasons are private.** `reason` and `rejection_reason` are shown to the person the leave is for and to approvers (holders of `schedule.update`, and superusers); everyone else with `schedule.view` gets empty strings. The request itself (who, which dates, type, status) stays visible, because planning needs it.
* **Interim choices, yours to confirm:** "approver" is whoever holds `schedule.update` (the full roles); a dedicated HR or producer code was not added. Artists still cannot request leave: they hold `schedule.view` only, although the create action falls back to the caller's own resource. Whether they should hold `schedule.create` for that, limited to their own resource, is open.

### Review of the scheduling app's own viewsets (item 1 above, item 2 in D-21, items 3 and 4 in D-22: all fixed)

Verified by running the endpoints in the test database, 2026-10-26:

* Events, resources, schedules and leaves are platform-global (no project scoping): any `schedule.view` holder saw a Private event of a project they are not in, every resource's `hourly_rate_usd` and `user_email`, and a booking could link a task of a project the caller is not in (the task title came back).
* `book` stores any `status` text and an end before the start; `update-status` stores any status text and moves Completed back to Scheduled; event create takes any `project_id` without a membership check.
* `PATCH` on an event answers 500 (its update serializer has no `update()`); resources likely the same, not tried.

## D-21 Calendar visibility and pay rates (scheduling app; review item 2)

* **Events follow `visibility`.** `Private`: its creator only. `Team` (the default): the members of its project; an event with no project is visible to everyone who may view the schedule, because an event has no team of its own to narrow it. `Organization` and `Public`: everyone who may view the schedule, whatever the project. The creator always sees their own event; platform admins and superusers see everything, private events included. An event the caller may not see is a 404 on read, edit, delete and `update-status`.
* **Bookings keep the slot, lose the titles.** A `/schedules/` row tied to an event or task the caller may not see shows "Booked on another project" for the title and an empty `notes`; times and resource stay (planning needs them). Same wording as D-09.
* **Pay rates and e-mail need `schedule.view_rates`.** Without it `hourly_rate_usd` is `null` and `user_email` is "" in resource lists and detail. A person always sees their own resource's values. A superuser sees all. The code is seeded to the full roles (production-admin, vfx-supervisor, org-admin; platform-admin holds the whole catalog) and not to lead-artist or artist. Re-run `init_platform` on each database.
* **Interim choices, yours to confirm:** the project-less `Team` events (visible to all) and platform admins reading private events; "Team" has no meaning beyond project membership; whether lead-artists need the rates code to plan their team.
* **Not part of this fix** (items 3 and 4 of the review): creating an event on a project the caller is not in, linking a booking to a foreign task or event on write, unvalidated statuses and times, and the `PATCH` 500s.

## D-22 Checked writes in the scheduling app (review items 3 and 4)

* **References stay in scope.** Booking an event or task (`/schedules/` create and edit, and the `event_id` / `task_id` of `/resources/{id}/book/`) needs an event the caller may see (D-21) and a task of one of their projects (platform admins: any). An unknown id, a malformed one and one out of reach all answer the same 400 ("Unknown event." / "Unknown task."). An event created with a `project_id` needs a project the caller belongs to (platform admins: any); otherwise "Unknown project.", where an unknown project used to be dropped silently.
* **Values are validated.** `book` takes a status from the booking statuses (default Booked), real date-times and a non-negative duration (an end before the start is a 400, here, in `block`, on schedules and on events); a bad payload stores nothing.
* **Event statuses.** Only the five known ones are accepted. **Completed and Cancelled are final**: changing them is a 400, echoing the same status is accepted. The other states move freely. This holds for `update-status` and for a status inside a `PATCH`. The status change takes a row lock. *Interim:* no further transition map (for example Postponed to Completed) was asked for; add one if wanted.
* **Resources.** A duplicate `code` is a 400 in any case, soft-deleted resources included (it used to be a 500 from the database). `user_id`, `department_id` and `team_id` must exist ("Unknown user." and so on) instead of being dropped silently; the same for department and team on edit.
* **The `PATCH`/`PUT` 500s are fixed** for events and resources: their update serializers had no `update()`. Both answer with the detail shape, like reads. An event edit goes through the same status rule; a resource edit cannot change its code or type (as before).
* **Not changed:** overlapping bookings are still allowed (overbooking is reported, not prevented); no transition rules for resources' own status; leave and holiday viewsets other than as in D-20.

## D-23 Numbered codes and the episode code (WP B4, B5)

* **Numbering on request.** In `POST .../bulk-create/` (the flat form, any entity), an item may leave out `code` and send `code_prefix` (for example `"SH"`): its code is the next number of that series in its project, `SH0010`, `SH0020`, ... The first is the next multiple of 10 above the highest number in use with that prefix (any case, soft-deleted rows included); four digits, ten apart. Typed codes and numbered ones can be mixed. The prefix is letters, digits, `_` or `-`, starting with a letter, 20 characters at most; a bad one fails its own items ("The codes could not be numbered; check code_prefix.").
* **Race-free.** A batch with numbered items runs in one transaction that locks the project row, so two batches numbering the same project wait for each other and never get the same code (checked by a concurrency test that fails without the lock). Each item is still its own savepoint: one bad row does not undo the others. Batches without numbered items are unchanged. The step (10) and padding (4) are fixed in this version; the service takes them as arguments if a studio wants other values. The form of bulk-create that wraps items in `action` / `data` does not number.
* **Episode code derivation** (new rows only, when no code is typed): `EP101` for season 1 episode 1 as before; larger numbers use `EP{season:02d}{episode:03d}` (`EP12034`). Seasons up to 9 with episodes up to 99 keep the 5-character form, anything else the 7-character form, so no two pairs can produce the same code (`S1E101` and `S11E01` both used to give `EP1101`). Season above 99 or episode above 999 derive nothing: a code must be typed (400). Existing codes are not touched.
* **Not done from B4/B5:** a format pattern per entity (declined, D-10), reserved ranges.

## D-24 Lifecycle: history is protected (WP B9, partly)

* **Done:** archiving a parent with live children is refused (D-13); restore returns a row to the status it had before it was archived (existing behaviour). Now also: the project foreign key of **Task, Version, Timelog, Review and ProjectNote**, and **Timelog.person**, are `PROTECT`: a project with any of these, and a person with time logged, cannot be hard-deleted (a database-level change of nothing, only Django's delete rule; migration 0030 has no SQL). A project holding only structure (sequences, shots, ...) can still be removed for good.
* **The admin cannot delete production rows.** `has_delete_permission` is false and the bulk delete action is removed for every production admin class, superusers included; archive through the API. This also covers membership, show, editorial and automation records; relax a class if the admin needs it.
* **One archive flag: done in D-25** (it was left out of P6 because it changes what lists show for existing rows).

## D-25 One archive marker: archived means soft-deleted (WP B9, last part)

`is_archived` existed on Task, Asset, Version, Playlist and Workflow with different meanings: Task and Playlist set it together with archiving, Version and Workflow archived by the flag alone (no soft delete, no way back except editing the field), Asset's was a field clients could type. From now on:

* **Archived = soft-deleted.** `archive` soft-deletes (with the status "Archived" where the entity has a status workflow, as before for shots and sequences); `restore` undoes it. The same actions exist on all five. Version and Workflow had flag-only archive actions: those are replaced by the common ones. Side effects kept: an archived playlist is labelled "Archived" and restored as "Active"; an archived workflow is switched off (`is_active` false) and a restored one stays off until re-activated.
* **`is_archived` in responses is derived** from the soft delete and read-only everywhere. Sending it on create or update is a **400** unless it equals the current value (as D-01); the Workflow update form never accepted it, so there a write is ignored.
* **`?is_archived=true`** lists the archived rows (needs the resource's delete grant, as `include_archived`; without it the answer is empty, never the live rows); `?is_archived=false` the live ones. Archived versions no longer count for a shot's current version; they could not be listed or picked before anyway once soft-deleted.
* **Migration 0031 (data).** Rows with the flag set and no soft delete are soft-deleted (`deleted_at` = now, `deleted_by` empty), so the data says what the code now says. Rows already soft-deleted and the column itself are untouched. Reverse does nothing (it cannot tell these rows from properly archived ones); the ids are logged (first 500 per model, event `archive_flag_reconciled`) so they can be restored by hand. **Run `report_production_data` first: "flag only" is the number of rows that will disappear from default lists.** This was built without having seen real numbers (nothing was run outside the test database); the report is the check.
* **The column stays** until the final cleanup (P12), unread and unwritten; the admin lists and filters use `is_deleted` instead. The seed commands still write the old column from mock data, so a seeded "archived" mock row stays live.

## D-26 Which assets a shot uses (WP C1, plan phase P7)

* **A link table with its own data.** `ShotAsset(shot, asset, quantity, notes)`, with the project copied on for scoping and the usual audit columns. At most one **live** link per shot and asset (the database enforces it; the service checks first for a clear message); `quantity` at least 1 (database check). Shot and asset are `PROTECT`: a linked shot or asset cannot be hard-deleted.
* **Same project only.** The asset is named by id or code (any case) inside the shot's own project. One of another project, a missing one, an archived one and a malformed id all answer the same 400 "Unknown asset." Cross-project libraries and variants are not part of this (Q5, plan C3 and C6 are not done).
* **Endpoints.**
  * `GET /shots/{id}/assets/` lists the shot's assets with code, name, category, status, thumbnail, quantity and note; needs `shot.view` and `asset.view`.
  * `POST /shots/{id}/assets/` links one (`asset_id`, optional `quantity` default 1, `notes`); 201; needs `shot.update` and `asset.view`. A second live link of the same pair is a 400.
  * `PATCH /shots/{id}/assets/{asset id or code}/` changes quantity or note; `DELETE` on the same path unlinks (204). Both need `shot.update`. A link that does not exist is a 404.
  * `GET /assets/{id}/shots/` lists the shots that use an asset; needs `asset.view` and `shot.view`.
  * Bodies reject unknown keys. A non-member gets 404 on all of them, like the shot itself.
* **Seeded roles:** artists can read links (they hold both view codes); leads and the full roles can change them (they hold `shot.update`). No new permission code.
* **Unlinking** soft-deletes the row, so linking the same pair again later works and the old row stays as the trail (who unlinked it and when). Archived shots and assets drop out of both lists; their links are not removed. The change log records creating and changing a link; it does not record soft deletes for any model.
* **Not done:** archiving an asset that live shots use is still allowed (plan C5 would warn or block; D-13 covers sequences and episodes only); a count of shots per asset in the asset's own responses; ordering of an asset's shots other than by code.

## D-27 Task types, task templates, asset types and parent assets (Q5, Q6; WP D1, D3, C2, plan phase P8a)

**Q5 (asset variants and libraries): not built.** Assets stay project-only. No variant model and no cross-project library: they would open a second access model to a code base scoped everywhere by project membership. Reuse across shows is a "copy asset into a project" action, to be built when asked. What was done instead:

* **`parent_asset` is checked.** On create and update the parent must be an asset of the same project (a foreign, missing or archived one reads "Unknown parent asset.", as in D-12 style) and an asset cannot be its own ancestor (400 "An asset cannot be its own ancestor."; the walk up stops after 50 steps, so old data holding a loop cannot hang a request). Existing violations are listed by `report_production_data`.
* **`Asset.asset_type`** (new, optional) links an asset to the masterdata asset type catalog. `category` stays as the contract text; the two are independent. Writes take `asset_type_id` (id or code; an unknown or archived entry is a 400 "Unknown asset type."); responses show `asset_type_id`, `asset_type_code`, `asset_type_name`. **Migration 0034** links each asset whose `category` equals the code or name (any case) of exactly one live catalog entry; none or several matching leaves it unlinked. Nothing is guessed, nothing fails; the report counts what is left.

**Q6 (steps and templates).**

* **Steps are the masterdata task type catalog** (`MasterTaskType`); no new step model. `Task.task_type` (new, optional): writes take `task_type_id` (id or code, active entries only, else "Unknown task type."), `""` clears it; responses show `task_type_id`, `task_type_code`, `task_type_name`. Setting a type also fills a blank `department` from the type. **Older tasks keep no type**: their `department` is a department, not a step, and one department has many step types, so no backfill was attempted.
* **Templates** (`/task-templates/`): `TaskTemplate` (name, description, `entity_type` Shot or Asset, `is_active`, optional project) with items (task type, name, order, default bid in hours). No project means a **studio-wide** template, seen by everyone with `tasktemplate.view`; with a project, only that project's members see it. **No inheritance**: a project uses a studio template as it is or copies it (`copy-to-project`) and edits the copy. Names are unique per project and kind (and separately across the studio), ignoring case. An item list is replaced as a whole by `PATCH` with `items`; items that match (type and name) are updated in place, new ones added, missing ones removed.
* **Rights.** New codes `tasktemplate.view|create|update|delete` and `tasktemplate.manage_studio`. Studio-wide templates need `manage_studio` on top of the action's code to create, change or delete. Seeded: the full roles hold all five; lead-artists and artists hold `view`. Run `init_platform`.
* **Applying** (`POST /task-templates/{id}/apply/`, needs `tasktemplate.view` and `task.create`): creates one task per item for a shot or asset (id or code) of a project the caller belongs to; a project template only in its own project. Task code `<entity code>_<type code>` (`_2`, `_3` ... when taken), title = item name, `estimated_hours` = the bid, department from the type, status as any new task. It **skips every task the entity already has with the same type and name** (live ones), so applying twice, or after adding an item, only adds what is missing; the entity row is locked meanwhile, so two applies at once cannot both create a task (the race test fails without the lock). 201 when something was created, 200 when not; the body lists `created` and `existing`. A switched-off template, or one for the other kind of entity, is a 400.
* **Not done:** per-project template overrides that merge, variants, libraries, asset dependencies (C3 to C6), D6 and D7. (D2, the real links on tasks, followed in D-28.)

## D-28 What a task is about: real links (WP D2, plan phase P8b)

* **Three optional links on `Task`: `shot`, `asset`, `sequence`.** At most one is set (database check); none means a General, project-level task. They are `PROTECT`: a shot, asset or sequence with tasks cannot be hard-deleted. The record must belong to the task's own project (the API resolves it inside the project).
* **The write contract does not change shape.** Clients still send `entity_type` (Shot, Asset, Sequence, General) and `entity_id`; `entity_id` is now an **id or a code** (any case) of a live record of that type in the task's project, or the write is a 400 ("Unknown shot." and so on). An id with no type means a shot, as before. **An empty `entity_id` means the task is about no record** (General) whatever type came with it: the model's own default was always "Shot" with no id, so that combination cannot be refused. An unknown type is a 400. A write that does not touch these fields leaves them; a full PUT that sends an older task's own text back unchanged is accepted.
* **`entity_code` and `entity_name` are derived** from the linked record. Sending them is allowed if they agree with it (any case) and a 400 if not ("Derived from the linked shot."); a General task has none to give. The four text columns are copies kept in step on save and remain the only trace on an unlinked task.
* **Responses** add `shot_id`, `asset_id`, `sequence_id` (null when not linked). Filters `shot_id`, `asset_id`, `sequence_id` take an id or a code; `entity_type` and `entity_id` filter the text as before. Applying a template links the tasks it creates.
* **Migrations 0035 (columns, constraint) and 0036 (data).** 0036 links an existing task when it provably names a record of its own project: `entity_id` is a UUID of a record of that kind in the project (archived ones count), or, when it is not a UUID, exactly one record of that kind in the project has the id or the `entity_code` as its code. A UUID of another project, no match, several matches, an unknown type and a task without a project stay unlinked with their text untouched. **It does not refuse**: unlike 0025 it adds no constraint over the old text, so unlinked rows cannot make it fail; `report_production_data` lists them with a reason ("Tasks naming a record they are not linked to"). Reverse does nothing.
* **Effect on older tasks.** An unlinked task keeps working and can be edited as before, except that pointing it at something that does not exist is now a 400.
* **Not done:** a count of tasks per shot or asset in their own responses; moving the text columns out (final cleanup); episode as a link target (nothing in the data model named it).

## D-29 Versions: numbering, what they are about, publishing, the hero (WP E1 to E3, plan phase P9)

* **The server numbers versions (E1).** A series is the versions of a task, or, for versions with no task, of a shot or of an asset. Creating a version locks the series owner (task, shot or asset) and takes the highest `version_index` ever used in the series, soft-deleted versions included, plus one; `version_number` is `v` and the index padded to three digits. Concurrent creates get consecutive numbers (a race test with eight creates fails without the lock). A `version_number` sent on create is **ignored**, not refused: a client's guess is expected to lose races, and a 400 would only force a retry; on update it is read-only (400 if changed, echo fine). Numbers are never reused. The database holds it: unique `(task, index)`, and `(shot, index)` / `(asset, index)` for versions without a task.
* **A blank `code` is derived:** `<entity code>_<task type code or department>_V###`, upper case, `_2`, `_3` ... on a clash in the project. A code that is sent is kept and checked for clashes as before.
* **A version is about a shot or an asset, not both (E2).** Database check. A version made from a task alone takes the task's shot or asset; a shot or asset that disagrees with the task's is a 400, as is a shot on a task about an asset and the reverse. `entity_type` / `entity_id` / `entity_code` / `entity_name` are copies of the shot or asset kept in step on save; sending ones that disagree is a 400. A version linked to nothing keeps free text. **`project` is required** (it was nullable). Shot, asset and task are now `PROTECT`, and cannot be changed by editing the version.
* **Publishing (E3).** `publish` needs an **approved** version (400 otherwise; it does not approve), records `published_at` and `published_by`, and merges the body into `publishing_info` with the server's time (a `published_at` in the body is replaced). Publishing twice is a 400; `unpublish` of an unpublished version is a 400 and clears who and when. **A published version can change only its notes and tags** (400 naming the fields otherwise; a full PUT that echoes the current values is fine); archiving or deleting one is a 400 ("Unpublish it first"). The status fence of D-03 stays.
* **One hero per shot and per asset.** Promoting demotes the previous hero in the same transaction under a lock on the shot or asset (a race test with two promotions fails without the lock); the database allows one live hero per shot and per asset. A version of neither cannot be hero (400). Promotion still approves the version and is still subject to separation of duties (D-04).
* **Migrations 0037 (published_by, published_at), 0038 (data), 0039 (constraints).** 0038 **refuses, changing nothing,** when a version has both a shot and an asset, a shot or asset has several live heroes, or a version has no project that can be derived (its shot, asset and task name none, or different ones), and lists the rows; fix them and migrate again (the report lists the same rows beforehand). Otherwise it fills a missing project from the shot, asset and task when they agree, backfills `published_at` from `publishing_info["published_at"]` when that parses, and numbers each series: `version_index` takes the number in `version_number` when free in its series, and the rest get the next numbers in creation order. `version_number` text is never rewritten, so an old version may show "v002" with index 11. Reverse does nothing.
* **Not done:** hero per department or step (the plan says per shot); `Shot.current_version` stays derived as in D-16 (the hero does not feed it); bulk archive reports any other refusal as `blocked` but versions have no bulk endpoint.

## D-30 Reviews: the parts are rows (WP E4, plan phase P10)

* **Six tables replace the six JSON lists of a review** (`versions`, `reviewers`, `comments`, `notes`, `annotations`, `activity`): `ReviewItem` (a version on the review, in order), `ReviewParticipant` (user, name, role, verdict, notes, time), `ReviewComment` (author, text, frame, timecode, client visibility, tags, resolved at / by, a parent for replies), `ReviewNote`, `ReviewAnnotation`, `ReviewActivity` (append-only). Review responses **rebuild the same JSON shapes from the rows** (D-18 stands: the response shape does not change; each entry gains ids and a few fields, none is removed). The JSON columns stay on `Review` but are neither read nor written; they go in the contract phase (P12).
* **Authors come from the request.** A comment, note or annotation is written by the caller: `author` / `author_name` / `author_role` in the body are accepted (old clients send them) and **ignored**. A note's role is the caller's role on the project membership (empty for someone with none). The same rule applies to project notes (`/projects/{id}/notes/`): name and role are the caller's own, `author_avatar` is cleared. A note created with no user (a seed) keeps what it was given.
* **A verdict belongs to its participant.** `participant-verdict` is accepted only from the participant's own account (**403** otherwise). A participant row with no account (converted from the old list, which named people only by free text) can be answered by someone holding `review.approve`, because nobody else could. The id can be the row's id or the id the old list gave it (`legacy_id`). An approving verdict still goes through separation of duties (D-04). Each verdict adds an activity line (`PARTICIPANT_VERDICT`).
* **Appends cannot be lost.** Each comment, note, annotation or activity line is its own insert (the JSON list was read, appended and rewritten, so two at once kept one). Adding a version takes a lock on the review so positions are distinct (the test fails 4 out of 4 without it). Resolve and reopen record who and when.
* **New endpoints (additive):** `POST /reviews/{id}/participants/` (`user_id`, `role`; the user must be an active member of the review's project, a stranger and an unknown id answer the same 400; a user once per review), `DELETE /reviews/{id}/participants/{id}/`, `POST /reviews/{id}/versions/` (`version_id`: id or code of a version of the review's project; once per review), `DELETE /reviews/{id}/versions/{version_id}/`. All need `review.update` and project membership. `POST .../comments/` takes an optional `parent_id` (a reply to a first-level comment of the same review; a reply to a reply is a 400).
* **Migrations 0040 (tables) and 0041 (data).** 0041 reads the old lists leniently (their shape was never written down; **UNVERIFIED** against real data) and converts what it can: a version entry is an id or `{id|version_id|code}` that names a version of the review's project; a reviewer is an object whose `user_id` is looked up (an unknown one stays a name only); comments carry their replies, resolved flag and time. It **never refuses**: an entry it cannot read is printed and skipped, the JSON stays. `report_production_data` runs the same code as a dry run and lists those entries beforehand (information, not a finding). The seed commands run it too, so seeded reviews are not empty.
* **Not done:** the plan's `ApprovalRecord` as its own table (the activity rows and `StatusHistory` carry who approved what; a separate record would repeat them); `Note` unified with `ProjectNote` and tied to versions (project notes keep their text entity fields; they are the subject of the contract phase); who may add participants beyond `review.update`; closing a review does not lock its comments (not asked for).

## D-31 Asset archive guard and playlist entries as rows (WP C5 and E5, plan phase P11)

Two of the "later items" were chosen: C5 and E5. B6 (manual ordering), B8, C3 to C4 and C6, D7, F3 and F4 were not.

* **An asset that live shots use cannot be archived (C5).** Single delete, the `archive` action and `bulk-archive` refuse it, like a sequence with shots (D-13): a 400 "TREE is still used by 2 shots. Unlink it from them first." (`has_children` in bulk). Links to archived shots, and unlinked (soft-deleted) links, do not count. The asset's own children (`parent_asset`) are still not checked. Restoring is unchanged. The `versions` / `hierarchy` JSON and `Asset.version` are **not** derived yet (the other half of C5 is destructive and left for the contract phase).
* **Playlist entries are rows (E5).** `PlaylistEntry` (playlist, optional version, position, `legacy_id`, `extra`) replaces the JSON `entries`; responses rebuild the same list (`id`, `version_id`, `version_number`, `item_order`, the client's own extra keys, plus `legacy_id`). The JSON column stays, unread and unwritten, until P12.
* **Every route is checked now.** Before, only `add-entry` checked that a version belongs to the playlist's project: creating a playlist with `entries`, or `PATCH`ing `entries`, wrote whatever came. Now `entries` sent on **create** become rows through the same check (a version of another project, or an unknown one, is a 400 and the whole create is rolled back); on **update** `entries` is locked (400 "Use add-entry, remove-entry and reorder." unless the value equals what is stored, so an echo is fine). `add-to-playlist` on a version goes through the same service.
* **Positions.** The playlist row is locked while entries are added, removed or reordered, so concurrent adds get distinct positions (a race test with six adds fails 4 out of 4 without the lock). Removing leaves gaps. The same version may be on a playlist twice, as before; no constraint was added. An entry with no version (a placeholder) is allowed, as before.
* **Reorder changed:** the listed entries come first in the order given, **entries not listed now follow in their old order instead of being dropped** (the old code silently deleted them). An unknown, foreign or repeated id is a 400. `remove-entry` with an unknown id still changes nothing and answers 200.
* **`share_settings` is typed** on create and update (the known keys `is_public`, `allow_client_approval`, `require_passcode`, `client_id`, `expires_at` are validated as the `share` action does; other keys pass through).
* **Migrations 0042 (table) and 0043 (data).** 0043 never refuses: it converts entries in `item_order` order (an entry's other keys go to `extra`, its old id to `legacy_id`, so old ids keep working), and prints and skips an entry that names a version outside the playlist's project or is not an object. The shape of the old entries was never written down (**UNVERIFIED** against real data). `report_production_data` dry-runs it (information); the seeds convert too.
* **Not done:** the `Version.playlists` JSON cache (D-18) is still appended to by `add-to-playlist` (stopped by review-pipeline RP-1, C-RP-02); the playlist `activity` JSON; ordering of episodes, sequences and shots (B6).

## D-32 Contract phase: legacy columns dropped (plan phase P12)

Migrations **0044** (check) and **0045** (drop). No API response changes: every field below is still in responses, now read from where it really lives.

* **Dropped:** `Shot.sequence_code`, `Shot.current_version`, `Task.logged_hours`, `is_archived` on Task, Asset, Version, Playlist and Workflow, the six JSON lists on `Review` (`versions`, `reviewers`, `comments`, `notes`, `annotations`, `activity`) and `Playlist.entries`, plus the indexes on them. `sequence_code` in shot responses, filters (`sequence_code=`, `sequence=`, `sequence_id=` by code), search and the admin is read from the shot's sequence (`sequence__code`, a property on the model); `current_version` and `logged_hours` stay derived (D-15, D-16); `is_archived` stays derived from the soft delete (D-25). A `PATCH` that sends one of them is still a 400 unless it equals the derived value.
* **0044 refuses, changing nothing,** if 0045 would lose data: a review or playlist entry that never became a row (it first re-runs the conversion for reviews and playlists that have none, then dry-runs it; what is left is listed), a shot whose `sequence_code` text names no sequence of its project (it has no `sequence`), or a row with `is_archived` set that is still live (the flag has not been read since D-25; the seed commands used to set it). It lists the rows and says how to clear each. `Task.logged_hours` and `Shot.current_version` are dropped without a check: they were not read since D-15 and D-16 and a hand-typed `logged_hours` was announced as discarded there.
* **0045 is destructive.** Its reverse puts the columns back **empty** (defaults); the data in them is gone. Take a database backup first (DEPLOY.md). Reverse of 0044 does nothing.
* **`report_production_data` still works on a database that has not been migrated:** the sections about these columns read them with plain SQL while they exist and print nothing once they are gone.
* **The seed commands** no longer write the dropped columns; the review and playlist lists in the frontend mocks are turned into rows by the same conversion code as the migrations. A seeded "archived" mock row is simply live.
* **Not dropped, on purpose (each needs its own decision):**
  * `entity_type` / `entity_id` / `entity_code` / `entity_name` on Task, Version, Asset and others: for a row with no link (a General task, a version of neither a shot nor an asset, the tasks 0036 could not match) they are the only copy of the information.
  * `Project.total_*` (B8): nothing decided about deriving them.
  * The JSON caches on Version (`reviews`, `playlists`, `notes_list`, `activity`, `media_items`, `attachments`; D-18), `Asset.version` / `versions` / `hierarchy` (D-31), `Review.client` / `vendor`, the playlist `activity`.
  * `EditorialCut.sequence_code`, `ProjectNote`'s entity text, and `is_archived` on `deliveries` and the core lifecycle mixin (other apps).

## D-33 The assigned artist of a shot or asset is a project member (CR-34)

Same rule as a task's assignee, through the same validator. Only a new artist is checked, so an older record whose artist has left the project stays editable; clearing the artist is always allowed. Platform administrators pass the check as they do for tasks.

## D-34 Bulk update reads wrapped fields and refuses an empty item (CR-35)

Both documented shapes mean the same thing, so both are read; saying "updated" for a call that changed nothing was the defect. An item with nothing to update is reported invalid per item (the batch carries on), not as a request error.


## D-35 A member is bound to a show through the existing add-member call (CR-36)

The binding already existed in the model, was enforced by the selectors and was tested; only the way to set it was missing, so the add-member call (which is already idempotent and already updates an existing member) takes `show`. Three states, because "leave it" and "release it" are different: omitted leaves it, `null` releases it, an id binds it. A bound member is refused by the whole members route (404, full project access is required), so a separate "a bound manager cannot widen" rule was not needed and was not added; a test pins the 404. Department narrowing has the same missing write path and is **not** part of this decision, nor is removing a member (there is no such route).

## D-36 A member is edited and removed by id; an add stays an add (CR-37)

The edit and the removal are a new route and not a change to the add: the add is idempotent and used by existing clients, and its side effects on someone who is already a member (reactivating them, replacing their roles) were the reason an edit route was needed, so altering it would have removed the only way the UI reactivates a member before the replacement existed. Removal is the model's soft delete, restorable by an add, so no history is lost; assigned records are not reassigned (the rule since C-51). A `role` sent alone also sets the role list because the list is what clients display; sending both keeps both. Department narrowing is set as the two text fields the rows already return, since a task's department is free text, not a link to the masterdata departments. The one new guard (nobody takes their own membership off the project) exists because the members routes need full membership: a creator who suspended or removed themselves could not undo it. A platform administrator is held to it for their own membership but not for anyone else's.

## D-37 An add names what it changes (CR-38)

D-36 left the add alone because existing clients used it; CR-38 corrects its one harmful property without changing its shape. The add is still idempotent and still the way to put someone on a project, but for a person who is already a member the request now changes only the fields it names. The defaults (`Artist`, `["Artist"]`, `PROJECT`, `active`) belong to creating a member, so they moved from the serializer and the view into the service's create and restore branches. Nothing about permissions changed: whoever may add a member may already reinstate or demote one with `PATCH` (C-54), so the fix removes a side effect, not a privilege. Evidence: `docs/sync/samples/production/_readd_flow.json` (before) and `_readd_after_cr38_flow.json` (after).

## D-38 A project's vendors are checked ids; their names are read, not written (CR-42)

`vendor_ids` and `vendor_names` were two free JSON lists on the project, nothing tied either to `masterdata.Vendor`, and the names were a second copy that went stale on every change, rename and delete. Only the server can keep names right (a rename or a delete happens elsewhere), so the names are computed on read and the API no longer writes them; the column stays, because dropping it is a migration nobody needs yet. The ids are checked on write (live vendors, each once) but not migrated: older rows are read as they are, and the next write must be valid, which keeps the change free of a data migration. A page of projects looks its vendors up in one query through `VendorSelector.names_by_id` (masterdata owns the read; production calls its selector). `vendor_team_ids` is left alone: there is no vendor-team model for it to point at. `seed_dev` wrote vendor codes into `vendor_ids`; it now writes the vendors' ids. The two seeds that copy the former frontend's mock arrays are unchanged (they write whatever those mocks held, through the ORM).


## D-39 Episodes exist only on episodic projects; a standard project's are hidden, not deleted (CR-47)

`Project.workflow_type` is the one authority (`type` is a label), and it is create-only, so a project cannot change kind under its episodes. The episode routes (list, detail, update, archive, restore, archived, bulk) serve episodes of episodic projects only, through the viewset's `narrow_queryset`, so a standard project's episode is **404** / `not_found` exactly like a missing one; create keeps its existing **400** on `project`. Rows that older data, seeds or the admin left on standard projects are not deleted: deleting is irreversible and nothing needs them gone, so `report_production_data` lists them (and any sequence or shot of a standard project still pointing at one) for an operator to decide. The D-12 rules moved into `validators/episodic.py` so the single and bulk paths share them, with one addition: a **shot** of a standard project is now refused an episode (`episode_id`: "Episodes are not used on standard projects."), as a sequence already was; an empty value clears it. The frontend reads `workflow_type` only (the legacy label and spelling fallbacks are gone) and shows no episode column, filter, picker, nav item or route for a standard project.

## D-40 A bulk route resolves rows inside the single route's narrowing (CR-46)

`scope_by_project_membership` checks membership but not the show, department or external narrowing that `narrow_queryset` adds, and the bulk update, archive, restore, recover and existence paths used only the former, so a narrowed member could write rows the single routes refuse. Every bulk lookup now goes through `bulk_scope` = `narrow_queryset(scope_by_project_membership(...))`, the single route's queryset. The other way round was considered (moving the narrowing into the membership scope) and rejected: other callers depend on that scope as it is. Bulk update also runs the single update's whole chain (`check_update`: mutability, the episode rule, references, privileged values, the show), which turned the probe's 500s into per-row 400s. An existence answer still says a code is taken, as a single create's 400 does, but no longer gives the id of a row the caller may not see.

## D-41 Bulk dry run is the real write rolled back; all-or-nothing is opted into (CR-48)

A dry run that only ran serializers would miss what the database and the status workflow decide (unique codes in another case, the numbering lock, `StatusService`), so `dry_run` runs the real path inside a transaction and rolls it back; events are dispatched on commit only, so none fire. `atomic` is a flag rather than the new default because existing callers rely on per-row success; the new UI sends `atomic: true` unless the user ticks "Skip invalid rows". Every batch now runs in one transaction (savepoint per row as before), so a crash midway no longer leaves half a batch. Rows are matched by `id` or by `code` inside `project_id`, since codes are unique per project and never per episode or sequence (D-10); `code` and `project_id` are keys in bulk update, never changes, so a rename stays the `rename-code` action. `bulk_update_fields` is a whitelist per viewset: the show (it decides who sees a row), approval fields, vendor and entity links, metadata and the code are left out and refuse the row; the single routes keep them. The 500-item cap applies whatever the flags, because no client sends more and an unbounded batch holds its transaction open. An unknown project in a code match reads `not_found`, like a project the caller cannot see. One `AuditLog` row per committed batch that stored something (`import` / `update`, operation id, project ids, counts); the per-row `ChangeLog` rows are unchanged.

## D-42 The frontend's bulk screens are one dialog driven by the backend's dry run (CR-48)

The three bulk managers each kept their own state machine, client-side existence checks and a paste parser that split on commas without quotes. They are replaced by one `BulkImportDialog` per entity spec (`modules/production/bulk/specs.ts`), which never decides validity itself beyond the file's shape (known columns, required columns, 500 rows, 2 MB): every row is judged by the backend's dry run and shown as returned. CSV is parsed by an RFC 4180 parser (`shared/utils/csv.ts`); no dependency was added. The selected-rows editor is a `BulkAction` of the list page whose input carries the ticked fields, sent as one atomic `bulk-update`.

Follow-up (2026-11-06): the Bulk menu is on the Production lists too (Shots, Assets, Tasks, Sequences), not only on a project's tab or a list filtered to one project. There the dialog asks for the project, starting from the list's Project filter or the active project, and refuses one the caller may not write in; on a project's tab the project stays fixed. "Load template" is back: on a create it fills the grid with three example rows whose parents are the project's own codes (its first episode; its first sequence and that sequence's episode for shots, D-12; its first shot or asset for tasks) and the catalog's first asset or task type, so the examples pass the check as they are. On an update it loads the project's current rows (at most 500) with parents by code, and only the cells changed since loading are sent; a row left as it was is not sent. A lookup the caller may not make (the catalog, say) leaves its cells empty. The old managers' "Load Template" filled in invented records (sequences and people that did not exist, fields the backend does not take); this one uses only what the backend returns. Shots went back to the staged "Bulk add shots" manager at the owner's request (2026-11-06): its separate validate, resolve (create / skip / recover per row) and preview steps are what the shot workflow expects, so the CR-48 dialog is no longer offered for shots; "Edit fields" on selected shots stays. The backend routes it uses are unchanged (`check-existence`, `bulk-create` with a per-item `action`, per-row by default), and the CR-46 narrowing covers them. Then, also at the owner's request, sequences, assets and tasks moved to the same staged flow (`StagedBulkManager`, one component driven by the entity spec, with the shot manager's screens): Validate marks batch duplicates, asks `check-existence` for active existing and soft-deleted codes, and dry-runs the remaining new rows so the backend's refusals show as validation errors before Execute; Execute sends create / skip / recover per item, row by row. The CR-48 Bulk menu (file dialog with bulk update) is no longer offered; the CR-48 routes stay (the dry run above, and Edit fields' all-or-nothing `bulk-update`). The CR-48 dialog's code (`BulkImportDialog`, `BulkMenu`, `BatchReport`, the update-by-file "Load template" and its helpers) was then removed; `specs.ts`, `rows.ts` (file reading, create items, per-row reports) and `template.ts` (example rows) serve the staged manager.

## D-43 New codes carry the project code; a new shot needs a sequence (CR-49)

At the owner's request (2026-11-06) every NEW episode, sequence, shot, asset and task code starts with its project's code (`SQ0010` in project `TST` is `TST_SQ0010`), and a new shot belongs to a sequence of its project. This supersedes two earlier decisions for **create**: D-10 ("nothing stricter is imposed (no pattern)") and D-11 / Q3 ("a shot may have no sequence"). Everything else in them stands: codes are unique per project in any case, upper case, free of spaces and slashes, a shot or asset code freezes once a version exists, and `rename-code` is the way past it.

* **Create only, one hook.** `ProductionEntityViewSet._enforce_project_code_prefix` runs in `perform_create` and in the bulk item check, before the uniqueness check and `prepare_create`, so single, bulk, `dry_run` and `atomic` creates are held to the same rule (`validators/code_prefix.py`). A viewset opts in with `requires_project_code_prefix = True` (the five above). Nothing that exists is renamed; update, `rename-code`, bulk update by code and recovery do not check it (an old record stays editable, and can be changed to any code it could always have).
* **Server-made codes get it.** An episode left blank (`EP101`) is `TST_EP101`; `code_prefix` numbering counts the series on the full prefix (`TST_SH0010`) and does not double a prefix that already starts with the project's. The prefix counts towards the length limit (a shot's code is 30 characters in all); a typed code that is too long with the prefix on is the serializer's 400 on `code`, and a derived one cannot overflow (project codes are at most 20 characters).
* **Shot sequence.** `apply_shot_episode_chain` (shared by single and bulk) adds `sequence_id: A shot needs a sequence.` on create, reported together with the episode errors. Editing a shot that has none, and clearing a sequence with `sequence_id: ""`, are unchanged.
* **Not covered:** records made by services rather than the routes (a task from a template, seeds, `seed_production_mocks`, factories) are not checked; versions keep their derived codes; a project's code is not renamed in existing records (renaming a project's code does not move its records' codes).
* **Consequences.** API clients and scripts that create bare codes or sequence-less shots get 400s. About 110 existing tests that created records through the API with bare codes were changed to prefixed ones; `test_cr49_code_prefix.py` holds the rule itself. Frontend: `modules/production/codePrefix.ts`, the create forms and Bulk add (they were built first, D-43 frontend part, and keep working).

## D-44 Archiving takes everything under a record along; platform admins restore or delete for good (CR-68)

At the owner's request (2026-12-04) a sequence with shots can be archived, and its shots and everything related disappear with it; platform admins get a page to restore or permanently delete. The owner chose: archive everything inside (not only the shots), episodes the same way, a permanent delete that removes everything (published and delivered work and time logs included), one page for every production entity. This replaces D-13 and changes the Q41 answer's consequence (a shot's versions no longer stay live when the shot is archived).

* **Cascade (`services/archive_cascade.py`).** `ArchiveCascadeMixin` on the episode, sequence, shot, asset, task, version and time log services: after the soft delete, every live row under the record is soft-deleted in the same transaction (queryset `update()`): episode → its sequences and the shots of the episode or of those sequences; sequence → its shots and the tasks on it; shot → its tasks, versions and asset links; asset → its tasks, versions and links; task → its time logs, versions and notes; version → its playlist entries and review items. Every path takes it: `DELETE`, `archive`, `bulk-archive`, task `bulk-delete`.
* **What the cascade does not do.** The rows under the root keep their status (only the root becomes "Archived", as before) and their own guards are not asked: a published version is archived with its shot (D-29 still refuses archiving one on its own) and approved time logs leave the hours while archived. An asset that live shots use is still refused (C5). Projects are unchanged. Deliveries, published files and publish items are other apps' rows: they keep pointing at the archived version and stay readable.
* **Exact restore.** `archive_batch_id` (migration `0020`) on eleven tables. An archive writes the root's own id on the root and on every row it took along; a row archived on its own carries its own id. Restoring the root restores the rows with its id and nothing else, and clears it. A row whose episode, sequence, shot, asset or task is archived cannot be restored: 400 "Restore SQ010 first." (`bulk-restore`: `blocked`). A restored row that clashes with a live one (the same asset link, review item or hero version) refuses the whole restore with a 400. Rows archived before 0020 have no batch and restore alone, as before.
* **Archived items page (`production.purge`, platform-admin only).** `GET /api/v1/production/archive/` lists archived projects, episodes, sequences, shots, assets and tasks of every project, no membership asked, newest first, by default only the rows archived on their own (`archived_with=any` adds the rest, each naming the record that took it along). `POST …/restore/` is the entity's restore plus its status out of Archived.
* **Permanent delete (`services/archive_admin.py`).** `POST …/purge/` on an archived record (a live one is a 400 "Archive it first.") deletes the record and its tree (live or archived), deepest kind first; for each row something still protects (delivery version refs and their files, published files and their events, publish items, review media), Django's collector names the protector and it is deleted first. The collector's own deletes are used, so the append-only and frozen-row guards of `QuerySet.delete()` are passed over on purpose (the owner chose "delete everything"); the audit log and change log are not linked by foreign key and keep their rows. Nothing above the record goes: a delivery loses the versions it carried, never itself. `dry_run` does the same inside a rolled-back transaction and answers the same counts. One `AuditLog` row per purge (action `delete`, the counts in `metadata`). Files on studio storage are not touched.
* **Frontend.** Settings → Archived items (`/settings/system/archive`, sidebar SETTINGS, the system-sections bar), shown with `production.purge`: filters for type and project, search, "Also show rows archived with a parent", Restore, and Delete permanently, which shows the dry run's counts and needs the code typed. The archive confirmations of episodes, sequences, shots, assets and tasks say what goes with them.
* **Not covered:** a cascade from a project; parent checks on restoring an asset link, playlist entry, review item or note on its own; removing files from storage on purge.

## D-45 An approved time log stays editable, without a second approval (CR-70)

Decided by the owner on 2026-12-07, over sending an edited log back to Submitted and over correction entries only.

* **Who:** the person who logged the time, and holders of `timelog.approve` (production-admin, vfx-supervisor, org-admin, lead-artist), each with `timelog.update`.
* **What:** the same fields as before approval. The log stays Approved, the approval's name and time are kept, and the task's logged hours change at once. Approved is still final as a status (D-03), and an approved log is still never deleted on its own.
* **Consequence for D-04:** an artist can change their own approved hours without anyone checking. The approval says who accepted the entry, not that its present hours were accepted. The change log (`apps.audit` `ChangeLog`, best effort by design) holds the old and new values and who changed them.
* **Adjustment entries** (`adjustment_of`) still work for API clients.

## D-46 Files on a record follow the record (CR-52)

Approved by the owner on 2026-12-08. A version, review, shot, asset or task carries files (`core.Attachment` with `entity_type` and `entity_id`).

* **Who sees and adds them:** whoever could open the record now, with its view code and the narrowing of its own route. That includes a vendor member on their own tasks' records and a client member on their reviews and the versions in them. There is no "internal only" file.
* **Who deletes them:** the uploader, and holders of `file.delete` (production-admin, vfx-supervisor, org-admin, platform-admin) on records they can open. Only the uploader renames or moves one.
* **The record decides, not the uploader:** an uploader who leaves the project loses the file, and archiving the record hides its files until it is restored. A file on no record stays its uploader's own.
* **Permanent delete (D-44)** removes the attachments of the records it deletes, and their stored files after the commit. Files on studio storage are still not touched.
* **Core stays free of domains:** it asks the provider `core.attachment_records` (`apps/core/services/attachment_records.py`), which Production registers (`selectors/attachment_records.py`). Without a provider no record has files.
* **Not affected:** a project's `review_downloads` (who may download review copies) says nothing about attachments.

## D-47 Supervisors approve tasks, and several artists work in several tasks (CR-71)

Approved by the owner on 2026-12-08, with both recommended answers (Q-71-1 = A, Q-71-2 = A).

* **One assignee per task.** Artists who work in parallel on the same shot or asset each get a task of the same task type, so each part has its own status, hours and retake. The main part's artist submits the assembled work. That the main part is approved last is a habit, not a rule of the server.
* **Who approves a task:** holders of `task.approve` (production-admin, vfx-supervisor, org-admin, platform-admin). Not lead-artist: leads check the work and send it back or pass it on. This closes the gap D-03 left, where `task.update` was enough.
* **Separation of duties (D-04) now covers tasks.** Producers are the assignee now and at any earlier time, and the artists of the task's versions, archived ones included. Not the creator.
* **The approval roll-up (RP-3) needs `task.approve` too.** A version approved by someone without it leaves its task alone.
* **Reopening:** `TaskService.reopen` moves Approved to Retake, with `task.approve` and a reason. The status map does not list the move, so an edit cannot make it. Versions keep their status.
* **A task's restore returns its former status,** as D-03 says; it used to set In Progress, which let anyone with `task.update` reopen an approved task. Artists may still archive and restore tasks.
* **One status per task type** is worked out on each request from the tasks the caller can open; nothing is stored.
* **Not covered:** a shot has the same dead end after Approved; a version's Retake does not move its task.

## D-48 One decision per version in dailies, and submitting in one request (CR-72)

Approved by the owner on 2026-12-08, with the three recommended answers (Q-72-1 to Q-72-3 = A).

* **Three decisions on a version in Pending Review:** approve, retake, keep going. Each moves the version and its task together, or nothing. The first of two at once wins; the second is a 409.
* **Who:** `version.update` (and `task.update` when the version has a task) sends work back, so leads do; approving also needs `version.publish` and, with a task, `task.approve`. Separation of duties applies to the version and the task. The override codes are not read here.
* **A retake needs a note.** It is kept as an open project note, and as the reason in the task's status history, which an artist who cannot read project notes can still open. It is never a reason in the version's history, because client members read that.
* **The newest version speaks for the task.** A retake or keep going on an older one changes that version alone. Any submitted version can be approved, and that approves the task whatever `approve_task_on_version_approval` says. An approved task is not sent back, except when it is named as a part.
* **Parts:** a retake may send back other tasks of the same shot or asset and task type. An approved part needs `task.approve`.
* **One notice per person.** The task's move and the note are quiet; the version's notice and each part's are sent.
* **The plain status menu and `PATCH` do not move the task** (the RP-3 roll-up stays). *Amended by D-52 (CR-76, Q-76-3 = A): on a task's newest version in Pending Review, they are the decision.*
* **Submitting** (`tasks/{id}/submit/`) is for the task's assignee. The version, its file and the task's move are one transaction.
* **Not covered:** client review decisions, a decision on a whole review session, sequences in Submit, closing old notes, reopening an approved shot.

## D-49 A deleted project's records go with it (CR-73)

Approved by the owner on 2026-12-08, with the recommended answer (Q-73-1 = A).

* **Nobody sees them, administrators included.** `ProductionBaseSelector.scope_by_project_membership` leaves out rows whose project is deleted, so every production route answers as if they did not exist.
* **Nothing is written on them.** Restoring the project brings all of them back as they were. This is unlike D-44, where archiving a record archives what is under it.
* **Time logs stay,** with their status history: the hours worked outlive the project.
* **Archived items (D-44)** does not use this selector and still shows what was archived in such a project.
* **Not covered here:** deliveries, published files and schedules, which decide access through `visible_project_ids`; D-50 covers them.

## D-50 A deleted project's deliveries, files and schedules go with it (CR-74)

Approved by the owner on 2026-12-09, with the recommended answers (Q-74-1 = A, Q-74-2 = A). D-49 for the other apps.

* **`visible_project_ids` leaves out deleted projects.** A member's checks by id (registering and linking files, a path template's project, capacity, the calendar) no longer reach them.
* **Nobody sees their records, administrators included.** `ProductionBaseSelector.without_deleted_projects` (D-49's filter, now public) is applied by the selectors of deliveries, milestones, publish jobs, published files (and the inbox's file source), path templates, task templates and calendar events. Their detail, edit and action routes answer 404, and their notifications leave the inbox. Studio-wide rows (no project) stay.
* **No file is registered and no publish job started on a deleted project's version:** `VersionSelector.resolve_visible` answers `None` for it.
* **Every calendar event of the project goes,** whatever its visibility, for its creator too (Q-74-1 = A).
* **Capacity is unchanged** (Q-74-2 = A): bookings on a deleted project's tasks still count. A member who is not an administrator sees them as "Booked on another project".
* **The audit log keeps them:** it asks `visible_project_ids(include_deleted=True)`.
* **Nothing is written on the records:** restoring the project brings all of them back.

## D-51 A default reviewer per task type (CR-75)

Approved by the owner on 2026-12-09, with the recommended answers (Q-75-1 = A, Q-75-2 = A, Q-75-3 = A).

* **A project keeps its default reviewers** in `production.ProjectDefaultReviewer`: a task type (empty: every task type without a rule of its own) and a reviewer, at most one rule per project and task type (two partial unique constraints, because a NULL type never collides in SQL). Migration `production.0021`.
* **Only someone who sees the tasks can be a default.** An active internal member: no vendor, no client, not bound to a show. A project-wide rule and the supervisor fallback need a membership covering the whole project; a task type's rule also accepts a member of the task's department, or, when the task has none, of the type's department. A rule is checked when saved (against the type's department) and again for each task, so a department member is not the default for a task of another department. An inactive account never fits.
* **A new task without a reviewer gets one,** in `TaskService.create`, so single create, Bulk add and task templates are all covered: the rule for its type, then the project-wide rule, then the project's supervisor (Q-75-1). A candidate who is the task's assignee is skipped (D-47). A reviewer sent with the task always wins.
* **Submitting fills it too** (Q-75-2): `tasks/{id}/submit/` on a task with no reviewer sets one the same way, under the task's lock, before the version is made, so the ready-to-review notice and Dailies reach that person.
* **Filling existing tasks is asked for** (Q-75-3): `POST projects/{id}/default-reviewers/apply/` fills the empty reviewer of the project's live tasks that are not approved or archived, with a dry run that only counts. A reviewer set meanwhile by someone else stays. It is recorded as one bulk batch.
* **A rule changes nothing by itself:** tasks keep the reviewer they have.
* **The rules are replaced, not archived:** `PUT` deletes the old rows and writes the new ones in one transaction (at most 200), and refuses all of them when one is wrong.

## D-52 Statuses stay in step (CR-76)

Approved by the owner on 2026-12-09, with the recommended answers (Q-76-1 = A, Q-76-2 = A, Q-76-3 = A). Amends D-48 for Q-72-2.

* **An approved shot can be reopened:** `POST shots/{id}/reopen/` with a reason, by a holder of `shot.approve` (who may approve a shot; leads included until D-63 took it from them). It goes to **Retake** (Q-76-1), `supervisor_approved` is cleared, and the reason is in its status history. Its tasks and versions are not touched. Only an approved shot (400 otherwise). The status map is unchanged: like a task's Reopen (D-47), this move is made only by the action.
* **A shot or asset follows its reopened task** (Q-76-2). When a live task leaves Approved for a working status, by any path (the task's Reopen, a part sent back by a Dailies decision, a status override), its approved shot and its approved asset move to Retake in the same transaction, with the reason "Task {code} reopened". A shot's `supervisor_approved` is cleared. A parent that is not approved, and an approved task that is archived, change nothing. `StatusService.transition_status` calls it for every task move, so no caller can leave it out.
* **The version menu is the Dailies decision for a task's newest version waiting for review** (Q-76-3, revising Q-72-2). A single `PATCH` of such a version's status is made as the decision:
  * Approved is `approve`: it needs `task.approve` (a lead is refused, 403), nobody approves their own work, and the task is approved too, whatever the project's roll-up switch says.
  * Retake is `retake`, without a note.
  * In Progress is `keep_going`.

  The version's other fields in the same `PATCH` are saved after it. Everything else moves the version alone, as before: another status, an older version, a version not waiting for review, a version without a task, a bulk update. The RP-3 roll-up and its switch now apply only to those.
* **Overrides on that path:** the decision path takes no `override_reason`, so a holder of `production.sod.override` can no longer approve their own work on such a version through the menu. That approval follows the decision's separation of duties.


## D-53 Submit a sequence or a render on studio storage (CR-77)

Approved by the owner on 2026-12-09, with the recommended answers (Q-77-1 = A, Q-77-2 = A). Extends D-48.

* **One request, three sources.** `POST tasks/{id}/submit/` takes exactly one of: an uploaded movie or still (`file`, as before); an image sequence (`name`, `extension`, `first_frame`, `last_frame`); or a render in the project's review folder (`path`, with the range for a frame pattern). None or more than one is a 400. Each source has the rules and refusals of the version page's route for it (C-RP-31, C-RP-48), and a refusal leaves no version and the task where it was.
* **The task moves when the version is made** (Q-77-1), as for a movie whose copy is still being made. For a sequence the answer carries the opened upload row in `review_media_job`, and the assignee sends the frames and completes it on that row's routes, which they may already use as the version's artist. The ready-to-review notice (RP-19) waits for the copy, as before.
* **A sequence that stops part way:** the version stays in Pending Review with a row still taking frames. The submit dialog counts it as unfinished: the next submit cancels the row and puts the chosen source on the same version. Left alone, the row is swept to failed after 24 hours (`STALE_UPLOADING`), and it is still unfinished.
* **Studio storage for everyone who may submit** (Q-77-2). The project's folder stays hidden from those who may not change the project (Q-RP-86). Project responses say nothing to them about a folder, so the dialog offers the tab to everyone who may submit. On a project without one, the server's 400 says "This project has no review folder on studio storage."

## D-54 The parts of a split task point to the task they came from (CR-78)

Approved by the owner on 2026-12-09, with the recommended answers (Q-78-1 = A, Q-78-2 = A). Extends D-47.

* **`Task.split_from`:** a part names its main task. One level only: a part has no parts, and a task with parts cannot become a part. A part and its main task share their project, their shot, asset or sequence, and their task type (or both have none). A task with parts keeps its shot, asset or sequence and its type; a part is checked against its main task again when either changes.
* **Who sets it:** single create, `bulk-create` (the Split dialog) and a single update, which also clears it. `bulk-update` does not take it. A task the caller cannot open reads as "Unknown task.", as other references do.
* **What a part keeps:** its own status, hours, versions, retake and approval (D-47). Archiving, restoring or reopening the main task does not touch its parts, and the roll-ups (RP-3, D-52) are unchanged. A permanent delete of the main task (D-44) leaves its parts without the link.
* **What responses show:** `split_from_id`, `split_from_code` and `parts_count`, the live parts the caller can open, counted in one subquery on lists.
* **Badges (Q-78-1):** tasks with a type keep one badge per type. Tasks without one are grouped by their main task: a typeless task and its parts share a badge named after it, so unrelated typeless tasks no longer share one status.
* **Splits made before (Q-78-2):** migration `production.0022` linked a live task to another as its part when its code is the other's followed by `_` and more, in the same project, on the same shot, asset or sequence, and of the same type; the longest code wins, and a task that would have parts and be a part stays unlinked. A suffix of digits only (`_2`) is not a part: an import numbers a second task of one type on the same shot or asset that way, and the Split dialog names a part after its name.

## D-55 Approving a task closes its open notes (CR-79)

Approved by the owner on 2026-12-09, with the recommended answers (Q-79-1 = A, Q-79-2 = A, Q-79-3 = A). Extends D-48 and D-52.

* **When:** a task that moves to Approved from a working status closes its notes, in the same transaction as the move. The rule sits in `StatusService.transition_status`, beside D-52's follow-up, so every way of approving does it: the Dailies decision, the version menu, `PATCH`, bulk update and bulk status. A task already Approved, a refused approval and a restore from Archived close nothing.
* **What (Q-79-1, Q-79-2):** every live thread whose `task` is that task and whose status is Open or Addressed becomes Closed, whatever its category. `addressed_by` and `addressed_at` stay; `updated_by` is the approver. Replies (no status of their own), deleted threads, other tasks' notes (a part's included) and threads that link one of the task's versions without naming the task are left alone.
* **Quietly:** one `UPDATE`, no `NoteStatusChanged` and so no note notice. The approval's own notice tells the assignee (a task status notice, or the version's for a Dailies decision). Notes are not in the change log, as before.
* **Reopening (Q-79-3):** sending an approved task back leaves its closed notes closed. The reason given is the new feedback, and My Work shows it from the task's history. A note closed by mistake is reopened on the Notes board.

## D-56 Deleting a project frees the people booked on it (CR-80)

Approved by the owner on 2026-12-09, with the recommended answers (Q-80-1 = A, Q-80-2 = A). Replaces Q-74-2 of D-50 for bookings.

* **Releasing (Q-80-1):** deleting a project (`DELETE`, its `archive` action) soft-deletes every live booking whose task or event belongs to it and that ends after the delete, whole, in the same transaction, and tags it with the project (`ResourceSchedule.released_with_project`, migration `scheduling.0002`). Bookings that ended before stay, so past weeks keep their figures. Capacity, resource weeks, overbooking and the Schedule screens read live bookings only, so the released ones leave every figure, and the overlap rule (DOM-SCH-04, the exclusion constraint) no longer counts them: the time can be booked again.
* **Restoring (Q-80-2):** restoring the project (`restore`, Settings → Archived items) brings back each booking it released, unless a live booking now occupies its time or its resource is gone. Such a booking stays released, keeps its tag and is logged (`project_bookings_not_restored`). The restore itself never fails because of a booking. A booking deleted on its own before is not brought back.
* **A permanent delete** of the project (D-44) deletes the bookings it released; the purge counts them as `scheduling.ResourceSchedule`.
* **One way in:** `ProjectService.after_delete` and `after_restore` (every delete and restore route of a project goes through `ProjectService`) and the purge call `ProjectLifecycle`, which reaches Scheduling through the provider `scheduling.project_bookings` (X-05), in the caller's transaction. Each booking is saved on its own, so the change log records it.
* **Not changed:** studio-wide bookings (no task, no event), time logs (D-49), and a task archived on its own (D-44 does not touch bookings).

## D-57 An artist changes only their own tasks, and never approves or sends back (CR-81)

Approved by the owner on 2026-12-10, with the recommended answers (Q-81-1 = A, Q-81-2 = A, Q-81-3 = A). Narrows what `task.update` alone means; D-47 (approving) is unchanged.

* **Only one's own tasks (Q-81-1):** without `task.create`, `task.update` covers only tasks whose assignee is the caller. `PATCH`/`PUT` and every `bulk-update` row on another person's task (or an unassigned one) are 403 `not_your_task`; `bulk-status` reports such a row as `not_permitted`. Holders of `task.create` (whoever plans tasks: lead-artist, vfx-supervisor, production-admin, org-admin, and any custom role with it) change every task they can open, as before. Reading is unchanged.
* **The status only (Q-81-2):** on their own task such a caller changes `status` and nothing else; a write naming another field is 403 `status_only`, naming the fields. `archive`, `restore`, `bulk-archive`, `bulk-restore` and `bulk-assign` are planning: 403 `planning_only` for the whole request. `submit` (the assignee, D-48) and time logs are their own routes and stay.
* **Sending back needs `version.update` (Q-81-3):** entering Retake on a task is fenced in `ENTERING[TASK]` with `version.update`, the right that sends a version back in Dailies (D-48), for every caller and every enforced way in (`PATCH`, `bulk-status`, `bulk-update`, creating a task straight in Retake). The Dailies decision, `reopen` (D-47) and system moves are unchanged. Leaving Retake for a working status stays open.
* **Seed:** only the artist role loses anything; it already could not approve (D-47).
* **Frontend:** status menus, board cards and arrows are offered only on tasks the caller may move (`useTaskAccess`), Retake only with `version.update`; Edit, Split, Archive, Restore, Assign and Edit fields only to holders of `task.create`.

## D-58 A task names the folder its artist works in (CR-82)

Approved by the owner on 2026-12-10, with the recommended answers (Q-82-1 = A, Q-82-2 = A, Q-82-3 = A).

* **One pattern per project (Q-82-1, Q-82-2):** `Project.work_root` (a storage root's code) and `Project.work_folder` (a relative pattern in the publishing pattern language, codes only: `{project}`, `{episode}`, `{sequence}`, `{shot}`, `{asset}`, `{asset_type}`, `{task}`, `{department}`), both blank by default, which is off. `{department}` and `{task}` tell a shot's tasks apart; there is no rule per task type. Migration `production.0023`, two blank columns, no data change.
* **Set with `project.update`:** on `PATCH`/`PUT projects/{id}/`. The root is upper-cased and must be an active storage root when it is written (a stored root that was retired later survives other writes; its tasks then show no folder); the pattern is trimmed of spaces and outer `/`, must use known code tokens only (no `{version}`, `{frame}`, `{ext}`, `{name}`, no width) and make a safe relative folder (no `..`, drive, leading `/`, backslash). One without the other is refused; both blank switches it off. Everyone on the project reads both fields, external (vendor and client) members do not: they work on their own storage.
* **`work_path` on a task's detail only:** `GET tasks/{id}/` adds `work_path: {"linux", "windows", "mac"}`, the root's path for each OS joined with the filled pattern (`\` on Windows), `""` for an OS the root names no path for. `null` when the project has none, the root is gone or inactive, a code in the pattern is missing on the task (an asset's task under a pattern naming `{shot}`), or the caller is an external member. Lists, writes, `reopen` and the bulk routes leave the key out, so no list pays for it. Anyone who can open the task reads it; it is a name, the server never looks at or makes the folder.
* **Boundaries:** Production asks Publishing, which owns storage roots and the pattern language, through the provider `publishing.work_paths` (`apps/publishing/providers.py`), never by importing it; the task's codes are filled as `version_values` fills a version's.
* **Versions are left as they are (Q-82-3).**
* **Frontend:** the project form's Work folder root (active roots) and folder, on edit, with `project.update`; the task page's What you need starts with a Work folder block, this computer's folder first, the others under it, each with a copy button.

## D-59 Sorting by priority puts the most urgent first (CR-83)

Approved by the owner on 2026-12-10, with the recommended answers (Q-83-1 = A, Q-83-2 = A).

* **Most urgent first (Q-83-1):** `ordering=priority` orders Critical, High, Medium, Low (`TaskPriority`'s declared order); `-priority` the reverse. Before, `priority` was ordered as text: Critical, High, Low, Medium. A value outside the four (none can be written through the API) sorts after them. Requests, responses and filtering still use the text.
* **Tasks and project notes (Q-83-2):** the task list (`GET tasks/`, so My Work and the Tasks page) and the project notes list (`GET /api/organizations/projects/{id}/notes/`), the two routes that offer `priority` in their ordering fields.
* **How:** `apps/production/api/filtersets/priority.py` `PriorityOrderingFilter`, DRF's `OrderingFilter` with each allowed `priority` term turned into a `Case`/`When` rank annotation, direction kept; ties follow the request's next term, an unknown term is still dropped. `TaskViewSet.filter_backends` and the project-scoped list machinery (`_entity_list`) use it; the activity list keeps DRF's.
* No model, migration, setting or permission change; the frontend only sends the parameter.

## D-60 Submit for review finds the newest render on studio storage (CR-84)

Approved by the owner on 2026-12-10, with the recommended answers (Q-84-1 = A, Q-84-2 = A, Q-84-3 = A).

* **Where (Q-84-1):** `Project.render_folder` (blank = off, migration `production.0024`), a pattern of codes under the project's review folder (`{sequence}/{shot}/{department}`), checked as CR-82's work folder pattern is (code tokens only, a safe relative folder; trimmed of spaces and slashes). It is read and written with the review folder, by those who may change the project, and left out for everyone else (Q-RP-86).
* **The route:** `GET tasks/{id}/renders/`, with `task.update` and `version.create` (submit's rights), and only for the task's assignee (403 `not_your_task` otherwise). The pattern is filled with the task's codes (`publishing.work_paths`), and that folder is read under the root's mount (`resolve_mount`) with the folders below it: at most 3 levels and 2,000 entries, sorted by name, breadth first; `truncated` says a limit was reached. A folder reached through a symbolic link is never entered; a linked file is kept only when it resolves to a regular file inside the mount. No file is opened.
* **What counts:** what the review worker makes a copy from. Movies and stills by extension (`detect.CONTAINERS`). Numbered frames of the sequence formats (`<stem><. _ -><digits>.<ext>`), grouped per folder, stem, padding and extension into one sequence with `%0Nd`, its first and last frame, the count and the frames missing in between. A numbered movie stays a movie, and an EXR without a number is left out.
* **Which is newest (Q-84-2):** the latest modification time; a sequence's is its newest frame's, wherever that frame lies. Ties follow the path.
* **How many (Q-84-3):** at most 10, the newest first. The dialog fills in the newest once, when the storage tab opens and nothing was typed, and offers the rest to pick.
* **Unavailable:** `available: false` with no renders when review media is off, the project has no review folder or render folder, the folder's root is not read, or a code of the pattern is missing on the task (an asset task under a shot pattern). A folder that does not exist answers `available: true` with no renders.
* Paths are relative to the review folder, as `POST tasks/{id}/submit/` takes them; the review folder, the mount and any server path never reach a response. Submitting still checks the path itself (CR-77), so the listing grants nothing.

## D-61 A daily summary of your work (CR-85)

Approved by the owner on 2026-12-10, with the recommended answers (Q-85-1 = A, Q-85-2 = A, Q-85-3 = A, Q-85-4 = A). It amends the review pipeline's Q-RP-7 ("in-app only, no e-mail") for this one message, which each person turns on for themselves.

* **How it reaches the person (Q-85-1):** an e-mail, off by default: `NotificationPreference.daily_summary` (migration `notifications.0005`, with `summary_at`), read and written on `GET`/`PUT notifications/preferences/`, the switch "E-mail me a summary on working days" on the notifications page. A `PUT` may now send `muted_kinds`, `daily_summary` or both; what is left out stays, and an empty body is a 400 on `detail`.
* **What it names (Q-85-2):** task, version and project codes, statuses, due dates and counts; never note text, people's or clients' names. The subject counts (`StudioHub: 1 back, 1 due today`); the text lists one line per item and links to My Work when `FRONTEND_BASE_URL` is set.
* **When (Q-85-3):** `notifications.daily_summary`, beat, hourly at :25. It sends from 08:00 in the default work calendar's time zone (UTC without one), on that calendar's working days: its worked weekdays (Monday to Friday when it names none), not its non-optional holidays. At most once per person and studio day (`summary_at`). A day with nothing to say sends nothing but counts as made, so it is not asked again that day. Active, undeleted users with an address only. One person's failure is logged and leaves them unmarked, so the next hour tries again; the others go on.
* **What is in it (Q-85-4):**
  * **came back:** the person's unread `task_status` and `version_status` rows moved to Retake or Approved, written since the last summary (the last 24 hours for a first one). A Dailies decision is the version's row; the task's own move is quiet (CR-72).
  * **notes:** the count of unread `note_created`, `note_mention` and `note_reply` rows.
  * **due:** their tasks due by today still in their hands (Not Started, In Progress, Retake; not Pending Review, which waits on someone else), overdue first.
  * **to review:** the versions waiting for their review, counted as `GET versions/?to_review=mine` counts them.
  * Everything is in the person's reach now (the inbox's and the task and version selectors' rules, CR-73 included), at most 20 of each list.
* **`GET notifications/summary/`** answers the same for the caller, without the since-last-summary window (every unread move that came back), with the studio's `date`; My Work shows it as a **Today** card (hidden when quiet).
* Details settled while building: `summary_at` (a time, not a date) also marks where the next summary's window starts; a due task carries its `id` so the card links it; "mail not configured" is not a state (every environment has a mailer: development mailpit, tests locmem), so a failed send is what retries.

## D-62 A lead passes checked work on, recorded on the version (CR-86)

Approved by the owner on 2026-12-11 with the recommended answers (Q-86-1 = A, Q-86-2 = A, Q-86-3 = A). Step L2 of the lead and supervisor workflow.

* **`Version.checked_by`, `checked_at`** (migration `production.0025`): who passed the version on for approval and when, set once, never cleared; responses carry `checked_by_id`, `checked_by_name` (profile name, else e-mail; `""` when unchecked) and `checked_at`. A new version starts unchecked.
* **`POST versions/{id}/check/`** (`version.update`, the right a decision needs; `VersionCheckService`), body `{note?, frame_number?, reviewer_id?}`. Refused: the task out of the caller's reach 403; not Pending Review 409 `status_conflict`; already checked 409 `already_checked` (naming who); a version with no task or not the task's newest 400 on `version`; the caller is the version's artist or the task's assignee 403 `own_work` (D-47); a note without `note.create` 403.
* **Who receives it (Q-86-1):** `reviewer_id`, else the project's supervisor. The person must hold `task.approve`, fit CR-75's rule for a reviewer of the task (active, internal, a member who sees it) and not be its assignee; otherwise 400 `no_approver` on `reviewer_id`, and nothing changes.
* **The note (Q-86-2):** an open project note on the task linking the version, subject `Checked: <code>`, with its frame, as a decision's note; the artist reads it too.
* **Telling (C-RP-30):** `VersionChecked` → one `version_checked` row to the new reviewer ("Work was passed to you for approval"), addressed by name, so not mutable (`UNMUTABLE_KINDS`, migration `notifications.0006`).
* **Information only (Q-86-3):** a supervisor may approve unchecked work; a decision after the check leaves it in place. `GET versions/?checked=true|false` takes checked work first.
* **Frontend:** Pass to supervisor in the decision panel (Dailies, the version page) for people who may decide but not approve, on the task's newest version, not their own; "Checked by … , <time>" on the panel, on Dailies, on the version's overview, and a Checked badge and filter on the Versions list.

## D-63 Approving a shot is the supervisor's, after its tasks (CR-87)

Approved by the owner on 2026-12-11. Replaces D-52's note that leads approve and reopen shots.

* **Seeding:** `shot.approve` leaves the lead-artist role (`PRODUCTION_LEAD_PERMISSIONS`) and is in `WITHDRAWN_GRANTS["lead-artist"]`, so `init_platform` takes it from roles seeded before; the holders' cached permissions go with it. Leads keep `shot.update`. Supervisor, production admin, org admin and platform admin keep it.
* **Tasks first:** a shot moves to Approved only once every live task of it (not deleted, not Archived) is Approved; otherwise 409 `tasks_open`, "Approve these tasks first: A, B." (codes in order, at most 10, then "and more"). In `StatusService.transition_status`, so the approve route, a `PATCH` of `status` and a bulk update all follow it; system moves (`enforce=False`) do not. A shot with no live task may be approved.
* **Frontend:** Approve Shot and Reopen Shot already follow `shot.approve`; a refused approval shows the server's sentence; the confirmation says the tasks come first.

## D-64 A lead approves the team's time in one action (CR-88)

Approved by the owner on 2026-12-11, with the recommended answers (Q-88-1, Q-88-2, Q-88-3 = A).

* **`POST timelogs/bulk-approve/ {"ids": [...]}`**, up to 500 distinct ids, needs `timelog.approve`. Each log goes through `TimelogService.approve`, so every rule of a single approval holds: Submitted only, never the approver's own time, the first of two racing approvals wins. Only logs a single call could reach count (`bulk_scope`, CR-46).
* **Skipped, not refused** (Q-88-1): `{"approved": [ids], "skipped": [{"id", "reason"}]}`, in the order asked. The reasons are `own_time`, `not_submitted` (approved, rejected or draft, or approved meanwhile) and `not_found` (out of reach, deleted, unknown). The rest are approved in the same transaction. No `override_reason` is read from a bulk body.
* **Rejecting stays one by one** (Q-88-2): a rejection needs its own reason.
* **The person is told once** (Q-88-3): one `time_approved` row per person and project for each action, with the count and hours, pointing at the task of the newest approved log. It can be muted. Approving one log on its own route still tells nobody, as before.
* **Frontend:** the Time logs page ticks rows and offers Approve (with `timelog.approve`), saying what was skipped and why. A "Logged from" filter (this week, since last week), with Status Submitted and every row ticked, approves the week.

## D-65 Work that needs attention (CR-89)

Approved by the owner on 2026-12-11, with the recommended answers (Q-89-1, Q-89-2, Q-89-3 = A).

* **`GET projects/{id}/attention/`**, read-only, needs `project.view`, `task.view` and `version.view`. Only the tasks and versions the caller may open count (the single routes' narrowing), so a lead narrowed to a department sees that department's. Archived and deleted tasks never count.
* **Three lists**, each the first 50 with a `total`:
  * `waiting`: Pending Review versions waiting more than `waiting_days`, oldest first. `waiting_since` is the version's newest move to Pending Review in the status history, else its `created_at` (a submit makes the version in Pending Review and writes no history row for it).
  * `retakes`: live tasks not yet approved sent to Retake at least `retakes` times, counted per task (Q-89-2) in the status history; a move from Archived is a restore, not a retake (as CR-69 counts). Most first.
  * `overdue`: tasks past their due date in a working status (Not Started, In Progress, Retake), most overdue first. Due today is not late; a task with its reviewer (Pending Review) is not either.
* **Limits** (Q-89-1): `waiting_days` and `retakes`, 1 to 30, 3 by default; the answer repeats them. Out of bounds is 400.
* **Milestones** (Q-89-3): not linked to tasks, so the answer carries `next_milestone`, the project's next milestone not completed and due today or later, beside every overdue task.
* **Frontend:** a Needs attention page (`/attention`) with the project picker and the two limits.

## D-66 One summary per Dailies session (CR-90)

Approved by the owner on 2026-12-11, with the recommended answers (Q-90-1, Q-90-2, Q-90-3 = A). Amends D-48 for decisions made in a session.

* **A decision in a session** names its playlist: `POST versions/{id}/decision/` takes `playlist_id`, a playlist the caller may open that lists the version (a live entry); otherwise 400 on `playlist_id`. The decision is unchanged (the version, its task, its parts and the notes move as before). Its notices to the artist (the version's) and to the parts' assignees are not written; the decision is recorded in `production.SessionDecision` (migration `production.0026`), with its note text, its frame (kept only with a note) and its parts. A second held decision on the same version replaces the first.
* **Sending** (Q-90-1): `POST playlists/{id}/send-notes/`, with `playlist.view` and `version.update`, by someone who decided in the session or who holds `playlist.update` (403 otherwise). Each person is told once with a `dailies_notes` row ("Notes from Dailies"), which cannot be muted: the session's decisions on their work, in order, each with the version and task codes, the decision, the note and the frame. It answers `{"decisions", "people"}`; sending again sends nothing.
* **Who is told** (Q-90-3): each decision's version artist and task assignee, and the assignee of each part sent back with it, once each; only the decisions whose task they may open now (or the version, when its task was deleted). The row points at the task of the newest one.
* **Nothing is lost** (Q-90-2): beat `production.send_session_notes`, every 15 minutes, sends every session whose newest held decision is an hour old, also when its playlist was archived.
* **Without `playlist_id`** nothing changes: one notice per decision, as D-48 says.
* **Frontend:** Dailies played from a playlist sends `playlist_id` and shows Send notes to artists with the count waiting (`notes_waiting` on the playlist's detail). The inbox lists a `dailies_notes` row's decisions, and desktop notices (B6a) announce it.

## D-67 The daily summary for leads and reviewers (CR-91)

Approved by the owner on 2026-12-11, with the recommended answers (Q-91-1, Q-91-2, Q-91-3 = A). Extends D-61.

* **`team_overdue`**: for a holder of `task.create`, the late tasks (past due, in a working status) of the people they lead, as My Team (Q-91-1): on each project of an internal membership, the membership's department, or the whole project without one (the single routes' narrowing gives exactly that). Assigned to someone else only (the person's own tasks are in `due`); unassigned tasks are left out. The first 10, overdue first, with the total.
* **`review_waiting`**: `oldest_since`, when the oldest version waiting for the person's review reached Pending Review (as D-65 reads it), and `over_days`, how many have waited more than 2 days.
* **The e-mail** names codes, projects, statuses and dates of the team's late tasks, never the assignees (Q-91-2, as Q-85-2); the Today card on My Work shows the names. A summary whose only news is the team's is still sent.
* **Who** (Q-91-3): everyone who turned the summary on; the sections are empty, and left out, for people who lead nobody.

## D-68 A narrowed member lists the members of their department (CR-92)

Approved by the owner on 2026-12-11, with the recommended answers (Q-92-1, Q-92-2 = A). Amends ADR-0033 D2's narrowing.

* **`GET projects/{id}/members/`** answers an internal member whose membership on the project is narrowed (a department, a show, or both) and who holds `project.view`, with the **active, internal members who share that narrowing**: the same department, by `department` in any case or by `department_id` (as a task's department is matched), and the same show when the caller's is bound to one. Several narrowed memberships on the project add up.
* **Anyone narrowed**, artists included (Q-92-2): they see colleagues in their own department, whose names they already meet on its tasks.
* **Unchanged:** a whole-project member and an administrator get every member; an external member, an inactive one and a stranger get 404; adding a member and changing or removing one by id (CR-37) still need whole-project access; the project's other whole-project views stay closed to narrowed members.
* **Frontend:** My Team reads the members for a department lead too, and lists who in the department has no open task (Free).


## D-69 My Reviews: the work nobody reviews, and a department's work by its tasks (CR-93)

Approved by the owner on 2026-12-11: Q-93-1 = B (My department lists everything waiting in the department, passed on or not), Q-93-2 = A (the No reviewer queue is shown to holders of `task.approve` or `project.update`), Q-93-3 = A (a whole-project lead picks from the members' departments and those of the waiting work).

* **`GET versions/?to_review=none`**: Pending Review versions on a live, not archived task with no reviewer, inside the caller's reach, as `to_review=mine` is read. Before, a version whose task had no reviewer was on nobody's Dailies and nothing listed it (70 of 73 on the development stack).
* **`GET versions/?task_department=<name>`**: by the task's department, case ignored, as the narrowing matches a task's department. The version's own `department` filter is unchanged; Submit for review leaves that field empty, so it cannot find submitted work.
* **Version responses** carry `task_department`, `task_reviewer_id` and `task_reviewer_name`, under the rule of `task_code` (C-RP-61): empty when the caller could not open the task. They show what the task already shows.
* **Frontend:** My Reviews (`/my-reviews`): Assigned to me, Passed to me, My department (leads: `task.create`), No reviewer (Q-93-2); a row opens Dailies on the same queue; No reviewer sets the task's reviewer (`task.update`).
* Step 2, routing by a lead per department and by a CG and a VFX supervisor, is a later CR.

## D-70 Review routing by department and by asset or shot (CR-94)

Approved by the owner on 2026-12-12: Q-94-1 = A (one new field, `cg_supervisor`; `supervisor` is the VFX supervisor), Q-94-2 = A (a default-reviewer rule may name a department), Q-94-3 = A (the coordinator, CG supervisor and supervisor are told when a submit finds no reviewer).

* **`Project.cg_supervisor`** (migration `production.0027`): reviews the work of assets. `supervisor` is the VFX supervisor: shots, sequences, and assets too while there is no CG supervisor. Written by the project's create and update routes as `supervisor` is, without a check on write: routing uses a person only if they fit (active, internal, a membership covering the whole project).
* **A rule for a department** (`ProjectDefaultReviewer.department`): one rule covers each of the department's task types, matched with the task's department in any case. A rule names a task type, or a department, or neither; never both (a 400, and a database check). One rule per department and project, case ignored. Its reviewer must cover the whole project or be narrowed to that department.
* **The order for a task without a reviewer** (task create, submit, `apply`): the rule for its type; for its department; for every other task; for an asset's task the CG supervisor; the supervisor. The assignee and anyone who does not fit are skipped. A project that sets neither a CG supervisor nor a department rule routes as before.
* **Pass to supervisor** without a named receiver hands an asset's task to the CG supervisor when the project has one, otherwise to the supervisor; a shot's or sequence's task to the supervisor. The receiver still needs `task.approve` and must fit (D-62); a CG supervisor who does not is a 400 naming both, not a silent hand-over to the supervisor.
* **No route at submit:** the project's coordinator, CG supervisor and supervisor, whoever is set, get one `review_unrouted` notice per submit (migration `notifications.0008`), after commit, through the fan-out's rules (never the artist, only someone who may open the version). It can be muted.
* **Frontend:** the project's Reviewers tab names the VFX supervisor, CG supervisor and coordinator (from the members, `PATCH projects/{id}/`) and takes rules by department; it says who stands in for an asset's task and for the rest, and warns when a named supervisor cannot. Pass to supervisor names its receiver. Tasks that already have a reviewer keep them; `apply` fills only empty ones.

## D-71 The summary of one project, for My Work's Today card (CR-95)

Approved by the owner on 2026-12-12: Q-95-1 = A (the daily e-mail keeps covering every project), Q-95-2 = A (a project the caller can't see gives the empty summary).

* **`GET notifications/summary/?project=<id>`** narrows every section to that project: what came back and the unread notes by the inbox row's project, what is due, the team's late tasks and the review queue (`to_review`, `review_waiting`) by the task's project. Each is still read inside the caller's reach. Without `project`, or with it empty, the answer is unchanged.
* **A project the caller can't see, or one that doesn't exist,** gives the empty summary, as a list filtered by it gives no rows; a value that isn't an id is a 400 on `project`.
* **The daily e-mail** (`SummaryService.run`) leaves `project` out: it arrives outside the app, where there is no toolbar.
* **Frontend:** the Today card sends the toolbar's project (the rule of 2026-12-12, `frontend/CLAUDE.md`), keys its query by it and reads it again on a switch; without a project it is not shown.

## D-72 Whoever creates a project is a member of it (CR-100)

Asked for by the owner on 2026-12-17. Amends D-14, which gave an administrator no membership because the server shows them every project.

* **`POST projects/`** makes its creator a member whoever they are: administrators by role and superusers too. The label stays "Production Admin" and grants nothing.
* **Why:** the browser knows a superuser but not an administrator by role, and goes by memberships for everyone else. Their new project was missing from the toolbar, and nothing could be created in it.
* **Existing projects** (data migration `production.0028`): a creator with no membership row gets one. One who was removed, suspended or ended, or whose account is inactive or deleted, stays as they are.
* An administrator by role sees the projects of others too: D-73.

## D-73 An administrator by role sees every project in the browser (CR-101)

Approved by the owner on 2026-12-17: Q-101-1 = A.

* **`GET /auth/me/`** (and the user a sign-in returns) carries `all_projects`: true for a superuser and for a holder of a role of ADMIN priority, from `ProductionBaseSelector.is_platform_admin`, the rule every project route already applies. Read only, and it grants nothing: the server checks each request as before.
* **The browser** treats such a person as it treated a superuser when the question is which projects they reach: the toolbar, a project's page and the checks inside a project. A narrowed or client membership doesn't narrow them, as on the server.
* **Permission codes still apply.** An administrator by role without `shot.delete` isn't offered it. What needs `is_superuser` still does.

## D-74 One reporting route that adds up hours, retakes, completed tasks and versions (CR-104)

Approved by the owner on 2026-12-17: Q-104-1 = A (approved hours count, submitted ones stand beside them), Q-104-2 = A (a retake is its task's present assignee's), Q-104-3 = A (the existing permissions decide who may compare people).

* **`GET analytics/query/`** adds up one measure, grouped one way, over rows the caller could open one by one: the lists' narrowing, and only their own hours without `timelog.view_all`. A total therefore holds nothing hidden from them, and taking one figure from another reveals nothing.
* **The measures are the ones the screens already count:** hours as a task's "Hours logged" (approved entries, corrections included), retakes as Needs attention (D-65), completed tasks as the dashboard's velocity. None is a new definition.
* **A completed task counts once in each week and once in the total.** Finished, reopened and finished again in another week, it is in both weeks, so weeks can add up to more than the total.
* **Status history has no narrowing of its own.** It is read only through the tasks in the caller's reach; a deleted task's history is left out.
* **Vendor and client members:** the projects they reach as such are left out, whatever else they are a member of.
* **It refuses what a list route ignores:** an unknown, empty or repeated parameter, and an unknown id or department, are a 400. In a figure each would read as a confident wrong number. A project out of reach gets the same words as one that doesn't exist.
* **Not recorded:** who had a task when it was sent back. Retakes and completed tasks per person go by who has it now.
