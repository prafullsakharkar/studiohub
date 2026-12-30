# Backend change requests

Rule (HARD RULE 1): no backend file is changed without explicit approval. Each entry states the problem, evidence, the minimal proposed diff, and whether a frontend workaround exists. **Status:** entries are PROPOSED unless marked otherwise below. On 2026-10-29 the user approved CR-02, Q-03 and Q-05; they were applied as three separate backend commits (see the table). Everything else is still unapplied.

| ID | Title | Blocks frontend work? | Severity |
|---|---|---|---|
| CR-01 | Stale deprecation registry marks the only directory/RBAC routes as deprecated | No (frontend ignores the headers) | Medium |
| CR-02 | 18 enforced permission codes are never seeded | **APPLIED** (`b728528`): seeded and assigned per Q7 | High |
| CR-03 | `AuditLog` list has no `target_id` filter | Worked around: `/audit/?search=<id>` matches `target_id`; EntityHistory keeps rows whose `entity_id` is the record | Medium |
| CR-04 | ChangeLog does not track several editable models | **Confirmed live (Phase 4):** positions, client/vendor contracts and contacts, catalog rows leave no entry; clients track only some fields | Medium |
| CR-05 | Dev seed commands are broken | No (tests use factories) — but blocks a seeded dev backend for e2e/manual verification | Medium |
| CR-06 | Unmapped methods return 403 instead of 405 on `MethodPermissionMixin` views | No | Low |
| CR-07 | Superuser fallback permission list contains non-catalog codes | No (frontend treats `is_superuser` as all) | Low |
| CR-08 | 19 views missing from the OpenAPI schema; 35 untyped `OBJECT` responses | No (hand-written types from samples) | Low |
| CR-09 | `CONTRACTS.md` states default page size 20; actual 25 | No (doc only) | Low |
| CR-10 | Server-side CSV/Excel export (`?format=csv` on list views; renderers already exist in `apps/core/api/renderers/`) | No (client-side export works up to ~10k rows) | Low — optional |
| CR-11 | httpOnly refresh-token cookie for the SPA | No (refresh token in `localStorage` with XSS hygiene) | Low — optional, security hardening |
| CR-13 | `archive` on projects and shows was missing from the viewsets' permission_map (403 even for a superuser) | **APPLIED** (`archive` only; see the amended entry): `check-existence` on projects/shows turned out to be unimplemented, so it stays fail-closed | Medium — bug |
| CR-14 | A timelog that is not an adjustment accepts negative `duration_hours` | **APPLIED**: 400 unless an adjustment (create and update) | Medium — bug |
| Q-16 | An `artist` can update any task of the project (assignee, status), not only their own | Question for the owner | — |
| Q-17 | Task Board / Calendar / Timeline views were not rebuilt in Phase 6 | Question for the owner | — |
| CR-15 | `archive` is missing from the `permission_map` of the media and review viewsets (403 for everyone, like CR-13) **APPLIED**: media `archive` needs `media.update`, reviews `review.delete` (C-47); the screens now use the `archive` action | Low — bug |
| CR-16 | Missing validation: a review accepts any `status` on create, an empty review comment is saved, any text is accepted as a verdict, media `media_type` is free text, workflow `code` is not unique (a clone repeats `<code>-COPY`) **APPLIED for status, comment text and verdicts** (C-48..C-50); `media_type` stays free text and workflow `code` uniqueness is not enforced (by decision) | Low |
| Q-18 | Automation rules are stored but nothing fires them (`execution_count` is written only by a seed command) and workflow `simulate` is a stub that reports every node a success | Question for the owner: is an engine planned? The screens say what is stored, not what runs | — |
| Q-19 | Playlist sharing is a record only: nothing reads `share_settings` (no public link, passcode check, expiry or client approval exists), and `expires_at` is stored as free text | Question for the owner: is a public review page planned? The share dialog says the flags are only recorded | — |
| CR-17 | The delivery lists (`/deliveries/` and the project route) ignore every filter but `search` and `ordering`: `status`, `client`, `project_id`, `delivery_method`, `destination_id` all answer the same rows | **APPLIED** (`DeliveryFilterSet`, API-DLV-20): the list and the project route filter by status (read or stored words), client, project, destination, method; the list offers the filters | Medium — missing feature |
| CR-18 | `DELETE /deliveries/{id}/` succeeds in any state, including Submitted and Completed (the contract says Draft or Cancelled only) | **APPLIED** (API-DLV-21): only a Draft or a Cancelled delivery can be deleted (409 `delivery_not_editable`) | Medium — bug |
| CR-19 | A destination's `type` accepts any text (the model has seven choices and the serializer does not check them) | **APPLIED** (API-DLV-22): `type` must be one of the seven; a saved row keeps its old value when sent back unchanged | Low |
| CR-20 | `remove-version` after the delivery was validated or prepared is a generic 409 `conflict`: the append-only QC rows protect the item | **APPLIED** (API-DLV-23, migration `0003_qc_item_set_null`): a checked item can be removed; its check rows stay as history | Medium — bug |
| CR-21 | Delivery history, QC rows, `signed_off_by` and `client_answered_by` name people by user id only (production status histories carry `actor_name`) | **APPLIED** (API-DLV-24): `actor_name`, `checked_by_name`, `signed_off_by_name`, `client_answered_by_name` beside the ids | Low |
| CR-22 | The export-job list ignores every filter but `search` and `ordering`, its rows carry no project id, the detail has no `version_id`, and there is no project route for jobs | **APPLIED** (`PublishFilterSet`, API-PUB-15): the list filters by status, tool, entity type, project and version; rows carry `project_id`, the detail `version_id` | Medium — missing feature, blocks the project jobs tab |
| CR-23 | `DELETE /publishing/{id}/` succeeds in any status and for a job that has registered files (the contract says it is refused for those) | **APPLIED** (API-PUB-16): only Pending and Cancelled jobs, and never one with registered files (409) | Medium — bug |
| CR-24 | A publish destination's `type` accepts any text (the model has seven choices), as in CR-19 | **APPLIED** (API-PUB-17): `type` must be one of the seven; a saved row keeps its old value when sent back unchanged | Low |
| CR-25 | The scheduling lists ignore nearly every filter (resources: type, status, department, calendar; bookings: resource, status; leave: status, resource, type; events: project, type, status and any date window; milestones: status, kind, project by code); event rows carry no project id; two error bodies are not objects | **APPLIED** (API-SCH-15..18): the lists filter, event rows carry `project_id`, the two error bodies are objects with plain text | Medium — missing feature |
| CR-26 | All six settings lists ignore their filters (`is_active`, `status`, `feature_type`, `data_type`, `category`, `code__icontains`, …) and show archived rows: the viewsets read `FilterSet.queryset` (the input) instead of `.qs` (the result) | **APPLIED** (branch `sync/backend-cr-26-31`): `.queryset` → `.qs` in the six viewsets | Medium — bug |
| CR-27 | A `select` setting definition accepts `choices` as plain strings, then creating its value is a **500** (the validator reads `c["value"]`) | **APPLIED**: the definition serializer checks `choices` (objects with `value` and `label`; a select needs at least one) | Medium — bug (500) |
| CR-28 | Tags (`/core/tags/`) have no permission model: any signed-in user, even one with no role, creates, renames and deletes any tag, including `is_system` tags, and can set `is_system`; colours are not checked; a create answers without an `id` | **APPLIED**: reads for anyone signed in, writes need `settings.manage`, system tags are a platform administrator's, hex colour, ids in the answers | High — security gap |
| CR-29 | Missing validation in settings: a feature flag's `percentage` is unbounded (150 accepted); `schedule` accepts no dates, an end before the start, and naive date-times (and answers 200); a localization's `week_start` is unbounded (9 accepted); theme colours are length-checked only; the active theme can be deleted | **APPLIED**: percentage, schedule, `week_start`, hex colours, the last active theme; `is_enabled` follows `status` (Q-21) | Low-Medium |
| CR-30 | The project dashboard's `schedule.milestones` are five invented phases (fixed names, dates at fractions of the project's span, statuses from the overall progress %), not the project's milestones; Scheduling's provider already serves the real ones to `/organizations/projects/{id}/schedule` | **APPLIED** (branch `sync/backend-cr-26-31`): `schedule.milestones` are the project's own, read through the scheduling provider | Medium — bug |
| CR-31 | Dashboard counts disagree with the rules: the per-task `is_overdue` flags Approved tasks past their date while `overdue` does not; a Cancelled delivery past its date counts as late, a Completed one is not "delivered" (its word is `completed`, the list has `complete`), and everything else not delivered is "upcoming" | **APPLIED**: one overdue rule for the flag and the count; a Cancelled delivery is neither late nor upcoming; `completed` and `signed off` count as delivered | Medium — bug |
| Q-01 | Contacts list 403 for users without directory roles despite an empty `permission_map` entry | Question | — |
| Q-02 | Attachments accept an empty body | Open question for the owner | — |
| Q-03 | `change-password` ignores `confirm_password` | **APPLIED** (`553b481`): validated when present, still optional | Low |
| Q-04 | `/auth/me/` does not say what the session still owes | Deferred (client handles it) | Low |
| Q-05 | A user with no roles is labelled "Artist" | **APPLIED** (`ad874da`): empty role; Header/Sidebar show "No role" | Low |
| Q-06 | Invalid filter values: 400 on departments, empty 200 on tasks | Noted | Low |

---

## CR-01 — Stale deprecation registry for the flat directory/RBAC routes

**Problem.** `apps/core/api/deprecations.py:28-45` marks `/api/v1/(departments|teams|offices|people|positions|work-calendars|work-hours|calendars|holidays|roles|groups|permissions|api-keys|pats|clients|vendors)` and `/api/v1/organization/.+` as deprecated, with replacement `/api/organizations/{organization_id}/<resource>/`. That replacement tree no longer exists: organizations were removed (ADR-0034, `apps/organization` gone). The flat routes are the **only** routes for these resources, and `CONTRACTS.md` API-GEN-01 names `/api/v1/{roles,groups,permissions}/` as canonical.

**Evidence.** `DELETE /api/v1/departments/{id}/` and `GET /api/v1/departments/{id}/` respond with `Deprecation: true`, `Sunset: Mon, 01 Mar 2027 00:00:00 GMT` ([samples/_misc/conflicts_and_pagination.json](samples/_misc/conflicts_and_pagination.json), keys `department_delete_referenced`, `department_detail_after_delete`). The schema marks these paths `deprecated: true`, so generated frontend types flag them as deprecated too.

**Proposed diff.**
```diff
--- a/backend/apps/core/api/deprecations.py
+++ b/backend/apps/core/api/deprecations.py
@@ DEPRECATED_API_PATHS: tuple[tuple[re.Pattern[str], str], ...] = (
-    # Flat frontend-contract aliases -> nested /api/organizations/<org>/<resource>/
-    (
-        re.compile(
-            r"^/api/v1/"
-            r"(departments|teams|offices|people|positions"
-            r"|work-calendars|work-hours|calendars|holidays"
-            r"|roles|groups|permissions|api-keys|pats|clients|vendors)"
-            r"(/|$)"
-        ),
-        "/api/organizations/{organization_id}/<resource>/",
-    ),
-    # Namespaced organization tree -> nested /api/organizations/<org>/<resource>/
-    (
-        re.compile(r"^/api/v1/organization/.+"),
-        "/api/organizations/{organization_id}/<resource>/",
-    ),
     # Identity auth namespace -> /api/v1/auth/*
```
plus the matching assertions in the deprecation tests, and a note in `docs/api/API_MIGRATION_MATRIX.md`.

**Frontend workaround.** Yes: keep using the flat routes and ignore the headers. The change is needed only to stop the backend advertising a sunset date for routes with no successor.

## CR-02 — 18 enforced permission codes are never seeded

**Problem.** Viewsets enforce these codes via `permission_map`, but `init_platform` (`apps/core/management/commands/init_platform.py`, `PERMISSION_SPECS`) never creates them, and no migration does. They are defined only as constants (`apps/identity/constants/permissions.py`, `apps/settings/constants/permissions.py`). No role can carry them, so **only superusers** can pass these checks:

`settings.view`; `identity.user.activate`, `identity.user.archive`, `identity.user.deactivate`, `identity.user.restore`, `identity.user.reset_password`, `identity.user.change_password`; `identity.ip_blacklist.{view,create,update,delete}`; `identity.login_attempt.{view,create}`; `identity.login_history.view`; `identity.security_event.{view,create}`; `identity.profile.delete`; `identity.trusted_device.delete`.

**Evidence.** [`tools/perm_catalog.py`](tools/perm_catalog.py) (catalog: 127 codes; enforced: 126; enforced-but-unseeded: the 18 above). Samples: `GET /api/v1/settings/{categories,definitions,localizations,system-settings,themes}/` → 403 for the `artist` and no-role users ([samples/settings/](samples/settings/)); `GET /api/v1/identity/{security-events,login-history,login-attempts,ip-blacklist}/` → 403 for every non-superuser.

**Proposed diff (sketch — the role assignment is a product decision).**
```diff
--- a/backend/apps/core/management/commands/init_platform.py
+++ b/backend/apps/core/management/commands/init_platform.py
 PERMISSION_SPECS: list[tuple[str, str, str]] = [
+    ("settings.view", "View settings", "settings"),
+    ("identity.user.activate", "Activate users", "identity"),
+    ("identity.user.deactivate", "Deactivate users", "identity"),
+    ("identity.user.archive", "Archive users", "identity"),
+    ("identity.user.restore", "Restore users", "identity"),
+    ("identity.user.reset_password", "Reset user passwords", "identity"),
+    ("identity.user.change_password", "Change user passwords", "identity"),
+    ("identity.security_event.view", "View security events", "identity"),
+    ("identity.login_history.view", "View login history", "identity"),
+    ("identity.login_attempt.view", "View login attempts", "identity"),
+    ("identity.ip_blacklist.view", "View IP blacklist", "identity"),
+    # …remaining codes from the list above
     …
 ]
```
and add them to the `org-admin` / `platform-admin` role specs (decision needed: which roles). `init_platform` is idempotent, so existing databases pick them up on the next run. Tuple shape must follow the existing `PERMISSION_SPECS` entries.

**Frontend workaround.** Partial and fragile: an admin could create the rows through `POST /api/v1/permissions/` and grant them with `POST /api/v1/roles/{id}/permissions/`. That works only if the admin already has `identity.permission.create`, and it would diverge between environments. Until this is resolved the frontend will show these screens to superusers only and degrade to a "no permission" state for everyone else.

**Questions for you.** Which roles should hold `settings.view` and the identity lifecycle/security codes? Is superuser-only intended for some of them?

## CR-03 — `AuditLog` has no `target_id` filter

**Problem.** `AuditLogFilter` (`apps/audit/filters/audit_log.py:12-30`) filters by `severity`, `target_type`, `actor`, `action`, `created_at` only. Deliveries, publishing, scheduling, masterdata and attachments write **AuditLog** rows (business actions such as approve/reject/sign-off), so a detail page cannot fetch "this object's audit entries". `ChangeLog` already supports `target_id`.

**Evidence.** Filter fields from [`tools/audit_filters.py`](tools/audit_filters.py): `AuditLogViewSet ['action', 'actor', 'created_at', 'created_at__gte', 'created_at__lte', 'severity', 'target_type']`; `ChangeLogViewSet [... 'target_id', 'target_type', 'user']`.

**Proposed diff.**
```diff
--- a/backend/apps/audit/filters/audit_log.py
+++ b/backend/apps/audit/filters/audit_log.py
         fields = {
             "severity": ["exact"],
             "target_type": ["exact"],
+            "target_id": ["exact"],
             "actor": ["exact"],
             "created_at": ["exact", "gte", "lte"],
         }
```
(`/api/v1/audit/` (`AuditCompatViewSet`) reuses the same filter class, so both endpoints gain it.) Plus one filterset test.

**Frontend workaround.** Only by downloading every AuditLog row of a `target_type` and filtering client-side, which is unbounded. The History panel can ship with ChangeLog + status-history only and add AuditLog rows once this lands.

## CR-04 — ChangeLog does not track several editable models

**Problem.** `apps/audit/signals/change_tracking.py:223-257` (`_TRACKED_MODEL_PATHS`) omits models that have full CRUD in the API: production `Show`, `Media`, `Playlist`, `EditorialTrack`, `Workflow`, `TaskTemplate`; masterdata `Position`, `ClientContact`, `VendorContact`, `ClientContract`, `VendorContract`, all catalog types/statuses/software; settings (all six models); publishing `PublishedFile`, `PublishDestination`, `StorageRoot`; deliveries `DeliveryDestination`. Edits to these leave no field-level history, so their detail-page History tabs would be empty.

**Evidence.** The tracked list itself; to be confirmed with a write-then-read check per module during its phase (Part C verification). Some omissions may be deliberate (settings may be audited elsewhere; RBAC rows emit `SecurityEvent`).

**Proposed diff.** Add the confirmed models to `_TRACKED_MODEL_PATHS` (one line each), with `audit_exclude_fields` where values are sensitive. Exact list to be fixed per module phase.

**Frontend workaround.** None for field-level history; the UI will show "no history recorded" for those entities.

## CR-05 — Dev seed commands are broken

**Problem.**
1. `seed_dev` fails at import: `apps/core/management/commands/seed_dev.py:1281` imports `approve_delivery`, `reject_delivery` from `apps.deliveries.services.delivery`; they no longer exist (the viewset now calls `DeliveryService.record_client_answer`, `apps/deliveries/api/viewsets/delivery.py:268-300`).
2. `seed_studiohub` / `seed_demo_data` require the frontend mock dataset at `frontend/src/mocks/db` (`seed_studiohub.py:350-362`), which was removed with MSW.

**Evidence.** Phase 0 run: `ImportError: cannot import name 'approve_delivery' from 'apps.deliveries.services.delivery'`; `CommandError: No mock dataset found. Set STUDIOHUB_REACT_MOCKS to .../src/mocks/db.`

**Proposed diff.** (1) Replace the two imports and their call sites (`seed_dev.py:1362-1380`) with `DeliveryService.record_client_answer(...)` as the viewset does. (2) Either vendor the mock dataset as backend seed fixtures or make `seed_demo_data` skip the overlay when the dataset is missing (it already has `--skip-base`; add a `--no-mock-overlay` path).

**Frontend workaround.** Not a frontend problem, but without a working seed there is no realistic dev database for end-to-end verification. Phase 0 used factories inside a rolled-back test transaction instead.

## CR-06 — Unmapped methods return 403 instead of 405

**Problem.** `MethodPermissionMixin` views (`apps/scheduling/api/views/capacity.py:35-42`) deny any method missing from `permission_map` with 403 before dispatch, e.g. `GET /api/v1/scheduling/resolve-overbooking/` → 403 for a superuser ([samples/scheduling/scheduling__resolve-overbooking.json](samples/scheduling/scheduling__resolve-overbooking.json)).

**Proposed diff.** In `MethodPermissionMixin.get_required_permissions`, return no requirement for methods the view does not implement so DRF answers 405. **Frontend workaround:** yes (never call unmapped methods).

## CR-07 — Superuser fallback permission list contains non-catalog codes

**Problem.** `serialize_frontend_user` (`apps/identity/api/serializers/frontend_user.py`) returns a hard-coded 23-code list for superusers without grants, including codes that are not in the catalog (`user.manage`, `settings.update`) and omitting most real codes. The backend itself lets superusers do everything.

**Proposed change.** Return `[]` plus `is_superuser: true` (already present) or the full catalog. **Frontend workaround:** yes — treat `is_superuser === true` as all permissions (planned for Phase 1).

## CR-08 — Views missing from the OpenAPI schema

**Problem.** spectacular cannot introspect 19 APIViews (no `serializer_class`): the 17 project-scoped views (`apps/production/api/views/project_scoped.py`), `AttachmentDownloadView`, `VersionInfoView`. 35 endpoints declare `responses=OpenApiTypes.OBJECT` (auth, MFA, capacity, several actions).

**Proposed change.** Add `@extend_schema(responses=...)` with response serializers. **Frontend workaround:** yes — hand-written types validated against [samples/](samples/).

## CR-09 — `CONTRACTS.md` page-size drift

`docs/identity/CONTRACTS.md` API-GEN-04 says the default page size is 20 (`drf.py:13`), but `BasePagination.page_size = 25` (`apps/core/api/pagination/base.py`) wins; verified 25 rows on a 34-row list. Doc fix only (either the doc or the class attribute).

## CR-10 — Server-side export (optional)

**Problem.** Q4 requires exporting every row matching the current filters. Client-side this means one request per 500 rows (a 20,000-row task list = 40 requests) and holding everything in memory. `apps/core/api/renderers/{csv,excel}.py` exist but no view enables them.

**Proposed change.** Add the CSV renderer to the list views that need export (or a `?format=csv` with `pagination_class=None` for that format), streaming the response. **Frontend workaround:** yes, the Phase 1 `exportAll()` utility; switch to the server endpoint per resource if this lands.

## CR-11 — httpOnly refresh cookie (optional)

**Problem.** The refresh token must live in JavaScript-readable storage today, so an XSS bug can steal a 7-day credential. **Proposed change.** `/auth/login/` and `/auth/refresh/` also set the rotated refresh token as an `HttpOnly; Secure; SameSite=Strict` cookie scoped to `/api/v1/auth/`, and `/auth/refresh/` accepts it when the body is empty (needs CSRF consideration). This would alter the trust model, so it needs an ADR. **Frontend workaround:** yes (Q6 recommendation).

## Q-01 — Contacts list enforcement

`ClientContactViewSet` / `VendorContactViewSet` have `permission_map['list'] = []` (authenticated is enough), yet `GET /api/v1/client-contacts/` returns 403 for the no-role and `artist` users while `/clients/` returns 200 ([samples/masterdata/](samples/masterdata/)). Something else (a PII guard?) enforces it. Intended? Which code grants it? Resolved during the masterdata phase.

## Q-02 — File-less attachment records

`POST /api/v1/core/attachments/` (and the `/api/v1/attachments/` alias) with an empty JSON body answers `201` and stores a blank record (`{"file": null, "name": "", "file_type": "document", "mime_type": "", ...}`), for any authenticated user. Evidence: [samples/core/core__attachments.json](samples/core/core__attachments.json) `create_empty_400` / `create_norole_403` (both 201; the sample keys were named for the expected 400/403 before the capture). Cause: `AttachmentCreateSerializer.file = FileField(required=False, allow_null=True)` (`apps/core/api/serializers/attachment.py:97`). Access control itself is by design (`IsAuthenticated`, rows scoped to the uploader).

**Question for the owner:** are metadata-only attachments (no file) intended, e.g. for externally stored files addressed by `storage_key`? If not, `file` should be `required=True` on create. **Frontend impact:** none — the upload primitive always sends a file and validates size/type client-side. Not blocking; no change proposed until answered.

## Q-03 — `change-password` does not compare `confirm_password`

`POST /api/v1/auth/change-password/` with `confirm_password` different from `new_password` answers `200 "Password changed. All sessions have been signed out."` and changes the password. Evidence: [samples/identity/_restricted_sessions_flow.json](samples/identity/_restricted_sessions_flow.json) `change_password_confirm_mismatch`. `reset-password` does compare them (`400 {"confirm_password": ["Passwords do not match."]}`, [samples/identity/_auth_password_reset_flow.json](samples/identity/_auth_password_reset_flow.json) `reset_mismatch`).

**Impact / workaround:** none needed for correctness — the frontend compares them before sending (`ChangePasswordPage`). Any other client (or a script) can still mistype a new password and lock itself out. **Proposed change if wanted:** validate the pair in the change-password serializer, as reset-password does. Awaiting a decision; no change made.

## Q-04 — `/auth/me/` does not say what the session still owes

A restricted session (see [restricted sessions](samples/identity/_restricted_sessions_flow.json)) learns it owes MFA enrollment only from the login response (`mfa_enrollment_required`) or from the first `403 {code: mfa_enrollment_required}`. After a page reload there is no flag in `/auth/me/` (`restricted_me` has none), so the client discovers the restriction through one failing request. Handled on the frontend (any restricted 403 routes to the right screen), so nothing is blocked; one wasted request per reload. **Optional improvement:** add `pending_actions: ["mfa_enrollment_required", ...]` to the `/auth/me/` payload.

## Q-05 — a user with no roles is labelled `role: "Artist"`

`serialize_frontend_user` falls back to the display name `"Artist"` when the user has no role (`frontend_user.py`, `role_name = "Artist"`), so a user with **no** roles is shown as an Artist. Display only (authorization uses `permissions[]`), but it is misleading in people/admin lists. Related to CR-07. Proposed: return `""`/`null` and let the UI show "No role".

## Q-06 — inconsistent handling of invalid filter values

`GET /api/v1/departments/?department_type=wizard` → `400 {"department_type": ["Select a valid choice. wizard is not one of the available choices."]}` ([samples/masterdata/_departments_flow.json](samples/masterdata/_departments_flow.json) `list_invalid_type_filter`), while `GET /api/v1/tasks/?project=not-a-uuid` → `200` with an empty list ([samples/_misc/conflicts_and_pagination.json](samples/_misc/conflicts_and_pagination.json) `invalid_filter_value`). The frontend only sends values from controlled selects, so it is not affected; noted for contract consistency.

## Note — `/health/` is liveness only

`GET /health/` returns `{"status": "ok"}` without touching the database (`config/urls.py`). It proves the process is up, not that the database is reachable. If a readiness probe is wanted (the frontend server's `isDjangoRunning` and any load balancer), it needs a separate route. Not requested.

---

## Phase 2 findings (identity administration)

Evidence for all of these: [samples/identity/_identity_admin_flow.json](samples/identity/_identity_admin_flow.json), captured through the real MFA-enrolled JWT flow by [tools/test_capture_identity_admin.py](tools/test_capture_identity_admin.py).

### CR-12 — Creating a user whose e-mail differs only by case is a 500 (**bug**) — **APPLIED**
Fixed in `UserCreateSerializer.validate_email` (case-insensitive check, same 400 message as the exact duplicate); regression test `test_create_user_duplicate_email_differing_only_by_case_is_400` fails without the fix.

`POST /api/v1/identity/users/` with `new@example.test` then `NEW@example.test` → the second answers `500 {"detail": "Internal server error."}` (`users_create_duplicate_case`). The exact duplicate is a clean `400 {"email": ["user with this email already exists."]}` (`users_create_duplicate_exact`). The uniqueness check is case-sensitive but a case-insensitive unique index (or `User.objects.get(email__iexact=…)` in the service) rejects it later as an unhandled `IntegrityError`. **Proposed fix:** compare case-insensitively in the serializer/`UserService.create` and return the same 400 as the exact duplicate. **Frontend workaround:** none that is reliable (a pre-check `GET /identity/users/?email=` is exact-match); the form shows the generic server error with its request id. *Needs your approval; not applied.*

### Q-07 — `POST /roles/` and `POST /groups/` return no `id`
Both answer `201` with only the submitted fields (`{"name", "code", "description", "parent", "scope", "priority"}`); `id`, `uuid`, `is_system`, … are missing (`roles_create_has_id`, `groups_create_has_id`: false). `POST /identity/users/`, credentials and IP-blacklist entries do return the full object. The frontend works around it by re-reading the row by `code` (`?search=<code>`), which costs a request and is unambiguous only because `code` is unique. **Proposed fix:** return the serialized instance (the service result is evidently not the instance that is serialized).

### Q-08 — nothing stops an administrator from deactivating or deleting their own account — **DECIDED: leave as designed**
Decision (project owner, Phase 3 review): self-action stays allowed, as `services/user_admin_guard.py` documents. No backend change. The UI keeps blocking it on the signed-in user's own row.

`POST /identity/users/{self}/deactivate/` → `200`; the very next call is `401 {"code": "user_inactive"}` (`self_deactivate`, `self_after_deactivate_me`). `DELETE /identity/users/{self}/` → `204`, then `401 user_not_found` (`self_delete`). The sole administrator can lock everyone out. **Not applied:** `services/user_admin_guard.py` documents that acting on yourself is allowed on purpose (the last-administrator guard covers *delete* only), so rejecting it reverses a stated decision and needs your call (and an ADR if it changes the trust model). **Frontend:** the lifecycle controls are disabled on the signed-in user's own row. **Proposed:** reject self-deactivate/archive/delete (and ideally "last active superuser") with a 400.

### Q-09 — the MFA "devices" tree under `/identity/auth/mfa/` is unusable; revoking your own trusted device needs an admin permission
`GET /identity/auth/mfa/devices/` and `POST /identity/auth/mfa/devices/revoke/` answer `401 "You do not have permission…"` for a valid, MFA-enrolled session (`mfa_devices`, `mfa_devices_revoke_unknown`). The working list is `GET /identity/trusted-devices/` (bare array), but its `DELETE` needs `identity.trusted_device.delete`, which only `platform-admin` holds after CR-02. So an ordinary user can see but not revoke their trusted devices. **Frontend:** lists via `trusted-devices`, shows revoke only to holders of the code. **Proposed:** let a user delete their own trusted devices (ownership, not a permission), and fix or remove the `auth/mfa/devices` views.

### Q-10 — security ledgers are not paginated
`GET /identity/{security-events,login-history,login-attempts,ip-blacklist}/` return bare arrays of everything (44 security events after a short test session). They filter by `start_date`/`end_date`/`status`/`ip_address`/…, so the frontend always sends a date window and slices client-side, but a busy installation will return very large bodies. **Proposed:** `StandardPagination` on these four viewsets.

### Note — MFA re-authentication fields
`POST /identity/mfa/recovery-codes/regenerate/` and `/identity/mfa/totp/disable/` require `{password, code | recovery_code}` (password **and** a verification code). A request with the right password but no code is answered `400 "Invalid verification code."` Regenerate returns `{"codes": [...]}`.

### Q-11 — profile fields that are writable but never returned
`PATCH /auth/me/` accepts `timezone`, `language`, `phone`, `bio`, `display_name` (the capture sent `timezone`/`language` and got `200`), but `GET /auth/me/` and the PATCH response contain only `first_name`, `last_name`, `avatar_url` (`me_patch_ok`). The frontend cannot show the current value, so My account edits first/last name only. **Proposal (not requested):** return the profile fields from `/auth/me/`, or document them as write-only.

### Q-12 — what a user's state and roles look like to the UI
- `GET /identity/users/{id}/` returns `is_active`, `is_email_verified`, `last_seen` and nothing about suspended / archived / locked / must-change-password / MFA, so the Account section cannot show those states; it offers every lifecycle action the caller is permitted and reports the server's answer.
- There is no user → roles route. The Account section reads each role's members (`GET /roles/{id}/users/`, a handful of requests) to list a user's roles.
- `GET /identity/users/` answers **403 without `identity.user.view`** (verified live, delegate without it). It is *not* "scoped to self" for such users; the artist sample, which holds the permission, sees only itself. The user pickers show a note instead of an empty list.

### Note — RBAC read/write rules (corrects an earlier reading, verified live)
`get_permission_required` in `viewsets/rbac.py` overrides the per-action `permission_map` for GET: `roles/{id}/permissions|groups` and `groups/{id}/roles` are open reference data; `roles/{id}/users` and `groups/{id}/members` need `identity.role.view` / `identity.group.view`; every write needs `.update`. The first Phase 2 UI gated all tabs on `.update` (wrong, from reading `permission_map` only) and was corrected in `a630a836`.

### Note — guards the UI relies on (all verified live, no change requested)
- Assigning a role that grants permissions the actor lacks: `403 "Actor does not hold every permission granted by this role: shot.view"`.
- Changing your own role assignments: `400 {"non_field_errors": ["You cannot modify your own role assignments."]}`. Combined with Q-08, the role guard exists while the lifecycle guard does not.
- The harness seeds MFA with a code from its start-up TOTP step; the server then rejects the first code from that same step as a replay (test helper now skips that step).

---

## Phase 3 findings (masterdata) — all verified against a running backend; none applied

### Q-13 — the catalog answers in three different envelopes
`/platform/master-data/*`: create, update and reorder return the bare row(s); **archive and restore return `{"success": true, "data": {row}}`**; **delete is a soft delete answering `200 {"success": true, "message": "Task type soft-deleted. It can be restored."}`** and the row then appears in no list (not even `?status=archived`), so "restore" cannot reach it from the UI. System rows answer `409 "System records cannot be changed this way."`. The detail route is slash-less (`…/task-types/{id}`); with a slash it is a 404, so the Phase 0 `detail_admin` captures are 404 bodies. The frontend unwraps the envelopes. **Proposal (not requested):** one envelope; make soft-deleted rows listable (`?status=deleted`) or return 204.

### Q-14 — a contract created without `status` is born Active
`POST /client-contracts/` without `status` → `status: "Active"` and `activated_at` set, and then requires `effective_date` ("An Active contract needs a start date."). Sending `status: "Draft"` creates a Draft. `PATCH` with `status` → `400 {"status": ["Read-only. Use POST …/activate or …/terminate to change it."]}`; editing a Terminated contract → `409 "A Terminated contract is read-only. Use adjust-end-date to correct its end date."`; terminating clears `activated_at`. The create form asks for Draft or Active explicitly. The OpenAPI schema lists `status` as `"Draft" | "Active"` only, although `Terminated` (and derived `Expired`) occur.

### Q-01 — confirmed
`GET /client-contacts/?client=…` answers 403 to a signed-in user without directory roles even though the viewset's `list` map entry is empty. The contacts tab shows the API's refusal.

### Note — observations the UI relies on
- Sensitive fields are omitted (not nulled) for callers without the grant: person `email`, `phone`, `date_of_birth`, `nationality`, `security_clearance`; client `total_billed_usd` (captures + live). Forms render those inputs only for holders of `masterdata.person.view_sensitive` / `masterdata.client.view_financial`.
- Deleting a department that teams/positions still reference: `409 "Still referenced by: masterdata.Position.department (2), masterdata.Team.department (1)."`.
- Person `status` ∈ draft/active/inactive/archived; lifecycle through `POST people/{id}/deactivate|reactivate|restore/`.


---

## Phase 4 findings (audit) — verified against a running backend; none applied

### Q-15 — what History can and cannot show (CR-04 confirmed)
Live (`audit.live.test.tsx`): a department, team or client edit writes a ChangeLog row; **position, contract and catalog-row edits write none**; and a client update that only touches `contact_name` writes none either (the tracked client fields are `active_projects, code, contract_tier, headquarters, logo_url, name, portal_access, status, studio_type`). History is therefore silent for those edits. **Correction (Phase 6):** a real server DOES write `AuditLog` lines for plain masterdata writes ("update by <user>: masterdata.Department updated"); the in-process captures showed none because those rows are written on commit and a test transaction never commits. EntityHistory lists them under "Audit events", one per write, beside the change log. **Proposal (not requested):** add the missing models/fields to the ChangeLog tracking list.

### Note — audit routes behave like this
- ChangeLog: filters `change_type`, `target_type` (the model CLASS NAME, e.g. `Department`), `target_id`, `user`, `created_at__gte|lte`; newest first; `before_values` is `{}` on create; values are strings. An unknown `ordering` is ignored (200).
- Cancelling an already-cancelled job and retrying a job that is not failed both answer 200 without error (nothing happens), so the UI offers Cancel only on queued/running jobs and Retry only on failed ones. Resolve answers `{"status": "resolved"}`.
- Every audit read and action answers 403 to a signed-in user without `audit.view` / `audit.update`.
- The old Logins tab of the system-logs page called a path that does not exist; login history is the identity ledger (`/identity/login-history/`, Phase 2).


---

## Phase 5 findings (production structure) — verified against a running backend

### CR-13 — project/show `archive` and `check-existence` answer 403 to everyone (**bug**, **APPLIED for `archive` only**)
**Applied (with the Phase 6b backend commit):** `archive` is mapped to `project.delete` / `show.delete`. **Amendment:** the proposal also mapped `check-existence`/`existence-check`; running it showed those viewsets do not implement `_existence_items_from_request`, so a mapped call answers **500**. They stay unmapped (403) and the frontend keeps checking codes with `GET /projects/?code=`; implementing them is a separate, optional change. The frontend keeps using `DELETE` to archive, which now has the same effect as `POST …/archive/`. Original text follows.

`POST /projects/{id}/archive/`, `POST /projects/check-existence/` (and `existence-check/`), `POST /shows/{id}/archive/`, `POST /shows/check-existence/` return `403 "You do not have permission to perform this action."` for an MFA-enrolled **superuser** (`_structure_flow.json`: `projects_archive`, `projects_check_existence`, `shows_archive`, `shows_check_existence`). Cause: `ProjectViewSet.permission_map` (and the show viewset's) has no entry for `archive`, `check_existence`, `existence_check`; `HasPermission` denies an unmapped action, logging `authorization_deny_no_map_entry`, even for superusers. The inventory shows these as `archive: —`. Episodes and sequences do map them and work. **Minimal diff:** add `"archive": (ProjectPermissions.DELETE,), "check_existence": (ProjectPermissions.CREATE,), "existence_check": (ProjectPermissions.CREATE,)` to `ProjectViewSet.permission_map` and the show equivalents (`ShowPermissions`). **Frontend workaround (in use):** `DELETE /projects/{id}/` soft-archives (204; the project then lists under `/projects/archived/` and `POST …/restore/` brings it back; its detail answers 404 meanwhile); codes are checked with `GET /projects/?code=`.

### Note — behaviours the project screens rely on
- Project `type` ∈ Feature Film, Episodic Series, Commercial, Game Cinematic; `status` ∈ In Progress, Pending Review, Approved, Archived, On Hold; `workflow_type` ∈ standard, episodic. An **episodic** project creates its first episode itself (`EP101`), and sequences on an episodic project need `episode_id` ("An episode is required for sequences on episodic projects."). Editorial track `track_type` ∈ Video, Audio, VFX Plates, Reference, Subtitles, Markers.
- Members are added at `POST /api/organizations/projects/{id}/members/` with `user_id` or `email` and a `role`; 201 when new, 200 when already a member, 404 `User not found.` for an unknown e-mail; only holders of `project.update` may add. A non-member gets 403 on the project list/detail; a member sees only their projects.
- Bulk routes answer 200 with per-item results (`processed`, `failed`, `partial_success`, `results[].actionTaken`), including when every item failed.
- Project notes need `subject` (the sample note came back with an empty `body`; the body field name is not `content`).

### CR-14 — an ordinary timelog accepts negative hours (**bug**, **APPLIED**)
**Applied (Phase 6b backend commit):** create rejects zero, negative or omitted hours unless `adjustment_of` is set; update applies the same rule per entry (an adjustment may be negative, never zero). Tests: `apps/production/tests/test_timelog_rules.py::TestOrdinaryHours`. The proposal text follows.

`POST /api/v1/timelogs/` with `{"task_id": …, "duration_hours": "-1", "date": "2030-01-15"}` and no `adjustment_of` answers **201** and stores `duration_hours: "-1.00"`, status Submitted (`_work_flow.json`: `timelogs_create_future_or_bad`). `docs/production/DECISIONS.md` (line 40) and `CONTRACTS.md` C-18b allow negative hours only on an *adjustment* entry (`adjustment_of` set; "non-zero, possibly negative"), and `logged_hours` sums approved entries, so an approved negative ordinary entry silently lowers a task's logged time with no link to what it corrects. `TimelogViewSet.validate_references` checks non-zero only when `adjustment_of` is present; nothing checks the sign otherwise. **Minimal diff:** in `TimelogViewSet.validate_references` (or `TimelogCreateSerializer.validate`) add: when `adjustment_of` is absent and `duration_hours <= 0`, raise `ValidationError({"duration_hours": ["Hours must be greater than zero. Correct an approved entry with an adjustment."]})`; the same check for PATCH of `duration_hours`. **Frontend workaround (in use):** the time form requires hours > 0 unless it is an adjustment, so the UI never sends it; a script still can.

### Note — behaviours the Phase 6 screens rely on (`samples/production/_work_flow.json`)
- **Writes ignore unknown keys silently.** A task created with `shot_id` is stored as a *General* task with no link and answers 201. The link is `entity_type` (`Shot`|`Asset`|`Sequence`|`General`) + `entity_id`; `shot_id`/`asset_id`/`sequence_id` exist only on reads and as list filters. `entity_type: "Asset"` with a shot's id is a 400 `Unknown asset.`.
- **Write responses are not read-shaped.** `POST/PATCH` on tasks, timelogs and shots answer with the write serializer (`assignee`, `project`, and no task-type keys at all even when `task_type_id` was saved); `GET` has `assignee_id`, `task_type_id`/`code`/`name`. After a write, re-read the record instead of trusting the response.
- **Hours change type by endpoint.** Timelog `duration_hours`/`hourly_rate_usd` are JSON *numbers* in list/detail/approve and *strings* in create/patch responses; task `estimated_hours`/`logged_hours`/`pending_hours` are strings. The client normalises with `Number()`.
- **Status machine** (`apps/production/constants/workflow.py`, enforced by the server): shot/task move freely among Not Started, In Progress, Pending Review, Retake (shots also On Hold); **Approved is entered only from Pending Review** and left only to Archived; a bad move is 400 `invalid_transition` (`"A shot cannot move from 'In Progress' to 'Approved'."`). Entering Approved on a shot needs `shot.approve`; timelogs go Draft → Submitted → Approved/Rejected, entering Approved/Rejected needs `timelog.approve` **and** the approver may not be the person who logged it. An unknown status is a plain 400 choice error. `production.status.override` plus a reason crosses a fence (shot, task, version, review).
- **Seeded roles:** `artist` holds `shot.view`, `asset.view`, `task.view/update`, `timelog.view/create/update` (own only), no create on shots/assets/tasks; `lead-artist` adds `shot.update/approve`, `asset.create/update`, `task.create`, `timelog.view_all/approve`; neither creates shots, deletes tasks or renames codes; `tasktemplate.view` only (template writes 403). An artist may update *any* project task, not only their own.
- **Visibility:** a stranger gets 200 with an empty list on `/shots/?project=` and 404 on a record; an artist sees only their own timelogs, a holder of `timelog.view_all` sees all; logging for someone else needs `timelog.manage` (403 with that message).
- **Time rules:** an approved timelog is final (PATCH 409 `An approved timelog is final. Add an adjustment entry to correct it.`); a rejected one may be edited and resubmitted; `reject` needs `rejection_reason`; an adjustment is a new entry with `adjustment_of`, same person, non-zero hours, possibly negative.
- **Filters that do something** (each probed alone, `fp_*` keys): shots `status code search sequence sequence_code sequence_id episode_id` (`sequence` takes a sequence *code*); assets `status category search`; tasks `status priority entity_type entity_id shot_id asset_id sequence_id assignee assignee_id team team_id department is_archived search` (`status`/`priority`/`entity_type`/`department` accept `ALL`); timelogs `status task person billable date start_date end_date`; templates `entity_type is_active project_id studio`. **Ignored without error:** shots `assigned_artist`; assets `code`; tasks `code`, `reviewer`, `show_id` (the method returns the queryset unchanged); every `nonsense` param.
- **Bulk shapes differ.** shots/assets/tasks `bulk-create|update|archive|restore` answer 200 `{processed, failed, successful, partial_success, results[], summary}`; tasks `bulk-assign` answers `{success, updated_count, results[{id,status}]}`; `bulk-status` answers 200, or **207** when any item failed, `results[{id, ok, error}]` (`error`: `not_found`/`invalid_transition`).
- **Templates:** `apply` answers 201 with `{created[], existing[]}` the first time and 200 with the same tasks under `existing` the second (task codes `<ENTITY>_<TYPE>`, e.g. `SH0020_COMP`); `copy-to-project` answers 201 with the new project template; an empty task-type catalog means templates have no items to apply (a fresh database has none).

### CR-15 — `archive` on media and reviews answers 403 to everyone (**bug**, **APPLIED**)
**Applied** (owner approved the suggestion): `"archive": (MediaPermissions.UPDATE,)` and `"archive": (ReviewPermissions.DELETE,)`, tests in `apps/production/tests/test_review_media_validation.py`, contract C-47. The Phase 7 text below is the original finding; the screens no longer use `DELETE`.

Same class as CR-13. `POST /media/{id}/archive/` and `POST /reviews/{id}/archive/` return 403 for every caller (`_review_flow.json`: `media_archive`, `reviews_two_archive`) because `archive` is missing from `MediaViewSet.permission_map` and `ReviewViewSet.permission_map` (the inventory lists `archive: —`; playlists, workflows, versions and tasks map it). `DELETE` does archive (reviews: the supervisor holds `review.delete`, 204), but a lead holds `media.update` and not `media.delete`, so only a supervisor or administrator can archive media. **Minimal diff:** `"archive": (MediaPermissions.DELETE,)` and `"archive": (ReviewPermissions.DELETE,)`, matching DELETE (or `media.update`/`review.update` to let leads archive, as playlists do; the owner's choice). **Frontend workaround (in use):** `DELETE`.

### CR-16 — missing validation on reviews, media and workflows (**low**, **APPLIED in part**)
**Applied:** (1) review `status` on create must be `Pending Review`, (2) a comment needs text, (3) a verdict must be one of the known values (C-48..C-50, same test file). **Not applied, by decision:** (4) `media_type` stays free text, (5) workflow `code` uniqueness. The finding as it was captured follows; `_review_flow.json` was captured again after the fix (`reviews_create_bad_status` now 400, `reviews_create_second` added).

(1) `POST /reviews/` with `"status": "Bogus"` answers 201 and stores it (`reviews_create_bad_status`); the status workflow table then treats an unknown status as "may move anywhere". (2) `POST /reviews/{id}/comments/` with an empty body answers 201 and stores an empty comment; comments are also accepted on a Closed review (documented in DECISIONS D-30 as not asked for). (3) `media_type` is free text (default `image`) and accepts any value. (4) Verdicts are free text: `participant-verdict` with `"Banana"` is stored as typed, and `verdict: "Banana"` on a review sets `supervisor_verdict` without moving its status (only `Approved`, `Rejected`, `Changes Requested` and `Retake` mean anything). (5) Workflow `code` is not unique per project: `cf1` next to `CF1` is accepted and a second `clone` repeats `CF1-COPY` (every other production entity is unique per project, any case). **Minimal diff:** a choice check on review `status` at create (only `Pending Review`) and on verdict values; `text` required on comments; `code` uniqueness for workflows (and a numbered clone code). **Frontend workaround:** the forms never send a status, require comment text, offer only the real verdicts, and show the clone for renaming.

### Q-19 — playlist sharing records flags and nothing more (question)
`POST /playlists/{id}/share/` merges `is_public`, `require_passcode`, `allow_client_approval`, `client_id` and `expires_at` into `share_settings` and returns the playlist (`playlists_share`). A search of `backend/apps` finds no reader of `share_settings`: no unauthenticated route, no passcode check, no expiry, no client approval; no link or passcode is returned. `expires_at` is a free string. **Frontend:** the share dialog sends only the three booleans, labels them "Mark as …", shows "Marked shared" on the playlist and says in the dialog that the server does not yet create a link, enforce an expiry or let anyone outside open it. The expiry field was left out for that reason. If a public review page is planned, the contract (token, passcode, expiry) is needed before the screen can promise anything.

### Note — behaviours the Phase 7 screens rely on (`samples/production/_review_flow.json`)
- **Version caches are not data (D-18).** `reviews`, `playlists`, `notes_list`, `media_items`, `activity`, `attachments` on a version are caches; the screens read reviews, playlists and media from their own routes.
- **Versions** are numbered by the server (`v001`, a number sent on create is ignored) and about a shot **or** an asset (both is 400). Only `entity_type` + `entity_id` (plus `status`, `department`, `is_published`) filter the list: `shot_id`, `task_id`, `asset_id`, `artist` and `is_hero` are silently ignored. `search` matched nothing on a note's text. Publishing needs an Approved version (400 otherwise), cannot repeat, freezes everything but notes and tags and blocks archiving; `unpublish` undoes it; `promote` approves and makes the hero.
- **Separation of duties** (D-04) is 403 with `error.code = separation_of_duties` for status Approved and promote on a version you produced, and for a review you moved to Submitted, on every path including `verdict`/`participant-verdict`. A version's artist, creator and its task's assignee are producers.
- **Reviews:** statuses `Pending Review, Submitted, In Review, Approved, Rejected, Changes Requested, Retake, Closed`; `submit`/`start-review`/`close` need `review.update`, `approve`/`reject`/`request-changes`/`verdict` need `review.approve` (a lead holds neither approve nor decisions; the vfx-supervisor does). `verdict` with `Retake` is the only way to the Retake decision. `participant-verdict` needs `review.update` **and** the participant's own account, does not move the review, and an approving one is subject to separation of duties. Adding a version or participant, and `resolve`/`reopen`, answer the whole review; a new comment/note/annotation answers the part. Participants must be project members ("Unknown user." otherwise), once each; a version once per review.
- **Playlists:** entries are rows; `PATCH` of `entries` is 400 (use add-entry/remove-entry/reorder); an empty `add-entry` makes a placeholder; `reorder` with an unknown id is 400, `remove-entry` with an unknown id is 200 and changes nothing; `share` validates its keys (`is_public: "maybe"` is 400) and an empty share is a 200 no-op. Artists read playlists but cannot create; leads build them.
- **Media** is a bare-array list; an artist creates but cannot edit (`media.update`), a lead edits but cannot delete.
- **Workflows:** `activate`/`deactivate` flip `is_active`; `clone` makes an inactive "<name> (Copy)" with code "<code>-COPY"; `simulate` returns `overall_status: success` and every node `success` whatever the graph (a stub); a lead can read and simulate but not create (`workflow.view` only).
- **Automations:** rules are definitions (nothing fires them, `execution_count` 0, audit log empty); `trigger` must be an object `{event, entity_type, filters}`; only a platform administrator can create a studio-wide rule, anyone else must pass `project_id`; an artist gets 403 even to list.
- **Phase 7 screens read around two server limits:** shots' and assets' versions and reviews cannot be listed by entity (only by project and type), and media cannot be listed by entity at all, so those tabs read the narrower list in full (`fetchAllRows`) and keep the entity's rows; workflow `PATCH` accepts `nodes`, `transitions` and `automation_rules` (serializer `WorkflowUpdateSerializer`), though the captures only exercised `description`.

## Phase 8 findings (deliveries) — verified against a running backend (`samples/deliveries/_flow.json`); CR-17 to CR-21 applied

### CR-17 — the delivery lists cannot be filtered (**missing feature**, **APPLIED**)
**Applied** (owner approved the suggestion; backend commit `68e846fc`, tests `apps/deliveries/tests/test_list_delete_names.py`, contract `docs/deliveries/CONTRACTS.md` §11). The text below is the original finding; `samples/deliveries/_flow.json` was captured again after the fix.
`GET /deliveries/?status=Completed`, `?client=…`, `?project_id=…`, `?delivery_method=…`, `?destination_id=…` all answer the unfiltered rows (`fp_deliveries_*`: the count never changes; for an administrator `?project_id=<other>` answers every project). Only `search` (name, code, client name) narrows and `ordering` (name, created_at, status) is declared. The project route `/api/organizations/projects/{id}/deliveries/` is scoped to the project and paginated but filters nothing either. **Minimal diff:** `filterset_fields = ("status", "client", "project", "delivery_method", "destination")` (and `client_status`) on `DeliveryViewSet`, passed through `ProjectDeliveriesView._entity_list(filterset_fields=…)` like media. **Frontend workaround:** the list offers search and sorting only; the project tab reads the project route.

### CR-18 — a sent or completed delivery can be deleted (**bug**, **APPLIED**)
**Applied** (owner approved the suggestion; backend commit `68e846fc`, tests `apps/deliveries/tests/test_list_delete_names.py`, contract `docs/deliveries/CONTRACTS.md` §11). The text below is the original finding; `samples/deliveries/_flow.json` was captured again after the fix.
`DELETE /deliveries/{id}/` by a holder of `delivery.delete` answers 204 for Submitted and Completed deliveries (`delete_submitted`, `delete_complete`), and the delivery then reads 404. `docs/deliveries/CONTRACTS.md` §4 says "delete (soft, Draft or Cancelled only)" and SEC-DLV-04 says sent deliveries are immutable: a delivery is the record of what was sent to the client. **Minimal diff:** refuse `destroy` unless the status is Draft or Cancelled (409 `invalid_transition` or `delivery_not_editable`). **Frontend workaround:** Delete is offered for Draft and Cancelled only.

### CR-19 — destination `type` is not validated (**low**, **APPLIED**)
**Applied** (owner approved the suggestion; backend commit `68e846fc`, tests `apps/deliveries/tests/test_list_delete_names.py`, contract `docs/deliveries/CONTRACTS.md` §11). The text below is the original finding; `samples/deliveries/_flow.json` was captured again after the fix.
`POST /deliveries/destinations/` with `type: "S3"` answers 201; the stored choices are "Aspera Connect", "Signiant Media Shuttle", "AWS S3 Bucket", "Frame.io Enterprise", "LTO Tape Archive", "Client SFTP" and "Hard Drive Ingest" (`models/__init__.py`). **Minimal diff:** `serializers.ChoiceField(source="destination_type", choices=…)`. **Frontend workaround:** the form offers the seven values.

### CR-20 — an item cannot be removed once the delivery was checked (**bug**, **APPLIED**)
**Applied** (owner approved the suggestion; backend commit `68e846fc`, tests `apps/deliveries/tests/test_list_delete_names.py`, contract `docs/deliveries/CONTRACTS.md` §11). The text below is the original finding; `samples/deliveries/_flow.json` was captured again after the fix.
`remove-version` works on a Draft that was never validated, but after `validate` or `prepare` it answers `409 {"error": {"code": "conflict"}}` "Resource conflict: the request conflicts with existing data." (`qcremove_remove`; the item has `DeliveryQCCheck` rows and `DeliveryQCCheck.item` is `PROTECT`, the rows being append-only). CONTRACTS §3 API-DLV-05 says items can be removed in Draft, Validating and Prepared. A mistaken item therefore forces cancelling the delivery. **Minimal diff:** let the item go with its checks marked superseded (or `on_delete=SET_NULL` on the check's item and keep the row), or say in the contract that checked items stay. **Frontend workaround:** Remove is hidden for an item that has check rows, with the reason.

### CR-21 — deliveries name people by id only (**low**, **APPLIED**)
**Applied** (owner approved the suggestion; backend commit `68e846fc`, tests `apps/deliveries/tests/test_list_delete_names.py`, contract `docs/deliveries/CONTRACTS.md` §11). The text below is the original finding; `samples/deliveries/_flow.json` was captured again after the fix.
`GET /deliveries/{id}/history/` (`actor`), `GET /deliveries/{id}/qc/` (`checked_by`) and the detail (`signed_off_by`, `client_answered_by`) carry user ids; the production histories (`/shots/{id}/status-history/` and the others) carry `actor_name`. A reader without `identity.user.view` cannot tell who signed off or sent a delivery, which is the point of the record. **Minimal diff:** add `actor_name`, `checked_by_name`, `signed_off_by_name`, `client_answered_by_name` (the user's display name or email). **Frontend workaround:** `UserName` looks the id up for callers who hold `identity.user.view` and says "A teammate" otherwise.

### Note — behaviours the Phase 8 screens rely on
- **Status words:** reads say `Ready` and `Completed` for the backend's Prepared and Complete; history rows use the backend words. `client_status` is Pending, Approved or Rejected. `client_name` is absent (not empty) when there is no client.
- **Who may do what (seeded roles):** a vfx-supervisor creates, edits, validates, prepares, **signs off and reopens** (`delivery.approve`) but cannot send or record the client's answer (`delivery.send`) or read the passcode; a production-admin does all of it except the two override codes; a lead-artist and an artist only read. A superuser is not exempt from separation of duties (the override code is held by no role).
- **Separation of duties:** whoever created the delivery, added an item or moved it to Ready cannot sign it off (403 `separation_of_duties`), whatever reason they give.
- **Create:** project required (`project_id`, an id or a code), client must exist, a blank code is numbered `DLV-<PROJECT>-<0001>`, a free destination text is refused once `destination_id` is set. `client_id`, `project_id` and `code` cannot be edited after creation.
- **Edit:** only Draft, Validating and Ready (409 `delivery_not_editable` otherwise); `status` is read-only.
- **Actions** answer the detail shape except `validate`, `prepare` and `submit`, which answer their own results (`all_valid` + per-item checks, `manifest_data`, `submission_result`), and `revise` (201, the new Draft plus `skipped_versions`). A state the action does not allow is 409 `invalid_transition` with `from` and `to`; a failed check is 409 `qc_failed` with the checks; repeating a revision is 409 `already_revised`.
- **Sending:** from Signed Off only, records `sent_at` and the optional `transfer_reference`, freezes the items (`frozen_at` on every file). Nothing is transferred by StudioHub.
- **Bulk cancel:** `ids` (1 to 100) plus an optional reason; 200 if all succeed, 207 otherwise with `error` null, `not_found` or `invalid_transition` per id.
- **Passcode:** write-only on create and edit; `has_passcode` on reads; `GET passcode/` needs `delivery.view_secret` and is audited.
- **Destinations:** names unique in any case (400 on a repeat), one default (a new default moves the old one), a supervisor can create destinations but not delete them (403), and an artist can only read them.

## Phase 9 findings (publishing) — verified against a running backend (`samples/publishing/_flow.json`)

### CR-22 — export jobs cannot be filtered or scoped to a project (**missing feature**, **APPLIED**)
`GET /publishing/?status=Exported`, `?job_status=…`, `?dcc_tool=…`, `?entity_type=…`, `?version_id=…` and `?project_id=<other>` all answer the same rows (`fp_jobs_*`: the count never changes; an administrator filtering by another project gets every project's jobs). Only `search` (name, code, shot or asset) and `ordering` work. The list row has no project id (`client_name` is the project's *name*), the detail has `project` but no `version_id`, and `/api/organizations/projects/{id}/publishing/` is a 404. So a project's jobs cannot be listed, and a job's files cannot be found from the job. **Minimal diff:** a `PublishFilterSet` (`status` in the read or the stored words as for deliveries, `job_status`, `dcc_tool`, `entity_type`, `version_id`, `project`/`project_id`), `project_id` on the list row and `version_id` on the detail, and `filterset_class` on `PublishingViewSet`. **Frontend workaround:** the list offers search and sorting; the project tab shows the project's registered files (that list filters by project); the job page has no Files tab.

### CR-23 — a job with files, or one that ran, can be deleted (**bug**, **APPLIED**)
`docs/publishing/CONTRACTS.md` §4: "delete job (soft): refused for jobs with registered files". `DELETE /publishing/{id}/` answered 204 for a job that a registered file refers to (`jobs4_delete_with_file`) and the job then reads 404. It is also accepted for Exported jobs. **Minimal diff:** refuse `destroy` when a registered file points at the job (409), and, as for deliveries, unless the job is Pending or Cancelled. **Frontend workaround:** Delete is offered for Pending and Cancelled jobs only.

### CR-24 — publish destination `type` is not validated (**low**, **APPLIED**)
`POST /publishing/destinations/` with `type: "S3"` answers 201; the choices are "Storage Cluster", "Client Delivery Ingest", "Render Farm Cache", "Cloud S3 Bucket", "Vendor Ingest", "Daily Review Repo" and "USD Asset Cache". **Minimal diff:** as CR-19. **Frontend workaround:** the form offers the seven.

**Applied** (one backend commit, tests in `apps/publishing/tests/api/test_job_list_delete_type.py`, 18 tests, every source change mutation-checked): `PublishFilterSet` (`status` takes the stored words and the read words, any case; `Published` is Validated and Exported, `Unpublished` also takes archived jobs; `job_status`, `dcc_tool`, `entity_type` any case; `version`/`version_id`, `project`/`project_id` by id, a non-id is a 400); `project_id` on the list row, `version_id` on the detail; `DELETE` is 409 `job_not_editable` outside Pending/Cancelled and 409 `job_has_files` when a registered file was produced by the job; destination `type` is validated. Contract: `docs/publishing/CONTRACTS.md` §8.

### Note — behaviours the Phase 9 screens rely on
- **Job status words:** `status` reads Queued, Publishing, Published, Failed or Unpublished and calls both Validated and Exported "Published"; `job_status` (Pending, Validating, Validated, Exporting, Exported, Failed, Cancelled) is the real one. The contract (API-PUB-08, Q15 = A) left the label change to a frontend release: the screens use `job_status`.
- **Job actions** all need `publishing.update`: `validate` (Pending or Validated), `start-export` (Validated), `complete-export` and `fail` with a required `reason` (Exporting), `retry` (Failed → Pending), `unpublish` (Pending, Validating, Validated, Failed → Cancelled, reason optional), `republish` (any status → a new Pending job, 201). Anything else is 409 `invalid_transition` with `from` and `to`. Details are editable in Pending and Failed only (409 `job_not_editable`).
- **Validating with no rules** configured passes: `all_passed: true`, every count zero, `validation_results: []`. The screen says nothing was checked.
- **Seeded roles:** a production-admin does everything but manage storage roots; a vfx-supervisor creates and updates jobs, registers files and **revokes** them (`publishing.revoke`), but cannot delete jobs or destinations; a lead-artist and an artist only read. Storage roots (`publishing.storage.manage`) are the platform administrator's. Nobody holds `publishing.status.override`, a superuser included.
- **Registering a file:** one registration per `(storage root, path)` ever (an identical retry is 200, different content under the path is 409 `path_already_registered`); only a published version of the caller's project; a root must be active; unknown keys are 400; unsafe paths (`..`, `.`, `//`, `\\`, a drive letter, a leading `/` or `~`, a trailing `/`, NUL) each answer 400 naming the rule; a frame range needs both frames, a `%04d` or `####` path and an end after the start. Uppercase hex is accepted. The registry has no PUT, PATCH or DELETE (405).
- **File lifecycle:** Registered ⇄ Deprecated (`publishing.deprecate`), Registered or Deprecated → Revoked (`publishing.revoke`, reason required, final). Leaving Revoked is 400 without an `override_reason` and 403 with one (no role holds `publishing.status.override`). `revoke_reason` is returned only to holders of `publishing.revoke`.
- **Bulk register:** 1 to 100 items, 200 when all succeed and 207 otherwise, `results[{index, ok, id, error, fields}]`.
- **Lists:** files filter by `project_id`, `version_id`, `status`, `role` and `latest=true` (the newest Registered file of each version and role); they have no search. Storage roots have no search or filter. Deleting a root that holds files is a 400 "Retire it instead.", not a 409. Destinations search by name, path and region.

## Phase 10 findings (scheduling) — verified against a running backend (`samples/scheduling/_flow.json`, 250 calls)

### CR-25 — the scheduling lists cannot be filtered (**missing feature**, **APPLIED**)
Every scheduling list is a bare array (decision D-bare, frontend contract) and each filter probe (`_by_*`, compared with a `_baseline` taken just before) answered the same rows: resources `resource_type`, `status`, `department`, `department_id`, `calendar_id`; bookings `resource`, `resource_id`, `status`, `event`; leave `status`, `resource`, `resource_id`, `leave_type`, `start_date`; events `project`, `project_id`, `event_type`, `status`, `start`, `end`; milestones `status`, `kind`, `project`, and `project_id=<code>` (answers nothing; the contract says id or code). Only `search`, `ordering`, bookings `start`/`end`, holidays `calendar_id` and milestones `project_id=<uuid>` work. Event rows have `project_name` but **no project id** (the detail has `project`), so a project's calendar cannot be told apart from another project of the same name. **Minimal diff:** one `FilterSet` per list as for deliveries (CR-17) and publishing (CR-22): `status` (any case), `resource_type`, `department_id`, `calendar_id`; `resource_id`; `leave_type`, `status`, `resource_id`, `start`/`end` window; `project_id`, `event_type`, `status`, `start`/`end` window for events; `status`, `kind`, `project_id` (id or code) for milestones; `project_id` on event rows. **Frontend workaround (in use):** the screens read the narrower bare array and filter in the browser; a calendar loads every event (fine for a studio, not for years of events).
Also seen, smaller: `POST /resolve-overbooking/` with an unknown alert answers 400 `{"detail": "['Unknown overbooking alert.']"}` (a Python list printed into the text), and a bad `start`/`end` on `GET /schedules/` answers 400 with a **bare list** body instead of an object (the error normalizer reads it, the field name is lost).

**Applied** (one backend commit, 619 scheduling tests pass, `apps/scheduling/tests/api/test_list_filters.py` has 10, every source change mutation-checked): one filter set per list (`api/filtersets.py`), `project_id` on event rows, keyed window errors, a plain `resolve-overbooking` error. Contract: `docs/scheduling/CONTRACTS.md` §12. Two reading notes: a resource's `status` filter follows the status the list shows (derived), and a leave `start`/`end` window uses plain days.

### Note — behaviours the Phase 10 screens rely on
- **Seeded roles:** a production-admin holds `schedule.manage`, `schedule.approve`, `schedule.update`, `schedule.delete`, `schedule.view_rates`; a vfx-supervisor also manages (creates calendars, resources, bookings) but cannot approve their own leave (403 "You cannot decide your own leave"); a lead-artist and an artist hold `schedule.view` and `schedule.create` only: they file leave for **their own resource** and create events, but cannot edit, change the status of or delete an event (not even their own: `schedule.update` / `schedule.delete`), and cannot decide leave. A user with no role gets 403 everywhere.
- **Rates:** `hourly_rate_usd` is `null` for a caller without `schedule.view_rates` unless the resource is their own; `?ordering=-hourly_rate_usd` is then ignored.
- **Leave:** created Pending; `status`, `total_days` and the decision fields cannot be sent; working days of the resource's calendar are counted; overlapping pending or approved leave is a 400 naming the other dates; "Unknown resource." for someone else's resource without `schedule.manage`; only Pending leave can be edited; reasons are hidden (empty) from everyone but the person and approvers; approve/reject need `schedule.approve`, `reject` needs `rejection_reason`.
- **Bookings:** `end_time` must be after `start_time` and carry a zone (naive is 400); overlapping Booked/Blocked/Overbooked bookings of one resource are 409 with the other booking's id and times in `detail`; an Available slot never conflicts; `bulk-delete` answers 200 or 207 with `results[{id, ok, error}]` and `succeeded_count`/`failed_count`; notes and titles are masked for bookings outside the caller's projects.
- **Resource status** is derived: "On Leave" while an approved leave covers today, and cannot be written; "Unavailable" is stored. Deleting a resource with bookings succeeds (soft delete).
- **Milestones:** `status` on create is ignored (always Pending); Completed is reached only through `complete`, left only through `reopen` (to In Progress); `project_id` cannot change; names are unique per project in any case; a `delivery` milestone needs a `delivery_package_id`.
- **Calendars:** one default; deleting the default or a calendar in use is 409 `calendar_in_use`. Holidays belong to a calendar (default when none is sent), unique per calendar and day.
- **Capacity and overbooking** describe the **current week** only (Monday in the resource's calendar zone). `capacity/` is one row per department (`department`, `total_resources`, `total_capacity_hours`, `allocated_hours`, `free_hours`, `utilization_pct`, `overbooked_count`); `overbooking/` lists alerts with `conflicting_events` (booking ids, hours, anonymous titles outside the caller's projects). `resolve-overbooking/` only flags the week's bookings **Overbooked** (needs `schedule.update`); the alert stays until the hours are fixed.
- **Events:** the event body takes `start_time`/`end_time` with a zone; the old frontend form's `start_date`/`end_date` is a 400; visibility Private/Team/Organization/Public narrows the list (a stranger sees only Organization/Public events); `GET /organizations/projects/{id}/schedule` returns the milestones.

## Phase 11 findings (settings) — verified against a running backend (`samples/settings/_flow.json`, ~190 calls)

### CR-26 — settings lists ignore their filters (**bug**, APPLIED)
Each of the six settings viewsets (`categories`, `definitions`, `system-settings`, `feature-flags`, `themes`, `localizations`) builds its queryset as `self.filter_class(queryset, data=params).queryset`. In django-filter `.queryset` is the queryset that was passed in; the filtered one is `.qs`. Every probe (`*_by_*` against `*_baseline`) answered the baseline: `categories?is_active=false` (one archived category) still lists both, `definitions?category=<other>`, `data_type=integer`, `flags?status=scheduled`, `themes?theme_type=light`, `locales?language=fr`, `values?setting=<id>` and `?code__icontains=` all return every row. Archiving (`is_active=false`) therefore never hides a row. No list has search or ordering. **Minimal diff:** `.queryset` → `.qs` in the six `get_queryset` methods (and a test per viewset). **Frontend workaround (in use):** the lists are small (tens of rows); the screens narrow them in the browser.

### CR-27 — a select definition with plain-string choices makes value creation a 500 (**bug**, APPLIED)
`POST /settings/definitions/` with `{"data_type": "select", "choices": ["Deadline", "Tractor"]}` answers 201 (`definitions_create_select_strings`); `POST /settings/system-settings/` for that definition then answers **500** (`values_create_select_with_string_choices`) because the validator reads `c["value"]`. With `choices: [{"value": "Deadline", "label": "Deadline"}]` the same value is accepted and `Banana` is a clean 400 "Invalid choice: Banana". **Minimal diff:** validate `choices` on the definition serializer (a list of `{value, label}` objects, required for the two select types, 400 otherwise). **Frontend workaround:** the definition form edits choices as JSON objects and says so.

### CR-28 — tags have no permission model (**security**, APPLIED)
`/api/v1/core/tags/` is `IsAuthenticatedPermission` only. An artist created a tag with `is_system: true`, renamed a system tag created by an administrator (`tags_patch_system_by_artist` 200), set `is_system` on their own tag, and **deleted the administrator's system tag** (`tags_delete_system_by_artist` 204); a user with no role created a tag. `color: "red"` is accepted, and the create answers `{name, description, color, is_system}` without `id` (the id has to be read from the list). **Minimal diff:** a permission map (`tag.view` for reads, `tag.manage`, or `settings.manage`, for writes), `is_system` read-only for everyone but a platform administrator and system tags immutable, a hex-colour check, and the create serializer returning `id`. **Frontend workaround:** the Tags screen is offered to holders of `settings.manage` only, which hides it but protects nothing; nobody in the UI creates tags yet.

### CR-29 — missing validation in settings (**low-medium**, APPLIED)
`POST /feature-flags/` with `feature_type: percentage, percentage: 150` answers 201; `POST /feature-flags/{id}/schedule/` answers 200 `{"status": "scheduled"}` with **no dates**, with an end before the start, and with naive date-times (a `RuntimeWarning` in the log); an unparseable date is a 400 whose `non_field_errors` carries Django's raw sentence. `week_start: 9` is accepted on a localization. Theme colours are checked for length (7) but not for hex. `DELETE` of the active theme is 204. **A flag has two independent booleans:** `status` (what `enable`, `disable` and `schedule` move, and what `PATCH status` writes) and `is_enabled` (what a create or a `PATCH` writes and nothing else touches): `enable` leaves `is_enabled` false, and a flag created with `is_enabled: true` is still `status: disabled` (`flags_detail_enabled`, `flags_create_is_enabled_true`, `flags_patch_status`). Which one means "on" is a question for the owner (Q-21); the client reads `status`. **Minimal diff:** `percentage` 0 to 100; `schedule` requires both dates with a zone and `end > start`; `week_start` 0 or 1; hex colours; refuse deleting the active theme; one source of truth for "on" (drop `is_enabled`, or derive it from `status`). **Frontend workaround:** the forms check all of these before sending.

### Applied: CR-26 to CR-29 (branch `sync/backend-cr-26-31`, approved with "go" after the Phase 12 report)
- **CR-26:** the six settings lists answer their filters (`.qs`); an unknown filter value is a plain 200/400, never a 500. The browser-side narrowing in the screens stays for now (it is harmless) and can go in the consistency pass.
- **CR-27:** `choices` on a definition must be a list of `{value, label}` objects (unique values), and a `select` or `multiple_select` definition needs at least one; otherwise a 400 under `choices`. A value is then checked against them (`Banana` is a clean 400), so the 500 cannot be reached.
- **CR-28:** `GET` on `/core/tags/` is open to anyone signed in (a scoped API key is still refused, as before); `POST`, `PUT`, `PATCH` and `DELETE` need `settings.manage` (the code already exists; no new code to seed). `is_system` can be set only by a platform administrator (anyone else's value is ignored), and a system tag can be changed or deleted only by one (403 "System tags cannot be changed."). `color` is empty or `#rgb` / `#rrggbb`. Create and update answer `id` and `uuid`.
- **CR-29:** a flag's `percentage` is 0 to 100 and its end must follow its start; `schedule` needs both dates, parseable and with a zone, and `end > start` (400 keyed by field, no raw Python text); a localization's `week_start` is 0 or 1; theme colours are `#rrggbb`; the **last active** theme cannot be deleted (400).
- **Q-21 answered:** `status` is "on". `is_enabled` is read-only and follows it (`enable` sets it, `disable` and `schedule` clear it, a create or patch derives it from the status that results); an enabled boolean flag is now on for a user (before, `enable` left it off); a scheduled flag without a start is off instead of a `TypeError`. No migration (the column stays).
- **Q-22 not applied, and why:** `is_active` on a theme or a localization defaults to **true** and is the same field as an archived/available flag (light and dark themes, several languages are meant to be active together), so making activation exclusive would silently deactivate rows when a new one is created. The model has no "default" or "current" marker to build "the active theme" on. If the studio wants one, it needs a new field (`is_default`) and a migration; that is a separate request. The CR-29 guard (the last active theme stays) is the part that follows from the idea without that field.
- **Q-22 applied afterwards** (branch `sync/q22-default-theme-locale`, on the owner's "yes"), as described above: a new `is_default` field, not a change to `is_active`.

### Applied: Q-22, one default theme and one default localization (branch `sync/q22-default-theme-locale`)
`is_active` keeps meaning "available" (several rows may be active). The new `is_default` (migration `settings/0002_theme_localization_default`) marks **the one the app uses**:
- At most one row of each kind is the default: a partial unique constraint (`is_default` and not deleted) holds it in the database. The default is always active.
- `is_default` is read-only on every write. `POST /themes/{id}/set-default/` and `/localizations/{id}/set-default/` (`settings.manage`) move it in one transaction: the previous default is cleared first, and it stays active. An inactive row cannot be made the default (400).
- The first active row made through the API becomes the default, so there is one whenever there is anything to choose from; the migration chose the earliest active existing row of each kind. An inactive first row does not.
- The default cannot be deactivated (the action or a `PATCH`), nor deleted (400, "Make another one the default first."). This replaces CR-29's "the last active theme cannot be deleted".
- `GET /themes/default/` and `GET /localizations/default/` answer the one the app uses (404 until one exists). They are open to anyone signed in (like the feature flags) and reachable with a scoped key; the lists, details and every write keep `settings.view` / `settings.manage`. The lists also filter on `is_default`.
- Tests: `apps/settings/tests/api/viewsets/test_q22_default.py` (33), 20 source and migration changes reverted in turn and caught. Frontend: both list screens show a Default badge and a "Make default" action, hide Deactivate and Delete on the default; applying the theme or locale to the app is still not done.

### Note — behaviours the Phase 11 screens rely on
- **Who may:** `settings.view` is held by the platform administrator and the production-admin; `settings.manage` (every write, lock, enable, activate, archive) by the platform administrator only. A vfx-supervisor, a lead, an artist and a user with no role get 403 on every settings list except the **feature flags**, which any signed-in user reads (the flags decide what the app shows).
- **ids** are uuids (`id` equals `uuid`). Category `code` is one of 14 fixed words (general, project, media, workflow, review, delivery, notification, billing, branding, analytics, ai, localization, theme, security); anything else is a 400 "is not a valid choice". A definition's `data_type` is one of 14 types and its `scope` is `system`.
- **Values:** one value per definition (a second is 400 "The fields setting must make a unique set"), always a string; checked against the definition (type, `validation_rules` min/max/min_length/max_length, `choices`, `is_required`). `lock` and `unlock` answer `{"status": "locked"}` and are idempotent; a locked value cannot be edited (400) or deleted (403 "Setting '…' is locked.").
- **Archive** (categories, definitions) sets `is_active=false` and answers `{"status": "archived"}`; the row stays in the list (CR-26). A definition's `code` can be changed after values exist (the value rows then show the new code).
- **Activation is not exclusive:** activating a theme or a localization leaves the others active (two themes and three localizations were active at once), and `deactivate` on an inactive one is 200. There is no "the active theme" to read.
- **Feature flags:** `status` is `enabled`, `disabled`, `scheduled` or `expired` and follows the actions; `enable`/`disable` answer `{"status": …}`; the flag types are boolean, percentage, scheduled and rollout; the server does no rollout bucketing (the client would have to).

## Phase 12 findings (dashboards) — verified against a running backend (`samples/dashboards/_flow.json`, ~75 calls)

### CR-30 — the dashboard's milestones are invented (**bug**, APPLIED)
`GET /projects/{id}/dashboard/` returns `schedule.milestones` of exactly five entries, ids `m1` to `m5`, with the names "Plate Turnover & Ingest", "Rough Layout & Asset Conform", "Mid-Point Client Temp Screening", and two more, dated at 0, 25, 50, 80 and 100 % of the span between the project's start and delivery date, and statuses derived from `overall_progress_pct` (the first is always "completed"). A project with two real milestones (Turnover, Previs lock) gets none of them; an empty project gets the five, the first "completed" on its first day. `GET /organizations/projects/{id}/schedule` already reads the real ones through provider `scheduling.project_milestones` (API-SCH-11). **Minimal diff:** build `schedule.milestones` from the same provider (`id`, `name`, `date`, and a status among `completed`, `in_progress`, `upcoming`, `overdue`), empty when there are none, and drop the fixed names. **Frontend workaround (in use):** the widget ignores the payload's milestones and lists the project's own from `/scheduling/milestones/?project_id=` (needs `schedule.view`).

### CR-31 — dashboard counts and flags disagree with the rules (**bug**, APPLIED)
- `tasks.recent_tasks[].is_overdue` is computed with `completed_only=True`, so only status "Completed" is finished: two **Approved** tasks past their dates were flagged overdue while `tasks.overdue` (and `summary.overdue_tasks`) counted one, the unfinished task (`dashboard`: T006, T007 flagged; T002 counted). **Frontend workaround:** a flagged task is overdue only while unfinished (`taskIsOverdue`).
- `deliveries.late` counts any delivery past its date whose status is not in `delivered, approved, sent, complete`: a **Cancelled** delivery is late; a **Completed** one (the read word is `completed`) is neither delivered nor on time; `upcoming` is everything else (`total - delivered - late`), so a Draft, a Cancelled and a Rejected delivery are all "upcoming". With one Draft due later, one Draft overdue and one Cancelled overdue the server says late 2, upcoming 1, delivered 0. **Frontend workaround:** the delivery figures are counted from the listed deliveries (Cancelled left out, finished words recognised) whenever the list holds every delivery; otherwise the server's numbers are shown. **Minimal diff:** treat `cancelled` as neither late nor upcoming, add `completed` and `signed off` to the delivered words, and use the same overdue rule for the flag and the count.

### Applied: CR-30 and CR-31 (branch `sync/backend-cr-26-31`)
- **CR-30:** `schedule.milestones` are the project's own milestones, read through the same provider as the schedule route (`id`, `name`, `date`, and a `status` of `completed`, `in_progress`, `overdue` (not completed and past its date) or `upcoming`); an empty project gets `[]`. The fixed names and the dates at fractions of the span are gone, and `overall` no longer feeds the schedule. The section is built for anyone who may read the dashboard (`project.view`), not only holders of `schedule.view`; the milestone names and dates are project information a member already sees on the project.
- **CR-31:** the task flag `is_overdue` and the `overdue` count use one rule (past its date and not Completed, Approved or Done). A delivery is **delivered** when its status is one of delivered, approved, sent, accepted, complete, completed, signed off (whatever its date), **late** when it is not delivered and past its date, and a **Cancelled** one is neither late nor upcoming; `delivered + late + upcoming + cancelled = total`. `total_deliveries` still counts the cancelled ones. A Rejected delivery past its date remains late (the client said no; it is still owed).
- **Frontend:** the workarounds that recomputed these figures (`getDeliveryFigures`, `taskIsOverdue`, the HUD's `deliveries` prop) are removed in their own commit; the screens show the server's figures as they are. The milestones card still reads Scheduling directly (it links to adding one and follows edits); the payload carries the same rows.

### Note — behaviours the Phase 12 screens rely on
- **Who may:** `GET /projects/{id}/dashboard/`, `statistics/` and the project summary need project membership with `project.view`: a member (artist, supervisor) and a platform administrator read them; someone in no project gets **404** (not 403, nothing is revealed), a user with no role 403, and an external (client) member 404 on the whole-project figures.
- **The dashboard** has ten sections (`project`, `summary`, `production`, `shots`, `tasks`, `reviews`, `schedule`, `workload`, `deliveries`, `activity`); every count is a real aggregate of the project's rows (shots 10, tasks 8, assets 4, reviews 5 in the capture). `production.overall_progress_pct` is `60 % approved shots + 40 % completed tasks` (it says so in `methodology_note`); `summary.shots_at_risk` is the number of **On Hold** shots; `tasks.critical` is **overdue or blocked**, not priority Critical; `schedule.is_delayed` is a rule (a late delivery or more than two overdue tasks), not a comparison with a plan. A project without dates gets today and +180 days.
- **`recent_*` lists** are the latest rows (tasks, shots, reviews, deliveries, activity); a `workload` row names the person by e-mail when there is no display name, and its `id` is prefixed `user-`.
- **Analytics:** `GET /analytics/kpis/` and `/analytics/departments/` need only a signed-in user and are narrowed to the caller's projects (a platform administrator sees every project, a user in none gets zeros and `[]`). `render_nodes_busy`, `render_nodes_total` and `average_render_time_mins` are `null` (no source); `storage_usage_tb` and `storage_quota_tb` are `0` (no telemetry, not "empty"). `active_artists` counts people with at least one assigned task. Departments with no name on their tasks are left out. Both routes are read-only (POST is 405).
- **The statistics route and the summary's `counts`** are the same twelve counts (`shots`, `tasks`, `assets`, `reviews`, `deliveries`, `sequences`, `versions`, `notes`, `editorial`, `approved_shots`, `in_progress_shots`, `completed_tasks`).

## Phase 14 findings (workspaces): owner requirement, 2026-10-31

### CR-32: a person can be in only one team (**missing feature**, **APPLIED**)
**Requirement (owner, in answer to the Phase 14 question):** "multiple team can have same person", a person may belong to several teams at once.

**Evidence (code):** `Person.team` is a single nullable `ForeignKey("masterdata.Team")` (`apps/masterdata/models/person.py`); `Team` has `lead` and no member list; `PersonSerializer` exposes `team` and `team_name`; `GET /people/?team=<id>` filters on that one column; and `PersonService` enforces DOM-MD-PER-06 ("a team belongs to one department, so the pair must agree"). Phase 14 therefore implements membership as `PATCH /people/{id}/ {team}`: adding a person to a second team **moves** them out of the first (the dialog says so). Nothing in the API can express two teams.

**Why a frontend workaround is not possible:** the only stored relation is the one column. A client-side list of extra teams would live in the browser and be wrong for everyone else.

**Minimal proposed change (backend, not made):**
1. New model `masterdata.TeamMembership(team FK PROTECT, person FK CASCADE, joined_at date null, role CharField blank, + the platform base fields)` with a partial unique constraint on `(team, person)` among non-deleted rows; one migration (`0002`), whose data step creates a membership for every existing `Person.team`.
2. New viewset `GET/POST /api/v1/team-memberships/`, `GET/PATCH/DELETE …/{id}/` with filters `team` and `person`, permission `masterdata.directory.manage` for writes (as the other directory routes); contract and sample added.
3. `Person.team` stays as the person's **primary team** so no existing client breaks; the DOM-MD-PER-06 department rule applies to the primary team only (extra teams may belong to other departments, which is the point). Setting `Person.team` also ensures a membership row exists.
4. Deleting a team with memberships is refused as `has_dependants` (like departments with teams); deleting a person removes their memberships.

**Design questions, answered by the owner's approval of my recommendation (2026-10-31):** (a) a plain link, no role or join date; (b) teams of any department (the department rule applies to the primary team only); (c) `Person.team` stays as the primary team.

**Frontend after approval:** the Team Members tab and the Person Teams tab read and write `team-memberships`; the people-with-`?team=` list is replaced. Until then both use `Person.team` (one team).

### Applied: CR-32 (branch `sync/backend-cr-32`, approved 2026-10-31)
- **Model and migration:** `masterdata.TeamMembership(team PROTECT, person CASCADE)` with a partial unique constraint on live `(team, person)`; `0002_team_membership` also makes every live person with a live `team` a member of it (idempotent).
- **API:** `/api/v1/team-memberships/` (list, retrieve, create, delete, `restore`; PUT/PATCH → 405), filters `team` and `person`, rows carry `team_name, person_name, person_status, person_department_name, person_office_name`. Reads open to any signed-in user; writes need `masterdata.directory.manage`.
- **Rules:** a duplicate add is a 400 naming `person`; removing the membership of the primary team clears `Person.team` (found while building the screens: without it a person could name a team they had left); a team with members cannot be deleted (409 `has_dependants`); `Person.team` stays as the primary team and setting it creates the membership; deleting a person soft-deletes their memberships and restoring brings back the ones removed with them; a hard delete removes them.
- **Evidence:** 23 new tests (`test_team_membership_api.py`); 14 source mutations tried: 13 caught (two were first missed, by a test that ignored status codes and by one the database constraint backed up, and were strengthened) and one, dropping the `is_deleted=False` in the migration filter, is equivalent because the default manager already hides deleted rows; `apps/masterdata`, bootstrap and audit suites 1,454 pass and 1 fails that is not mine (the deliveries migration-count test); `makemigrations --check` clean; ruff clean; basedpyright 0 errors; schema snapshot gained only the three new paths. `masterdata` now has two migrations, the most the bootstrap test allows.
- **Frontend:** the Team Members tab and the Person Teams tab move to `team-memberships` (next commit series); `GET /people/?team=` is not used for membership any more.

### CR-33: a team has no member count (**low**, **APPLIED**, branch `sync/backend-cr-33`)
**Evidence:** `GET /teams/` rows (`samples/masterdata/teams.json`) have no count of members, while clients and vendors carry `contact_count`. The screens could show the number only by fetching every team's memberships. **Change (approved 2026-10-31, "go ahead with CR-33"):** `TeamSelector` annotates `member_count` (live memberships) and `TeamSerializer` exposes it read-only; no migration. A person in two teams counts once in each; removed memberships do not count; the list still costs a fixed number of queries.
**Evidence of the fix:** 5 tests (`TestMemberCount`), 3 of 3 mutations caught (a removed membership counted; the count taken from `persons` instead of `memberships`; the field left out); `apps/masterdata`, bootstrap, audit and scheduling suites 2,078 pass and 1 fails that is not mine (the deliveries migration-count test); ruff clean; basedpyright 0 errors. Real responses: `samples/masterdata/_team_memberships_flow.json` (`teams_list`, `team_detail`). **Frontend:** the Team type gains `member_count`; the teams list, the team Overview and the person's Teams tab show it.

## Phase 18 findings (shot and asset workspaces) — verified against a running backend (`samples/production/_workspaces_flow.json`)

### CR-34: a shot's or asset's artist need not be a project member (**low**, **APPLIED**, branch `sync/backend-cr-34`)
**Evidence:** `PATCH /shots/{id}/ {"assigned_artist": <user outside the project>}` answered **200** and stored it (task assignees already must be members: "Unknown user."). **Change (approved by the owner, "Yes and approved"):** `require_assignable_artist` (`apps/production/validators/references.py`), called from the shot and asset `validate_references` hooks, so it covers create, update and the bulk items; a **new** artist must be an active member of the project (platform administrators pass); an unchanged artist is not re-checked and `null` unassigns. Contract C-51. **Evidence of the fix:** 16 tests (`test_cr34_artist_membership.py`; shots and assets: assign, unassign, non-member, member of another project, inactive member, create, an artist who left, bulk create and bulk update), 5 of 5 mutations caught; production, masterdata and bootstrap suites 2,558 pass and 1 fails that is not mine (the deliveries migration-count test); ruff clean; basedpyright 0 errors. Real responses: `shot_assign_non_member_400`, `asset_assign_non_member_400`. **Frontend:** the assign dialog shows the server's reason; its comment no longer says the server does not check.

### CR-35: `bulk-update` answers "updated" and changes nothing when the item uses the documented shape (**bug**, **APPLIED**, branch `sync/backend-cr-35`)
**Evidence (running backend, `bulk_update_wrapped` / `shot_after_bulk_wrapped` / `bulk_update_flat` / `shot_after_bulk_flat`):** `POST /shots/bulk-update/ {"items": [{"id": X, "data": {"description": "Wrapped"}}]}` answers 200 with `successful: 1` and `actionTaken: "updated"`, but the shot's description is still `""`; the same call with the fields beside the id (`{"id": X, "description": "Flat"}`) applies them. The typed module's `bulkUpdate(items: [{id, data}])` and the earlier capture (`_work_flow.json` `shots_bulk_update`, whose "success" proved nothing) used the wrapped shape. `PATCH` of the same route behaves the same. The same applies to assets, episodes and sequences (one shared service). No screen calls it today, so nobody is hurt yet.
**Minimal proposed diff:** in `ProductionBulkMixin` / `bulk_update` (`apps/production/services/bulk.py`), read the fields from `item["data"]` when it is a dict (and still accept flat fields), and refuse an item that carries no updatable field as `invalid` instead of "updated". **Why a frontend workaround is not possible:** the request shape is the contract; the workaround (sending flat items) only works until the route is fixed, and the route reports success for a call that did nothing. **Frontend until then:** the typed `bulkUpdate` sends flat items (verified against the capture).

**Applied (approved by the owner, 2026-10-31):** `ProductionBulkService._item_fields` (`apps/production/services/bulk.py`) reads an update item's fields from beside the id **and** from a `data` object (the wrapped fields win; a `data` that is not an object is dropped like any unknown field); an item that carries no field the entity can change is reported `invalid` (`{"non_field_errors": ["The item has no field that can be updated."]}`) instead of "updated". The other shapes (`{items: [...]}`, a bare list, `{ids, changes}`) and every per-item rule (the project-member artist rule, the status workflow, the privileged-value guard) are unchanged. One service, so it covers shots, assets, episodes and sequences. Contract C-52.
**Evidence of the fix:** 22 tests (`test_cr35_bulk_update.py`, shots and assets: wrapped, flat, both, `ids` + `changes`, the artist rule through a wrapped item, five kinds of item with nothing to update, one empty item beside a good one), 4 of 5 mutations caught (the fifth, leaving `data` among the flat fields, is equivalent: the serializer ignores an unknown key); the production, masterdata and bootstrap suites 2,580 pass and 1 fails that is not mine (the deliveries migration-count test); ruff clean; basedpyright 0 errors. Real responses: `samples/production/_workspaces_flow.json` (`bulk_update_wrapped` then `shot_after_bulk_wrapped` is now `Wrapped`; `bulk_update_nothing_to_update`). **Frontend:** the typed `bulkUpdate` keeps spreading the fields beside the id (it works before and after the fix); the contract test now pins the fixed behaviour.


### CR-36: a project member cannot be bound to a show through the API (**feature gap**, **APPLIED**, branch `sync/backend-cr-36`)
**Problem.** A `ProjectMembership` can be bound to **one show** of its project (`ProjectMembership.show`, ADR-0033 D2: "narrows this membership to a single show within the project"; `save()` makes it `scope: "SHOW"`). The backend enforces it: a show-bound member sees only that show's records (`selectors/internal_scope.py`, `ProductionBaseSelector._internal_q`, the `Show` scope in `scope_queryset`), what they create defaults into their show (`default_show_id`), and they cannot take a record out of it (`viewsets/base.py` `_resolve_show`). Tests cover it (`tests/security/test_internal_narrowing.py`, `test_show_assignment.py`, `test_canonical_access_matrix.py`). But **no request can create or change such a membership**: only the `assign_shows` management command and the ORM can. So the feature exists, is enforced, and cannot be used.

**Evidence (running backend, `docs/sync/samples/production/_membership_show_flow.json`, `docs/sync/tools/test_capture_membership_show.py`):**
- `POST /api/organizations/projects/{id}/members/ {"user_id": …, "role": "Artist", "show": <show id>}` → **201**, and the stored row has `show_id: null, scope: "PROJECT"`. The same with `show_id` → 200 (the member already exists), still unbound. The field is ignored without an error.
- `GET …/members/` rows carry `department`, `department_id`, `team_id`, `vendor_id`, `client_id`, `scope`, but **no `show_id`**, so an administrator cannot see who is bound to what.
- `PATCH` and `DELETE …/members/{id}/` → **404** (the route does not exist): a member can be added (and re-adding the same user updates them), never removed or narrowed except by adding again.
- Once a membership is bound in the database, `GET /auth/me/` returns it with `scope: "SHOW"` and the real `show_id`, and the frontend's permission engine already honours it (`core/permissions/access.ts`).

**Minimal proposed diff (backend, 4 files plus tests):**
1. `apps/production/api/serializers/membership.py`: `ProjectMembershipCreateSerializer` gets `show = UUIDField(required=False, allow_null=True)`; `validate` rejects a show that is not this project's (or is deleted) with `{"show": ["Unknown show."]}`. `ProjectMembershipSerializer` gets read-only `show_id` (and `show_code`).
2. `apps/production/services/project_scoped.py`: `add_member(..., show=_UNSET)`: **omitted leaves the binding alone, `null` clears it** (back to the whole project), a show binds it; applied on create, on update of an existing member and on restore of a soft-deleted one. `scope` stays derived by `ProjectMembership.save()`.
3. `apps/production/api/views/project_scoped.py` (`ProjectMembersView.post`): pass the validated show through. No new permission: it is already behind `_require_member_management` (superuser, global admin, or the project's creator).
4. Docs: `docs/production/CONTRACTS.md` (C-53) and `DECISIONS.md` (D-35).
5. Tests (`tests/test_cr36_member_show.py`): bind on create, rebind, clear with `null`, omitted leaves it, unknown show and another project's show → 400, a soft-deleted show → 400, the response and the list carry `show_id`, a re-add restores a deleted row with its show, a **bound member then sees only that show's shots through the API** (the end-to-end proof that the binding works), and a member manager who is bound cannot widen their own binding. Each source change mutation-checked.

**Why a frontend workaround is not possible.** The binding is a server-side fact (a column the API never writes). The frontend cannot set it, and must not fake it in the UI: a picker that appeared to restrict a member while the server did not would be worse than none.

**Frontend work after approval (not before):** the project members panel gets a "Show" picker (the project's shows from `showsApi`, "Whole project" as the default), a Show column in the list, the `ProjectMember` type and the captured sample updated, tests (unit from the captured sample, live: bind a member, sign in as them, see only that show), and the permission scope in the UI stays as it is (a bound member's own show comes from `/auth/me`).

**Not in this request, and the owner may want it:** (a) **department narrowing** has the same gap (`department` / `department_id` are readable and enforced, not writable; `add_member` already takes `department_id`, the serializer does not); (b) there is **no route to remove a member** (404 above). Both are separate requests; say if you want them folded in.

**Risk.** Low. Only a caller who can already manage members can bind; binding can only *narrow* what a member sees (it cannot grant a permission code); an omitted field changes nothing for every existing client.

**Applied (approved by the owner, 2026-11-02, "Approved CR-36"):** exactly the proposed diff, in `serializers/membership.py` (`show` on create with the project check, `show_id` and `show_code` on the rows), `services/project_scoped.py` (`add_member(show=UNSET)`: omitted leaves it, null releases it) and `views/project_scoped.py` (the show passed through, the list selects it); contract C-53 and decision D-35 in `docs/production/`.
**One planned test became a different test.** The plan said "a member manager who is bound cannot widen their own binding". I first wrote a rule for it and found it could never run: the members routes need *full* project access, so a bound member gets 404 on every one of them. The rule was removed (dead code) and a test pins the 404 instead (`TestABoundMemberCannotManageMembers`).
**Evidence of the fix:** 16 tests (`apps/production/tests/test_cr36_member_show.py`): bind on create, no show means the whole project, re-adding leaves the binding, null releases, moving, the list carries `show_id` and `show_code`, unknown / another project's / deleted / not-an-id shows refused with nothing stored, an existing binding survives a refused show, a non-manager cannot bind, a deleted membership restored with and without a show, **a member bound through the API sees only that show's shots and sees all of them again once released**, and a bound project creator is refused (404) on list and add. **11 of 11 source mutations caught** (write field, project check, validation, `show_code`, list fields, re-add clearing, re-add ignoring, restore, create, view, deleted-show filter). Production, masterdata, audit and identity API tests: **3,087 pass** (the full backend suite was not run, as agreed).
**Not in CR-36 (separate requests if wanted):** department narrowing has the same missing write path; there is no route to remove a member.

### CR-37: a project member cannot be edited or removed by id; a department cannot be set (**feature gap**, **APPLIED**, branch `sync/cr-37-member-detail`)
**Problem.** `projects/{id}/members/` has `GET` and `POST` and nothing else. So:
1. A member **cannot be changed except by adding them again**, and an add has side effects on someone who already exists: it writes `status` (the serializer default is `active`), `scope` (default `PROJECT`) and replaces `roles` with the one `role`. A plain re-add therefore **reactivates a suspended or terminated member and drops their other roles**. The frontend works around it for a show change by sending the member's own values back (CR-36), which is a workaround for a missing edit route, not a design.
2. A member **cannot be removed** at all (and cannot be suspended or terminated through the API: `status` can only be set on an add).
3. **Department narrowing** (a membership that names a department sees only that department's tasks and what they reach; enforced in `selectors/internal_scope.py`, tested in `tests/security/test_internal_narrowing.py`) cannot be set through the API: `department` and `department_id` are on the rows, not on the add serializer. Only the ORM can.

**Evidence (running backend, `docs/sync/samples/production/_member_detail_flow.json`, `docs/sync/tools/test_capture_member_detail.py`; the member holds every permission code, so only the membership decides access):**
- `PATCH` and `DELETE …/members/{id}/` → **404** (no such route).
- A member with `status: "active"` reads the project: **200**. Suspended (set in the database): **404**. Soft-deleted: **404**. So `status` and removal are real, enforced levers (`ProductionBaseSelector._active_memberships`: `status = active` and `is_deleted = False`); only the API to pull them is missing.
- A suspended member re-added with `{"role": "Artist"}` → **200, `status: "active"`, `roles: ["Artist"]`**: reactivated, and the second role is gone. The call is the only "update" there is.
- `POST … {"role": "Artist", "department": "Comp", "department_id": "d-comp"}` → 200, and the stored row still has `department: ""`, `department_id: ""`: **ignored without an error**.

**Minimal proposed diff (backend):**
1. **`PATCH projects/{project_id}/members/{member_id}/`** (new route beside `members/`; `{member_id}` is the membership `id` the rows already carry). Body, every field optional: `role`, `roles`, `role_id`, `status` (`active | on_leave | terminated | suspended`, case-insensitive as on the add), `show` (as in CR-36: `null` releases, an id binds, another project's or a deleted show is `400 Unknown show.`), `department` and `department_id` (text, as the rows already carry them; blank clears; a task's department is free text matched case-insensitively, so no masterdata link is assumed). An empty body is `400 {"non_field_errors": ["Nothing to update."]}` (the CR-35 rule). It answers `200` with the member row. `user`, `project`, `vendor_id` and `client_id` are not editable here.
2. **`DELETE projects/{project_id}/members/{member_id}/`** → `204`, a soft delete (the model's own; re-adding the user restores the row, which `add_member` already does). Records the person is assigned to are **not** touched (the rule since C-51: a record whose artist has left can still be edited).
3. **Permission:** the same as adding: `ProjectPermissions.UPDATE` plus `_require_member_management` (superuser, global admin, or the project's creator). A member bound to a show or a department already gets **404** on every members route (full project access is required), so none of this can widen anyone's reach from inside a narrowed membership.
4. **One new guard:** nobody may remove, suspend, put on leave or terminate **their own** membership through this route (`400 {"detail": "You cannot take your own membership off the project."}`). Without it a project creator can lock themselves out (the members routes need full membership) in one click. A platform administrator can still do it for someone else.
5. `POST members/` is **unchanged** (add, or re-add as before), so no existing client changes behaviour. Its side effects on an existing member are documented in the contract instead of altered.
6. Docs: `docs/production/CONTRACTS.md` (C-54), `DECISIONS.md` (D-36). Tests: each field on its own; status changes remove and restore access (the member really gets 404 and 200 again); delete then re-add; the empty body; unknown show; the self-protection rule in both directions; the narrowed-member 404; department narrowing set through the API **actually narrows** what that member lists; mutation checks on every source change.

**Why a frontend workaround is not possible.** Suspending, removing and department narrowing are server-side state with no write path. For a show change the frontend already re-adds with the member's own values (CR-36), and that is as far as a workaround goes.

**Frontend work after approval:** the members panel gets a status select, a Remove action (with a confirmation), and a Department field; the show picker switches from "re-add with the member's own values" to `PATCH` (the workaround is deleted); the `ProjectMember` samples and the pinned key lists are re-captured; unit tests from captured samples, a live test (suspend a member and see them lose the project, restore, remove, narrow by department and see only that department's tasks).

**Decisions for the owner (my recommendation first):**
- **Self-protection (item 4):** yes, as proposed. Say if you would rather allow it.
- **`POST` for an existing member:** leave it as it is (item 5). The alternative is to make an add leave `status` and `roles` alone for someone already on the project; that would take away the only way the UI reactivates a member today, so I would do it only after this route exists.
- **Delete is a soft delete** that a re-add restores. There is no "purge".

**Risk.** Low to medium: new route and one new write path, no migration, no change to the existing add. Removing or suspending is what the feature is for; it needs the same privilege as adding.

**Applied (approved by the owner, 2026-11-02, "Approved CR-37", as written, including the self-protection guard, `POST` unchanged and the soft delete):** `PATCH` and `DELETE` on `projects/{id}/members/{member_id}/`, the update serializer, `ProjectMembershipService.update_member` / `remove_member`, contract C-54 and decision D-36 (`docs/production/`). Evidence, the one addition (a restored member no longer keeps the department it had) and the frontend are in `docs/sync/backend-cr-37-verification.md`: 25 backend tests, 16 of 16 source mutations caught, production/masterdata/audit/identity API tests 3,111 pass, a live test against the real backend.

### CR-38: adding a person who is already a member reinstates them and demotes them (**bug**, **APPLIED**, branch `sync/backend-cr-38`)

Found in Phase 24 (§5 of `backend-cr-36-verification.md`), left alone in CR-36 and CR-37 ("`POST` unchanged"), and now written up with its own capture: `samples/production/_readd_flow.json`, `tools/test_capture_readd.py`.

**Problem.** `POST projects/{id}/members/` is documented as an idempotent add, but for a person who is already on the project every field the request leaves out takes the serializer's default and the default **overwrites the stored value**: `status` becomes `active`, `role` becomes `Artist`, `roles` becomes `[role]` (`ProjectMembershipCreateSerializer`: `status` default `"active"`, `role` default `"Artist"`; the view: `roles = payload.roles or [payload.role or "Artist"]`; `add_member`: `membership.status = status or membership.status`, where `status` is never empty). So a call that means only "make sure this person is on the project" can:
- **give project access back to someone an administrator suspended, put on leave or terminated**, and
- **demote a Lead or Supervisor to Artist** and drop their other roles.

Nothing in the request asks for either. Anyone who may manage members can do the same on purpose with `PATCH` (CR-37), so this is not a privilege problem: it is a side effect nobody asked for, and a quiet one (the answer is a normal `200`).

**Evidence** (real responses, pytest test database; a Lead with `roles ["Lead","Artist"]`, each added with an explicit status, then added again with **only** `{"user_id": …}`):

| Before | Request | After | Can the member open the project? |
|---|---|---|---|
| `suspended`, Lead, `["Lead","Artist"]` | `{"user_id": …}` | `200`, **`active`**, **`Artist`**, **`["Artist"]`** | `404` → **`200`** |
| `on_leave`, same | same | `200`, **`active`**, `Artist`, `["Artist"]` | `404` → **`200`** |
| `terminated`, same | same | `200`, **`active`**, `Artist`, `["Artist"]` | `404` → **`200`** |
| `active`, Lead | same | `200`, `active`, **`Artist`**, `["Artist"]` | `200` |
| `active`, Lead | `{"user_id": …, "role": "Artist"}` (what the frontend's add form sends) | `200`, `active`, `Artist`, `["Artist"]` | `200` |

(`_readd_flow.json`: `add_*`, `readd_*_user_only`, `*_sees_project_before/after`, `readd_lead_with_role`. The earlier captures `other_readd_naive` and `readd_plain` show the same with a role sent.)

**Minimal proposed diff** (backend only, no migration):
1. `ProjectMembershipCreateSerializer`: no default for `status`, `role` and `scope` (the fields stay optional, and an omitted one is absent from `validated_data`).
2. The view: `roles` is `payload["roles"]` when sent, else `[payload["role"]]` only when a role was sent, else `None`.
3. `ProjectMembershipService.add_member`: `role`, `roles`, `scope`, `status` default to `None`. For an **existing** member only what the request names changes (it already does `x or membership.x`); for a **new** member the defaults are applied where the row is made (`status or "active"`, `role or "Artist"`, `roles or [role or "Artist"]`, `scope or "PROJECT"` already read that way). A **restored** (soft-deleted) membership still starts fresh, as today.
4. Tests: a re-add naming only the person changes nothing for each of the four statuses and for a Lead; a role sent changes the role and roles (as before); a status sent changes the status; a new member still defaults to `active`/`Artist`/`["Artist"]`/`PROJECT`; a restored membership is fresh; the member's access (404/200) follows the status; the existing CR-36 and CR-37 tests stay green. Mutation-check each default.
5. `docs/production/`: contract C-55 and decision D-37.

**Why no frontend workaround.** The frontend can only avoid the side effect by reading the member list first and sending every stored value back (what `setMemberShow` did before CR-37). That is a race (the list can change between the read and the write), it is not available to any other client of the API, and the add form sends `role: "Artist"` on purpose, so the **role** half of the problem cannot be avoided by the form at all.

**Compatibility.** An add of a **new** person is unchanged. An add of an existing person that names a role still replaces the role (and roles), as today, and one that names a `status` still sets it. What changes is only the unrequested overwrite. The frontend's add form keeps working; a person already on the project who is added again from the form keeps their status, and their role becomes whatever the form says (as before).

**Risk.** Low: three small defaults and a view line, no migration, no new route. The behaviour change is the point of the request; a caller that relied on "add again reactivates them" must now send `"status": "active"` (or use `PATCH`, CR-37).

**Approved by the owner, 2026-11-03 ("Approved CR-38"), as written.** **Applied** as written on `sync/backend-cr-38` (report `backend-cr-38-verification.md`; contract C-55, decision D-37): 18 new tests, 11 of 11 mutations caught, 3,130 related tests pass. The captures before and after are `samples/production/_readd_flow.json` and `_readd_after_cr38_flow.json`.

### CR-39: an account that owes a password change AND MFA enrollment can do neither (**bug**, **APPLIED**, branch `sync/backend-cr-39`)

Found when the owner signed in as the account `manage.py bootstrap` creates and got "Something went wrong" after changing the password. Captured with `tools/test_capture_restricted_both.py` (`samples/identity/_restricted_both_flow.json`) and reproduced in a browser against the live harness (`bootstrap` user).

**Problem.** The bootstrapped superuser is created with `must_change_password` (so it owes a password change) and, being a superuser, also owes MFA enrollment. `identity/authentication/restrictions.py::enforce` lets an endpoint through only when it settles **every** debt the user has:

```python
for code in owed:
    if view_name not in _ALLOWED[code]:
        raise RestrictedSession(code)
```

`_ALLOWED[PASSWORD_CHANGE_REQUIRED]` holds the change-password endpoints and `_ALLOWED[MFA_ENROLLMENT_REQUIRED]` the MFA ones, so for an account that owes both the permitted set is only `me` and `logout`. The password change is refused for the MFA debt, and MFA setup is refused for the password debt. The first sign-in of the account the documentation tells you to create ends in a dead end. (`docs/setup/BOOTSTRAP.md` says the session "can reach only the endpoints that do those two things"; in fact it can reach neither.)

**Evidence** (real responses, pytest test database; the same password for each, a session from `POST /auth/login/`):

| Account | Login | `GET /auth/me/` | `POST /auth/change-password/` | `POST /identity/mfa/totp/setup/` |
|---|---|---|---|---|
| owes password **and** MFA (the bootstrap superuser) | `200`, `mfa_enrollment_required: true`, `must_change_password: true` | `200` | **`403 mfa_enrollment_required`** | **`403 password_change_required`** |
| owes only the password | `200` | `200` | `200` ("All sessions have been signed out.") | `401` (the sessions ended, as designed) |
| owes only MFA | `200`, `mfa_enrollment_required: true` | `200` | `403 mfa_enrollment_required` | `200` |

**Minimal proposed diff** (backend, `restrictions.py`, no migration): permit an endpoint that settles **any** debt the user owes, and name the first debt (password before MFA, the order `pending()` already returns) in the refusal:

```python
allowed = frozenset().union(*(_ALLOWED[code] for code in owed))
if view_name not in allowed:
    raise RestrictedSession(owed[0])
```

An account that owes both can then change its password (which ends its sessions), sign in again owing only MFA, and enrol; or enrol first and change the password after. Everything else stays refused with `403` and a stable code, and an account that owes one debt behaves exactly as before.

**Tests proposed:** an account owing both can call the change-password endpoint (`200`) and the MFA setup endpoint (`200`), and every other endpoint answers `403 password_change_required` (the first debt); an account owing one debt is unchanged (the three rows above); after the password change and a new sign-in the account owes only MFA. Mutation-check the union and the code reported. `docs/setup/BOOTSTRAP.md` is already worded for this and needs no change; `docs/identity/CONTRACTS.md` (SEC-AUTH-06) gets one sentence, no ADR (the control still denies everything except what settles a debt).

**Why no frontend workaround.** The frontend cannot call endpoints the server refuses. It was also sending this account back and forth between the two screens without end (fixed separately in the frontend: password first, then MFA, which is also the order the backend reports); that stops the crash but leaves the dead end. The only way out today is outside the application (clear the flag in a shell).

**Risk.** Low: it widens the permitted endpoints only for accounts that owe two debts, which today are stuck, and only to the endpoints that settle a debt.

**Approved by the owner, 2026-11-04 ("Approved CR-39"). Applied on `sync/backend-cr-39`, narrower than the diff above.** I wrote the union (any debt's endpoints open) above, and building it showed it contradicts a rule the code already states and tests: `SEC-AUTH-06` says "the password is settled first when both are owed" and `test_the_password_is_settled_before_the_enrollment` requires MFA setup to be refused with `password_change_required` while the password is owed. So `enforce` now opens only the endpoints that settle the **first** debt (the order `pending()` returns):

```python
first = owed[0]
if view_name not in _ALLOWED[first]:
    raise RestrictedSession(first)
```

That removes the dead end with fewer open endpoints than the proposal: the account changes its password (which ends its sessions), signs in again owing MFA only, and enrols. The union is kept out on purpose, and a mutation that switches to it is caught by that existing test. Report: `backend-cr-39-verification.md`; `docs/identity/CONTRACTS.md` (SEC-AUTH-06) says it in one sentence; no ADR (the control still refuses everything except what settles the first debt).

### CR-40: sign in with an OpenLDAP username, set up and switched from the application; the first sign-in makes the account and the People record (**feature**, **APPLIED**)

Requested by the owner (2026-11-04), revised the same day (MFA off by default for directory users, required per user by an administrator; the settings managed from the frontend). The design and the owner's answers are in `docs/adr/ADR-0039-ldap-authentication.md`. **Approved** by the owner on 2026-11-04 ("approved CR-40") and built on `sync/backend-cr-40-ldap`; evidence in `backend-cr-40-verification.md`.

**Need.** Staff sign in with their directory username and password. A platform administrator sets the directory up and turns it on and off from a settings screen. The first successful sign-in creates the account and its People record, and every sign-in keeps the name and e-mail current. Directory users need no MFA unless an administrator requires it for them.

**What exists today** (read from the code, 2026-11-04): accounts are found by e-mail only (`AuthenticationSelector.get_user`; `User.USERNAME_FIELD = "email"`, no username column); `AuthenticationValidator.validate_login` makes one password-hash comparison per attempt; `AuthenticationService.login` then records the attempt, applies the MFA state and starts the session. `MFAPolicy.is_required` requires MFA of superusers, staff, external project members, and everyone when `MFA_REQUIRE_ALL` is on (the production default, ADR-0038); there is no per-user requirement. A user made by `UserService` gets a People record after commit (DOM-MD-PER-10). Per-account actions are on the person's page (`identity/components/AccountSection.tsx`, `api/identity/users.ts`). There is no directory library in `pyproject.toml`.

**Proposed change** (backend and frontend; additive migrations):

| Work package | What |
|---|---|
| WP L.1 | `identity.DirectoryConfiguration` (one row; service password encrypted with `DIRECTORY_ENCRYPTION_KEY` through `FieldCipher`, write-only); `GET`/`PATCH /api/v1/identity/directory/`, `POST …/test-connection/`, `POST …/test-user/`; permission `identity.directory.manage` (platform administrator); save refuses `ldap://` without StartTLS, enabling requires a passing connection test; changes audited without the secret; `DIRECTORY_LOGIN_FORCE_OFF` environment override; `ldap3` dependency |
| WP L.2 | `identity.ExternalIdentity`; the directory client (search then bind, filter escaping, empty password refused, verified TLS, timeouts) |
| WP L.3 | Provisioning and refresh: create the `User` (unusable password, profile names), the identity row and the default role (`artist`) once; refuse an entry with no `mail` and an e-mail a local account already has; refresh name and e-mail on later sign-ins. The People record comes from DOM-MD-PER-10 |
| WP L.4 | `AuthenticationService.login` chooses the check (ADR-0039 decision 2); an outage is recorded but does not count toward the lockout; change-password and reset refuse a directory user (`password_managed_by_directory`); `auth/me` gains `auth_source` and `mfa_required` |
| WP L.5 | Per-user MFA: `User.mfa_required`; `POST /api/v1/identity/users/{id}/require-mfa/ {"required": bool}` with `identity.user.require_mfa` (platform administrator and `org-admin`); `MFAPolicy.is_required` as in ADR-0039 decision 5 (the blanket rule skips directory users unless the configuration turns it on; the external-member rule stays for everyone) |
| WP L.6 | `manage.py ldap_sync [--dry-run]` and a command to link an existing local account to a directory entry on purpose; docs (`docs/identity/CONTRACTS.md` API and SEC rows, the environment variables, the pre-deploy checklist) |
| WP L.7 (frontend) | **Settings → System → Directory (LDAP)**: on/off, server, StartTLS, CA certificate, service account (password shown only as "set"), base, filter, attribute names, timeout, default role, "require MFA for directory users"; **Test connection** and **Test a username** with their results; route and sidebar entry gated by `identity.directory.manage`. On the person's account section: a **Require MFA** switch gated by `identity.user.require_mfa`, and an "LDAP" badge for directory accounts. Change-password and reset hidden for `auth_source: "ldap"`; the login field reads "Username or e-mail" |

**Tests proposed:** with directory sign-in off or `DIRECTORY_LOGIN_FORCE_OFF` set, every existing login test is unchanged and no connection is attempted; with it on, against `ldap3`'s mock server: first sign-in creates one user, one identity, one People record and the Artist role; a second sign-in creates nothing and refreshes the name; wrong password, empty password, no entry, two entries, no `mail`, and an e-mail clash each fail with the generic error and the right ledger reason; an outage fails closed, is logged, and does not lock the account; a local account signs in while the directory is down. Configuration: the password is never returned or logged, saving `ldap://` without StartTLS is refused, enabling without a passing test is refused, someone without `identity.directory.manage` gets 403. MFA: a directory user is not asked for MFA with `MFA_REQUIRE_ALL` on; `require-mfa` makes them enrol at the next request; an org-admin may set it and an artist may not; a directory user who is a vendor or client member is still required. A filter-injection username (`*)(uid=*`) matches nothing. Frontend: unit tests from captured responses for the settings page and the switch; one live run against an OpenLDAP container on the test harness. Mutation-check the empty-password refusal, the filter escaping, the outage-not-counted rule, the e-mail-clash refusal, the write-only password and the MFA exemption.

**Why no frontend workaround.** Sign-in and the MFA policy are decided by the server; the frontend cannot check a directory password or exempt anyone from MFA.

**Risk.** Medium: a new way in, and a weaker MFA default for directory users than production has today (ADR-0039 decision 5, flagged for the owner). Kept small by sharing every step after the password check, failing closed, never linking accounts by e-mail on its own, verified TLS only, an encrypted write-only service password, and a server-side emergency off. A trust-model change, so ADR-0039 is required.

**Applied:** ADR-0039 accepted; backend `a4983c98`, schema snapshot `c3a74f43`, frontend and docs on the same branch (`backend-cr-40-verification.md`). Merged into `develop` (`bfd304d0`).

### CR-41: connect to a directory with older TLS while keeping the certificate check: allow static-RSA ciphers and name the certificate to expect (**feature**, **security**, **APPLIED**)

Asked by the owner (2026-11-04): "write CR-41 for option B". Directory sign-in cannot reach the studio's OpenLDAP server. Skipping the certificate check (option C, what the studio's other clients do with `TLS_REQCERT never`) was considered and is **not** part of this CR. **Approved** by the owner on 2026-11-04 ("approved CR-41") and built on `sync/backend-cr-41-ldap-tls`; evidence in `backend-cr-41-verification.md`.

**Evidence** (from the backend host 192.168.1.109 to `ldap://192.168.1.17` with StartTLS, 2026-11-04, no credentials sent; ldap3 2.9.1, OpenSSL 3.0.16):

| Client TLS setting | Result |
|---|---|
| The app today (certificate checked, Python's default ciphers) | `SSLV3_ALERT_HANDSHAKE_FAILURE` |
| Default ciphers, the server's certificate trusted, expected name `ldap` | `SSLV3_ALERT_HANDSHAKE_FAILURE` (the ciphers are the blocker) |
| Static-RSA ciphers allowed, the server's certificate trusted, by IP only | refused: the certificate names `ldap`, not `192.168.1.17` |
| **Static-RSA ciphers allowed, the server's certificate trusted, expected name `ldap`** | **StartTLS succeeds, certificate checked** |
| The same with expected name `x` | refused (`doesn't match any name in ['192.168.1.17', 'x']`) |
| The same with no certificate trusted | refused (`CERTIFICATE_VERIFY_FAILED: self-signed certificate`) |
| Certificate check off, default ciphers (option C alone, for the record) | `SSLV3_ALERT_HANDSHAKE_FAILURE` |

`openssl s_client -starttls ldap`: the server accepts TLS 1.2 with `AES256-GCM-SHA384` (static RSA key exchange) only; ECDHE, DHE and TLS 1.3 are refused. Python's default cipher list has no static-RSA suites. The server certificate is self-signed, `CN=ldap`, `subjectAltName DNS:ldap`, RSA 2048, SHA-256, valid to 2028-12-28.

**The problem.** `DirectoryClient.server()` builds `Tls(validate=CERT_REQUIRED, version=PROTOCOL_TLS_CLIENT, ca_certs_data=…)` with Python's default ciphers and checks the certificate against the host in the server URI. The studio's server shares no cipher with that list, and its certificate does not carry the address the app is given.

**Fix on the directory side, needing no change here** (still the cleanest): allow ECDHE in slapd (`olcTLSCipherSuite`), then use `ldap://ldap` with a hosts entry and paste the server's certificate in the CA field. This CR is for when the directory cannot be changed.

**Proposed change** (additive migration `identity/0004`; both defaults keep today's behaviour exactly):

| Part | What |
|---|---|
| 1. Older ciphers | `DirectoryConfiguration.tls_allow_legacy_ciphers` (boolean, default off). When on, Python's default cipher list plus `kRSA+AESGCM`: only `AES256-GCM-SHA384` and `AES128-GCM-SHA256` are added (built tighter than the `DEFAULT:kRSA` first proposed, which would also have added SHA-1 and CBC suites). The certificate check is unchanged |
| 2. Expected certificate name | `DirectoryConfiguration.tls_server_name` (text, default empty). When set, the certificate must name it (`Tls(valid_names=[name])`, matched as well as the URI's host). The app still connects to the address in the server URI, so no hosts entry is needed. Empty means the URI's host only, as today. Refused on save: a value with spaces, `*` or a scheme |
| 3. Connection fields | both are connection settings, so changing either clears the last successful test (turning sign-in on needs a new test), and every change is audited (`SETTINGS_UPDATED`, the fields named) |
| 4. Frontend | in the Connection card: an "Allow older RSA ciphers (no forward secrecy)" checkbox and a "Certificate name" field, with hints and the server's validation messages; tests from captured responses |
| 5. Docs | ADR-0039 decision 4 amended (the certificate is always checked; older ciphers and an expected name are options for a directory that cannot be updated); `CONTRACTS.md` API-ID-09 fields and SEC-SEC-11 |

**Not proposed:** any way to switch the certificate check off.

**Tests proposed:** with both defaults, the `Tls` arguments are exactly today's; each setting changes only its own argument; the expected name is passed alongside the URI host; a wrong expected name or an untrusted certificate is still refused (checked against a real TLS handshake in a local test server, not only the arguments); either change clears `last_tested_at` and is audited; validation of the name field. Mutation-check the defaults, the "clears the test" rule and that `validate` stays `CERT_REQUIRED`.

**Risk.** Low to medium. The certificate is still checked, so the directory's identity is proven as today. Static-RSA key exchange loses forward secrecy only: someone who records sign-in traffic today and later obtains the LDAP server's private key could read the passwords in it. The expected-name field widens nothing by itself: the certificate must still chain to the trusted CA (here, the server's own certificate).

**Why no frontend workaround.** The TLS connection is made by the backend.

**Applied:** backend `06d99f00` (migration `identity/0004`), schema snapshot `6e5ad49c`, frontend `6c8b5b13`, docs on the same branch (`backend-cr-41-verification.md`). Not merged.

### CR-42: a project's vendors are unchecked text: any id is stored, and the names are whatever the client writes (**data integrity**, **APPLIED**, branch `sync/cr-42-vendor-ids`; verification `backend-cr-42-verification.md`)

Found while planning the multi-select picker (`docs/frontend/component-migration-plan.md`, branch 2): the project form has no Vendors field, and the obvious one to give it is `vendor_ids`. Captured with `tools/test_capture_vendor_ids.py` (`samples/production/_vendor_ids_flow.json`).

**Problem.** `Project.vendor_ids` and `Project.vendor_names` are plain `JSONField(default=list)` columns that the create and update serializers accept as sent. Nothing ties either to `masterdata.Vendor`:
- an id that names no vendor, or is not even a string, is stored;
- `vendor_names` is a second list the client writes; it does not follow the ids, so it goes stale when the ids change, when a vendor is renamed and when one is deleted;
- deleting a vendor leaves its id on every project that lists it.

Nothing in the backend reads `vendor_ids` (only the serializers, the model and the two seed commands mention it), and the project serializer hides both fields from external members (`EXTERNAL_HIDDEN_FIELDS`), so this is **not an access problem**: access is the project membership, checked by the backend. It is a data problem that a UI would make worse, because a picker would write ids and leave the names to drift.

**Evidence** (real responses, pytest test database; a superuser, one vendor `NLR`):

| Request | Answer | `vendor_ids` stored | `vendor_names` stored |
|---|---|---|---|
| `POST projects/` with `vendor_ids: [NLR, "not-a-vendor", "00000000-…"]`, `vendor_names: ["Somebody Else"]` | `201` | all three | `["Somebody Else"]` |
| `PATCH` `vendor_ids: [NLR]` | `200` | `[NLR]` | still `["Somebody Else"]` |
| `PATCH` `vendor_ids: [{"id": NLR}, 42]` | `200` | `[{"id": …}, 42]` | still `["Somebody Else"]` |
| `PATCH` `vendor_ids: [NLR]`, then `DELETE vendors/NLR/` (`204`, then `404`) | `200` | still `[NLR]` | still `["Somebody Else"]` |

(`_vendor_ids_flow.json`: `project_create_bad_ids`, `project_patch_ids_only`, `project_patch_not_strings`, `project_patch_real_id`, `vendor_delete`, `project_detail_after_vendor_delete`.)

**Minimal proposed diff** (backend only, no migration):
1. Project create and update serializers: `vendor_ids` becomes a list of UUIDs (`ListField(child=UUIDField())`, empty allowed, stored as strings as today). `validate_vendor_ids` refuses duplicates and any id that is not a vendor that exists and is not deleted, with a field error naming the id (`400`, `{"vendor_ids": ["Unknown vendor: …"]}`).
2. `vendor_names` becomes read-only: computed on read from the vendors in `vendor_ids`, in that order, skipping one that no longer exists (deleted). Lists compute it for the whole page in one query (the project selector or the serializer context), not one query per project. The column stays (dropping it would be a migration; not proposed); the API no longer writes it.
3. Rows that already hold bad ids are read as they are (their names skip what is not a vendor); the next write of `vendor_ids` must be valid. No data migration.
4. `vendor_team_ids` is left alone: there is no vendor-team model for it to point at (only the seed commands write it). Not proposed here.
5. Tests: unknown, deleted, malformed and duplicate ids are refused with the field error and change nothing; valid ids are stored; names follow the ids, a rename and a delete; a list of projects computes the names in a constant number of queries; external members still see neither field (`test_external_segregation.py` stays green). Mutation-check the validator and the "skip deleted" rule.
6. Docs: `docs/production/` contract and decision entries; the OpenAPI snapshot the frontend generates from.

**Then, frontend** (after this is applied): `EntityMultiPicker` (the kit's multi-select: chips in the field, checkmarks in the menu, search inside it, Load more), a `multi-entity` field kind in `modules/directory` (the form model learns lists of ids; an edit sends the list only when it changed), and a Vendors field on the project form. Tests from captured responses, mutation-checked.

**Why no frontend workaround.** The frontend can offer only real vendors, but it cannot stop any other client from writing anything, and it cannot keep `vendor_names` right: a rename or a delete happens elsewhere, so only the server can compute the names. Building the picker on the current fields would store ids that no one checks and names that drift.

**Compatibility.** A write with valid vendor ids is unchanged. A write that sends `vendor_names` is no longer an error and no longer stores it (DRF ignores a read-only field). The frontend sends neither field today. The seed commands write through the ORM and are unaffected. The only behaviour change is the refusal of ids that are not vendors.

**Risk.** Low: one field type, one validator, one read-only computed field, no migration, no new route.

**Approved** by the owner ("Approved", 2026-11-05) and applied as written, plus one addition: `seed_dev` wrote vendor codes into `vendor_ids` and now writes the vendors' ids (otherwise its projects would show no vendor names). Contract C-56, decision D-38.

### CR-43: the project list runs two profile queries per project (**performance**, **APPLIED**, branch `sync/cr-43-project-profiles`; verification `backend-cr-43-verification.md`)

Found while writing the CR-42 list test (it expected 6 queries and counted 14); measured afterwards on a clean test database.

**Problem.** `ProjectSelector.get_queryset` (`apps/production/selectors/project.py`) joins the two users with `select_related("supervisor", "coordinator")`, but `ProjectBaseSerializer.get_supervisor_name` and `get_coordinator_name` (`api/serializers/project/base.py`) then read `user.profile.display_name`. `profile` is the reverse one-to-one of `identity.UserProfile`, which `select_related` did not name, so each name costs its own query: two per project, on every list page and on every detail, create and update response that serializes the project.

**Evidence** (real queries, pytest test database; a superuser; each project has its own supervisor and coordinator; `GET /api/v1/projects/`, queries counted with `CaptureQueriesContext`):

| Projects on the page | All queries | Queries on `identity_profiles` |
|---|---|---|
| 1 | 5 | 2 |
| 3 | 9 | 6 |
| 6 | 15 | 12 |

That is `3 + 2n`: a page of 25 (the default page size) costs about 53 queries, where 3 would do. The two profile queries are `SELECT … FROM identity_profiles WHERE user_id = …`, one for the supervisor and one for the coordinator. The answers are correct; only the number of queries is wrong.

**Minimal proposed diff** (backend only, one line, no migration, no API change):

```python
return Project.objects.select_related("supervisor__profile", "coordinator__profile").all()
```

Tried on a scratch copy of the selector, then reverted (nothing is changed): the same three page sizes then cost **3 queries each**, with 0 on `identity_profiles`. A reverse one-to-one is joined by `select_related`, and a user with no profile reads as before (`getattr(user, "profile", None)` is `None`).

1. Selector: the one line above.
2. Test: a list of projects with different supervisors and coordinators runs in a constant number of queries (compare 1 against 6 rows), and the names are unchanged (display name when the profile has one, e-mail otherwise, empty when there is no user). Mutation-check: drop `__profile` and expect the test to fail.
3. Other readers of the same selector (the detail, create and update responses) get the same saving. Whether other list endpoints have the same pattern has **not** been checked; this CR is only the project list.

**Why no frontend workaround.** The queries happen on the server before the response is built; the client cannot make them cheaper (asking for a smaller page only hides it).

**Compatibility.** None: the response is identical. **Risk.** Very low: one line; the join adds two columns' worth of rows already read today.

**Approved** by the owner ("approved CR-43") and applied as written: the one line in `ProjectSelector.get_queryset`, no other backend file changed. Tests in `apps/production/tests/test_cr43_project_list_queries.py`.

### CR-44: nine more list endpoints run one to two queries per row (**performance**, **APPLIED**, branch `sync/cr-44-list-queries`; verification `backend-cr-44-verification.md`)

The follow-up CR-43 named: "other list endpoints may read a related record the same way the project list did". Surveyed with a throwaway pytest (not committed) that, for every list route that has a test factory, counted the queries of `GET` at 1 row and again at 6 rows (real queries, pytest test database, a superuser; each row made by its factory, so each has its own related rows). **46 endpoints were measured; 37 cost the same number of queries at 1 and 6 rows. These nine grow with the row count.** Tables hit by the repeated queries were read from the captured SQL.

**Evidence** (queries at 1 row, at 6 rows, per added row; the request-log insert the API makes on every request is one of the queries and is constant):

| Endpoint | 1 row | 6 rows | Per row | Repeated queries hit |
|---|---|---|---|---|
| `audit/activities/` | 4 | 14 | 2.0 | `identity_users`, `identity_profiles` |
| `audit/audit-logs/` | 4 | 14 | 2.0 | `identity_users`, `identity_profiles` |
| `audit/change-logs/` | 5 | 15 | 2.0 | `identity_users`, `identity_profiles` |
| `audit/error-logs/` | 5 | 15 | 2.0 | `identity_users`, `identity_profiles` |
| `audit/tracks/` | 5 | 15 | 2.0 | `identity_users`, `identity_profiles` |
| `audit/api-requests/` | 5 | 17 (7 rows) | about 2.4 | `identity_users`, `identity_profiles` |
| `identity/users/` | 4 | 9 | 1.0 | `identity_profiles` |
| `settings/definitions/` | 3 | 8 | 1.0 | `settings_categories` |
| `settings/system-settings/` | 3 | 8 | 1.0 | `settings_definitions` |

At the default page size (25) the audit lists cost about 54 queries and the other three about 28, where 3 or 4 would do. The answers are correct; only the number of queries is wrong. A related record that is read without `select_related` is fetched once per row, whether or not rows share it, so this does not depend on how many distinct users the data has.

**Constant, not a problem** (9 queries at 1 row and 6, so the cost does not grow with rows): `production/reviews/`. Not part of this CR.

**Minimal proposed diff** (backend only, no migration, no API change; the same shape as the CR-43 fix, which took the project list from `3 + 2n` queries to 3). **This diff was not tried before approval**; the relation paths below follow from the tables seen in the captured SQL and were confirmed when it was applied, each by its own count test (two paths differ from this text as first written: see the note after the list):
1. The audit selectors (`apps/audit/selectors/`: activity, audit log, change log, error log, track, API request): add `select_related("user__profile")` (the user and the profile that names them) to the queryset each one returns, keeping the project scoping they apply today. **Applied as: `user__profile` for five of them and `actor__profile` for the audit log, whose user field is called `actor`.**
2. `UserViewSet` (`apps/identity/api/viewsets/user.py`, `queryset = User.objects.all()`) or its selector: add `select_related("profile")`.
3. `SettingDefinitionSelector`: add `select_related("category")`. `SystemSettingSelector`: add `select_related("definition")` (**applied as `select_related("setting")`: the relation to the definition is called `setting`**).
4. Tests: for each endpoint, one row and six rows cost the same number of queries, and the response is unchanged (compare a name or label before and after). Mutation-check: drop the `select_related` and expect the count test to fail.

**Not measured** (no test factory, or a different shape): deliveries, publishing and scheduling lists (no factories), automation rules and task templates, the platform master-data lists, API keys, personal access tokens, trusted devices, the admin session list, the flat aliases (`audit/`, `activity/`), and any list with filters, search or ordering applied (only the unfiltered first page was counted). A survey of those needs factories first; this CR does not claim they are fine.

**Why no frontend workaround.** The queries run on the server before the response is built; asking for a smaller page only hides the growth.

**Compatibility.** None: responses are identical. **Risk.** Low: `select_related` additions on the selectors, one count test per endpoint. The audit lists are the largest tables in a running studio, so the count matters most there.

**Approved** by the owner ("CR-44: approve") and applied as written, with the two relation names above. Nine one-line selector changes, no other backend file.

### CR-45: a login cannot be moved from one person to another: `link-user` refuses it, and no other call does it (**feature**, **APPLIED**, branch `feature/cr-45-move-login`)

Found while verifying the "Or link an existing login" form on a person's Account tab, against the throwaway live backend (`identityAdmin.live.test.tsx`, "offers only logins that can be linked").

**Problem.** Since DOM-MD-PER-10 (`4735c265`, `masterdata/services/user_person.ensure_person_for_user`) every user gets a person when it is created, so a login is never "free". `PersonService.link_user` (`masterdata/services/person.py`) then refuses to attach a login to a second person in two ways:

1. `Person.objects.filter(user=target).exclude(pk=locked.pk).exists()` raises `409 "This user is already linked to another person."` while the login still has its own person.
2. After `unlink-user` frees it, linking copies the login's e-mail onto the person (`identity_values`), and `Person.objects.filter(email__iexact=email).exclude(pk=locked.pk).exists()` raises `409 "Another person already uses this e-mail address."`, because the person it was unlinked from keeps that e-mail.

So the only supported move is back to the same person. An administrator who made a person first and later wants it to own an existing login (made by another route, for example directory sign-in, ADR-0039, or a login created before the person) has no way to do it.

**Evidence** (real backend, factory-seeded, `manager` superuser; live test output, 2026-11-06):

| Step | Response |
|---|---|
| `POST /identity/users/` (login A) | 201; the server also makes person PA and links it |
| `POST /people/{PB}/link-user/ {user: A}` for another person PB | 409 `This user is already linked to another person.` |
| `POST /people/{PA}/unlink-user/`, then the same link to PB | 409 `Another person already uses this e-mail address.` |
| the same link back to PA | 200 (the e-mail is PA's own) |

**What the frontend does meanwhile** (no backend change, shipped in `1ebbee6e`): the form offers only a login that belongs to no person and whose e-mail no other person uses, and says "No existing login can be linked to this person" when none qualifies. "Create login" works because the server adopts an unlinked person by e-mail (the form first gives the person the login's e-mail).

**Minimal proposed diff** (backend only, no migration; the route and its permission stay, one optional field is added):

`POST /people/{id}/link-user/` accepts `{"user": "<uuid>", "move": true}` (default `false`: today's behaviour, unchanged). With `move`, inside the one existing `transaction.atomic()`:

1. If this person already has a login: `409` as today ("unlink first").
2. If the login is linked to another person P: unlink it from P and **clear P's e-mail** (the e-mail belongs to the login and moves with it, which is what keeps the second check true). P stays a person, without a login and without an e-mail; nothing is archived or deleted.
3. Link the login to this person (copying name and e-mail from Identity, as today).
4. Publish `PersonUnlinked` for P and `PersonLinked` for this person, so both show in the history.

Without `move`, a login that has its own person still gets the same 409 (no silent merge). The permission stays `masterdata.person.update`.

Tests: moving a login from PA to PB leaves PA unlinked with no e-mail and PB linked with the login's e-mail; `move` against a person that already has a login is refused; without `move` the two 409s stay; both events are published; concurrent moves of one login serialise (the user row is already locked). Mutation-check: drop the e-mail clearing and expect the second check to fail.

Frontend after approval: the form lists every login, marks the ones that belong to another person, and asks for confirmation ("<Person> will be left without a login and without an e-mail address") before sending `move: true`.

**Why no frontend workaround.** It would take three calls (`unlink-user` on P, clear P's e-mail with a PATCH, `link-user`), not atomic and not one history entry. A failure after the first leaves a login with no person; after the second, a person whose e-mail was wiped for nothing. The frontend cannot make them atomic.

**Compatibility.** None: `move` is optional and defaults to the current behaviour. **Risk.** Low to medium: it deliberately empties another person's e-mail, so the confirmation text and the audit entries matter. **Alternatives.** (a) Do nothing: moving a login stays impossible, and the form stays as it is now. (b) Make `unlink-user` clear the e-mail, so unlink + link works without `move`: smaller, but it changes an existing action for everyone.

**Approved** by the owner ("approve CR-45") and applied as written, with the proposed diff and no alternative: `move` on `link-user` (`LinkUserSerializer`, `PersonViewSet.link_user`, `PersonService.link_user`), contract DOM-MD-PER-11, the committed OpenAPI schema and its TypeScript types (`LinkUser.move`). Tests: `test_person_services.py` (move, refusal without `move`, the e-mail clash after an unlink, a person that already has a login, a login nobody holds, audit), `test_organization_api.py` (move, permission, boolean), `test_directory_concurrency.py` (two moves leave one holder); mutation-checked (keep the e-mail, ignore `move`, `move` on by default, no unlink event: each fails a test). Masterdata app: 1,248 passed.

### CR-46: bulk routes see and write more than the single routes allow (**security**, **APPLIED**, `cd774091` on `feature/episodic-bulk`)

Found in the Phase 0 discovery of the episodic/bulk work (`docs/episodic-bulk-discovery.md` §2.4, probed on the pytest database).

**Problem.** `BulkOperationService.bulk_update`, `bulk_archive` and `bulk_restore` find rows with `_allowed_project_ids` (any active membership), not with the viewset's `get_queryset()`. A member bound to a show, one naming a department, and an external (vendor/client) member get 404 on a single PATCH of a record outside their reach, and 200 "updated" on `bulk-update` of the same record. `check-existence` returns the full `existing_entity` of an out-of-scope row. Bulk create skips `_resolve_show` / `_with_default_show` (a show-bound member's bulk-created shot has no show and drops out of their view), and bulk update skips `perform_update` (`guard_mutable`, the D-12 episode/sequence chain, `_resolve_show`): any item carrying `episode_id` or `show_id` is a 500.

**Diff.** Bulk update/archive/restore resolve each id through `get_queryset()` (the `tasks/bulk-status` pattern); out-of-scope ids report `not_found`. A `prepare_update(instance, data)` hook holds what `perform_update` checks and is called by both. Bulk create runs the show resolution per item. `check-existence` reports `EXISTS` without `existing_entity` for a row the caller cannot see. Response shapes unchanged.

**Approved** by the owner ("Approved", Phase 0 plan, 2026-11-06). Applied as written; Verification: `docs/sync/backend-cr-46-48-verification.md`.

### CR-47: episodes only on episodic projects (**feature**, **APPLIED**, `b7a4c692` on `feature/episodic-bulk`)

**Problem.** Only episode create is refused on a standard project (400); list, detail, update and archive answer 200 for episodes left on standard projects by seeds, the admin or legacy data. The D-12 rules live in the sequence and shot viewsets only.

**Diff.** The episode queryset is limited to `project__workflow_type="episodic"` (404 on detail/update/archive/bulk for a standard project's episode, an empty list for its project); create keeps its 400. The D-12 rules move into `validators/episodic.py`, called by single and bulk writes. `report_production_data` lists episodes on standard projects and standard-project sequences/shots that point at one. No migration; no data is changed.

**Approved** by the owner ("Approved", Phase 0 plan, 2026-11-06). Applied as written; Verification: `docs/sync/backend-cr-46-48-verification.md`.

### CR-48: bulk create/update with dry run, all-or-nothing, code matching and limits (**feature**, **APPLIED**, `2a18c908` on `feature/episodic-bulk`)

**Diff (additive).** `bulk-create` / `bulk-update` accept `dry_run: true` (the real path inside a transaction that is rolled back) and `atomic: true` (any failed row rolls back the batch). Bulk update matches by `id` or by `code` within the batch's `project_id`. Parents resolve by code inside the project. A per-entity whitelist of bulk-updatable fields. At most 500 items per request (400 above). Each result row keeps `error` and the response adds `errors: [{row, field, message}]`. One `AuditLog` row per committed batch. Without the new flags the routes behave as today.

**Approved** by the owner ("Approved", Phase 0 plan, 2026-11-06). Applied as written, with two additions found while building it: bulk update refuses a field outside the whitelist per row ("This field cannot be changed in bulk.") instead of ignoring it, and a row named by code that the caller cannot see answers `not_found` without an id. Verification: `docs/sync/backend-cr-46-48-verification.md`.

### CR-49: new production codes start with the project code; a new shot needs a sequence (**feature**, **APPLIED** on `sync/cr-49-code-prefix`)

Asked by the owner (2026-11-06): "while creating any production entity the code should start with project code (SQ0010 → TST_SQ0010) … for creating a shot the sequence is compulsory, and if it does not exist it should show an error". Decisions this changes: D-10 ("Nothing stricter is imposed (no pattern…): that needs a decision of its own") and D-11 / Q3 ("A shot may have no sequence").

**Done in the frontend already (no backend change).** The create forms (episode, sequence, shot, asset, task, and the project tabs' Add episode / Add sequence) show `TST_` beside the code input and send `TST_<typed>`; Bulk add (all four entities) adds it to every code at Validate; a shot form needs a sequence and says so when the project has none; Bulk add shots refuses a row whose sequence is not one of the project's. Existing records keep their codes; the prefix is only for new ones.

**Problem.** Only the UI enforces it. `POST /shots/` (or `bulk-create`, or an import script) still accepts `SH010` and a shot with no sequence, so the studio's naming and "every shot has a sequence" hold only for people who use this screen.

**Minimal diff (create only, nothing existing is touched).**
1. `NormalizedCodeMixin.validate_code` on create, and the bulk-create item check: the code must start with `<PROJECT.CODE>_` (any case; stored upper case), else 400 `code: "Codes in project TST start with TST_."`. Applies to episode, sequence, shot, asset and task. Update, `rename-code` and bulk update by code are unchanged (so every existing record can still be edited).
2. The server-made codes carry it too: an episode left blank becomes `TST_EP101`; bulk `code_prefix: "SH"` numbers `TST_SH0010`, `TST_SH0020` … (the series is counted on the full prefix).
3. `Shot` create (single and bulk) without a sequence: 400 `sequence_id: "A shot needs a sequence."`; a code or id that is not a sequence of the project keeps today's "not found" error. A shot that has none keeps working on update.
4. D-10 / D-11 are rewritten, `CONTRACTS.md` gets the rule, seeds and factories use prefixed codes, `report_production_data` lists existing codes without the prefix and shots without a sequence (read-only).

**Why no frontend workaround.** None can bind another client: the rule is the server's to enforce. The frontend part above is already shipped and keeps working whether or not this is approved.

**Compatibility.** Breaking for any API client or script that creates un-prefixed codes or sequence-less shots (they get a 400). Existing data is untouched. **Risk.** Medium: every test and fixture that creates records by code changes; the code length limits (shots 30) now include the prefix. **Alternatives.** (a) Frontend only, as now. (b) An opt-in project setting (`enforce_code_prefix`, default off), so projects choose; costs a column, a migration and a UI switch.

**Approved** by the owner ("approve CR-49", 2026-11-06) and applied as proposed, with these details settled while building it: the check sits in the shared create hook (single, bulk, dry run, atomic alike) and runs before the uniqueness check; the prefix is compared in any case and counts towards the model's code length (a longer code is a 400); a shot's missing sequence is reported together with the episode errors; clearing a sequence on an existing shot (`sequence_id: ""`) stays allowed; `report_production_data` gained two information sections. Alternative (b), an opt-in project setting, was not taken. Verification: `docs/sync/backend-cr-49-verification.md`.


### CR-50: find the shots that have no sequence (**feature**, **APPLIED** on `sync/cr-50-shot-has-sequence`)

**Problem.** Until v4.4.1 the "Bulk add shots" screen sent the sequence as `sequence_code`, which the backend treats as read-only and drops (found 2026-11-06, fixed in the frontend; evidence: `src/test/live/bulkRoutes.live.test.ts`). Every shot it made has no sequence, and the sequence it was meant for is not stored anywhere (the old text column was dropped in the contract phase, D-32), so they cannot be repaired automatically. CR-49 stops new ones, and `report_production_data` counts the old ones, but the app has **no way to list them**: the shots list has no filter for "no sequence" (`sequence_id` and `sequence_code` match a value; an empty value is no filter) and cannot be ordered by sequence (`ordering_fields` is code, name, created_at, status). A person who knows which sequence each shot belongs to has to scan every page.

**Minimal diff.** One optional filter on the shots list: `has_sequence=false` (or `true`) in `ShotFilterSet`, a boolean (`sequence__isnull`), additive; the same narrowing and permissions as the list. No migration, no change to any response, nothing is repaired or written by the server.

**Frontend after approval.** A "Sequence" filter on the Shots page and a project's Shots tab (Any / Without a sequence). With it the clean-up is: filter to the shots without one, tick them (or the page), **Edit fields**, tick Sequence, type the sequence's code; every row changes or none does (`bulk-update` is all-or-nothing there).

**Why no frontend workaround.** The list is paged on the server; without a filter the frontend would have to download every shot of the project (500 per call, with many projects) to find the ones with no sequence and could not page, sort or count them. `report_production_data` already exists for the count; it is a command line, not something a producer can use.

**Compatibility.** None: an optional query parameter. **Risk.** Very low. **Alternatives.** (a) Do nothing: the report lists the shots and someone edits them one by one through the shot form. (b) Also let `sequence_id=none` mean "no sequence": no new parameter name, but it overloads a field that already means "this sequence".

**Approved** by the owner ("approve CR-50", 2026-11-06) and applied as proposed: `has_sequence` (`true` / `false`) on the shots list (`ShotFilterSet.has_sequence`), the committed OpenAPI schema and its types carry the parameter (three list routes), and the Shots list has a "Sequences" filter (Without a sequence / In a sequence), also on a project's Shots tab. Alternative (b), `sequence_id=none`, was not taken. A value that is not `true`/`false` is no filter. Tests: `test_shot_sequence.py::TestHasSequenceFilter` (false, true, not a boolean, combined with search and status, archived and other projects stay out, and filling the sequence through `bulk-update` empties the list); frontend `shotsWithoutSequence.test.tsx`; browser: `e2e/live/bulk-add.smoke.spec.ts` "shots without a sequence" (filter, tick, Edit fields > Sequence on the seeded shots).



### CR-51: say which export job a republish was made from (**feature**, **PROPOSED**)

**Problem.** `PublishItem.republished_from` (a self reference, `PROTECT`, nullable) is written by `POST /publishing/{id}/republish/` (API-PUB-06) but no serializer returns it and no filter takes it. A republished job gets a fresh project-numbered code (`allocate_code`), so nothing in a response ties it to the job it came from. The old frontend's "Publish revision history" (`PublishHistoryModal`) showed that chain; this frontend can only show "every export job for the same shot or asset" (the job's **History** tab), which is the same list but cannot tell a republish of job A from an unrelated new export of the same shot.

**Minimal diff.** (1) Return `republished_from` (the id, or `null`) on the publishing job row and detail serializers. (2) An optional list filter `republished_from=<id>`. Additive, read-only: no migration, no change to any write, no change to permissions or narrowing (the id of a job the caller cannot see is not returned: it is null for them).

**Frontend after approval.** The job's History tab marks "republished from PUB-…-0003" and links to it, and the job page lists "Republished as" the jobs that point at it (the filter), so the chain reads in both directions.

**Why no frontend workaround.** The link is not in any response; matching codes or names would guess. The "same shot or asset" list shipped in the History tab stays correct either way.

**Compatibility.** None: one new field and one optional parameter. **Risk.** Very low. **Alternatives.** (a) Do nothing: the History tab as shipped. (b) Return the whole chain as a `revisions` list on the detail: more server work for the same information.


### CR-52: let an attachment belong to a version, review or shot (**feature**, **APPLIED** on `feature/record-attachments`)

**Problem.** `Attachment` (`core_attachment`, `/api/v1/core/attachments/` and the compat `/api/v1/attachments/`) has no link to anything: no entity type or id, no project. Its docstring says "attachments can be linked to any entity", but the model has `file`, `name`, `description`, `file_type`, `mime_type`, `file_size`, `storage_key`, `is_public`, `expires_at` and the audit columns only, and the viewset shows a caller their own uploads (`AttachmentSelector`) and filters on `file_type` and `is_public` only. So a file cannot be attached to a version, a review, a shot or a task: the old frontend's Attachments tab on a version has no server to talk to, and this frontend has no attachments screen at all (CR-less: the inventory lists `core/attachments` as "untouched").

**Minimal diff.** (1) Two optional fields on `Attachment`: `entity_type` (the model name: `Version`, `Review`, `Shot`, `Asset`, `Task`) and `entity_id` (uuid), both blank by default, with an index on the pair; one migration. (2) Accept and return them on create and update, and refuse an entity the caller may not see (the same "not found" as everywhere else). (3) Two optional list filters, `entity_type` and `entity_id`. (4) Visibility: an attachment of a record is listed to everyone who may see the record (through the project narrowing), not only to its uploader; one without an entity stays "mine". Delete stays the uploader's (and `file.delete` holders').

**Frontend after approval.** An "Attachments" tab on a version, a review, a shot and an asset: the files of that record (name, type, size, who, when), upload (multipart, with the 413 and 429 answers shown), the signed download link, and delete. The upload primitive (`ApiClient.upload`) already exists.

**Why no frontend workaround.** Without a link in the data, any list of "this version's files" would be a guess from file names, and visibility would still be per uploader.

**Compatibility.** Additive for the API (two nullable-by-default fields, two optional filters); existing attachments stay "mine". **Risk.** Medium: a migration, and the visibility rule in (4) widens who can see an attachment once it has an entity, which is a security decision for the owner. **Alternatives.** (a) Do nothing: no attachments on records. (b) A separate `RecordAttachment` table that links an existing attachment to a record, so `Attachment` is untouched (more tables, same result).


**Approved** by the owner ("approve CR-52", 2026-12-08): everyone who can see a record sees its files; only the uploader and holders of `file.delete` delete them. Settled while building it:

- `file.delete` existed only in the frontend's catalog. It is now seeded (`init_platform`), for the roles that hold `note.delete`: production-admin, vfx-supervisor, org-admin (platform-admin holds all).
- A file on a record follows the record only: its uploader loses it when they leave the project or the record is archived.
- A list without `entity_id` is the caller's own uploads, not every file of every record they can open.
- Only the uploader edits a file (403 for anyone else who sees it). Tasks carry files too.
- A permanent delete (CR-68) also deletes the files of the records it removes: the link is no foreign key, so nothing else would.

Decision D-46, contracts C-86 to C-88, verification `backend-cr-52-verification.md`.


### CR-53: every signed-in user reads every client, vendor and contract, and an artist's dashboard shows the client's deliveries (**security**, **APPLIED**, branch `sync/cr-53-partner-reads`; verification `backend-cr-53-verification.md`)

Asked by the owner (2026-11-12): "artist has access to client vendors dashboard". The role matrix was settled with the owner before this request: artists see no client, vendor or delivery records; leads keep delivery view but not clients and vendors; supervisors see clients, vendors and contracts without their money; producers (production-admin) and org-admins see everything, money included. Contract values already follow that last rule (below), so this CR does not touch them.

**Problem.**
1. **Partner reads are open.** `ServiceRecordViewSet.read_permissions = ()` (`apps/masterdata/api/viewsets/records.py:74`), and `ClientViewSet`, `VendorViewSet`, `ClientContractViewSet` and `VendorContractViewSet` (`api/viewsets/partners.py`) keep that default. Any signed-in user lists and opens every client, vendor and contract of the studio, whatever their role or projects: client tier, headquarters and portal access; vendor rating, security tier and bandwidth; contract number, title, type, dates, NDA flag and **`document_url`** (the link to the contract document). What is gated today: contacts (`masterdata.person.view_sensitive`, 403), the contact fields on clients and vendors, `total_billed_usd` and the contract values `value_usd` / `total_value_usd` (`masterdata.client.view_financial`, omitted; `api/serializers/directory.py:368,396`).
2. **The frontend mirrors it.** `page.clients`, `page.vendors`, `client.view` and `vendor.view` are `open` in `frontend/src/core/permissions/permissionMap.ts` (`DIRECTORY_READ`), as its rule requires (no stricter gate than the backend), so Clients and Vendors are in every user's sidebar.
3. **Artists hold `delivery.view`** (`PRODUCTION_ARTIST_PERMISSIONS`, `apps/core/management/commands/init_platform.py:344`), so the deliveries list gives them every delivery of their projects with `client_name`.
4. **The project dashboard ignores `delivery.view`.** `ProjectDashboardSelector.build(project)` (`apps/production/selectors/dashboard.py`) adds the delivery figures and the six newest delivery cards, each with `recipient` = the client's name (`apps/deliveries/providers.py`, `_card`). Both routes that return it (`ProjectViewSet.dashboard`, `ProjectDashboardView`, permission `project.view`) give it to anyone who may read the project. The nested `/projects/{id}/deliveries` route checks `delivery.view` (`apps/production/selectors/delivery_figures.py`, `view_permission`); the dashboard does not. So removing `delivery.view` from artists alone would still show them the client's deliveries.
5. A role grant removed in the Access screen comes back: `init_platform` re-creates every grant of its matrix that a system role lacks (`_assign_role_permissions`, `init_platform.py:569`), and removes only what `WITHDRAWN_GRANTS` lists.

**Evidence** (real responses, pytest test database, rolled back; `init_platform` roles; an `artist` and a `lead-artist`, each an active member of project `CRT`; client `ACME` with `total_billed_usd` 1,250,000 and a contract worth 480,000; vendors `NLR`, `FXH` with a 90,000 contract; one delivery of `CRT` to `ACME`). Captured with `tools/test_capture_partner_reads_cr53.py` (`samples/masterdata/_partner_reads_cr53.json`):

| Request | Artist | Lead | What comes back |
|---|---|---|---|
| `GET clients/`, `GET clients/{ACME}/` | 200 | 200 | name, code, tier, HQ, portal access; no contact fields, no `total_billed_usd` |
| `GET vendors/` | 200 (2 rows) | 200 | name, code, rating, security tier, bandwidth, NDA |
| `GET client-contracts/`, `GET client-contracts/{id}/` | 200 | 200 | number, title, type, dates, `document_url`; no `value_usd` |
| `GET vendor-contracts/` | 200 | 200 | the same; no `total_value_usd` |
| `GET client-contacts/` | 403 | 403 | (already gated) |
| `GET deliveries/?project=CRT` | 200 | 200 | `client_name: "Acme Pictures"` |
| `GET projects/{CRT}/dashboard/` | 200 | 200 | `deliveries.items[0].recipient: "Acme Pictures"`, totals |

(`clients_list_*`, `client_detail_*`, `vendors_list_*`, `client_contracts_list_*`, `client_contract_detail_*`, `vendor_contracts_list_*`, `client_contacts_list_*`, `deliveries_list_*`, `dashboard_*`.) A member of no project and an external (client or vendor side) member pass the same empty permission check; read from the code, not captured.

**Minimal proposed diff** (backend only, no migration, no new route, no change to any response shape):
1. **A new code `masterdata.partner.view`** (`masterdata_partner`, `view`): in `PERMISSION_SPECS` and as `MasterdataPermissions.PARTNER_VIEW`.
2. **Gate the four partner viewsets' reads:** `read_permissions = (P.PARTNER_VIEW,)` on `ClientViewSet`, `VendorViewSet`, `ClientContractViewSet`, `VendorContractViewSet`. Like contacts, the check runs before any object lookup, so a missing id and a forbidden id both answer 403. Writes keep `masterdata.directory.manage`; contacts keep `view_sensitive`; the field gates for money and contact data are unchanged.
3. **Who holds it:** org-admin (`DIRECTORY_CRUD_PERMISSIONS`), production-admin (`PRODUCTION_ADMIN_PERMISSIONS`) and vfx-supervisor (added to its list); platform-admin has the full catalog. Not lead-artist, artist or org-member. These three are also the roles that pick a client or vendor (project create/update, delivery create), so every form that reads the partner lists keeps working for whoever can submit it.
4. **Artists lose `delivery.view`:** drop `delivery="view"` from `PRODUCTION_ARTIST_PERMISSIONS`, and add `"artist": ("delivery.view",)` to `WITHDRAWN_GRANTS` so the next `init_platform` run removes it from existing databases too (real delete, so the RBAC signals clear the cached permissions, as for vfx-supervisor in Q34).
5. **The dashboard follows `delivery.view`:** `ProjectDashboardSelector.build(project, *, include_deliveries: bool)`. Both dashboard routes pass whether the caller holds `delivery_figures().view_permission` for that project (the same check as the nested deliveries route). Without it the delivery figures are empty and keep their shape: `deliveries` = `{total: 0, upcoming: 0, delivered: 0, late: 0, items: []}`, the summary's `total_/upcoming_/delivered_/late_deliveries` = 0, and no delivery as the next due date. The frontend schema already defaults all of these.
6. **Unchanged on purpose:** `client_name` on projects and deliveries, and `vendor_names` on projects, are read from those records, not from the client endpoint, so an artist's project still says whose show it is. The external-member field hiding (`EXTERNAL_HIDDEN_FIELDS`) is untouched.
7. **Tests:**
   - artist, lead and a user with no role get 403 on list and detail of all four routes; supervisor, production-admin and org-admin get 200;
   - a supervisor still gets no `value_usd` / `total_value_usd` / `total_billed_usd`, and contacts are unchanged;
   - a production-admin still creates a project with a `client_id` and a delivery with a client;
   - an artist's project and delivery-free dashboard still name the client of the project;
   - the artist's dashboard has no delivery items and zero delivery counts, while the lead's has them;
   - rerunning `init_platform` removes the artist's `delivery.view`, and a second run changes nothing;
   - `apps/production/tests/test_permission_matrix.py` is updated to the new matrix.

   Mutation-check by emptying `read_permissions`, by always passing `include_deliveries=True`, and by dropping the `WITHDRAWN_GRANTS` entry: each must fail a test.
8. **Docs:**
   - `docs/masterdata/CONTRACTS.md` §4 (who reads partners) and a `DECISIONS.md` entry;
   - `docs/production/DECISIONS.md` D-07 (the artist row);
   - `docs/deliveries/PLAN.md` §6 (roles);
   - the dashboard contract (deliveries follow `delivery.view`).

**Then, frontend** (after this is applied):
- `permissionMap.ts`: `page.clients`, `page.vendors`, `client.view` and `vendor.view` become `codes(..., 'masterdata.partner.view')`, so the sidebar entries and the routes follow the backend.
- The deliveries list's **Client** filter (`modules/deliveries/deliveries.tsx`, it reads the client list) shows only to holders of the new code; a lead keeps the list without that filter.
- The dashboard's delivery widgets (`ClientDeliveryHealth` and the delivery counts) show only with `delivery.view`.
- Tests from re-captured samples, mutation-checked.

Hiding the people, departments, teams, offices and positions *pages* from artists (their reads stay open, the pickers need them) is a frontend-only question and is not part of this CR.

**Why no frontend workaround.** Hiding the pages leaves the API answering: anyone signed in, including a client's or vendor's own staff on a shared project, can list every client, vendor and contract (with its document link) by calling the route. The dashboard's delivery cards are in the response itself. Only the server can refuse them.

**Compatibility.** Breaking for anyone without the new code who calls the four partner routes: lead-artist, artist, org-member and custom roles now get 403 where they got 200. A custom role that needs them must be given `masterdata.partner.view`. The current frontend build then shows an error state on the Clients and Vendors pages for those users until the frontend step above ships; no form they can submit reads the partner lists. Artists lose the deliveries list and the dashboard's delivery cards.

**Risk.** Low to medium: four one-line permission changes, a role-matrix change with a withdrawal, and one keyword argument on the dashboard selector. The risk is in who loses access, which is the point. Run the role smoke (`tools/run_role_smoke.sh`) for artist and lead after applying.

**Alternatives.**
- (a) Frontend only: hide the pages. Cosmetic; the routes keep answering.
- (b) Narrow partners by project: a member sees only the clients and vendors of their own projects. Closer to need, but `Project.client_id` is a text column (and `vendor_ids` a list), so it needs a join through text ids or a migration first.
- (c) Keep `delivery.view` for artists and only fix the dashboard: they keep the deliveries list with client names.

**Approved** by the owner ("approve CR-53", 2026-11-12) and applied as proposed, with no alternative taken. Settled while building it:
- `include_deliveries` is a **required** keyword of `ProjectDashboardSelector.build`, so a new caller cannot get the deliveries by default. Without it the selector reads the deliveries through the same empty provider used when the deliveries app is absent (`delivery_figures.NO_DELIVERIES`), so `schedule.is_delayed` no longer counts late deliveries for that caller either.
- The OpenAPI schema now documents `403` on GET of the four partner routes (eight operations). This is the only schema change: the committed schema and its TypeScript types were regenerated, and the masterdata schema snapshot was updated.
- Tests that pinned open reads now give their reader `masterdata.partner.view`, and each such file gained a test that a plain user gets 403 on list, detail and a missing id.

Contracts: masterdata SEC-MD-01 and D-CR53, production C-67 and D-07, deliveries PLAN §6. Pre-deploy checklist: run `init_platform` after deploying.

**Frontend step, applied** on the same branch, as proposed:
- `page.clients`, `page.vendors`, `client.view` and `vendor.view` map to `masterdata.partner.view` (`permissionMap.ts`, rule `PARTNER_READ`), so the sidebar entries, the command palette, the routes and the record pages follow the backend.
- The deliveries list offers its **Client** filter only with that code and does not load the client list without it.
- The dashboard's *Client Deliveries* panel, its KPI card and the watchlist's *Upcoming Client Turnovers* show only with `delivery.view`.
- `backendCodes.ts` and the catalog sample (`samples/_misc/permissions.json`) carry the new code and the new role grants.
- The role smoke spec expects Clients and Vendors for producer and supervisor, refused for lead, artist and no-role, and Deliveries refused for the artist.


### CR-54: the project's delivery count still reaches people who may not read deliveries (**security**, **APPLIED**, branch `sync/cr-53-partner-reads`; verification `backend-cr-54-55-verification.md`)

Found while building CR-53 (its verification, "Not changed, noted while building it"); the owner asked for it as a CR and approved it ("approve CR-54 and CR-55", 2026-11-12).

**Problem.** CR-53 made the dashboard's delivery figures follow `delivery.view`. Two other routes still count the project's deliveries for anyone who may read the project (`project.view`):
- `GET /api/v1/projects/{id}/statistics/` (`ProjectViewSet.statistics`);
- `GET /api/organizations/projects/{project}/summary/` (`ProjectSummaryView`, its `counts`).

Both use `ProjectSelector.summary_counts` (`apps/production/selectors/project.py`), whose `deliveries` is `delivery_figures().count(project)` with no permission check. The project overview panel (`frontend/src/modules/production/structure/panels.tsx`) lists every count it receives, so an artist sees "deliveries 2" there while the dashboard tells them 0. It is a number only: no names, no client.

**Evidence** (real responses, pytest test database, rolled back; `init_platform` roles, each an active member of project `BDG`, which has two deliveries). Captured with `tools/test_capture_budget_counts_cr54_55.py` (`samples/production/_budget_counts_cr54_55.json`):

| Request | artist | lead-artist | vfx-supervisor | production-admin |
|---|---|---|---|---|
| `GET projects/{BDG}/statistics/` → `deliveries` | 2 | 2 | 2 | 2 |
| `GET …/projects/{BDG}/summary/` → `counts.deliveries` | 2 | 2 | 2 | 2 |
| `GET projects/{BDG}/dashboard/` → `deliveries.total` (CR-53) | **0** | 2 | 2 | 2 |

**Minimal proposed diff** (backend only, no migration, no new route, no change of shape):
1. `ProjectSelector.summary_counts(project, *, include_deliveries: bool)`, required like the dashboard's. Without it, `deliveries` is 0 (read from `delivery_figures.NO_DELIVERIES`, as the dashboard does).
2. Both routes pass `has_permission_code(request, delivery_figures().view_permission)`.
3. Tests: with real seeded roles, the artist's `statistics` and `summary` count no deliveries and the lead's count them; the other counts are the same for both. Mutation-check: always passing `include_deliveries=True` must fail a test on each route.
4. Docs: production contract C-68 (beside C-67).

**Frontend after approval:** nothing is required. The overview panel shows `deliveries 0` for an artist. Optional: leave the `deliveries` entry out of the panel without `delivery.view`, so it does not show a 0 that is not a count.

**Why no frontend workaround.** The number is in the response. Hiding it on one panel leaves it on the route.

**Compatibility.** None for callers with `delivery.view`. For others, `deliveries` becomes 0. **Risk.** Very low: one keyword argument, two call sites.

**Alternatives.**
- (a) Do nothing: a count is not a name, and the risk is small.
- (b) Omit the `deliveries` key instead of answering 0. Clearer, but it changes the shape for some callers, and `ProjectCounts` in the frontend types expects the key.


### CR-55: every internal member reads the project's budget (**security**, **APPLIED**, backend and frontend, branch `sync/cr-53-partner-reads`; verification `backend-cr-54-55-verification.md`)

Found while building CR-53; the owner asked for it as a CR and approved it as written, supervisors without the budget ("approve CR-54 and CR-55", 2026-11-12). Built beyond the text: the answers to a project create and update leave the field out too (the write serializers render it), found while building it.

**Problem.** `Project.budget_usd` (`DecimalField(12, 2)`) is a field of `ProjectSerializer` (`apps/production/api/serializers/project/base.py`), so every route that returns a project returns it to every internal member who may read the project:
- the project list and detail;
- the project-scoped `summary`, which embeds the detail;
- the dashboard (`_project_metadata`, `apps/production/selectors/dashboard.py`).

Only external (client or vendor side) members have it removed (`EXTERNAL_HIDDEN_FIELDS`). This contradicts the role matrix's own rule: "Production admins track contract and budget figures; supervisors, leads and artists share PRODUCTION_FULL_PERMISSIONS or less and do not see them" (`init_platform.py`, above `PRODUCTION_ADMIN_PERMISSIONS`). CR-53 applied that rule to contract values (`masterdata.client.view_financial`), but the project budget has no gate at all.

Writes follow the same pattern: anyone with `project.create` / `project.update` writes `budget_usd`. That includes the vfx-supervisor, who also reads it. The frontend shows a "Budget (USD)" input in the project form to every editor (`modules/production/structure/configs.tsx`; `field.project.budget.view` is `open`, "no backend gate").

**Evidence** (same capture, project `BDG` with `budget_usd` 4,800,000):

| Request | artist | lead-artist | vfx-supervisor | production-admin |
|---|---|---|---|---|
| `GET projects/` (row `BDG`) → `budget_usd` | 4800000.00 | 4800000.00 | 4800000.00 | 4800000.00 |
| `GET projects/{BDG}/` → `budget_usd` | 4800000.00 | 4800000.00 | 4800000.00 | 4800000.00 |
| `GET …/projects/{BDG}/summary/` → `project.budget_usd` | 4800000.00 | 4800000.00 | 4800000.00 | 4800000.00 |
| `GET projects/{BDG}/dashboard/` → `project.budget_usd` | 4800000.0 | 4800000.0 | 4800000.0 | 4800000.0 |

The budget cannot be filtered, searched or ordered on (`ProjectViewSet` and `ProjectFilterSet`), so the field itself is the whole exposure.

**Minimal proposed diff** (backend only, no migration, no new route):
1. **A new code `project.view_budget`** (`projects`, `view_budget`), named like `schedule.view_rates`. It is in `PERMISSION_SPECS` and held by production-admin and org-admin; platform-admin has the full catalog. Not vfx-supervisor, lead-artist, artist or org-member, following the matrix comment above and the CR-53 decision that supervisors see contracts without their money.
2. **Read:** `ProjectSerializer.to_representation` drops `budget_usd` for a caller without the code, next to the external-member rule (omitted, never blanked, as for the masterdata financial fields). `_project_metadata` leaves `budget_usd` out on the same condition. `ProjectDashboardSelector.build` takes the answer as a keyword, as CR-53 did for deliveries.
3. **Write:** a create or update that names `budget_usd` without the code is refused with **403** and changes nothing (the DOM-MD-BIZ-07 pattern for `total_billed_usd`), so a supervisor can still edit a project but not its budget. A write that leaves the field out is unchanged.
4. **Tests,** with real seeded roles:
   - every read route omits the field for artist, lead and supervisor and returns it for the producer;
   - the supervisor's PATCH with `budget_usd` is 403 and leaves the value, and without it is 200;
   - a producer still creates a project with a budget;
   - external members still never see it.

   Mutation-check: drop each gate and expect a failure.
5. **Docs:** production contract C-69 and a D-07 note; the OpenAPI schema and its types, if the 403 is documented on the project write operations.

**Frontend after approval:**
- `field.project.budget.view` and `field.project.budget.edit` map to `project.view_budget` (they are `open` and `project.update` today).
- The project form shows the "Budget (USD)" input only with it (`FieldDef.permission`). A hidden field is never sent; today a create leaves blank inputs out and an edit sends only the changed ones (`DirectoryFormPage`).
- The hand-written `Project` type (`src/api/production/structure.ts`) declares `budget_usd: string` as always present; it becomes optional. The generated OpenAPI types already have it optional.
- Tests from re-captured samples; the role smoke for supervisor and producer.

**Why no frontend workaround.** The value is in every project response. Hiding the input leaves it on the list, the detail, the summary and the dashboard, and another client could still write it.

**Compatibility.**
- **Breaking for writes:** a vfx-supervisor (or a custom role with `project.update` or `project.create` and without the new code) that sends `budget_usd` gets 403 where it got 200. The current frontend sends it only when the input is filled in on create or changed on edit, so a supervisor who leaves the budget alone is unaffected. Until the frontend step ships, a supervisor who types a budget gets the 403 as an error message on the form.
- **Reads:** the field disappears for those callers. In the current frontend only the project form reads it; an absent value shows as an empty input. The hand-written type is corrected in the frontend step.
- **Deploy:** run `init_platform` after deploying, or only superusers read budgets.

**Risk.** Low to medium: one serializer rule, one write check, one selector keyword, one role-matrix entry; the effect is who loses access.

**Alternatives.**
- (a) Reuse `masterdata.client.view_financial` instead of a new code: the same holders today, one code fewer. But it is masterdata's code and is named for clients, so the production app would read another app's permission for its own field.
- (b) Let the vfx-supervisor read the budget but not write it (grant only the read code). That is a different answer to the matrix comment; say if supervisors should see budgets.
- (c) Do nothing.

### CR-56: new studio codes start with their kind's prefix (**feature**, **APPLIED** on `feature/studio-code-prefix`)

Asked by the owner (2026-11-25): "While creating Department the DEPT- prefix should add default like what we do for production entities … for all studio entity form where ever code is needed".

**Done in the frontend already (no backend change).** The department, team, position, office, client and vendor create forms show `DEPT-`, `TEAM-`, `POS-`, `OFF-`, `CLI-`, `VEN-` beside the code input and send `<PREFIX><typed>`, upper case (`docs/masterdata/DECISIONS.md`, "Studio code prefixes"). Edits are unchanged.

**Problem.** Only the UI enforces it, as CR-49 found for production codes: `POST /api/v1/departments/` (or a script such as `scripts/atom/`) still accepts `LGT`, so the convention holds only for people who use these screens.

**Minimal diff (create only, nothing existing is touched).**
1. In `_OrganizationService` (departments, positions, offices, teams) and `PartnerService` (clients, vendors), on create: the code must start with its kind's prefix (any case), else 400 `code: "Department codes start with DEPT-."`. The prefix counts towards the length limit (30, or 20 for clients and vendors). Update and restore are unchanged.
2. Seeds and factories already use the prefixes; tests that create with bare codes change.
3. `CONTRACTS.md` (masterdata) gets the rule.

**Why no frontend workaround.** None can bind another client: the rule is the server's to enforce. The frontend part works whether or not this is approved.

**Compatibility.** Breaking for an API client or script that creates bare studio codes (it gets a 400). Existing data is untouched. **Risk.** Low to medium: test fixtures that create studio records by code change. **Alternative.** Frontend only, as now.

**Approved** by the owner ("approved", 2026-11-25) and applied as proposed, with these details settled while building it: the check is one hook in `DirectoryService.create` (a `code_prefix` class attribute on the six services), after field cleaning and before the uniqueness check; the code must have something after the prefix; the prefix is compared in any case and the code is stored as written. Seeds already used the prefixes; 38 masterdata tests that created bare codes, six capture tools (`docs/sync/tools/`) and the frontend live tests were changed to prefixed codes (the captured samples were not recaptured). Contract DOM-MD-COD (`docs/masterdata/CONTRACTS.md` §5.7). Verification: `docs/sync/backend-cr-56-verification.md`.

### CR-57: a project member's name is their name, not their e-mail; people with a login can be listed (**bug** + **feature**, **APPLIED** on `feature/project-members-tab`)

Asked by the owner (2026-11-26): "In Project -> Member tab should have member search option and also while adding user and role should be in dropdown to add also add sort for role and name, name shows email please correct".

**Done in the frontend (no backend change):** a search box over the members (name, e-mail, role, show, department), Name and Role sort by a click on their header, and the add form picks a person and a role (a studio position) from dropdowns instead of typing an e-mail and a role.

**Problem 1, the name.** `ProjectMembershipSerializer.name` (`apps/production/api/serializers/membership.py`, `_user_display_name`) is the profile's `display_name`, else the e-mail. Most accounts have no profile name: the ATOM import (`scripts/atom/users.py`) and the LDAP link put the name on the linked directory person, and say so ("A linked person's name comes from the account's profile, which these accounts lack"). So the Members tab shows the e-mail twice (captured: `docs/sync/samples/production/_structure_flow.json` `members_get`, `name` = `email` on both rows), and every notice built from it ("… is on the project") names an address.

**Problem 2, the person dropdown.** Who may add members (a global admin role or the project's creator, D-14) is mostly not staff, and `GET /identity/users/` shows a non-staff caller only themselves (ADR-0034), so it cannot feed a dropdown. `GET /people/` is open to every signed-in user and has the person's `user`, but it cannot be narrowed to people who have a login, and only those can be added.

**Minimal diff.**
1. `name` falls back in this order: the profile's `display_name`; the profile's first and last name; the linked live person's `name`; the e-mail. The members list looks the people up in one query (`Person.objects.filter(user_id__in=…, is_deleted=False)`), not one per row, and selects `user__profile`. Production reads masterdata through the model only (it already does for vendors). Nothing is stored.
2. `GET /people/?has_user=true|false`: people with (or without) a linked login.

**Why no frontend workaround.** The members response is the contract for the name; mapping user ids to people in the browser would make a second request per tab, and every other reader of `name` (the add notice, notes, the API) would still get the e-mail. A dropdown that hides people without a login on the client cannot page correctly.

**Compatibility.** `name` changes from the e-mail to a person's name for members with no profile name; nothing keys on it (the frontend matches members by `user_id` and `email`). The filter is new and optional. **Risk.** Low. **Alternative.** Leave the name as is; list every person in the dropdown and refuse one without a login when it is picked (what the frontend does until this lands).

**Approved** by the owner ("Approved", 2026-11-26) and applied as proposed, with these details settled while building it: the people lookup is `PersonSelector.names_by_user` (masterdata, one query; a person with a blank name does not count); the members list passes the names to the serializer, and the add and the edit answers look their one person up. Note mentions (`ProjectNoteSerializer.mentions`) use the same name and now look the people of a whole page of notes up once (the RP-6 bounded-query test caught a lookup per mention). The dashboard's own `_user_display_name` (`selectors/dashboard.py`) is unchanged. `has_user` is a `BooleanFilter` in `masterdata/api/filtersets/people.py`. The members panel's person dropdown sends `has_user=true`. Captured: `docs/sync/samples/production/_member_name_cr57_flow.json` (`docs/sync/tools/test_capture_member_name_cr57.py`). Verification: `docs/sync/backend-cr-57-verification.md`.

### CR-58: link an account to the directory and sync the directory from the Directory (LDAP) screen (**feature**, **APPLIED** on `feature/ldap-admin-page`)

Asked by the owner (2026-11-26): "Can you make available on frontend page for admin only", then "Make all settings available on frontend for admin". The owner chose both the navigation and the two actions.

**Done in the frontend already (no backend change).** The sidebar has a SETTINGS section that links every system settings screen. System settings, Feature flags, Themes, Localizations, Setting categories, Setting definitions and Tags need `settings.view`. Directory (LDAP) needs `identity.directory.manage`. Each link uses the same code as its route. The user menu's Pipeline Settings entry also reaches someone who holds only the directory code.

**Problem.** Everything on the directory screen is reachable through the API except two operations, which exist only as management commands:
- `manage.py ldap_link <email> <username> [--dry-run]` links an existing local account to its directory entry (ADR-0039 decision 6);
- `manage.py ldap_sync [--dry-run]` deactivates accounts whose entry is gone and refreshes the others (decision 10).

An administrator without shell access cannot link an account that already existed before directory sign-in. They also cannot run a sync after removing someone from the directory; they have to wait for the schedule.

**Minimal diff.**
1. **Move the logic into a service.** `apps/identity/services/directory/accounts.py` gets `DirectoryAccountService.link(actor, email, username, dry_run)` and `.sync(actor, dry_run)`, containing the bodies of the two commands, unchanged. The commands become thin callers with the same output, so a scheduled `ldap_sync` keeps working.
2. **`POST /api/v1/identity/directory/link/`** with `{"email", "username", "dry_run": false}`:
   - 200 `{"email", "username", "dn", "linked": true|false}`, where `linked: false` is a dry run;
   - 400 with the command's own messages: no account has this e-mail; already linked; no entry has this username; more than one entry; the entry is linked to another account;
   - 503 when the directory cannot be reached or `DIRECTORY_ENCRYPTION_KEY` is missing.
   
   A real link does what the command does: it removes the local password, ends the account's sessions, and records the security event. The event's metadata adds the actor.
3. **`POST /api/v1/identity/directory/sync/`** with `{"dry_run": true|false}`:
   - 200 `{"dry_run", "refreshed": n, "deactivated": [usernames], "skipped": [usernames]}`, where `skipped` means more than one entry matched;
   - 409 when directory sign-in is off;
   - 503 when the directory cannot be reached, in which case nothing changed (the command's existing guarantee).
4. **Access and limits.** Both routes need `identity.directory.manage` (platform-admin only, as for the rest of the screen). Both use the `sensitive` throttle (20/min), like `test-connection` and `test-user`, because they open outbound connections.
5. **Frontend.** The Directory (LDAP) screen gets two cards:
   - **Link an account:** e-mail and directory username, with **Check** (dry run, which shows the matched entry) and then **Link**. Link asks for confirmation: "the local password is removed and their sessions end".
   - **Sync now:** **Preview** (dry run, which lists who would be deactivated) and **Sync**, which also asks for confirmation.
   
   Captured responses come from a new tool in `docs/sync/tools/`.

**Why no frontend workaround.** These are server-side writes. There is no route to call, and the browser must not reach the directory itself.

**Compatibility.** New routes only. The commands keep their arguments and output. **Risk.** Low to medium:
- a link removes a password and ends sessions, which the dry run and the confirmation guard;
- a sync runs inside the request, with one directory search per linked account (each limited by the screen's timeout). That is fine for a studio's few hundred accounts. A directory with thousands of accounts would need a background task instead (not proposed).

**Alternative.** Keep both as shell-only commands, as now.

**Approved** by the owner ("approved", 2026-11-26) and applied as proposed, with these details settled while building it:
- **Errors.** A refusal is a 400 on the field it concerns (`email` or `username`), with the command's own sentence. An outage, or a missing `DIRECTORY_ENCRYPTION_KEY`, is a 503 `directory_unavailable` whose detail names the LDAP error class. Sign-in being off is a 409 `directory_sign_in_off`.
- **Behaviour kept from the commands.** Link works while sign-in is off, as the command does. Sync lists accounts by username; the commands print the same lines as before, with skipped accounts listed before deactivated ones.
- **The actor is recorded.** It is in the link's security event and passed on to `UserService.deactivate`.
- **The screen.** Link is enabled only after a Check of the same e-mail and username. Sync now is enabled only after a Preview, and both buttons are off while sign-in is off.

Captured: `docs/sync/samples/identity/_directory_link_sync_cr58_flow.json` (`docs/sync/tools/test_capture_directory_link_sync_cr58.py`). Verification: `docs/sync/backend-cr-58-verification.md`.

### CR-59: a deleted role or group stays on the list, can be deleted again, and keeps its code (**bug**, **APPLIED** on `fix/role-delete`)

Reported by the owner (2026-11-26): "unable to delete temporary role".

**Problem.** `DELETE /api/v1/roles/{id}/` (and `/groups/{id}/`) is a soft delete: `BusinessService.delete` sets `is_deleted` and `deleted_at` and answers 204. But `RoleSelector` and `GroupSelector` (`apps/identity/selectors/rbac.py`) read through `Role.objects` and `Group.objects`. Those are a plain `BaseManager` that does not hide deleted rows. As a result, after a delete:
- the role stays in `GET /roles/`, and its page still opens (200);
- it can be edited (`PATCH` 200) and deleted again (204);
- its code stays taken: creating a role with that code again is 400 "role with this code already exists.";
- the frontend says "Role deleted.", returns to the list, and the role is still there. That is what "unable to delete" looks like from the screen.

Reproduced on the test database for a role with no links, and for roles with a permission, a user or a group attached. Every case gives the same result, as superuser and as platform-admin. Groups behave the same way.

Not a security hole: the permission resolver and the user's role label already skip deleted roles (`role__is_deleted=False`), so a deleted role grants nothing.

**Minimal diff.**
1. `RoleSelector.get_queryset` and `GroupSelector.get_queryset` add `.filter(is_deleted=False)`. A deleted role or group leaves the list, and its detail, edit, delete and nested actions (`permissions`, `users`, `groups`) answer 404.
2. **Free the code when deleting.** `RoleService.delete` and `GroupService.delete`, inside the same transaction, rename the code to `<code>--deleted-<first 8 characters of the id>` (cut to fit the field's length). The security event keeps the original code. A data migration (`identity.0005`) does the same for roles and groups that are already deleted, so the "temporary" code can be used again straight away.
3. `AttachRoleSerializer.role_id` and `AttachGroupSerializer.group_id` choose from live rows only. Today a deleted role or group can be passed by id; the services refuse some of these, and this makes all of them a 400.
4. Unchanged: the links of a deleted role (`UserRole`, `GroupRole`, `RolePermission`) are left as they are. Every reader already ignores them through `role__is_deleted=False`.

**Why no frontend workaround.** The list and detail are the server's. Hiding deleted rows in the browser would leave the code taken and the routes open.

**Compatibility.** Deleted roles and groups disappear from the API, which was the point of deleting them. Deleted codes change, and nothing looks a deleted row up by its code. One data migration; `apps/core/tests/test_bootstrap.py`'s per-app migration limit goes up by one. **Risk.** Low.

**Alternative.** Make the code unique among live rows only (a partial constraint, like the existing `uq_identity_role_name_live` on the name) instead of renaming. Not proposed: several lookups (`bootstrap`, the seed commands) take `Role.objects.filter(code=…).first()` without `is_deleted`, and these would become ambiguous.

**Approved** by the owner ("approvde", 2026-11-26) and applied as proposed, with these details settled while building it:
- **Security events.** A delete now records a `role_changed` event (`delete_role` or `delete_group`) with the actor and the original code. Before this, a delete left no security event.
- **The group's role list.** `groups/{id}/roles/` leaves out links to deleted roles, so a deleted role does not linger on the group's page, where it could not be detached.
- **Contract.** DOM-RBAC-03 (`docs/identity/CONTRACTS.md`) now says how a deleted row's code is renamed. The trust model is unchanged, so no ADR.

No frontend change: the role page's Delete already returns to the list, which now leaves the role out. Verification: `docs/sync/backend-cr-59-verification.md`.

### CR-60: a project has one checked client and its own vendors, and only those can be chosen on its records (**feature**, **APPLIED** on `feature/project-partners`)

Requested by the owner (2026-11-27): "Add provision to add client and vendor for project so that on project basis they can select provided clients or vendor … whenever required we can select only project client or vendor". Decisions taken with the owner before writing this:
- a project has **one client** and **several vendors** ("Can you make single client but multiple vendors"). A first draft proposed several clients;
- a project with no client (or no vendors) yet offers **nothing** until one is added;
- the rule applies to the **task vendor** and the **member's client or vendor**. The **delivery client** is item 4 below: the request names deliveries ("like in delivery we need client"), but the choice of places did not tick it. Strike item 4 if it should stay open.

**Problem.** Today:
- `Project.client_id` is one unchecked text value (`CharField(50)`); any string is stored. `client_name` is never filled by the server, so the project list's Client column, the project switcher and the dashboard header show nothing. The seed commands store a client **code** there, others a UUID.
- `Project.vendor_ids` is a checked list of live vendors (CR-42), but nothing else uses it.
- A delivery's `client_id` may be any active client in the studio, whatever the project (`DeliveryPackageService.create`).
- A task's `vendor_id`, `vendor_name` and `vendor_code` are free text, written as sent.
- A member's `vendor_id` and `client_id` (`POST …/members/`) are free text too. These are what make a member **external** (`selectors/external_scope.py`: a vendor member sees only their vendor's tasks, matched by `vendor_id` or `vendor_code`). A mistyped value silently shows an external member nothing, or the wrong vendor's tasks.

**Minimal diff.**
1. **The project's client is checked.**
   - A write of `client_id` must name a live client (its UUID), or be blank for none: otherwise 400 on `client_id` "Unknown client.". It is stored as the UUID.
   - `client_name` becomes read-only and is the server's: the client's name, written with the id. The project list, the switcher and the dashboard header show the client again.
   - No schema change: the same column. Same visibility as today (hidden from external members by `EXTERNAL_HIDDEN_FIELDS`).
   - `vendor_ids` and `vendor_names` stay as CR-42 made them.
2. **Data migration** (`production.00NN_project_partners`, reverse is a no-op). For every project:
   - `client_id` is resolved to a live client, by UUID or by code ignoring case, and stored as its UUID, with `client_name` filled in;
   - a project with no client gets one only when its deliveries and members all name the **same** single client. With two or more different clients it is left blank and counted in the output, for a person to choose;
   - `vendor_ids` gains the vendors its tasks and members name (by UUID, or by code ignoring case), after the ones already there;
   - values that name no live client or vendor are left alone and counted in the output.
   So existing data already follows the rule as far as it can, and nothing in use drops out of a picker.
3. **Task vendor.** On create, and on an update that changes it, a task's `vendor_id` must be one of its project's `vendor_ids`: otherwise 400 on `vendor_id` "This vendor is not on the project.". The server then fills `vendor_name` and `vendor_code` from the vendor (what a client sends for these two is ignored). A blank `vendor_id` clears all three. A task that keeps a vendor no longer on the project can still be edited.
4. **Delivery client** (strike if not wanted). On create, when the delivery has a project, `client_id` must be the project's client: otherwise 400 on `client_id` "This client is not the project's client.". A delivery without a project (a platform admin sending a code) keeps today's rule (any active client). Existing deliveries are not touched.
5. **Member client or vendor.** On add (`POST …/members/`):
   - a `client_id` must be the project's client: otherwise 400 on `client_id` "This client is not the project's client.";
   - a `vendor_id` must be one of the project's `vendor_ids`: otherwise 400 on `vendor_id` "This vendor is not on the project.".
   The update route (`PATCH …/members/{id}/`, CR-37) gains both fields with the same check. A blank clears it, which makes the member internal again. That is the only way to clear it today short of removing the member.
6. **Changing or clearing the project's client, or taking a vendor off it,** is refused while something on the project still uses the old one. The 400 is on `client_id` or `vendor_ids`, and names who uses it, for example "Acme is still the client of 2 deliveries and 1 member.". Records that already use it are never rewritten.

**Frontend** (after approval, same branch):
- **Project form:** the Client picker stays a single choice; Vendors stays a multi-picker. The project page shows both.
- **Delivery create:** the Client field is the chosen project's client, filled in. With none, it says "Set the project's client first", with a link to the project's edit form.
- **Task form:** a Vendor picker offering only the project's vendors (the vendor and the outsourced work are stored today but cannot be chosen anywhere).
- **Members tab:** the add and edit forms get a "Works for" choice: the studio (internal), the project's client, or one of its vendors. It says what an external member sees.
- These read the project's own `client_id`/`client_name` and `vendor_ids`/`vendor_names`, so no new list route is needed.

**Why no frontend workaround.** The pickers alone would narrow the screens but not the API: any script or old screen could still store a client or vendor that is not on the project. For members this decides what an external user can see, so the check belongs on the server.

**Compatibility.**
- A project's `client_id` must now be a live client's UUID (a code or free text is a 400), and `client_name` is the server's.
- Writes that name a client or vendor not on the project become a 400: a delivery's client, a task's vendor, a member's client or vendor.
- A task's `vendor_name` and `vendor_code` are now the server's.
- One data migration, no schema change; `apps/core/tests/test_bootstrap.py`'s per-app limit goes up for `production`.
- Contracts: the project, task, membership and delivery entries in `docs/production/` and `docs/deliveries/` are updated.
- The external-access rules themselves (`external_scope.py`) do not change: only which values can be stored. So no ADR.

**Risk.** Medium. It touches four write paths and a data migration on every project. Each is a 400 on a named field and is tested both ways. The migration only fills blanks and adds vendor ids; it never removes one.

**Approved** by the owner ("approved", 2026-11-27), all six items including the delivery client (item 4), and applied as proposed. Details settled while building it:
- **Where the checks sit.**
  - The project's client: `ProjectClientMixin` on the create and update serializers.
  - The in-use refusal: `ProjectViewSet.check_update`.
  - The task vendor: `TaskViewSet.validate_references`, which single and bulk creates and updates all run.
  - The delivery client: `DeliveryPackageService.create`.
  - The member's client and vendor: the add and edit serializers.
  - The shared rules live in `apps/production/validators/partners.py`, and `ClientSelector` now has `names_by_id`, like vendors.
- **Migration** `production.0019_cr60_project_partners`, data only. It prints a count when values stay unresolved or a project's records name several clients.
- **Members tab:** a field refusal is shown as the server's own sentence ("This vendor is not on the project."), because the table has no input to put it on. Other refusals are reported as before.
- **Contracts:** production C-74 to C-78 and deliveries API-DLV-25.

Verification: `docs/sync/backend-cr-60-verification.md`.


### CR-61: a successful directory sign-in links the local account that has the entry's e-mail (**feature**, **APPLIED** on `feature/ldap-link-at-sign-in`)

Requested by the owner (2026-12-01): "if successful login user should create and link". After the directory was turned on in the development database, people whose account had been imported (ATOM) were refused at their first directory sign-in.

**Problem.** A directory sign-in whose password the directory accepts:
- **creates and links** an account when no account has the entry's e-mail (`DirectorySignIn.provision`), as ADR-0039 decision 6 says;
- **is refused** with `ldap_email_conflict` when an account already has that e-mail, whatever that account is (`provision`: "Never take over a local account by e-mail"). Only an administrator can link the two (`ldap_link`, or the Directory (LDAP) screen's Link card, CR-58), one account at a time.

Evidence (development database, 2026-12-01): `sandeep.yadav` and `omkar.more` signed in with correct directory passwords and were refused `ldap_email_conflict`; their accounts came from the ATOM import, had never signed in and had no password in use. 479 such accounts had to be linked by a one-off script so that people could sign in at all.

**The risk ADR-0039 guards against** still holds: anyone who controls a directory entry's `mail` attribute could sign in as the local account with that e-mail. So the link is automatic only where taking the account over gives little, and only when the studio turns it on.

**Minimal diff.**
1. **A switch** on `DirectoryConfiguration`: `link_existing_by_email` (boolean, **off by default**), editable on the Directory (LDAP) screen as "Link existing accounts by e-mail at sign-in". Migration `identity.00NN` (one column, reversible). Off, sign-in behaves exactly as today.
2. **On, in `DirectorySignIn.provision`:** when an account has the entry's e-mail (exact, ignoring case), it is **linked instead of refused**, but only if all of these hold. Otherwise the refusal stays `ldap_email_conflict`, as today.
   - the account is **active and not deleted**;
   - it is **not a superuser** and holds **no administrative permission** (the same test as the last-administrator guard: `identity.role.`, `identity.permission.`, `identity.group.`, `identity.user.`, `RbacGuardMixin._admin_holder_ids`). Administrators are still linked only by hand;
   - it is **not linked** to any directory entry yet.
3. **What linking does**, as `DirectoryAccountService.link` does today:
   - the `ExternalIdentity` is created (subject, username, DN);
   - the local password is made unusable, and other sessions end;
   - the profile and e-mail are refreshed from the entry (`refresh`);
   - the account **keeps its roles**; it gets the default role only when it has no platform role.
   The attempt is a successful login. A security event "Directory account linked at sign-in" and a `directory_link` audit row record it, with `metadata.how = "sign_in"`, so these links can be told apart from an administrator's.
4. **Contracts and docs:**
   - ADR-0039 decision 6 gains an amendment: the conflict is linked when the switch is on and the account is not administrative.
   - The `DirectoryConfiguration` API shape gains `link_existing_by_email`; a tool that compares it key by key needs the new key.
   - The login route, its errors and the Link card are unchanged.

**Tests (backend):**
- the switch off: `ldap_email_conflict` as today;
- the switch on, for an ordinary account: linked, password unusable, roles kept, the default role only when the account had none, security event and audit row written;
- the switch on, still refused (`ldap_email_conflict`) for: a superuser, a holder of an administrative permission, an inactive account, a deleted account, an account already linked to another entry;
- two first sign-ins at once link once (the existing `IntegrityError` path);
- the setting is saved, shown and audited like the other fields.

**Frontend** (after approval, same branch):
- the Directory (LDAP) screen gains the switch, with a hint that says what it does and that administrators are never linked this way;
- the role smoke spec reads the new key.

**Why no frontend workaround.** Sign-in happens on the server; nothing on the screen can link an account at the moment the directory accepts a password. The alternative is to keep linking by hand (the Link card, or a bulk script) whenever accounts are imported.

**Compatibility.** Off by default, so nothing changes until a studio turns it on. Turned on, an imported account with the same e-mail as a directory entry starts signing in through the directory at that person's first sign-in, and its local password stops working.

**Approved** by the owner on 2026-12-01 ("Approve as written"), with the switch, off by default.

**Applied** on `feature/ldap-link-at-sign-in`, with one change from the text above, made during implementation:
- **What counts as administrative.** Item 2 said "the same test as the last-administrator guard". Applied literally, that test refuses almost everyone: `identity.user.view` falls under its `identity.user.` prefix, and `artist`, `lead-artist`, `org-member`, `production-admin` and `vfx-supervisor` all hold it (to pick people). So an account counts as administrative when it holds a code under those prefixes **other than a `.view`**. Of the seeded roles, only `org-admin` and `platform-admin` are then administrative.
- The last-administrator guard itself (`RbacGuardMixin._admin_holder_ids`) is unchanged. It also counts holders of `identity.user.view`, so it treats every artist as an administrator. That is a separate question, not part of this CR. (Fixed by CR-62, which also moves this CR's test into a shared `is_administrative_code`.)
- The record is a security event (`area: directory_link`, `how: sign_in`), like an administrator's link, rather than a separate audit row.

Frontend: the Directory (LDAP) screen's "New accounts" card has the switch, "Link existing accounts by e-mail at sign-in", with a hint. No role smoke or live test reads the directory settings keys, so none needed a change.

Verification: `docs/sync/backend-cr-61-verification.md`.

### CR-62: the last-administrator guard counts real administrators, and also covers deactivating one (**bug**, **APPLIED** on `fix/last-admin-guard`)

Found while applying CR-61 (2026-12-01). DOM-RBAC-05: "The last user holding an administrative permission cannot be demoted/deleted".

**Problem.** The guard (`RbacGuardMixin._admin_holder_ids` / `_ensure_admins_remain`, `services/rbac.py`) does not protect the last administrator, for two reasons.
1. **It counts almost everyone as an administrator.** An administrator is anyone holding a code under `identity.role.`, `identity.permission.`, `identity.group.` or `identity.user.`. That includes the read-only `identity.user.view`, which `artist`, `lead-artist`, `org-member`, `production-admin` and `vfx-supervisor` hold so they can pick people. As long as one such account is active, the "after" set is never empty. So removing the `platform-admin` role from the last platform administrator, deleting that account, or revoking the last `identity.*` write permission from the role is allowed.
2. **Deactivating is not guarded at all.** `UserService.deactivate` and `UserService.archive` (`POST …/users/{id}/deactivate/` and `…/archive/`), and a plain update that sets `is_active: false`, never call the guard. Only delete and the role, group and permission changes do. A deactivated account resolves to no permissions, so this removes an administrator as surely as a delete.

Evidence (development database, read-only, 2026-12-01):
- 490 active accounts;
- **489** count as administrators today;
- under the rule below, **3** do: `admin@studiohub.local` (platform-admin, superuser), `org.admin@studiohub.local` (org-admin) and one other org-admin.

The guard's own tests pass only because their administrators hold `identity.role.update` and no artist exists in them.

**Minimal diff** (backend only; no migration, no new permission code):
1. **One definition of "administrative"**, shared with CR-61's sign-in rule: a code under the four prefixes **other than a read (`.view`)**. A helper `is_administrative_code(code)` in `services/rbac.py`. `_admin_holder_ids` filters on it (`permission__code__startswith=… AND NOT endswith(".view")`). `DirectorySignIn._may_link_at_sign_in` calls the same helper, so the two cannot drift.
2. **An active, live superuser counts as an administrator** whatever their roles, since a superuser passes every check. So:
   - the last `org-admin` role can be removed while a superuser exists;
   - the last superuser who holds no admin role cannot be removed while no one else administers.
   
   Strike this item if superusers should not count.
3. **Deactivating is guarded.** `UserService.deactivate`, `UserService.archive`, and `UserService.update` when it turns `is_active` off, take the same before and after reading as delete, under the same advisory lock. The refusal is the existing `400` "Operation would remove the last user with administrative permissions.".
4. **Contracts:**
   - DOM-RBAC-05 becomes "The last active user who can administer (a superuser, or a holder of an `identity.role.`/`.permission.`/`.group.`/`.user.` code other than `.view`) cannot be demoted, deleted, deactivated or archived";
   - CR-61's SEC-LOGIN-07 wording points at the shared definition.

**Tests (backend):**
- with an active artist present (holding `identity.user.view`):
  - removing the last `platform-admin` role is refused;
  - deleting that account is refused;
  - revoking the last `identity.*` write code from the role is refused;
  - removing the account from the group that gives it the role is refused;
- the last administrator cannot be deactivated, archived, or set `is_active: false` by an update; a second administrator can be;
- a superuser with no role counts: the last org-admin role can be removed while one exists, and that superuser is the last administrator when no one else is;
- a `.view`-only role never counts;
- the existing guard tests still pass, unchanged;
- the CR-61 tests still pass through the shared helper.

**Frontend.** None needed. The refusal is a 400 the user and role screens already show (`notify.fromError`). The development database has 3 real administrators, so nothing there is refused today.

**Why no frontend workaround.** It is a server-side safety check on administrative changes; hiding buttons would not stop the API.

**Compatibility.**
- Requests that were wrongly allowed become a 400: demoting, deleting, deactivating or archiving the last real administrator.
- Nothing else changes.
- A script that deactivates accounts in bulk gets the 400 only for the last administrator.

**Approved** by the owner on 2026-12-01 ("Approve as written"), superusers counting.

**Applied** on `fix/last-admin-guard`, as written, with these details settled during implementation:
- **The helper** is `is_administrative_code` with `READ_PERMISSION_SUFFIX = ".view"` (`services/rbac.py`). `_admin_holder_ids` excludes `.view` codes in the query and adds active, live superusers; `DirectorySignIn._may_link_at_sign_in` calls the helper.
- **Account closing.** The guard sits in `UserService._close_account`, which `deactivate` and `archive` share; `suspend` goes through `deactivate`. `UserService.update` is guarded when it turns `is_active` **or `is_superuser`** off. The API cannot write `is_superuser`, but since superusers now count, the service keeps the shell and admin-site paths consistent.
- **The directory sync** (`POST …/directory/sync/`, `manage.py ldap_sync`) deactivates each leaver in its own transaction. A refusal there would have stopped the rest of the sync, so the last administrator is listed under `skipped` and stays active, and the other leavers still go. A dry run does not try the guard, so it still lists that account under `deactivated`.
- **Existing tests.** `TestLastAdministratorGuardIsolated` (3 tests) and `TestLastAdministratorRace` used an active superuser **actor** only to get past the actor checks (PLAN WP 4.2 says so). That actor now counts as an administrator, so it is created inactive: the actor checks still let it through, and it is not counted. What those tests check is unchanged.
- **No ADR.** The trust model is unchanged (superusers already pass every check); the change makes DOM-RBAC-05 hold as stated. The contract wording is updated in `docs/identity/CONTRACTS.md`.

Verification: `docs/sync/backend-cr-62-verification.md`.

### CR-63: the directory connection test says which step failed (**improvement**, **APPLIED** on `fix/directory-test-messages`)

Found on 2026-12-01, while setting up the development directory.

**Problem.** `POST /api/v1/identity/directory/test-connection/` answers every failure with one message: "The directory could not be reached, or the service account was refused.". The development directory was refused because its self-signed certificate was not trusted. The screen gave no hint of that, so it took a diagnostic script to find. The cause is known inside the client, `DirectoryClient._bind`, which keeps `type(exc).__name__` in the exception; `DirectoryConfigurationService.test_connection` then throws it away. `test-user` has the same problem ("The directory could not be reached.").

**Evidence.** ldap3 2.9.1 reports each cause with its own text. I provoked each locally, against a refused port, an unroutable address, an unknown host, and a local TLS server with a self-signed certificate:

| Cause | ldap3 raises | Text contains |
|---|---|---|
| Nothing listening | `LDAPSocketOpenError` | `Connection refused` |
| No answer | `LDAPSocketOpenError` | `timed out` |
| Unknown host | `LDAPSocketOpenError` | `invalid server address` |
| Certificate not trusted (self-signed, private CA) | `LDAPSocketOpenError` | `CERTIFICATE_VERIFY_FAILED` |
| Certificate trusted but naming another host | `LDAPSocketOpenError` | `doesn't match any name` |
| StartTLS refused | `start_tls()` false, or `LDAPStartTLSError` | (as above, for a certificate fault) |
| Service account refused | `bind()` false | result `49` (invalidCredentials), already logged |
| Search base unreadable | `search()` false | result `32` (noSuchObject) or `50` (insufficientAccessRights) |

**Minimal diff** (backend only; no migration, no new setting):
1. `DirectoryUnavailable` gains a `reason` from a fixed set: `unreachable`, `certificate_untrusted`, `certificate_name`, `tls_failed`, `starttls_refused`, `bind_refused`, `search_base`, `unknown`.
   - `_bind`, `_service_connection` and `test_connection` in `client.py` set it.
   - A helper reads the ldap3 text with the markers in the table. A text it does not recognise stays `unknown`.
2. `test_connection` and `test_user` answer `detail` with one fixed sentence per reason, each naming the screen setting that fixes it:
   - `unreachable`: "The server could not be reached (refused, timed out, or an unknown host). Check the address and port, and that this server can reach it."
   - `certificate_untrusted`: "The server's certificate is not trusted. If it is self-signed or from a private CA, paste the CA certificate."
   - `certificate_name`: "The server's certificate does not name this address. Use the name it carries in the server URI, or set Certificate name."
   - `tls_failed`: "The secure connection could not be set up. For an older server, try Allow legacy ciphers."
   - `starttls_refused`: "The server refused StartTLS. Use ldaps://, or turn StartTLS on at the server."
   - `bind_refused`: "Connected, but the service account was refused. Check its DN and password."
   - `search_base`: "Connected, but the search base cannot be read. Check that it exists and that the service account may read it."
   - `unknown`: today's message.
   
   The response also gains `reason` (the code), so the screen and scripts can tell the causes apart without matching sentences.
3. Never shown: the server's own text, the certificate's contents, or the password. Only the fixed sentence and code go out, and the logged warning names the reason code only.

**Scope.**
- Only the two test routes change. Both need `identity.directory.manage` (platform-admin).
- Sign-in still fails with the same generic body (SEC-LOGIN-07) and records `ldap_unavailable` as before. Users learn nothing new.
- The link and sync routes keep their `503 directory_unavailable`.

**Tests (backend):**
- the reader, on the exact ldap3 texts above;
- through `POST …/test-connection/`:
  - a refused port and an unknown host give `unreachable`;
  - a real local TLS server with a self-signed certificate gives `certificate_untrusted` without the CA, and `certificate_name` with the CA under another name;
  - a wrong service password gives `bind_refused`, and a missing search base gives `search_base` (ldap3's in-memory directory);
  - a pass is unchanged;
- `test-user` shows the same sentences;
- no response contains the password or the certificate text.

**Frontend.**
- Nothing needed: the screen already shows `detail` as it comes (`DirectorySettingsPage`).
- `reason` is added to the committed schema and `openapi.ts`, unused for now.
- `_directory_flow.json`'s `test_connection_down` is captured again; its fake outage has no ldap3 text, so it stays `unknown` and keeps today's sentence.

**Why no frontend workaround.** The cause is known only on the server.

**Compatibility.**
- The `detail` text changes for the recognised causes. One key, `reason`, is added. Nothing else changes.
- A script matching today's sentence still sees it for `unknown`.

**Approved** by the owner on 2026-12-02 ("Approve as written").

**Applied** on `fix/directory-test-messages`, as written, with these details settled during implementation:
- **Names.** The codes are `DirectoryFault` in `services/directory/client.py`. The readers are `fault_from_text` and `fault_from_exception`, and they also read ldap3's per-address history. `DirectoryUnavailable` carries `.fault`. The sentences are `TEST_FAULT_DETAILS` in `services/directory/configuration.py`.
- **No bare "TLS" marker.** A refused StartTLS reads "startTLS failed - …", so the TLS markers are ldap3's two wrapping-error prefixes and OpenSSL's `[SSL`. A refused StartTLS is `starttls_refused`; a certificate fault during StartTLS is read from ldap3's `last_error`.
- **Name before trust.** The certificate-name check runs before the trust check: Python's own hostname check writes both `CERTIFICATE_VERIFY_FAILED` and "Hostname mismatch".
- **`reason` in the frontend.** The two test routes' responses are untyped in the schema (`OpenApiTypes.OBJECT`), so `reason` was added to the hand-written `DirectoryConnectionResult` and `DirectoryUserResult` in `frontend/src/api/identity/directory.ts` (type `DirectoryFault`), not to `openapi.ts`.
- **`test-user` fallback.** For `unknown`, it keeps its own old sentence, "The directory could not be reached.".
- **A missing search base at `test-user`** still reads as "No entry matches this username.". `find()` is also what sign-in uses, and changing it would change sign-in, which this CR leaves alone. The connection test names the search base.
- **Shared TLS fixtures.** The real local TLS server and certificate helper from the CR-41 tests moved to `apps/identity/tests/security/conftest.py`, so both test files share them. The CR-41 tests are otherwise unchanged.

Verification: `docs/sync/backend-cr-63-verification.md`.

### CR-64: the production web server runs out of database connections (**bug**, **APPLIED** on `fix/asgi-db-connections`)

Found on 2026-12-03, while checking the frontend served by the production compose stack (branch `feature/docker-frontend`).

**Problem.** `config/settings/components/database.py` sets `CONN_MAX_AGE: 600` for every PostgreSQL deployment. The production image serves Django with uvicorn (ASGI, `start-prod.sh`). Under ASGI Django opens a connection per worker thread and does not reuse or close it at the end of the request, so every request can leave one more connection open for ten minutes. Once PostgreSQL's limit is reached, every request that needs the database fails with a 500, the token refresh included, so every user is signed out.

Django 6.1 says so in its own documentation (`docs/ref/databases.txt`, "Persistent connections"): "When using ASGI, persistent connections should be disabled. Instead, use your database backend's built-in connection pooling if available".

**Evidence** (the production compose stack: `compose.yml` + `compose.prod.yml`, `WEB_CONCURRENCY=2`, PostgreSQL 19 with `max_connections` 100 and 3 reserved; one signed-in user):
- After a restart of the `django` service: 1 client connection.
- After 36 full page loads (each a token refresh plus the page's API calls): **50 idle connections**, still 50 a minute later.
- Two such passes in a row: `POST /api/v1/auth/refresh/` answered **500**, and the log shows `OperationalError: connection failed: … FATAL: sorry, too many clients already` on the refresh and on every request after it. `psql` inside the `postgres` container was refused the same way.
- The development server (`runserver`, WSGI) and the Celery workers are not affected: they reuse their thread's connection.

**Minimal diff** (backend; no migration, no new dependency):
1. `config/env.py`: a new setting `DB_CONN_MAX_AGE` (integer seconds, default `600`, so nothing changes where it is not set).
2. `config/settings/components/database.py`: `CONN_MAX_AGE` reads it instead of the fixed `600`.
3. `infrastructure/docker/django/start-prod.sh`: before starting uvicorn, `export DB_CONN_MAX_AGE="${DB_CONN_MAX_AGE:-0}"`. Every deployment that serves Django through ASGI with this image then closes its connection at the end of each request (Django's default), whatever compose file starts it; workers, beat and the development server keep persistent connections.
4. `.env.example` files and `docs/07-deployment/production.md` name the setting and why the ASGI launcher sets it to 0.

Tests: the setting's default and its effect on `DATABASES`; `start-prod.sh` exports 0 unless the environment sets it. Then the compose check again: connections stay at the number in flight after the same 36 page loads, and no 500.

**Cost.** A new connection per request, over TLS to the `postgres` service (`compose.prod.yml` requires it): a few milliseconds per request on the same host. If that ever matters, the next step is psycopg's pool (`OPTIONS: {"pool": {...}}`, which Django 6.1 supports with `CONN_MAX_AGE` 0). It needs the `psycopg[pool]` extra (a new dependency, not in `uv.lock` today) and must stay out of the Celery prefork workers (a pool opened before the fork is not usable in the children), so it is not proposed here.

**Frontend workaround.** None: the failing requests are the API's own, and a refused refresh signs the user out.

**Related, not part of this CR (observed in the same check).** Refresh tokens are rotated and the old one is blacklisted (`ROTATE_REFRESH_TOKENS`, `BLACKLIST_AFTER_ROTATION`). A full page load that is cut off while its refresh is in flight (a second reload at once, a navigation, or two tabs opening together with the same stored token) leaves the browser holding a token the server has already replaced; the next refresh is refused with `revoked_token` and the user is signed out. Seen only with scripted, immediate navigations; worth its own CR (for example a short grace period for the token just rotated) if users report being signed out.

**Applied** as proposed (approved 2026-12-03). Verification: `docs/sync/backend-cr-64-verification.md`.

### CR-65: a new setup gets the starter catalog, as it gets departments (**improvement**, **APPLIED** on `feature/bootstrap-catalog`)

Requested by the owner on 2026-12-04, after a fresh production compose stack came up with every catalog tab empty while departments, teams, offices and positions were there.

**Problem.** `bootstrap` runs `init_platform` (permissions, roles, some statuses, departments, teams, offices, positions) but not `seed_catalog`, so a new setup has no software, task, asset, shot, review or file types until someone runs a second command that `docs/setup/BOOTSTRAP.md` mentions only for development and demo databases.

**Change** (backend; no migration, no new setting, no API change):
- `bootstrap` calls `seed_catalog` after `init_platform`, on a **new setup only**: when none of software, task, asset, shot, review and file types has a row, live or deleted (statuses are left out of the test because `init_platform` seeds some).
- A database whose catalog is in use is left alone, with a line saying so. A re-run of `bootstrap` (for example `--reset-password` on a production database) therefore never mixes the starter set into a studio's own catalog; `seed_catalog` still adds it on request.
- `--no-catalog` keeps a new setup's catalog empty.
- `seed_catalog` itself is unchanged (idempotent, never overwrites, never brings a deleted row back).

**Tests** (`apps/core/tests/test_bootstrap.py`, `TestBootstrapCatalog`, 5): a new setup gets every tab's starter set; a second run adds nothing and does not bring back a row deleted in between; a catalog with one studio entry is not added to; a deleted entry still counts as a catalog in use; `--no-catalog` leaves it empty. Mutation-checked: the call removed, the in-use test always false, live rows only, the flag ignored: each fails at least one test.

**Checked live:** the new `bootstrap` (mounted into a one-off container of the production compose stack, against its bootstrapped database with an empty catalog) seeded 9 software, 8 versions, 25 statuses, 14 task, 8 asset, 6 shot, 5 review and 17 file types; a second run said "already has entries" and changed nothing.

### CR-66: the sign-in page names the live release (**improvement**, **APPLIED** on `feature/release-version`)

Requested by the owner on 2026-12-04: the sign-in page's status pill said "V4.8 PRODUCTION", a fixed text, whatever was deployed.

**Problem.** The public `GET /api/v1/info/version/` exists for this ("live application version + environment"), but nothing set `APP_VERSION` or `APP_ENVIRONMENT`, so it always answered `{"version": "1.0.0", "environment": "development"}`, in production too. The Docker build cannot read git (`.git` is not in the build context), so the images could not know their release either.

**Decision** (the owner chose it among a build argument, a `VERSION` file bumped at each release, and a deploy-time variable): a build argument from git.

**Change** (backend and images; no migration, no permission code, no new dependency; the route's shape is unchanged):
- `config/env.py`: `APP_VERSION` (`app_version`, default ""). `config/settings/components/release.py`: `APP_VERSION` (stripped) and `APP_ENVIRONMENT` (`DJANGO_ENV`), imported in `base.py`.
- `VersionInfoView` answers `APP_VERSION` ("" when the build was given none, never a made-up "1.0.0") and `APP_ENVIRONMENT`.
- `infrastructure/docker/django/Dockerfile`: `ARG APP_VERSION` / `ENV APP_VERSION` at the end of the `worker` and `app` stages (a new version reuses every cached layer). `compose.prod.yml` passes `APP_VERSION: ${APP_VERSION:-}` to all five builds from that Dockerfile.
- Build with `APP_VERSION="$(git describe --tags)"`: `v4.32.0` for a tag, `v4.32.0-2-gabc1234` between releases. Build from `main` or a tag: the tags are on `main`'s merge commits, so on `develop` it names an older tag.

**Frontend.** The status pill shows `releaseLabel(...)` of the route's answer (`modules/platform/health/releaseLabel.ts`): "V4.32.0 PRODUCTION", the environment alone without a version, and nothing (no bullet) until the route answers or when it fails. `local` reads as DEVELOPMENT.

**Tests:**
- backend `apps/core/api/views/tests/test_version_info.py` (8): a release, a build between releases, a build without a version (""), anonymous access with nothing else in the body, the setting, both final Dockerfile stages taking the argument after their last layer, every compose build passing it;
- frontend `releaseLabel.test.ts` (6) on the captured responses and an older backend's, and `loginRelease.test.tsx` (3): the page shows the release, the environment alone, and nothing (never the old fixed text) on a failure.
- Mutation-checked: 6 breakages (a made-up fallback, a fixed environment, the `app` stage without the argument, the fixed label back, a bullet with no release, `local` not named), all caught.
- Samples: `docs/sync/samples/core/_version_cr66.json` (`docs/sync/tools/test_capture_version_cr66.py`).


### CR-67: the sign-in page's network status is live (**improvement**, **APPLIED** on `feature/live-status`, approved by the owner on 2026-12-04)

Requested by the owner on 2026-12-04: the sign-in page's status pill said "STUDIO NETWORK STATUS: ALL SYSTEMS LIVE", a fixed text, whatever state the systems were in.

**Problem.** The sign-in page may only make anonymous calls, and nothing public says whether the systems answer: `/health/` returns `{"status": "ok"}` without checking anything, and the API health page's probes (`useApiHealth`) need a signed-in user. No frontend workaround is honest: the page cannot reach the database or Redis itself.

**Change** (backend; no migration, no permission code, no new dependency, no setting):
- `GET /api/v1/info/status/` (`apps/core/api/views/status.py`, `SystemStatusView`, `AllowAny`), beside the version route: `{"status": "operational" | "degraded", "checks": {"api": "ok", "database": "ok" | "down", "cache": "ok" | "down"}, "checked_at": "<ISO time>"}`. Always 200: the answer itself is the API check. Never an error text, host or version.
- The database check is `SELECT 1` (the check's own connection is closed after it, CR-64). The cache check writes a random value to Redis and reads it back.
- The checks run at once, each in its own thread, under one 2 s deadline (`CHECK_TIMEOUT_SECONDS`): a system that has not answered by then is down. A system whose previous check is still hung is down without a second thread.
- One answer is reused for 10 s per process (`STATUS_CACHE_SECONDS`), kept in the process and not in Redis, which may be what is down. That bounds the checks to one per 10 s per process whatever the traffic, so the route has no rate limit, like the version route (the scoped throttle counts in Redis and, with Redis stopped, held each answer until Redis timed out).
- `apps/audit/middleware/telemetry.py`: `/api/v1/info/` (version and status) is no longer an `APIRequest` row. The sign-in page asks on a timer (a login tab would add 2,880 rows a day), and with the database down that write held the answer for a second connection attempt.

**Measured** on the production compose stack (`compose.yml` + `compose.prod.yml`): every service up 0.1–0.2 s, Redis stopped 0.9–2.04 s, PostgreSQL stopped 2.04 s, both stopped 2.04 s, and `operational` again at the first check after both restarted. Before the deadline the answer with either stopped took 8.1 s.

**Frontend.** `useSystemStatus` (`modules/platform/health/useSystemStatus.ts`) asks every 30 s; `networkStatus(...)` turns it into the pill: "ALL SYSTEMS LIVE" (green) only when the backend says `operational`, "DEGRADED: DATABASE, CACHE DOWN" (amber) naming what is down, "UNREACHABLE" (red, a failed request wins over an older good answer), and "CHECKING…" (grey, no claim) before the first answer. The pill is `role="status"`; its parts wrap whole.

**Tests:**
- backend `apps/core/api/views/tests/test_system_status.py` (10): everything up and anonymous, a database error named down without its text, a cache that raises and one that keeps nothing, one answer reused, the deadline, one deadline for both checks, no second thread beside a hung check, no telemetry rows for status and version, no rate limit.
- frontend `networkStatus.test.ts` (3) on the captured responses, and `loginNetworkStatus.test.tsx` (5): live, degraded naming the system, unreachable on a 503, no claim before the answer, and a change followed at the 30 s refresh.
- Mutation-checked: 11 breakages (no reuse, always operational, the cache not read back, a cache error not caught, no deadline, a deadline per check, a second thread beside a hung one, telemetry recorded, the fixed text back, an older good answer winning over a failure, no refresh, down systems not named), all caught.
- Samples: `docs/sync/samples/core/_status_cr67.json` (`docs/sync/tools/test_capture_status_cr67.py`).

### CR-68: archiving a sequence or an episode archives everything inside it; platform admins restore or delete for good (**feature**, **APPLIED** on `feature/archive-cascade`, approved by the owner on 2026-12-04)

Requested by the owner on 2026-12-04: "when I try to archive sequence it not allow me … sequence should archive and their shots show not visible or any entity related to that sequence, also Platform admin should have access or page to recover or hard delete". Choices the owner made on 2026-12-04: archive everything inside (not only the shots), episodes the same way, a permanent delete that removes everything (published and delivered work and time logs included), one page for every production entity.

**Problem.** `SequenceService.before_delete` and `EpisodeService.before_delete` call `ensure_no_live_children` (`validators/hierarchy.py`, D-13, contract C-26/C-26a): a sequence with one live shot, or an episode with one live sequence or shot, answers 400 "SQ010 still has 3 shots. Archive or move them first." (`has_children` in bulk). Archiving a shot leaves its tasks, versions and time logs live and listed (Q41 answer A). There is no hard delete anywhere in production and no cross-project view of archived rows: each list has its own Archived view, scoped to the caller's projects.

**Evidence** (code read on `main` 5db78265):
- the refusal: `services/sequence.py:38`, `services/episode.py:38`, `validators/hierarchy.py`;
- the database refuses a hard delete of a parent with children: `Shot.sequence`, `Sequence.episode`, `Task.shot|sequence|asset`, `Version.shot|asset|task`, `PlaylistEntry.version`, `ReviewItem.version`, `ReviewMedia.version`, `PublishedFile.version`, `PublishItem.version`, `DeliveryVersionRef.version`, `DeliveryItemFile.version_ref` are all `PROTECT`; a project is also protected by its tasks, versions, time logs, reviews, notes, deliveries, published files, publish templates, calendar events and milestones;
- a published version cannot be archived (`VersionService.before_delete`, D-29).

**Change** (backend):

1. **Cascade archive.** Archiving an episode, sequence, shot, asset or task (single `DELETE`, `POST …/archive/`, `bulk-archive`) soft-deletes, in one transaction, every live row under it:
   - episode → its sequences and shots; sequence → its shots and the tasks on the sequence; shot → its tasks, its versions and its asset links (`ShotAsset`); asset → its tasks and versions (still refused while live shots use it, C5, unchanged); task → its time logs, its versions and its notes (`ProjectNote.task`); version → its playlist entries and review items.
   - Published versions are archived by the cascade (D-29 still refuses archiving a published version on its own). Approved time logs are archived too: their hours leave the task's `logged_hours` and the project totals while archived, and come back on restore.
   - Only the archived row itself gets the status "Archived" (as today); the rows under it keep their status, so a restore needs no status rewrite for them.
   - Not changed: archiving a project (it hides its contents through project access already), deliveries, published files and publish items (other apps; they keep pointing at the archived version and stay readable).
   - `HasLiveChildren` / `has_children` is no longer used for sequences and episodes. Contract C-26/C-26a change: 200 / archived instead of 400 / `has_children`.
2. **Exact restore.** Each archive writes one id, `archive_batch_id` (new nullable, indexed `UUIDField`), on the root and on every row the cascade archived. Restoring the root restores the rows with its batch id and nothing else: a shot archived on its own before the sequence stays archived. Restoring a row whose parent (episode, sequence, shot, asset or task) is still archived is a 400 "Restore SQ010 first." Migration `production.0020` adds the column to Episode, Sequence, Shot, Asset, Task, Version, Timelog, ShotAsset, PlaylistEntry, ReviewItem and ProjectNote (no data change; rows archived before it have no batch and restore alone, as today).
3. **Archive admin API** (new permission `production.purge`, granted by `init_platform` to `platform-admin` only; superusers hold everything):
   - `GET /api/v1/production/archive/?type=&project_id=&search=&archived_with=self|any&page=`: archived projects, episodes, sequences, shots, assets and tasks across every project (no membership needed), newest first: `type`, `id`, `code`, `name`, `project_id`, `project_code`, `deleted_at`, `deleted_by_name`, `archived_with` (`{type, id, code}` of the root when the row was archived by a parent's cascade, else null). Default `archived_with=self`: only rows archived on their own.
   - `POST /api/v1/production/archive/restore/` `{type, id}`: the same restore as item 2 (batch, parent check, status back for the root).
   - `POST /api/v1/production/archive/purge/` `{type, id, dry_run}`: **permanent delete** of an archived row (a live one is a 400 "Archive it first.") and of every row under it, live or archived, in dependency order in one transaction: delivery item files and delivery version refs of its versions, published files and publish items, review media, review items (comments and annotations keep `version` null), playlist entries, versions, time logs, notes, tasks, asset links, shots, sequences, the episode. A project also takes its deliveries, publish templates, calendar events, milestones, reviews, playlists and everything its foreign keys `CASCADE`. The answer is the count per kind (`{"counts": {"shot": 24, "task": 130, …}, "dry_run": true}`); `dry_run` deletes nothing. One audit entry per purge (`audit.AuditLog`, the counts in its changes). Database rows only: files on studio storage are not touched.
4. Docs: `docs/production/DECISIONS.md` (D-13 replaced by the cascade, a new D-entry for exact restore and purge), `docs/production/CONTRACTS.md` (C-26/C-26a amended, new rows for the archive admin routes), `docs/apps/production` if it lists the routes.

**Frontend.**
- The sequence and episode Archive confirm says "Everything inside (shots, tasks, versions, time logs) is archived with it and comes back when it is restored." instead of "One that still has live children is refused"; shot, asset and task confirms say the same for their contents.
- New page **Settings → Archived items** (`/settings/archive`, SETTINGS sidebar section, shown with `production.purge`): table of the archive admin list, filters for type and project, search, a toggle for rows archived by a parent, per row **Restore** and **Delete permanently**. Delete permanently asks for a dry run first and shows its counts, and needs the code typed to confirm.
- A restore refused because the parent is archived shows the backend's sentence.

**Tests** (backend, targeted): archive of a sequence with shots, tasks, published versions, time logs, playlist entries and review items soft-deletes all of them and lists none; episode the same; bulk archive too; restore brings back exactly the batch (a shot archived earlier stays archived); restore of a child under an archived parent is a 400; a published version alone is still refused; `logged_hours` drops and returns; archive admin list/restore/purge need `production.purge` (403 for a production-admin, 200 for platform-admin); list spans projects the caller is not a member of; purge of a live row is a 400; dry run deletes nothing and counts what purge then deletes; purge of a sequence with deliveries and published files leaves no row behind and writes one audit entry; purge of a project. Frontend: the page against captured responses (`docs/sync/samples/production/_archive_cr68*.json`), the confirm texts. Mutation-check the cascade, the batch filter, the parent check and the permission.

**Frontend workaround.** None: the refusal and the missing hard delete are the backend's; archiving the shots one by one first works but leaves their tasks and versions listed, and nothing can delete for good.

**Risk.** Purge is irreversible and removes delivery history and hours; it is limited to platform admins, needs the row archived first, a dry run, and the typed code, and is audited.

**Applied** as proposed (approved 2026-12-04), with these details settled while building it: the batch id is the root's own id (so the page can tell a row archived on its own from one a parent took along); the purge answer's `counts` are keyed by model label (`production.Shot`, `publishing.PublishedFile`, …); restoring a row that clashes with a live one is a 400 for the whole restore; `bulk-restore` reports a refused item as `blocked`. Decision D-44, contracts C-79 to C-83 (`docs/production/`). Verification: `docs/sync/backend-cr-68-verification.md`.

### CR-69: the dashboard's Velocity Trend shows the tasks approved each week (**feature**, **APPLIED** on `feature/velocity-trend`, approved by the owner on 2026-12-07: live tasks only)

Requested by the owner on 2026-12-07: "what is the velocity trend in dashboard and why it not reflect"; then "yes write the CR".

**Problem.** The project dashboard's chart widget has a third tab, **Velocity Trend**, that never shows a chart: it is a fixed message, "Velocity history is unavailable … Cumulative burn-up requires completed-task timestamps, which the API does not collect yet" (`frontend/src/features/dashboard/components/DashboardWidget.tsx:342`, left alone in Phase 12, `docs/sync/phase-12-verification.md:45,57`). The reason it gives is out of date. Since production phase 3 (`838342a3`, 2026-10-26) every status change of a task is recorded in `production.StatusHistory`, with the project, the old and new status and the time. What is missing is a way to read those records for a whole project: the only route is per record (`GET <entity>/{id}/status-history/`), so the frontend would have to ask once for every task in the project.

**Evidence** (code read on `develop` 5a53ad5d):
- the record: `apps/production/models/status_history.py` (append-only; `project`, `entity_type`, `entity_id`, `entity_code`, `from_status`, `to_status`, `actor`, `changed_at`; index `(project, -changed_at)`);
- written by `StatusService.transition_status` (`services/status.py:301`) for every task status change: an edit (`api/viewsets/base.py:552`), the task routes (`api/viewsets/task.py:251`), the approval rollup (`services/approval_rollup.py:52`), time logs and versions (`services/timelog.py`, `services/version.py`), archive (`_set_status(…, "Archived")`) and restore (`StatusService.restore_status`, `task.py:315`); `entity_type` is the model name, `"Task"`;
- only read per record: `api/viewsets/status_history.py` (`StatusHistoryMixin`), `selectors/status_history.py` (`for_entity`);
- a task's finished status is `Approved` (`constants/task.py`, `TaskStatus`: Not Started, In Progress, Pending Review, Approved, Retake, Archived); the dashboard already counts `completed`, `approved` and `done` as finished (`selectors/dashboard.py:114`, `_task_bucket`);
- the dashboard payload (`ProjectDashboardSelector.build`, `selectors/dashboard.py:72`, served by `GET /api/v1/projects/{id}/dashboard/`, `api/viewsets/project.py:163`, and its project-scoped alias, `api/views/project_scoped.py:421`) has no time series.

**Change** (backend; no migration, no permission code, no setting, no dependency):
- `ProjectDashboardSelector.build` adds one key, `velocity`:
  ```json
  "velocity": {
    "weeks": [{"week_start": "2026-09-21", "completed": 0}, …, {"week_start": "2026-12-07", "completed": 14}],
    "since": "2026-10-28T09:14:02Z"
  }
  ```
  - `weeks`: the last 12 weeks, oldest first, the current week (partial) last; a week starts on Monday in the server's time zone (`TIME_ZONE`); weeks with nothing are `0`, so there are always 12.
  - `completed`: the number of distinct tasks of the project with a `StatusHistory` row in that week whose `to_status` is a finished status (`approved`, `completed`, `done`, case ignored, the dashboard's own rule), **leaving out** a row whose `from_status` is `Archived` (a restore putting the status back is not new work) or is already a finished status. A task approved, sent back and approved again in the same week counts once; approved again in a later week, it counts in that week too.
  - Only tasks that are live now count (not archived, not purged), so the bars agree with the task figures beside them (the owner's choice on 2026-12-07, over counting every approval whatever happened to the task later).
  - `since`: the time of the project's earliest task `StatusHistory` row, or `null` when there is none. It tells the screen where the record starts, so a project whose tasks were imported (the ATOM MUS import, a bulk add) is not shown as a slow start.
- One query for the weeks (`StatusHistory` filtered by project, `entity_type="Task"`, the window and the statuses, `TruncWeek("changed_at")`, `Count("entity_id", distinct=True)`, live tasks as a subquery) and one for `since`, both on the existing `(project, -changed_at)` index.
- Same permission as the dashboard (`project.view` with full project access; a member limited to part of the project is already refused the whole dashboard). The per-record history route already shows these rows to the same callers.
- Docs: a new `C-` row in `docs/production/CONTRACTS.md` for the `velocity` key, and the payload in `docs/api/dashboard.md`.

**Frontend.**
- The **Velocity Trend** tab shows a bar chart of the 12 weeks (Recharts, as the other tabs), titled "Tasks approved per week", with the current week marked as in progress.
- Under it: "Recorded since <date>" from `since`, through `formatDate`. Weeks before `since` are drawn empty and labelled "no record". With `since` null: "No task has been approved in StudioHub yet in this project", and no chart.
- `ProjectDashboardData` gains the `velocity` type; `dashboardContract.test.ts` pins it.

**Tests** (backend, targeted, `apps/production/tests/…/test_dashboard_velocity.py`): 12 weeks always, zero-filled, oldest first; an approval counts in its week; approved, retaken and re-approved in one week counts once; re-approved in a later week counts there too; a restore (Archived → Approved) does not count; Approved → Approved does not count; a shot or version approval does not count; an archived task and another project's task do not count; the week starts on Monday in `TIME_ZONE`; `since` is the earliest task row, `null` with none; the query count of `build` grows by at most 2. Frontend: the tab against a captured response (re-capture `docs/sync/samples/dashboards/_flow.json` with `docs/sync/tools/test_capture_dashboards.py`, seeded with approvals in two weeks), the empty state, the "no record" weeks. Mutation-check the restore exclusion, the distinct count, the live-task filter and the zero fill.

**Frontend workaround.** None that holds: the per-record route would mean one request per task on every dashboard load (hundreds on a real project), and the task list's `updated_at` changes on any edit, not only on approval.

**Risk.** Read-only, one key added to an existing response; older frontends ignore it. History starts when tasks first changed status inside StudioHub (2026-10-26 at the earliest), which `since` makes visible.

**Applied** as proposed (approved 2026-12-07, live tasks only). Settled while building it: `velocity` is optional in the frontend type, since a server before it leaves it out (the screen then keeps the former message); the samples are a new capture, `docs/sync/samples/dashboards/_velocity_cr69.json`, because re-capturing `_flow.json` would move the dates other tests pin. Contract C-84 (`docs/production/CONTRACTS.md`). Verification: `docs/sync/backend-cr-69-verification.md`.

### CR-70: an approved time log stays editable (**feature**, **APPLIED** on `feature/approved-timelog-edit`, approved by the owner on 2026-12-07)

Requested by the owner on 2026-12-07: "we should have timelog edit option after approval also". Asked how, the owner chose: the log **stays Approved**; **its person and approvers** may edit it.

**Problem.** An approved time log with a wrong number could not be corrected in StudioHub: the backend refused the edit (409, D-05) and no screen creates the adjustment entries it expected instead.

**Evidence** (`develop` 00bed72f): `TimelogViewSet.guard_mutable` (`api/viewsets/timelog.py`) raised for every edit, delete and archive of an Approved log; `frontend/src/modules/production/work/timelogs.tsx` hid Edit; `adjustment_of` is sent by no screen. Captured: `timelogs_patch_approved`, `docs/sync/samples/production/_work_flow.json`.

**Change** (no migration, permission code, setting or dependency): a hook `guard_update` in the production base viewset (by default `guard_mutable`), overridden for timelogs: an Approved log is edited by its person or a holder of `timelog.approve`, otherwise 403. Deleting stays 409. The status map is untouched, so an edit cannot take the log out of Approved.

**Frontend workaround.** None: the server refused the request.

**Risk.** An artist can change their own approved hours with no second approval; the change log keeps the old and new values (D-45). A frontend before CR-70 simply keeps hiding Edit.

Contract C-85. Verification: `docs/sync/backend-cr-70-verification.md`.

### CR-71: only an approver approves a task, an approved task can be reopened, and several tasks of one type show one status (**security** + **feature**, **APPLIED** on `feature/task-approval-split`, approved by the owner on 2026-12-08: Q-71-1 = A, Q-71-2 = A)

Requested by the owner on 2026-12-08: "what is the best way of handling if 2 or more are working on same task type like animation", "will it work for asset tasks?", then "yes, write CR-71". The method: each artist gets a task of their own with the same task type, on the same shot or asset (`ANIM_Main`, `ANIM_Dragon`; `MOD_Main`, `MOD_Wings`), and the owner of the main task submits the assembled work. A task keeps one assignee.

**Problem.**
1. Anyone who may edit a task may approve it, their own included. The artist role holds `task.update`.
2. An approved task cannot be sent back when the client rejects the work. The only ways out are `production.status.override`, which no seeded role holds, and a side door: archive the task and restore it, which any artist can do.
3. With several Animation tasks on a shot, nothing says whether the shot's animation is done.

**Evidence** (`main` 02a0a3ac; a throwaway test on the pytest database, 2026-12-08, users holding exactly the seeded codes of `ROLE_SPECS`):

| Request | Answer today |
|---|---|
| Artist, own task, `PATCH` Pending Review → Approved | **200**, Approved |
| Another artist of the project, the same on a task that is not theirs | **200**, Approved |
| Artist, own task, `POST tasks/bulk-status/` Approved | **200**, `ok: true` |
| Lead artist, `POST tasks/` with `status: "Approved"` | **201**, Approved |
| VFX supervisor, `PATCH` Approved → Retake, with and without `override_reason` | **400** `invalid_transition` |
| Artist, `archive/` then `restore/` of an approved task | **200**, **In Progress** |
| Supervisor, two tasks of one type on one shot | **201**, **201** |

- `constants/workflow.py`: `ENTERING`, `LEAVING` and `SEPARATION` have no `TASK` entry (D-03, D-04 left tasks out).
- `api/viewsets/task.py`, `restore`: always sets "In Progress". D-03 says a restore returns the status the record had before; the shared restore (`api/viewsets/base.py:359`) and the archive admin (`services/archive_admin.py:115`) do that through `StatusService.restore_status`.
- `GET tasks/` filters by one `shot_id` or `asset_id`, so a page of 50 shots would need 50 requests to show a status per task type.

**Change** (backend; no migration, setting or dependency; one new permission code).

1. **`task.approve`.**
   - Added to the task actions of `_PRODUCTION_RESOURCES`, so it is held by platform-admin, org-admin, production-admin and vfx-supervisor. Not lead-artist (Q-71-1), not artist.
   - `ENTERING[TASK] = {Approved: task.approve}`. This covers `PATCH`, `bulk-update`, `bulk-status` and a create straight into Approved.
   - `bulk-status` reports such a task as the new error `not_permitted`, not `not_found`: the caller can already see the task.
2. **Separation of duties for tasks.** `SEPARATION[TASK] = {Approved}`. A task's producers are its assignee now and at any earlier time (as for a version, D-04) and the artists of its versions. Its creator is not one: coordinators create tasks. `production.sod.override` with a reason applies, as elsewhere.
3. **The approval roll-up (RP-3) follows `task.approve`.** With `approve_task_on_version_approval` on, approving a version approves its task only when the approver holds `task.approve`. Otherwise the version is approved and the task stays as it is. Without this, a lead's `version.publish` would still close the task. Amends C-RP-15 ("the rule decides, not the approver's own task rights").
4. **Reopen.** `POST /api/v1/tasks/{id}/reopen/` `{"reason": "Client: the landing is too soft"}`.
   - Moves an Approved task to Retake and answers the task. The reason is required and is kept in the status history.
   - Needs `task.approve` (403 without). A task that is not Approved is a 400.
   - The status map is unchanged, so a plain `PATCH` out of Approved is still refused.
   - Approved and published versions are not touched; the artist submits a new one. The assignee gets the existing "Your task changed status" notice.
5. **Restore keeps the status.** Task `restore/` uses `StatusService.restore_status`, so an approved task comes back Approved and the side door closes.
6. **One status per task type.** `GET /api/v1/tasks/type-status/?entity_type=Shot&entity_ids=<uuid>,<uuid>` (`Shot` or `Asset`, 1 to 100 ids, `task.view`):
   ```json
   {"results": [{"entity_id": "…", "types": [
     {"task_type_id": "…", "task_type_code": "animation", "task_type_name": "Animation",
      "status": "Retake", "total": 3, "approved": 1}
   ]}]}
   ```
   - The first rule that fits: any Retake → **Retake**; all Approved → **Approved**; all Approved or Pending Review → **Pending Review**; all Not Started → **Not Started**; otherwise **In Progress**.
   - Counts live tasks inside the caller's usual narrowing (project, show, vendor), so a limited member sees a status made from the tasks they can open. An id out of reach has no row. Tasks without a type share one entry with null type fields.
   - One query for the tasks, whatever the number of ids. Nothing is stored, so nothing can go stale.
7. Docs: decision D-47; contracts from C-89; C-RP-15 amended; the role matrix in D-07.

**Splitting a task needs no backend change.** `POST tasks/bulk-create/` with `atomic: true` (CR-48) creates all parts or none, has a dry run, and takes every field a part copies.

**Frontend.**
- **Split task** on a task page (`task.create` and `task.update`; not for an Approved task).
  - The task stays as the main part, with its versions, notes and hours logged. Each new part has a name, an assignee and estimated hours.
  - New parts copy the shot or asset, task type, department, team, reviewer, vendor, priority, due date and software, and start at Not Started. Codes are `<task code>_<PART>`.
  - A shot offers the characters linked to it as part names; an asset offers Body, Face, Wings and similar. Free text always works.
  - The estimate is divided evenly to start with. Lowering the main task's own estimate is a second request, after the parts exist; if it fails the parts stay and the screen says so.
- **The combined status** as one badge per task type ("Animation: Retake, 1 of 3 approved") on the shot and asset lists and pages.
- **Reopen** on an approved task, asking for the reason. Approved is offered only to holders of `task.approve`, on the task page, the board and the bulk action. `statusFlow.ts` and the permission catalog follow.

**Not in this CR.** A version's Retake moving its task, one decision per version in dailies, choosing which part goes back, task dependencies, and enforcing that the main part is approved last. **An approved shot has the same dead end** as problem 2 (`Approved` leads only to Archived); it is left for its own decision, so after a reopen the shot can still say Approved while its Animation badge says Retake.

**Questions.**

| ID | Question | Options | Recommended |
|---|---|---|---|
| Q-71-1 | Who gives a task its final approval? | A: supervisors and production admins. Leads check the work first and send it back or pass it on. B: leads too (`task.approve` is added to lead-artist; item 3 then changes nothing for them). | **A** |
| Q-71-2 | May artists still archive and restore tasks? They can today, with `task.update`. | A: leave it; item 5 removes the harm to approvals. B: ask for `task.delete`, which leads do not hold either. | **A** |

**Tests** (backend, targeted): every row of the evidence table with its new answer; approval refused through `PATCH`, `bulk-status`, `bulk-update`, `bulk-create` and create without `task.approve`; a former assignee and a version's artist who hold `task.approve` are refused, the creator is not; the roll-up with and without `task.approve`; reopen (reason required, 403, wrong status, history row, notice, `PATCH` still refused); restore returns Approved and In Progress as they were; type status for each rule, shots and assets, archived tasks left out, a vendor member, an id out of reach, more than 100 ids, a fixed query count. The pinned role sets (`test_permission_matrix.py` and masterdata's org-admin test) gain the code. Frontend: the three screens against captured responses. Mutation-check the permission, the separation, the roll-up check and the status rules.

**Frontend workaround.** None for 1 to 5: hiding a button does not stop the request. For 6, one request per shot works on a single page but not on a list.

**Risk.**
- `init_platform` must run on deploy. Until it does, only superusers can approve a task, or have a version approval roll up to one.
- Artists and leads who approve tasks today lose that. A project where leads close the work needs Q-71-1 = B.
- A supervisor who is also a task's artist needs someone else to approve it.
- Tasks already approved by their own artist stay approved.
- A reopened task that is approved again counts again in the Velocity Trend, in its new week (CR-69's rule).

**Applied** as proposed. Settled while building it: the split sends one all-or-nothing batch and no dry run, because a code that already exists fails such a batch; the frontend's permission map listed `task.approve` as a code with no backend, and that entry is gone. Decision D-47, contracts C-89 to C-93 (`docs/production/`), C-RP-15 amended. Verification: `docs/sync/backend-cr-71-verification.md`.

### CR-72: one decision per version in dailies, and submitting work in one request (**feature** + **fix**, **APPLIED**)

Approved by the owner on 2026-12-08 with Q-72-1, Q-72-2 and Q-72-3 = A. Applied on `feature/dailies`: `docs/sync/backend-cr-72-verification.md`. Two additions while building: sending a task back also needs `task.update`, and the note is the reason in the task's status history.

Asked for by the owner on 2026-12-08 ("write the changes"), after "how dailies will happen for assignees and how the task status will switch after approve or reject". It follows CR-71 (who approves a task, splitting a task) and My Work (`docs/sync/my-work-verification.md`).

**Problem.**
1. In dailies one answer takes three edits: the version's status, the task's status and a note. When one is forgotten, the version and its task disagree.
2. A lead who approves a version takes it out of the supervisor's queue while its task still waits for the supervisor.
3. Submit for review needs three requests. When the upload is refused or the connection drops, the reviewer's queue keeps a version with nothing to watch.
4. After a split (CR-71) the supervisor watches the assembled shot. Sending back only the dragon means finding that task and writing the note there.

**Evidence** (`develop` 5edb8ab4).

| Fact | Where |
|---|---|
| A supervisor moves a version to Retake; its task stays in Pending Review | `e2e/live/my-work.smoke.spec.ts`, real backend, 2026-12-08 |
| `versions/?to_review=mine` lists only versions in Pending Review, so a version a lead approved is gone from it; the lead lacks `task.approve`, so the task does not move | `filtersets/version.py` `filter_to_review`, `services/approval_rollup.py` |
| A refused upload (400) leaves the version in Pending Review without a movie | `samples/production/_submit_review_flow.json`: `submit_version`, `upload_refused_400`, `newest_without_movie` |
| An artist cannot correct that version (403) | same file, `version_update_by_artist_403` |
| No screen plays a list of versions and takes a decision on each | `modules/production/review/` (`PlaylistWorkspace.tsx` has no player) |

**Change** (backend; no migration, setting, dependency or permission code).

1. **The decision.** `POST /api/v1/versions/{id}/decision/` `{"decision": "retake", "note": "More weight on impact", "frame_number": 1042, "parts": ["<task id>"]}`. All of it happens, or none.

   | Decision | Version | Its task | Note | Needs |
   |---|---|---|---|---|
   | `approve` | Approved | Approved | optional | `version.update`, `version.publish`, and `task.approve` when it has a task (Q-72-1) |
   | `retake` | Retake | Retake | **required** | `version.update` |
   | `keep_going` | In Progress | In Progress | optional | `version.update` |

   - The version must be in Pending Review, else 409: someone decided first, or it was never submitted.
   - **Only the newest version of a task sends the task back** (`retake`, `keep_going`). An older one changes itself alone.
   - `approve` works on any submitted version: the supervisor may prefer v002 to v003. It approves the task whatever the project's `approve_task_on_version_approval` says, because the approval is explicit.
   - A task that is already Approved is left alone by `retake` and `keep_going`; reopening it stays its own action (CR-71).
   - Separation of duties applies to `approve`, for the version and for the task.
   - A version without a task: only the version moves.
   - Answer: `{"version": …, "tasks": [{"id", "code", "status", "moved"}], "note_ids": […]}`.
2. **The note** becomes an open project note by the decider (category Supervisor Note), linked to the version and naming the task, with the frame. My Work already shows those, and replies work as today. A caller who sends a note also needs `note.create`.
3. **Sending back parts.** `parts` (only with `retake`, at most 20) names other tasks of the same shot or asset and the same task type. Each goes to Retake and gets its own copy of the note. A part that is already Approved is reopened, which needs `task.approve`. A task that does not belong is a 400 and nothing changes. The version's own task goes to Retake too: its artist assembles the shot again.
4. **One notice per person.** A decision tells the version's artist and the task's assignee once, with the version's notice. The task's move and the note send none of their own; each part's assignee gets one for their task.
5. **Submit in one request.** `POST /api/v1/tasks/{id}/submit/`, multipart: `file` (required), `notes`, `color_space`.
   - Checks the file first, then creates the version (the caller as artist, Pending Review), moves the task to Pending Review and queues the review copy, in one transaction. A refused or broken upload leaves nothing behind, and the task where it was.
   - For the task's assignee, with `version.create` and `task.update` (403 otherwise). An Approved task is a 400. 409 `review_media_disabled` before anything is made.
   - Answers 202 with the version.
6. Existing routes are unchanged: a `PATCH` of a version's status moves only the version, plus the RP-3 roll-up (Q-72-2).
7. Docs: decision D-48; contracts from C-94.

**Frontend.**
- **Dailies** (`/dailies`, sidebar, for holders of `version.update`): plays the versions waiting for my review, or a playlist, one after another. Approve, Retake and Keep going have a button and a key each; a note takes the frame on screen. After a decision the next version opens. The artist's submit note and the last round's notes show beside the picture. On a split task, Retake offers the other parts.
- The same three buttons on a version's page while it is in Pending Review.
- Submit for review uses the new request. A movie the server later cannot read is still finished on the same version.
- The New version form fills in the caller as artist, so their movie upload works.

**Not in this CR.** Client review decisions, decisions on a whole review session (they stay as they are), image sequences in Submit for review, closing old notes automatically, and reopening an approved shot.

**Questions.**

| ID | Question | Options | Recommended |
|---|---|---|---|
| Q-72-1 | What may a lead do in dailies? | A: Retake and Keep going. Approve is for supervisors and production admins, so a version a lead likes stays in the supervisor's queue. B: leads approve too; the version is approved, the task waits, and the version has left the supervisor's queue (problem 2). | **A** |
| Q-72-2 | Should the plain status menu on a version also move its task? | A: no. Scripts and existing screens keep working as they do, and My Work already catches a version sent back alone. B: yes, moving the newest version to Retake always moves the task. | **A** |
| Q-72-3 | Does Retake need a note? | A: yes, always. B: no, for rooms where everything is said out loud. | **A** |

**Tests** (backend, targeted): each decision with the seeded roles; note required; not in Pending Review is 409, and two at once give one decision; newest and older versions; no task; an Approved task; separation of duties; parts (another shot, another type, another project, an Approved part with and without `task.approve`, all or none); notes and their links; one notice per person; vendor and show members out of reach. Submit: refused file, broken upload and switched-off media leave no version, file or status change; not the assignee; an Approved task; numbering under concurrency. Frontend: the Dailies screen and Submit against captured responses, and a browser run of submit, retake, submit again, approve. Mutation-check the permissions, the newest-version rule and the rollback.

**Frontend workaround.** Three requests in a row, as Submit for review does now. When the second fails, the first stays: that is problem 3. The one-notice rule cannot be done from the browser.

**Risk.**
- Low for existing use: both routes are new, and no existing answer changes.
- Submit holds its transaction open while the received file is written to disk, as the upload does today; the task's row is locked for that long.
- `keep_going` gives a version the status In Progress, which the version list then shows.


### CR-73: a deleted project's records leave the lists (**fix**, **APPLIED**)

Approved by the owner on 2026-12-08 with Q-73-1 = A. Applied on `fix/deleted-project-rows`: `docs/sync/backend-cr-73-verification.md`.

Asked for by the owner on 2026-12-08 ("next fix"), after My Work was seen listing a deleted project's tasks (`docs/sync/backend-cr-72-verification.md`, known limits).

**Problem.** Deleting (archiving) a project hides the project and nothing else. Its tasks, shots, assets and versions stay in every list, can be opened and can still be changed. Artists see dead tasks in My Work and reviewers see dead versions in Dailies; opening the project itself is a 404.

**Evidence** (a probe on the pytest test database, 2026-12-08: one project with a shot, an asset, a task and a version, then `DELETE projects/{id}/` as production admin, 204).

| Asked after the delete | Artist | Supervisor | Superuser |
|---|---|---|---|
| `projects/`, the project, its dashboard, its notes | none, 404 | none, 404 | none, 404 |
| `tasks/`, `versions/`, `shots/`, `assets/` | 1 each | 1 each | 1 each |
| `versions/?to_review=mine` | 0 | 1 | 0 |
| The task's page | 200 | 200 | 200 |
| `PATCH` the task's title | 200 | 200 | 200 |
| Create a task in the project | 403 (no code) | 400 | 400 |

`ProductionBaseSelector.scope_by_project_membership` reads the caller's memberships, which stay active, and returns everything to administrators. Nothing in it looks at `project.is_deleted`.

**Change** (no migration, setting, dependency or permission code).
1. `scope_by_project_membership` leaves out rows whose project is deleted, for everyone, administrators included. Rows without a project are not touched. Every production list, detail, edit and bulk route goes through it, so a deleted project's records answer 404 there and leave the inbox.
2. `Project` itself is not filtered, so the list of archived projects and the restore keep working. Nothing is written on the records: restoring the project brings all of them back as they were.
3. Settings, Archived items does not use this selector and keeps showing what was archived in such a project.

**Question.**
- **Q-73-1. Time logs of a deleted project.** A (recommended): they stay readable, because hours worked are a record of their own and a finished show is often archived before the hours are reported. B: they disappear with the rest.

**Why not in the frontend.** My Work and Dailies could drop such rows, but every other list, the counts and the edits would still be wrong, and the pages of a list would come out short.

**Not in this CR.** Deliveries, published files and schedules decide access on their own (`visible_project_ids`) and were not probed with data.

**Tests.** Each production model with the seeded roles and a superuser, before the delete, after it and after the restore; edit and bulk routes; a row without a project; show, department and vendor members; the Archived items page; time logs as decided; query counts of the lists. Then all of `apps/production` and `apps/notifications`.

**Risk.** One more join on every production query. A studio that works in projects it has deleted would lose sight of that work until the project is restored.


### CR-74: a deleted project's deliveries, files and schedules leave the lists (**fix**, **APPLIED**)

Approved by the owner on 2026-12-09 ("go as per recommandation": Q-74-1 = A, Q-74-2 = A). Applied on `fix/deleted-project-leftovers`: `docs/sync/backend-cr-74-verification.md`. Found while testing it and fixed with it: `VersionSelector.resolve_visible` reached a deleted project's version, so a superuser could still register a file on it.

Asked for by the owner on 2026-12-09 ("write CR-74"), after CR-73 left these records out of its reach (CR-73, "Not in this CR").

**Problem.** CR-73 hides a deleted project's production records (tasks, shots, assets, versions, reviews, playlists) from everyone. The other apps decide access on their own, through `ProductionBaseSelector.visible_project_ids`, and none of them looks at `project.is_deleted`. A deleted project's deliveries, milestones, publish jobs, published files, project path templates, project task templates and calendar events stay listed, can be opened, and milestones can still be changed. The inbox keeps notifications about them, because it follows each record's selector.

**Evidence** (a probe on the pytest test database, 2026-12-09: one project with a delivery, a milestone, a publish job, a Team calendar event and a project task template, then `DELETE projects/{id}/` as superuser, 204, `is_deleted` true).

| Asked after the delete | Production admin, member | Superuser |
|---|---|---|
| `deliveries/{id}/` | 200 | 200 |
| `scheduling/milestones/{id}/` | 200 | 200 |
| `PATCH scheduling/milestones/{id}/` (name) | 200 | 200 |
| `publishing/{id}/` (publish job) | 200 | 200 |
| `scheduling/events/{id}/` | 200 | 200 |
| `task-templates/{id}/` | 200 | 200 |

Published files (`publishing/files/`) and path templates (`publishing/path-templates/`) were not probed with data; they filter on `visible_project_ids` exactly like the publish jobs. Creating a delivery or a milestone on a deleted project is already refused: the project is looked up with `ProjectSelector.resolve_by_lookup`, which skips deleted projects.

Two causes:
- `visible_project_ids` lists a member's full memberships, which stay active after the delete, so deleted projects are in the list.
- For platform administrators it answers `None` ("nothing narrows"), and every caller then returns all rows.

**Change** (no migration, setting, dependency or permission code).
1. `visible_project_ids` leaves out deleted projects. This covers every check by id for members: registering and linking files, choosing a project for a path template, capacity's "Booked on another project", calendar events.
2. CR-73's `_without_deleted_projects` becomes a public `ProductionBaseSelector.without_deleted_projects(qs)`. The selectors that list whole-project records call it before their membership filter, so administrators lose those rows too:
   - `DeliverySelector`
   - `MilestoneSelector`
   - `PublishSelector` (publish jobs)
   - `PublishedFileSelector` and the inbox's published-file source
   - `PathTemplateSelector`
   - `TaskTemplateSelector`
   - the calendar's `ViewerScope` (`filter_events`, `sees_event`)

   Studio-wide rows (no project) are not touched.
3. The detail, edit and action routes already go through these selectors. A deleted project's delivery, milestone, job, file, template or event then answers 404, exactly like an unknown id, and leaves the inbox.
4. Nothing is written on the records: restoring the project brings all of them back as they were.

**Unchanged.**
- The audit log keeps every entry of a deleted project; it records what happened, like time logs (D-49).
- Settings, Archived items is untouched.

**Questions.**
- **Q-74-1. Calendar events of a deleted project.** A (recommended): every event tied to the project disappears, whatever its visibility. B: Organization and Public events stay visible.
- **Q-74-2. Bookings of a deleted project's tasks in capacity.** A (recommended): leave them as today in this CR. They keep counting toward a person's booked time, and members who are not administrators see them as "Booked on another project". B: they stop counting. That reaches into every capacity figure and is better as its own CR.

**Why not in the frontend.** The Deliveries, Schedule and Publishing screens could drop such rows, but the detail routes, the edits, the inbox and the page counts would still be wrong.

**Tests.** For each record type: the seeded roles and a superuser, before the delete, after it and after the restore; list and detail; an edit (milestone, delivery) and an action (publish job); a studio-wide row stays; the inbox drops the notification and gets it back; registering a file on a deleted project's version is refused. Then all of `apps/deliveries`, `apps/publishing`, `apps/scheduling`, `apps/notifications` and `apps/production`.

**Risk.** One more join on these lists. A member's `visible_project_ids` gets one join more. Anything that counted a deleted project's deliveries or milestones in a report now leaves them out.


### CR-75: a default reviewer per task type (**feature**, **APPLIED**)

**Applied** on `feature/default-reviewer` (2026-12-09), approved by the owner with the recommended answers (Q-75-1 = A, Q-75-2 = A, Q-75-3 = A). D-51, C-99 to C-101; `docs/sync/backend-cr-75-verification.md`.

Asked for by the owner on 2026-12-09 ("next", after the v4.39.0 housekeeping), from the known limits of My Work and CR-72.

**Problem.** A task's `reviewer` is optional and nothing fills it. When it is empty:
- an artist's Submit for review tells nobody (the dialog says so; `docs/sync/my-work-verification.md`);
- the version is in nobody's Dailies (`docs/sync/backend-cr-72-verification.md`, known limits);
- someone has to remember to set a reviewer on every task by hand.

A studio usually knows its reviewers up front: comp work goes to the comp supervisor, animation to the animation supervisor. That knowledge has nowhere to live today.

**Evidence** (read in the code, 2026-12-09):
- `TaskService.create` stores the `reviewer` it is sent and nothing else. Single create, Bulk add (`BulkOperationService._create_items` calls `cls.create`) and task templates all go through it.
- Applying a task template (`services/task_template.py`, `apply`) never sends a reviewer, so every templated task starts without one.
- The "ready for you to review" notification goes to the version's task reviewer only (`notifications/events/handlers.py`, `task_reviewer_id`). Dailies lists the versions whose task names the caller as reviewer.
- `Project.supervisor` exists, but no task reads it.

**Change.**
1. **A project's default reviewers.** New model `production.ProjectDefaultReviewer`: a project, a task type (empty: every task type without its own rule) and a reviewer. At most one rule per project and task type. Migration `production.0021`.
2. **Routes:**
   - `GET projects/{id}/default-reviewers/` lists the rules, for anyone who may open the project.
   - `PUT projects/{id}/default-reviewers/` replaces them in one request and needs `project.update`. Each reviewer must be an active internal member of the project, and each task type must exist.
3. **A new task without a reviewer gets one,** in `TaskService.create`, so every create path is covered. The first that fits is used:
   1. the rule for the task's type;
   2. the project-wide rule (no task type);
   3. the project's supervisor (Q-75-1).

   A candidate is skipped when they are the task's assignee (nobody approves their own work, D-47) or are no longer an active member of the project. A reviewer sent with the task always wins.
4. **Submitting fills it too** (Q-75-2). `tasks/{id}/submit/`, on a task that still has no reviewer, sets one the same way and stores it. The existing notification and Dailies then work unchanged.
5. **Existing tasks** (Q-75-3). `POST projects/{id}/default-reviewers/apply/` with `dry_run` sets a reviewer on the project's live tasks that have none and are not yet approved or done, and answers how many tasks got which reviewer. It needs `project.update`.
6. **A rule changes nothing by itself:** tasks keep the reviewer they have, and only the apply route fills empty ones.

No new permission code or setting. The frontend gets a Reviewers section on the project page (task type → reviewer, with a preview of the apply), and the task forms show who the default reviewer will be.

**Questions.**
- **Q-75-1. With no rule, fall back to the project's supervisor?** A (recommended): yes. A project with a supervisor then needs no setup at all. B: no, only rules count.
- **Q-75-2. Fill an empty reviewer when work is submitted?** A (recommended): yes, so tasks created before the rules existed, or created when no reviewer fitted, still reach someone. B: only when the task is created.
- **Q-75-3. A route to fill the empty reviewers of existing tasks?** A (recommended): yes, with a dry run, run by hand from the Reviewers section. B: no; existing tasks wait for a submit (Q-75-2) or a manual edit.

**Why not in the frontend.** The forms could pre-fill a reviewer, but Bulk add, task templates and every other client would still create tasks without one, and nothing could fill them when work is submitted.

**Tests.**
- Each create path (single, Bulk add, template) with a type rule, a project-wide rule, the supervisor and nothing.
- An explicit reviewer wins; the assignee and a former member are skipped.
- The routes: permissions, a non-member reviewer refused, replacement, an unknown task type.
- Submit fills and notifies. The apply route: dry run, approved and done tasks left alone, counts.
- A deleted project is out of reach (CR-73).
- Then all of `apps/production` and `apps/notifications`, the frontend gates and a browser smoke of the Reviewers section.

**Risk.** A rule can name someone who should not see a vendor's task; only internal members can be rules, and the reviewer of a task already sees it. Applying rules to existing tasks writes many rows at once; the dry run shows the count first.

### CR-76: statuses stay in step: an approved shot can be reopened, and the version menu moves the task (**feature** + **fix**, **APPLIED**)

**Applied** on `feature/status-sync` (2026-12-09), approved by the owner with the recommended answers (Q-76-1 = A, Q-76-2 = A, Q-76-3 = A). D-52 (D-48 amended), C-103 to C-105; `docs/sync/backend-cr-76-verification.md`.

Asked for by the owner on 2026-12-09 ("next", after CR-75), from the known limits of CR-71 and CR-72. It revisits **Q-72-2**, which was answered A ("the plain status menu on a version does not move its task").

**Problem.**
1. **An approved shot cannot be reopened.** The status map lets an approved shot move only to Archived. The only way out is a status override with a reason (`production.override.status`), which the frontend does not offer. When a task on the shot is reopened (CR-71) or sent back as a part of a split task (CR-72), the shot still says Approved while its badge says Retake.
2. **A plain status change on a version moves only the version.** The Dailies decision (CR-72) moves the version and its task together, but the status menu on the Versions list and the version page sends a `PATCH`. Then:
   - a **lead** (who holds `version.publish` but not `task.approve`) approves the version from the menu, the task stays in Pending Review, and the version leaves the supervisor's to-review list: the task waits for a review nobody is shown;
   - **Retake** or **In Progress** from the menu leaves the task in Pending Review, so the artist's My Work does not show it as sent back.

**Evidence** (read in the code, 2026-12-09):
- `constants/workflow.py`, `_working`: `graph[approved] = frozenset({ARCHIVED})` for shots, tasks and versions. Leaving an approved shot also needs `shot.approve` (`LEAVING`).
- `TaskService.reopen` (CR-71) and `VersionDecisionService._reopen_part` (CR-72) move an approved task to Retake. Nothing reads the task's shot or asset afterwards. `ShotService.approve_shot` sets `supervisor_approved`, and nothing clears it.
- The frontend's status table (`api/production/statusFlow.ts`) offers nothing after Approved, and no screen sends `override_reason` for a shot.
- `VersionWorkspace.tsx` and `versions.tsx`: the menu calls `versionsApi.update(id, {status})`, a `PATCH`. `ProductionEntityViewSet.perform_update` moves only the version. The RP-3 roll-up (`ApprovalRollupService`) approves the task only when the project's switch is on and the approver holds `task.approve`, and nothing moves the task for Retake or In Progress.
- Seeded roles: `shot.approve` and `version.publish` are held by lead-artist, vfx-supervisor, production-admin, org-admin and platform-admin; `task.approve` by the same roles except lead-artist.

**Change.**
1. **Reopen a shot.** `POST shots/{id}/reopen/` with a `reason` moves an approved shot to **Retake** (Q-76-1) and clears `supervisor_approved`. It needs `shot.approve`, the code that approves a shot. The reason goes into the shot's status history. Its tasks and versions are not touched. Any other status: 400 "Only an approved shot can be reopened."
2. **A shot or asset follows its reopened task** (Q-76-2). When a live task leaves Approved for a working status (the task's Reopen, a part sent back by a Dailies decision, an override), its approved shot or asset moves to Retake in the same transaction, with the reason "Task {code} reopened". The task's own history keeps the person and reason. A shot's `supervisor_approved` is cleared. A shot or asset that is not approved is left alone.
3. **The version menu follows the Dailies rules** (Q-76-3, revisits Q-72-2). A status change by `PATCH` of a version that is in **Pending Review** and is its task's **newest** version is made as the Dailies decision would make it:
   - Approved: the decision's `approve`. It needs `task.approve` (403 "Approving a version with a task requires task.approve."), separation of duties applies, and the task is approved too.
   - Retake: the decision's `retake`, without a note (the menu has none); the task moves to Retake. Needs `task.update`, as the decision.
   - In Progress: `keep_going`; the task moves to In Progress.
   - Not Started, On Hold or any other move: unchanged.

   Everything else is unchanged: other versions of the task, versions without a task, versions not in Pending Review, and bulk updates. A version's PATCH for other fields is unchanged. The RP-3 roll-up stays for the versions this does not cover.
4. **Frontend.**
   - A **Reopen** action on an approved shot (shot page and Shots list), for holders of `shot.approve`, asking for a reason. It is the same dialog as the task's Reopen.
   - The version status menu shows the server's refusal, which names `task.approve`, as today.
   - The status table (`statusFlow.ts`) is unchanged: Reopen is an action, as it is for tasks.
5. Docs: decision D-52 (D-48 amended for Q-72-2), contracts from C-103. No migration, setting or permission code.

**Questions.**
- **Q-76-1. Which status does a reopened shot go to?** A (recommended): **Retake**, as a reopened task does. The shot says why it is open again. B: **In Progress**.
- **Q-76-2. Does a shot or asset reopen when one of its tasks is reopened?** A (recommended): **yes, automatically.** The shot can then never say Approved while one of its tasks is open again after approval. B: **no**, a supervisor reopens the shot by hand with point 1.
- **Q-76-3. Does the version menu move the task, as Dailies does?** A (recommended): **yes**, for a task's newest version in Pending Review only (point 3). A lead can then no longer approve such a version from the menu. They can send it back, as in Dailies. B: **no** (Q-72-2 stays A). The frontend then hides Approved, Retake and In Progress in the menu of such a version and points to the decision buttons, and scripts can still move the version alone.

**Why not in the frontend.**
- Reopening a shot needs a server move that the status map forbids today (or an override every supervisor would have to hold).
- Hiding menu entries (Q-76-3 B) still lets a `PATCH` from a script, a bulk update or an older screen move the version alone.
- The shot following its task must happen in the same transaction as the task's move.

**Tests.**
- Reopen: needs `shot.approve`, only from Approved, needs a reason, history row, `supervisor_approved` cleared, tasks untouched.
- Follow:
  - a task's Reopen, a decision's part sent back and an override each reopen the approved shot, and the asset likewise;
  - a shot that is not approved is not touched;
  - an archived task does not reopen anything;
  - a deleted project is out of reach (CR-73).
- Menu, for a task's newest version in Pending Review:
  - Approved by a lead: 403, with nothing changed;
  - Approved by a supervisor approves the task;
  - Retake and In Progress move the task;
  - an older version, a version without a task, and a bulk update are unchanged;
  - separation of duties applies.
- Then all of `apps/production` and `apps/notifications`, the frontend gates, mutation checks and a live run of the shot's Reopen.

**Risk.**
- **Scripts:** a script that `PATCH`es a Pending Review version to Approved with a lead's token is now refused. That is the case Q-76-3 is about, and the refusal names the code.
- **History:** reopening writes a status-history row on the shot, so the velocity trend (CR-69, tasks only) is unaffected.

### CR-77: submit an image sequence or a render on studio storage for review (**feature**, **APPLIED**)

**Applied** on `feature/submit-sequences` (2026-12-09), approved by the owner with the recommended answers (Q-77-1 = A, Q-77-2 = A). D-53, C-106 and C-107; `docs/sync/backend-cr-77-verification.md`.

**One deviation from point 3 and Q-77-2:** the dialog offers "On studio storage" to everyone who may submit, **whether or not the project has a review folder**. Project responses leave both folder fields out for whoever may not change the project (Q-RP-86), so the dialog cannot tell. On a project without a folder, the server's 400 says so. Showing the tab only where a folder exists would need a boolean such as `has_review_folder` on the project, which is not part of this CR.

Asked for by the owner on 2026-12-09 ("next", after the v4.40.0 release), from a known limit of CR-72: "One file per submit. Image sequences and renders on studio storage are still added on the version's page."

**Problem.** Submit for review (`POST tasks/{id}/submit/`, CR-72) takes one uploaded movie or still. Comp, lighting and FX artists usually deliver an **EXR or DPX sequence**, or a render that is already in the project's review folder on studio storage. Today they must:
1. submit something else (or nothing; submit needs a file);
2. open the version's page and add the sequence there.

Without step 1, there is no version, the task stays where it was, no default reviewer is filled (CR-75) and the reviewer is not told. My Work and Dailies were built around one step, and these artists cannot use it.

**Evidence** (read in the code, 2026-12-09):
- `TaskSubmitSerializer` extends `ReviewMediaUploadSerializer`: `file` is required. `SubmissionService.submit` calls `ReviewMediaService.check_upload` and `upload` only.
- The version page already has the two other sources:
  - `POST versions/{id}/review-media/sequence/` (`ReviewMediaService.open_sequence`, C-RP-31) opens an `uploading` row. The frames follow in parts on `POST review-media/{id}/frames/`, and `POST review-media/{id}/complete/` queues the copy.
  - `POST versions/{id}/review-media/from-storage/` (`open_from_path`, RP-18, C-RP-48) reads a render from the project's review folder: a movie, or a frame pattern with a range.
- All three routes need `require_manage_review_media`: `version.update`, or being the version's artist with `version.create`. The assignee who submits is the new version's artist and holds `version.create` (submit needs it), so they may already send the frames and complete the sequence.
- An abandoned sequence (no part for 24 h, `STALE_UPLOADING`) is swept to failed. The submit dialog's existing rule (`isUnfinished`: the assignee's Pending Review version with no copy and a failed or missing job) then offers to finish the same version on the next submit.
- The frontend already plans a folder of frames (`sequenceFrames.ts`, `planSequence`) and sends parts (`ReviewMoviePanel.tsx`).

**Change.**
1. **`POST tasks/{id}/submit/` takes exactly one source** (multipart, as today; the same version, task move, default reviewer and checks as CR-72):
   - `file`: as today;
   - **a sequence:** `name`, `extension`, `first_frame`, `last_frame`. These are the fields of `review-media/sequence/`, with its rules and refusals. The version is made, the task moves to Pending Review, and the `uploading` row is opened in the same transaction. The answer (202, the version) carries the row in `review_media_job`, and the browser sends the frames to its `frames/` and `complete/` routes, as on the version's page;
   - **a render on studio storage:** `path`, with `first_frame` and `last_frame` for a frame pattern. These are the fields of `review-media/from-storage/`, with its rules: the path is relative to the project's review folder, and every refusal is a 400 on one field that never names a directory.

   No source, or more than one: 400 "Give a file, a sequence, or a path in the project's review folder." `color_space` and `notes` apply to all three. A refusal leaves no version and the task where it was, as today.
2. **The task moves when the version is made** (Q-77-1), as for a movie whose copy is still being made. The ready-to-review notice (RP-19) still waits for the copy. A sequence whose frames never all arrive is swept after 24 hours, and the next submit finishes the same version (`isUnfinished`, unchanged).
3. **Frontend: the Submit for review dialog** offers three tabs:
   - **File:** as today.
   - **Image sequence:** pick a folder of frames, checked by `planSequence`. Progress shows "Sending frames 1–50 of 240…", then complete.
   - **On studio storage:** a path relative to the review folder, with the frame range for a pattern, as on the version page (Q-77-2).

   An unfinished version is finished from the same dialog, by any of the three sources.
4. Docs: decision D-53, contracts from C-106. No migration, setting or permission code.

**Questions.**
- **Q-77-1. When does the task move to Pending Review for a sequence?** A (recommended): **when the version is made**, as for a movie; frames that never arrive are swept and the next submit finishes the same version. B: **when the sequence is completed**. The task stays where it is until the last frame is in. This needs a link from the upload row back to the submit, and a reviewer fill and task move inside `complete`.
- **Q-77-2. Who sees the "On studio storage" tab?** A (recommended): **everyone who may submit**, but only when the project has a review folder. The folder itself stays hidden from those who may not change the project (Q-RP-86); they type the path relative to it, as on the version page. B: **only those who see the folder** (`project.update`). Most artists then cannot use it.

**Why not in the frontend.** The browser could already make a version, open the sequence, send the frames and then move the task, in four requests. But:
- it is not one transaction: a failure between steps leaves a version without a task move, or a task in Pending Review without a version;
- the default reviewer fill (CR-75) and the assignee and status checks run only in submit;
- moving the task needs a status change the artist would have to make separately, and that change does not fill the reviewer.

**Tests.**
- Each of the three sources makes one version, moves the task and fills the reviewer.
- The sequence answer carries the uploading row, and the artist can send its frames and complete it.
- From storage queues the copy, and a path outside the folder is a 400 that names no directory.
- No source, or two sources: 400, with nothing made. A refused sequence or path (bad name, bad range, no review folder) leaves no version and the task unmoved.
- Not the assignee: 403. An approved task: 400.
- `REVIEW_MEDIA_ENABLED=false`: refused before the body is read.
- Then all of `apps/production` and `apps/notifications`, captured samples, the frontend gates, mutation checks and a live run that submits a small sequence.

**Risk.** Low: `file` alone behaves as today. The new fields are the version page's, with its rules and limits (`REVIEW_MEDIA_MAX_FRAMES`, the frame-name rules, the review folder's path checks).

### CR-78: the parts of a split task point to the task they came from (**feature**, **APPLIED**)

**Applied** on `feature/split-task-parts` (2026-12-09), approved by the owner with the recommended answers (Q-78-1 = A, Q-78-2 = A). D-54, C-108 to C-110; `docs/sync/backend-cr-78-verification.md`.

**Two additions to point 4 and point 2:** each `type-status` entry also carries `group_name`, the main task's title, so the badge can be named without a second request. And a task with parts whose type or shot, asset or sequence changes is refused (400 on `task_type_id` or `entity_id`), and a part is checked against its main task again when its own change; otherwise an edit could undo what point 2 checks.

**Amended after the merge (owner, 2026-12-09):** point 6 leaves a code whose suffix is digits only (`_2`) unlinked. The ATOM import numbers a second task of one type on the same asset that way, and the first version linked 267 such tasks on the development database (cleared there by hand).

Asked for by the owner on 2026-12-09 ("next", after the v4.41.0 release), from a known limit of CR-71: "Nothing links the parts of a split to each other: the badge groups by task type, so tasks without a type share one badge."

**Problem.** Split task (CR-71, D-47) gives each artist who works in parallel on a shot or asset their own task of the same type. Nothing records that the parts belong together:
- **On the task page,** a part does not say which task it came from, and the main task does not list its parts. A lead who opens the main task cannot see who is doing which part, or how many parts are approved, without searching the Tasks list by code.
- **On the shot and asset lists,** the badge groups tasks by task type. Every task without a type falls into one "No type" badge, so two unrelated typeless tasks, each split in parts, show as one status.
- **The link is only a naming habit:** a part's code is `<task code>_<PART>` (`splitTask.ts`, `partCode`). A code can be edited, and the server knows nothing of it.

**Evidence** (read in the code, 2026-12-09):
- `Task` (`apps/production/models/task.py`) has no field that names another task. `dependencies` is free JSON that no rule reads.
- The Split dialog (`frontend/src/modules/production/work/TaskDialogs.tsx`, `splitRows`) creates the parts with `POST tasks/bulk-create/` (`atomic`), copying the task's shot or asset, type, department, team, reviewer, vendor, priority and due date. The rows go through the task create serializer, as a single create does.
- `TaskTypeStatusSelector.for_entities` (`apps/production/selectors/task.py`) groups by `task_type_id`; tasks with none share the key `None`, shown as "No type" (`typeStatus.tsx`).

**Change.**
1. **`Task.split_from`:** a nullable link to another task (`related_name="parts"`, `on_delete=SET_NULL`), migration `production.0022`. A part names its main task. One level only: a task that is a part has no parts.
2. **Writing it:** `split_from` (a task id) is accepted by a single create, by `bulk-create` (the Split dialog) and by an update, which may also clear it (`null`). It is refused (**400** on `split_from`) unless the named task:
   - is one the caller can open (the single routes' narrowing; otherwise the same 400, which names nothing);
   - is live, in the same project, on the same shot, asset or sequence, and of the same task type (or both have none);
   - is not itself a part, and is not the task being written.

   A task that has parts cannot become a part.
3. **Reading it:** every task response carries `split_from_id` and `split_from_code` (null when it is not a part) and `parts_count` (live parts the caller can open). `GET tasks/?split_from=<id>` lists a task's parts.
4. **Badges on the shot and asset lists (Q-78-1):** tasks with a type keep one badge per type, as today. **Tasks without a type get one badge per main task:** a typeless task and its parts share a badge named after the main task's title. Each entry of `GET tasks/type-status/` adds `group_task_id` (null for a typed group); `task_type_id` stays null for these.
5. **What a part does not change:** a part keeps its own status, hours, versions, retake and approval (D-47). Archiving, restoring or deleting the main task does not touch its parts, and a part whose main task is permanently deleted loses the link. The roll-ups (RP-3, CR-76) are unchanged.
6. **Existing splits (Q-78-2):** the migration links a task to another as its part when its code is the other's code followed by `_` and more, and both are live, in the same project, on the same shot, asset or sequence, and of the same task type. When several tasks could be the main task, the longest code wins. A task that would then have parts and be a part stays unlinked.
7. **Frontend:**
   - the Split dialog sends `split_from`;
   - a part's task page says "Part of <code>", linked to the main task;
   - the main task's page lists its parts (code, artist, status, hours) with "2 of 3 approved";
   - the badges show a typeless main task's title instead of "No type".
8. Docs: decision D-54, contracts from C-108. No setting or permission code. `apps/core/tests/test_bootstrap.py`'s per-app migration limit is raised by one.

**Questions.**
- **Q-78-1. What do tasks without a type show on the shot and asset lists?** A (recommended): **one badge per main task**, named after its title, so each typeless task and its parts have their own status. B: **keep one "No type" badge** and only link the parts; the page of each task still shows its parts.
- **Q-78-2. Are splits made before this change linked?** A (recommended): **yes, by the migration**, using the code the Split dialog gave them (point 6). B: **no**; only new splits are linked, and an older part is linked by hand by setting `split_from` on it.

**Why not in the frontend.** The browser could guess the parts from their codes, as point 6 does once. But a code can be renamed, the Tasks list would need every task of a shot to find them, the badges come from the server, and nothing would stop a part from naming a task of another shot. The link has to be stored and checked where tasks are written.

**Tests.**
- A split made through `bulk-create` links every part, and the main task's `parts_count` and `?split_from=` list them.
- Each refusal of point 2: a task of another shot, project or type, an archived or deleted task, a part, the task itself, a task with parts becoming a part, and a task the caller cannot open (the same 400). Clearing the link by update works.
- `type-status`: typed tasks unchanged; typeless tasks give one entry per main task with `group_task_id`; a part the caller cannot open is not counted.
- Archiving the main task leaves its parts live; a permanent delete clears the link.
- The migration on a copy of each case: a plain part, two candidates (the longest code wins), another type, another shot, a code that only looks alike, a chain left unlinked.
- Then all of `apps/production`, captured samples, the frontend gates, mutation checks and a live run that splits a task and opens the main task's parts.

**Risk.** Low to medium. One new nullable column and index; every existing response gains three fields; the only behaviour change is the typeless badge (Q-78-1). The migration only sets the new column.

### CR-79: approving a task closes its open notes (**feature**, **APPLIED**)

**Applied** on `feature/close-notes-on-approval` (2026-12-09), approved by the owner with the recommended answers (Q-79-1 = A, Q-79-2 = A, Q-79-3 = A). D-55, C-111; `docs/sync/backend-cr-79-verification.md`.

Asked for by the owner on 2026-12-09 ("next", after CR-78), from a known limit of CR-72: "Old notes stay open until someone closes them."

**Problem.** A note that asks for a change on a task (a retake from Dailies, or a thread written on the Notes board for the task) starts Open and changes only by hand (C-RP-13): its author, the task's assignee or a holder of `note.update` marks it Addressed or Closed. Approving the task leaves every one of its notes open, and so:
- **My Work** shows the task's open notes as feedback (`feedback.ts`, `status: 'Open'`). When an approved task is reopened (CR-71, CR-76), the notes of every earlier round come back beside the new reason, and the artist cannot tell which ones still apply.
- **Dailies** shows "Open notes since vN" from the same read, so the reviewer of a reopened task also sees rounds that were approved long ago.
- **The Notes board** keeps the threads of approved work in its Open column until someone closes each one.

**Evidence** (read in the code, 2026-12-09):
- `ProjectNote.status` is Open, Addressed or Closed (`models/project_note.py`); the only writer is `ProjectNoteService.set_status`, called by the notes route (C-RP-13). Nothing else changes it.
- A Dailies decision writes one Supervisor Note per task it moves, with the task set and a link to the version (`VersionDecisionService._note`, CR-72).
- Every task status change goes through `StatusService.transition_status`: the decision, the version menu (CR-76), `PATCH`, bulk update and bulk status (`api/viewsets/base.py` `_apply_update`, `api/viewsets/task.py`), reopen and restore. CR-76 already follows a task leaving Approved from there (`StatusFollowService`).
- `set_status` publishes `NoteStatusChanged`, and `NoteStatusHandler` (notifications) sends one notice per thread to its author and to its task's assignee. `ProjectNote` is not in the change log (`audit/signals/change_tracking.py`).

**Change.**
1. **When a task moves to Approved** from a working status (not from Archived, so a restore changes nothing), every live thread whose `task` is that task and whose status is Open or Addressed becomes **Closed** (Q-79-1), in the same transaction as the move. A thread's `addressed_by` and `addressed_at` stay as they were; `updated_by` is the approver. Replies have no status and are not touched.
2. **Every way of approving does it,** because the rule sits in `transition_status`, beside CR-76's follow-up: the Dailies decision, the version menu, `PATCH`, bulk update and bulk status. A task that is already Approved closes nothing.
3. **Which notes (Q-79-2):** every category, client and director notes included. A thread that names the task's version but not the task (written on the Notes board without a task) is not touched: it may be about other work.
4. **Quietly:** no notice per note, and no `NoteStatusChanged`. The approval already tells the assignee (a task status notice, or the version's for a Dailies decision), and N notes would mean N notices to the same people. The board shows the thread as Closed by its status.
5. **Reopening (Q-79-3):** sending an approved task back (reopen, a retake by the version menu, a part reopened by a decision) leaves the closed notes closed. The reason given is the new feedback, and My Work already shows it from the task's history.
6. **Response:** none changes. The decision answers `{version, tasks, note_ids}` as before; the closed notes are read from the notes routes.
7. **Frontend:** the Approve button of the decision panel says what happens ("Approving closes the task's open notes."), and My Work, Dailies and the Notes board read the notes again after a decision.
8. Docs: decision D-55, contracts from C-111. No migration, setting or permission code.

**Questions.**
- **Q-79-1. What happens to a task's open notes when it is approved?** A (recommended): **Closed.** Approval is the check that the notes were dealt with. B: **Addressed, by the approver.** They leave My Work and Dailies but stay in the board's Addressed column until someone closes each. C: **nothing**, as today.
- **Q-79-2. Client and director notes too?** A (recommended): **yes, every category.** The supervisor approves only once the client's and the director's notes are dealt with, and a client note left open would come back on a reopen like any other. B: **Client Note and Director Feedback stay open** until someone closes them.
- **Q-79-3. Does reopening an approved task reopen its notes?** A (recommended): **no**; the reopen's reason is the new feedback. B: **yes**, the notes closed by that approval are opened again.

**Why not in the frontend.** The browser could close the notes after its own Approve, one `PATCH` each, but approving by the version menu, a `PATCH`, a bulk update or a script would still leave them open; each `PATCH` would also send a notice; and a failure halfway would leave some closed. The rule has to sit where the task is approved, in one transaction.

**Tests.**
- Approval by each route (decision, version menu, `PATCH`, bulk status) closes the task's Open and Addressed threads, keeps `addressed_*`, sets `updated_by`, and sends no note notice.
- Not touched: a Closed thread, a reply, a deleted thread, another task's notes (a part's included), a thread that only links the version, and every note on a restore to Approved.
- A refused approval (separation of duties, no `task.approve`) closes nothing; a task already Approved closes nothing.
- Reopening leaves the notes closed.
- Then all of `apps/production` and `apps/notifications`, captured samples, the frontend gates, mutation checks and a live run: retake with a note, submit again, approve, and the note is Closed on the board and gone from My Work.

**Risk.** Low. No schema change; the one behaviour change is that approving closes notes that stayed open before. A note closed by mistake is reopened on the board, as today.

### CR-80: deleting a project frees the people booked on it (**feature**, **APPLIED**)

**Applied** on `feature/release-deleted-project-bookings` (2026-12-09), approved by the owner with the recommended answers (Q-80-1 = A, Q-80-2 = A). D-56, C-112; `docs/sync/backend-cr-80-verification.md`. Built as proposed, with two differences: the scheduling migration limit of `test_bootstrap.py` needed no change (the default allows two), and the `DELETE` route already went through `ProjectService`, so the hook sits in `ProjectService.after_delete` and `after_restore` alone.

Asked for by the owner on 2026-12-09 ("next", after CR-79), from Q-74-2 of CR-74: "Bookings of a deleted project's tasks in capacity … better as its own CR."

**Problem.** When a show is cancelled and its project deleted, the people booked on it stay booked:
- **Capacity and overbooking** still count those bookings (D-50, Q-74-2 = A). A department looks full that is not, and a member who is not an administrator sees the hours as "Booked on another project", a project nobody can open any more.
- **Nobody else can be booked in that time.** A resource holds one live booking at a time: `BookingService` refuses an overlap with 409 `booking_overlap`, and so does the database constraint `scheduling_booking_no_overlap`. So hiding the bookings where capacity is read would not free anyone: the figures would say free and the booking would still be refused.

**Evidence** (read in the code, 2026-12-09):
- `ResourceSchedule` (`apps/scheduling/models`) links a booking to a project only through its `task` or its `event` (both `SET_NULL`). The capacity, resource week and overbooking selectors (`selectors/capacity.py`, `_slots_in`) read every live booking, whatever its project.
- The overlap rule: `BookingService.book`/`update` (`services/booking.py`, `find_overlap`) and the PostgreSQL exclusion constraint on live Booked, Blocked and Overbooked rows (`is_deleted=False`). A constraint cannot look at another table, so it cannot leave out a deleted project's bookings.
- Production reaches Scheduling only through `apps.core.providers` (X-05): `scheduling.project_milestones`, `scheduling.capacity`. Domain events are dispatched after commit (`core/events/bus.py`), so they cannot keep both writes in one transaction.
- A project is deleted by `DELETE projects/{id}/`, its `archive` action or bulk archive, and comes back by `restore`, bulk restore or Settings → Archived items (D-44). Its other records are hidden on read and nothing is written on them (D-49, D-50).

**Change.**
1. **Deleting a project releases its bookings** (Q-80-1): every live booking whose task or event belongs to the project and that **ends after the moment of the delete** is soft-deleted, in the same transaction as the project, and tagged with the project in a new nullable column `ResourceSchedule.released_with_project` (UUID, indexed; migration `scheduling.0002`). Bookings that ended before stay: that time was spent, and capacity of past weeks does not change. A booking that has started is released whole.
2. **Restoring the project brings them back** (Q-80-2): each booking tagged with the project returns, unless its time was taken in the meantime; such a booking stays released and keeps its tag. The restore itself never fails because of a booking. The bookings left out are logged (`project_bookings_not_restored`, with their ids); they stay in the audit log and can be booked again by hand.
3. **One way in:** Production calls a new provider, `scheduling.project_bookings` (`release(project, at)`, `restore(project)`), from one function that every delete and restore route of a project goes through, so no route can forget it. A permanent delete of a project (D-44 purge) removes its released bookings with it.
4. **What follows by itself:** capacity, resource weeks, overbooking alerts and the Schedule screens read live bookings only, so the released ones leave every figure and the time can be booked again. The audit log keeps the soft delete.
5. **Not changed:** a booking with neither task nor event (studio-wide), time logs (D-49), and bookings of a task archived on its own (D-44 does not touch bookings; out of scope here).
6. **Frontend:** the project delete confirmation says "Bookings from now on are released, so the people booked on it are free again." The Schedule views need no change.
7. Docs: decision D-56, contracts from C-112 (numbered after CR-79). `apps/core/tests/test_bootstrap.py`'s scheduling migration limit is raised by one. No setting or permission code.

**Questions.**
- **Q-80-1. Which bookings does deleting a project release?** A (recommended): **those that end after the delete**, whole; past ones stay, so past weeks keep their figures. B: **all of them**, past ones too; past weeks' utilization drops. C: **none, they only stop counting** in capacity. Not recommended: the overlap rule still refuses new bookings in that time.
- **Q-80-2. A restored project's booking whose time was taken meanwhile?** A (recommended): **it stays released**, the rest come back, and the restore succeeds. B: **the restore is refused** (409) until the clash is resolved, listing the bookings in the way.

**Why not in the frontend.** The Schedule screens could hide the bookings, but capacity is computed on the server, and the overlap rule there and in the database would still refuse the next booking. The bookings have to be released where they are stored, in the same transaction as the delete.

**Tests.**
- Each delete route (`DELETE`, `archive`, bulk archive) releases the project's future bookings, by task and by event, and leaves past ones, other projects' and studio-wide bookings live; capacity and overbooking drop them; the freed time can be booked.
- Each restore route (`restore`, bulk restore, Archived items) brings them back; one whose time was taken stays released and is logged; a booking released on its own before the delete is not brought back.
- A failure in the release rolls the delete back (one transaction).
- Purge removes the released bookings.
- The migration on its own; then all of `apps/scheduling`, `apps/production`, the deleted-project suites (CR-73, CR-74), captured samples, the frontend gates, mutation checks and a live run: book a person on a project, delete the project, book them on another project in the same time.

**Risk.** Medium. One new column; deleting and restoring a project now writes to Scheduling in the same transaction. A restore can leave bookings released when their time was taken, which is reported but not undone.

### CR-81: an artist changes only their own tasks, and never approves or sends back (**fix**, **APPLIED**)

**Applied** on `feature/artist-task-limits` (2026-12-10), approved by the owner with the recommended answers (Q-81-1 = A, Q-81-2 = A, Q-81-3 = A). D-57, C-113; `docs/sync/backend-cr-81-verification.md`. Built as proposed, with two differences: archive, restore and the bulk planning routes refuse the whole request (403 `planning_only`), since such a caller may never use them, rather than row by row; and the task form is not cut down to the status for an artist: Edit is hidden, and the status menu on the row and the task page is the way to move it.

Asked for by the owner on 2026-12-10, after the artist timer flow (`docs/sync/artist-timer-verification.md`) found that an artist may move another member's task: "no, also he can not approve or reject status".

**Problem.** The artist role holds `task.update` and nothing else on tasks. `task.update` is checked per route, not per task, so an artist may change **any** task they can open in their projects, not just the ones assigned to them: change its status, send it back to Retake, change its due date, take it over, move it in bulk, archive it. On their own task they may also send it to Retake themselves, which is a reviewer's decision (in Dailies only holders of `version.update` send a version back, CR-72). Approving is already refused (`task.approve`, CR-71).

**Evidence** (captured on the test database, 2026-12-10, `docs/sync/tools/test_capture_artist_task_limits.py` → `docs/sync/samples/production/_artist_task_limits_cr81.json`; seeded `artist`, another seeded artist's tasks in the same project):

| Request by the artist | Answer |
|---|---|
| own task → Retake | 200 |
| own task in Pending Review → Approved | 403 (already refused) |
| another artist's task → Not Started; their Pending Review task → Retake | 200, 200 |
| another artist's task: `due_date`; `assignee` = the artist (take over) | 200, 200 |
| `bulk-status` (Retake) and `bulk-assign` (to the artist) on another artist's task | 200, 200 |
| `archive` another artist's task | 200 |
| a lead: another artist's task → Retake, `due_date` | 200, 200 (stays) |

In the seed (`init_platform`), `artist` is the only role with `task.update` but neither `task.create` nor `version.update`: lead-artist, vfx-supervisor, production-admin and org-admin hold all three, platform-admin everything. The status map (`production/constants/workflow.py`) lets every working status move to every other; `ENTERING[TASK]` guards only Approved.

**Change.**
1. **Only one's own tasks** (Q-81-1): without `task.create`, `task.update` covers only tasks whose assignee is the caller. Every route gated on `task.update` follows: `PATCH`/`PUT`, `archive`, `restore`, `bulk-status`, `bulk-assign`, `bulk-update`, `bulk-archive`, `bulk-restore`. Another person's task is 403 `not_your_task` on a single route and `not_permitted` per row on a bulk route (the caller can open the task, so not `not_found`). Reading is unchanged.
2. **On their own task, the status only** (Q-81-2): such a caller may change `status` and nothing else; a write naming another field is 403 naming the fields. Archive and restore are planning, so they are refused too. `submit` (assignee only, CR-72) and time logs are their own routes and stay.
3. **Sending back needs `version.update`** (Q-81-3): entering Retake on a task is added to `ENTERING[TASK]` with `version.update`, the right that sends a version back in Dailies. It applies to every caller and every way in (`PATCH`, `bulk-status`); the Dailies decision and `reopen` already require more. System moves (`enforce=False`) are untouched. Nobody but the artist loses anything in the seed.
4. **Not changed:** approving (`task.approve`), leads, supervisors and administrators, custom roles that hold `task.create`, the status map itself.
5. **Frontend:** the task status menu offers only what the caller may set (no Retake without `version.update`, no Approved without `task.approve`); edit, archive and bulk actions are hidden on others' tasks for a caller without `task.create`, and their own task's form offers the status only. My Work and the timer already move only one's own task.
6. **Docs:** decision D-57, contract C-113; the error code `not_your_task` in `docs/sync/00-backend-inventory.md`. No migration, no setting, no new permission code (with Q-81-1 = A).

**Questions.**
- **Q-81-1. Who may change any task?** A (recommended): **holders of `task.create`**, i.e. whoever may plan tasks; no new code, no migration. B: **a new code `task.manage`**, seeded to lead-artist, vfx-supervisor, production-admin and org-admin, with a data migration; more explicit, more to keep in step.
- **Q-81-2. What may an artist change on their own task?** A (recommended): **the status only**. B: **the status and the description.** C: **everything but assignee, reviewer, due date and estimate.**
- **Q-81-3. Who may send a task to Retake?** A (recommended): **holders of `version.update`**, the same people who send a version back in Dailies (leads, supervisors, administrators). B: **holders of `task.approve` only**; leads would then send back only through Dailies.

**Why not in the frontend.** Hiding buttons does not stop a request: any artist with a token, or later a personal access token from a DCC panel, can call the API. The check has to be where the write happens.

**Tests.**
- Each route of change 1 refuses another person's task for an artist and accepts it for a lead; bulk routes report `not_permitted` for those rows and move the rest.
- Change 2: an artist's own task accepts `status` and refuses `due_date`, `assignee`, `reviewer`, `title`; archive and restore are refused.
- Change 3: Retake by `PATCH` and `bulk-status` is refused without `version.update` (own task too) and accepted with it; the Dailies decision, `reopen` and the CR-76 sync still send back.
- Unchanged: the artist's Not Started → In Progress → Pending Review and Retake → In Progress on their own task, `submit`, time logs; the existing CR-71/72/76 suites.
- The capture tool above run again (the expected answers flip), the frontend gates, mutation checks and the My Work live smoke.

**Risk.** Low to medium. A studio whose custom role relies on `task.update` alone to edit other people's tasks loses that until the role gets `task.create`; the seed has no such role.

### CR-82: a task names the folder its artist works in (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-10 with the recommended answers (Q-82-1 = A, Q-82-2 = A, Q-82-3 = A). Built on `feature/task-context`. **Applied** there (D-58, C-114; `docs/sync/backend-cr-82-verification.md`). Beyond the text above: external (vendor and client) members read neither the project's work folder nor a task's `work_path` (they work on their own storage); one field without the other is refused; a stored root retired later survives other writes, its tasks show no folder; `work_path` is left out of every response but `GET tasks/{id}/` (lists, writes, `reopen`, bulk routes).

**Problem.** An artist who opens a task learns what to do and by when, but not where on studio storage to work. Every studio has a convention (`/mnt/projects/<project>/<sequence>/<shot>/<department>`), and today the artist has to know it or ask. This is the third piece of the artist's "what you need" panel (A3); the plates and the approved upstream versions are already served (Phase 1, frontend only).

**Evidence** (captured on the test database, 2026-12-10, `docs/sync/tools/test_capture_work_path.py` → `docs/sync/samples/production/_work_path_cr82.json`; a seeded `artist` assigned a Compositing task on shot `WRK_SH0010`):
- `GET tasks/{id}/` as the artist: 200, and no field names a folder or path.
- `GET projects/{id}/` as the artist: the review folder (`review_source_root`, `review_source_folder`) is left out (Q-RP-86); the administrator sees it. It is the folder the server reads review renders from, not a work folder.
- `GET publishing/storage-roots/` as the artist: 200, each root with `linux_path`, `windows_path`, `mac_path`. The roots are readable; nothing says which folder under them belongs to a task.
- `GET publishing/path-templates/` as the artist: 200, empty. Those templates place *published* files (by file type and role), not a work folder.

**Change.**
- **`Project`** gains `work_root` (a storage root's code, as `review_source_root`) and `work_folder` (a relative pattern), both blank by default, which means off. Migration `production.0023`. They are set with the rest of the project by holders of `project.update`, and validated on write:
  - the root must be an active storage root;
  - the pattern uses the publishing pattern language (`apps/publishing/domain/templates.py`), limited to its code tokens: `{project}`, `{episode}`, `{sequence}`, `{shot}`, `{asset}`, `{asset_type}`, `{task}`, `{department}`;
  - the pattern must be a safe relative folder (no `..`, no leading `/`), checked as the review folder is.
- **`GET tasks/{id}/`** adds `work_path`: `{"linux": …, "windows": …, "mac": …}`, the root's three paths joined with the rendered pattern, an empty string for an OS the root has no path for. It is `null` when the project has no work folder, or when the task lacks a value a token needs (for example `{shot}` on an asset task). It is not added to lists, to keep them cheap.
- Anyone who can open the task reads it, artists included. Unlike the review folder, this is the folder they are meant to use.
- Production reaches the roots and the pattern language through a provider (as `core.attachment_records`, X-05), not by importing publishing.
- **Not in scope:** the server does not create, check or list the folder on disk; DCC tools do that.

**Questions.**
- **Q-82-1. Where does the pattern live?** A (recommended): **per project**, on the project settings form beside the review folder. B: **per project, with a studio-wide default** in Settings that a project may override. That suits studios with one convention, and adds a settings field and a fallback rule.
- **Q-82-2. One folder per task, or per task type too?** A (recommended): **one pattern per project**; `{department}` and `{task}` tell tasks apart. B: **a pattern per task type** (comp and anim work in different trees), a small table like the default reviewers (CR-75).
- **Q-82-3. Upstream versions for department-limited artists.** A member limited to one department sees only that department's versions, so a comp artist limited to Comp does not see the approved animation on their shot. A (recommended): **leave visibility as it is** in this CR. B: **also let such a member see the Approved versions on the shots and assets they have a task on**; a visibility change in `internal_scope`, with its own decision.

**Why not in the frontend.** The pattern has to be stored somewhere every artist reads, and set by someone allowed to; the frontend has no such place. The server also fills it from the task's shot, sequence and episode codes, which a list response does not carry.

**Tests.** Pattern validation (unknown token, a width token, `..`, absolute path, inactive root); `work_path` per OS, including a root with only a Linux path; `null` when off and when a token has no value; an artist reads it on their task; the project settings round trip; a project write naming the fields without `project.update` is refused; no change to list responses.

**Risk.** Low: two optional fields, off by default. A path is only as right as the pattern a producer types.

### CR-83: sorting by priority puts the most urgent first (**fix**, **APPLIED**)

**Approved** by the owner on 2026-12-10 with the recommended answers (Q-83-1 = A: most urgent first; Q-83-2 = A: tasks and project notes). Built on `feature/board-drop-submit` and **applied** there (D-59, C-115; `docs/sync/backend-cr-83-verification.md`). As proposed; the project activity list, which shares the scoped list code, keeps DRF's ordering.

**Problem.** Sorting tasks by Priority (the Tasks table's Priority column, My Work's Sort by Priority) gives Critical, High, **Low**, Medium: the server orders the text alphabetically. An artist sorting by priority to see what is most urgent finds Low tasks above Medium ones. Project notes carry the same four priorities and the same `ordering=priority`.

**Evidence** (captured on the test database, 2026-12-10, `docs/sync/tools/test_capture_priority_order.py` → `docs/sync/samples/production/_priority_order_cr83.json`; an artist's four tasks and four project notes, one per priority, made in the order Low, Critical, Medium, High):
- `GET tasks/?assignee_id=…&ordering=priority` as the artist: Critical, High, Low, Medium; `ordering=-priority`: Medium, Low, High, Critical.
- `GET /api/organizations/projects/{id}/notes/?ordering=priority`: Critical, High, Low, Medium; `-priority`: Medium, Low, High, Critical.
- `apps/production/api/viewsets/task.py` lists `priority` in `ordering_fields` (DRF's `OrderingFilter`, a plain `order_by("priority")` on the `CharField`); `api/views/project_notes.py` likewise (`ordering_fields=("created_at", "priority", "status")`). `TaskPriority` (`constants/task.py`) is Critical, High, Medium, Low.

**Change.**
- `ordering=priority` orders by urgency: **Critical, High, Medium, Low**; `-priority` the reverse. The value stays the same text in requests and responses; only the order changes. A priority outside the four (none can be written today) sorts last.
- Done with a rank annotation (`Case`/`When` over `TaskPriority`, in its declared order) that the ordering uses in place of the text, in a production ordering backend for the task list and the notes routes; the order within one priority is the route's next term or its default, as now.
- Not in scope: no model, migration, setting or permission change; filtering by priority is unchanged.

**Questions.**
- **Q-83-1. Which way is `ordering=priority`?** A (recommended): **most urgent first** (Critical, High, Medium, Low), so the first click on Priority, which today starts with Critical, still does; `-priority` puts Low first. B: least urgent first (Low up to Critical), as a number would sort.
- **Q-83-2. Which routes?** A (recommended): **the task list and the project notes routes**, the two that order by this vocabulary. B: tasks only.

**Why not in the frontend.** Lists are paginated (My Work and the Tasks table ask the server for one page in order); the frontend cannot sort rows it has not received, and re-sorting a page would disagree with the next one.

**Tests.** Tasks and notes, `priority` and `-priority`, one per priority made out of order; a tie keeps the route's next ordering term; combined with another term (`priority,due_date`); filtering by priority unchanged; an unknown ordering term still ignored.

**Risk.** Low: an order change on two routes, no data change. Anything relying on the alphabetical order (none found in the frontend, which only sends the parameter) would see the new one.

### CR-84: Submit for review finds the newest render on studio storage (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-10 with the recommended answers (Q-84-1 = A: a pattern under the review folder; Q-84-2 = A: the latest modification time; Q-84-3 = A: the newest filled in, up to 9 more to pick). Built on `feature/newest-render` and **applied** there (D-60, C-116; `docs/sync/backend-cr-84-verification.md`). As proposed, with these details: a folder reached through a symbolic link is never entered, and a linked file is kept only when it resolves inside the root's mount; another caller's 403 is `not_your_task` with its own sentence; the render folder is trimmed of spaces and slashes as the work folder is.

**Problem.** Submit for review's **On studio storage** tab (CR-77) asks the artist to type the path of their render relative to the project's review folder, and a frame range for a sequence. The artist cannot see that folder (Q-RP-86: only those who may change the project read it), so they type a path they have to know by heart, such as `WRK_SQ010/WRK_SH0010/Compositing/v002/wrk_sh0010_comp_v002.%04d.exr` with 1001 to 1048. A typo is a refusal or the wrong render. The server can read the folder (its root is in `PUBLISHING_STORAGE_MOUNTS`), but no route lists anything.

**Evidence** (captured on the test database, 2026-12-10, `docs/sync/tools/test_capture_newest_render.py` → `docs/sync/samples/production/_newest_render_cr84.json`; a project whose review folder, root `STUDIO` on a temporary directory, holds under `WRK_SQ010/WRK_SH0010/Compositing` an older movie `v001/wrk_sh0010_comp_v001.mov` and a newer sequence `v002/wrk_sh0010_comp_v002.1001-1048.exr` of the artist's Compositing task):
- `GET tasks/{id}/` as the artist: 200, nothing about renders.
- `GET projects/{id}/` as the artist: the review folder is left out (Q-RP-86).
- `GET publishing/storage-roots/` as the artist: 200, the roots and their OS paths, nothing under them.
- `GET tasks/{id}/renders/`: 404. The only directory reads on the server are the worker's (`review_media.py`: the frames of an upload, the links it makes); no route lists a folder.

**Change.**
- **`Project.render_folder`** (blank = off, migration `production.0024`): where under the review folder a task's renders lie, a pattern of codes in the publishing pattern language, checked as CR-82's work folder is (`{project}`, `{episode}`, `{sequence}`, `{shot}`, `{asset}`, `{asset_type}`, `{task}`, `{department}`; no `{version}` or `{frame}`; a safe relative folder), for example `{sequence}/{shot}/{department}`. Set with `project.update` and shown only beside the review folder, to the same people (Q-RP-86).
- **`GET tasks/{id}/renders/`**, for the task's assignee with the rights to submit (`task.update` and `version.create`, as `POST tasks/{id}/submit/`; another caller 403 `not_your_task`, as submit's). The server fills the pattern with the task's codes and reads that folder and the folders below it, at most 3 levels and 2,000 entries. It keeps what the worker can make a review copy from (movies, stills, and frames of the sequence formats, grouped into one sequence per name pattern with its first and last frame, the count, and the frames missing in between) and answers the newest first, at most 10:
  `{"renders": [{"path", "name", "kind": "movie" | "still" | "sequence", "first_frame", "last_frame", "frames", "missing", "modified_at"}], "available": true, "truncated": false}`.
  `path` is relative to the review folder, exactly what submit takes (with `%04d` for a sequence). The folder itself, the root's mount and any server path never appear; a folder that does not exist answers no renders. `available: false` with no renders when review media is off, the project has no review folder or render folder, its root is not read, or a code of the pattern is missing on the task.
- **Frontend:** the On studio storage tab asks the route when it opens, fills in the newest render's path and range, and offers the others in a list; typing a path stays.
- Not in scope: nothing is read from the files (no probing), nothing is registered or copied before the artist submits, and nothing happens on its own (Q-RP-85).

**Questions.**
- **Q-84-1. Where does the server look?** A (recommended): **a pattern per project under the review folder** (`render_folder`, as above). B: search the whole review folder for file names containing the task's or shot's code: no setting, but unbounded on a large show and easily wrong (`SH0010` inside `SH00100`). C: CR-82's work folder: only when its root is one the servers read, and work folders hold scenes and caches as well as renders.
- **Q-84-2. Which is newest?** A (recommended): **the latest modification time** (a sequence's is its newest frame's). B: the highest version number in the name (`v003`), then the time: closer to how artists name renders, but guessed from names.
- **Q-84-3. How many are offered?** A (recommended): **the newest filled in, up to 9 more to choose from.** B: the newest only.

**Why not in the frontend.** The browser cannot read studio storage, and the artist may not know the review folder (Q-RP-86); only the server can look, and only it can keep the answer inside the folder.

**Tests.** The pattern's checks and its gating with the review folder; the listing: newest first, movies, stills and sequences (range, count, missing frames), files the worker cannot read left out, the 3-level and 2,000-entry limits (`truncated`), at most 10; a folder that does not exist; `available: false` for each cause; another caller 403; no server path or folder name in any answer, including refusals; a symbolic link leading out of the root is not followed.

**Risk.** Medium: the first request that reads a directory on studio storage. It is bounded (one task's folder, 3 levels, 2,000 entries, no file read), read-only, and keeps the review folder's rule that no directory is named.

### CR-85: a daily summary of your work (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-10 with the recommended answers (Q-85-1 = A: an opt-in e-mail; Q-85-2 = A: codes and counts; Q-85-3 = A: working days from 08:00 in the studio's time zone; Q-85-4 = A: the full morning view). Built on `feature/daily-summary` and **applied** there (D-61, C-117; `docs/sync/backend-cr-85-verification.md`). As proposed, with these details:
- the field is `summary_at`, a time, so it also starts the next window;
- working days follow the default work calendar (its weekdays and holidays);
- "due" leaves out Pending Review;
- a due task carries its `id`;
- there is no "mail not configured" state; a failed send retries the next hour;
- the frontend shows the summary as My Work's Today card.

**Problem.** Step B6b of the artist workflow. Desktop notices (B6a) reach a person only while StudioHub is open in a tab. Someone who starts the day without it has no single place that says what happened overnight and what is due. To find out, they open My Work (one request per status, sorted by due date: the task list has no due-date filter), the inbox, and for a reviewer the Dailies queue. Nothing reaches them before they open StudioHub: the inbox is in-app only by decision (Q-RP-7 = A, "no e-mail, so no new outward channel").

**Evidence** (captured on the test database, 2026-12-10, `docs/sync/tools/test_capture_daily_summary.py` → `docs/sync/samples/notifications/_daily_summary_cr85.json`; the artist's version sent back with a note, a second task due today, the resubmitted version waiting for the supervisor):
- `GET notifications/?unread=true` as the artist: the version's move to Retake.
- `GET tasks/?assignee_id=<artist>&status=In Progress&ordering=due_date`: the task due today, found by sorting; there is no due-date filter.
- `GET versions/?to_review=mine` as the supervisor: the version waiting.
- `GET notifications/preferences/`: 18 kinds to mute, nothing to turn on, no e-mail.
- `GET notifications/summary/`: 404.
- Beat (`config/settings/components/celery.py`) runs the hourly milestone reminders and the purges; no summary. Mail is sent only by identity (password reset, security alerts) through `MAILERS`.

**Change** (with the recommended answers):
- **`NotificationPreference.daily_summary`** (bool, off) and **`summary_sent_on`** (date, null); migration `notifications.0005`. `GET`/`PUT notifications/preferences/` gain `daily_summary`. Each person turns it on for themselves on the notifications page.
- **`NotificationSummaryService.build(user, today)`**, read-only, only what the person may open now (the inbox's and the selectors' usual narrowing). It returns `{"came_back": [...], "notes": n, "due": [...], "to_review": n}`:
  - **came back:** their unread `task_status`/`version_status` rows moved to Retake or Approved since the last summary, or the last 24 hours (code, project code, status).
  - **notes:** the count of their unread note rows.
  - **due:** their open tasks (not Approved, Completed or Archived) due by today, overdue first (code, project code, due date).
  - **to review:** the count of versions waiting for their review (`to_review=mine`).
- **`GET notifications/summary/`**: that answer for the caller, so the frontend can show the same thing as a "Today" card on My Work.
- **`notifications.daily_summary`**, beat, hourly. Each run reads the studio's local time (the default work calendar's time zone, as the milestone reminders do). On a working day at 08:00 or later, it sends each person who turned the summary on and has `summary_sent_on` before today one message, then sets `summary_sent_on`. A person with nothing in any section gets nothing. Active, undeleted users only. One person's failure is logged and skipped.
- **The message** (Q-85-1): an e-mail through `MAILERS`, plain text: subject `StudioHub: 2 back, 1 due today`, one line per item, and a link to My Work (`FRONTEND_BASE_URL`, as the password reset links). The send is skipped when mail is not configured, and the "Today" card still works.
- D-61 (it amends Q-RP-7 for this one opt-in message) and C-117.

**Questions.**
- **Q-85-1. How does it reach the person?** A (recommended): **an e-mail they turn on themselves**, off by default. That reverses Q-RP-7 for this one message: it is the only way to reach someone who has not opened StudioHub. B: an inbox row each morning (a `daily_summary` kind), announced by desktop notices when they are on: no outward channel, but it reaches only people already in StudioHub. C: both.
- **Q-85-2. What does the e-mail name?** A (recommended): **task, version and project codes, statuses, due dates and counts**, never note text, names of people or client names. B: counts and a link only, so nothing about the work leaves the studio.
- **Q-85-3. When?** A (recommended): **working days (Monday to Friday) from 08:00 in the studio's time zone, nothing when empty.** B: every day at 08:00. C: each person picks the hour (one more field).
- **Q-85-4. What is in it?** A (recommended): **what came back (Retake, Approved), unread notes, tasks due today or overdue, and versions waiting for your review.** B: only what came back.

**Why not in the frontend.** The frontend can draw a "Today" card from existing routes. But reaching someone who has not opened StudioHub needs the server to send something on a schedule, and only the server knows when the studio's morning is.

**Tests.** The sections, each in the person's reach only (another project's task, a deleted project's, a version they cannot see); the since-last-summary window; overdue first; nothing sent when empty; once per day across hourly runs; weekends; the studio's time zone; off by default and per person; inactive or deleted users; mail not configured; the e-mail's text (codes only, no note text, no people's names); `GET notifications/summary/` for the caller only; the preference round trip.

**Risk.** Medium: the first message StudioHub sends about work, and an amendment of Q-RP-7. It is opt-in per person, has no content beyond codes and counts (Q-85-2 A), goes through the configured mailer, and runs at most once a day per person.

### CR-86: a lead passes checked work to the supervisor, recorded on the version (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-11 with the recommended answers: Q-86-1 = A (the project's supervisor unless the lead names another approver), Q-86-2 = A (an open project note on the task), Q-86-3 = A (the check is information). **Applied** on `feature/lead-check` (D-62, C-118; `docs/sync/backend-cr-86-87-verification.md`).

Step L2 of the lead and supervisor workflow. Owner's decision of 2026-12-11: the lead's check is **recorded on the version**.

**Problem.** A lead may send a version back or tell the artist to keep going, but not approve it (CR-72 Q-72-1 = A, CR-71). Q-72-1 assumed that a version the lead likes "stays in the supervisor's queue". But that queue is `versions/?to_review=mine`, the versions of tasks whose **reviewer** is the caller, and a task reviewed by a lead (CR-75's rule for its type) never reaches the supervisor. The lead can change the task's reviewer to the supervisor, and the version then shows up in the supervisor's queue. But the version keeps no record that anyone looked at it. The supervisor cannot tell checked work from unchecked work, and nobody is told the work is waiting for them.

**Evidence** (captured on the test database, 2026-12-11, `docs/sync/tools/test_capture_lead_check.py` → `docs/sync/samples/production/_lead_check_cr86_87.json`; the artist's Animation task, reviewed by the lead, is submitted):
- `GET versions/{id}/` as the lead: 200, Pending Review. None of its 44 fields names a check or the person who checked it.
- `POST versions/{id}/decision/ {"decision": "approve"}` as the lead: 403 `transition_not_permitted`, "Approving a version with a task requires task.approve."
- `PATCH tasks/{id}/ {"reviewer": <supervisor>}` as the lead: 200. The version reads the same as before.
- `GET versions/?to_review=mine` as the supervisor: the version is listed (count 1), with no sign that the lead passed it on.

**Change.**
- **`Version.checked_by`** (user, null) and **`checked_at`** (datetime, null); migration `production.0025`. Responses carry `checked_by_id`, `checked_by_name` and `checked_at`. The names are neutral: they record who passed the work on, whatever their role.
- **`POST versions/{id}/check/`**, body `{"note"?: str, "frame_number"?: int, "reviewer_id"?: uuid}`. It needs `version.update`, the right a decision needs, and the version's task in the caller's reach. It is refused in these cases:
  - 409: the version is not Pending Review, or it is already checked;
  - 400: it is not the task's newest version;
  - 403: the caller is the version's artist or the task's assignee (nobody checks their own work, D-47).

  In one transaction it:
  1. sets `checked_by` and `checked_at`;
  2. sets the task's reviewer to `reviewer_id`, or by default to the project's supervisor. The person must hold `task.approve`, be an active internal member and see the task (CR-75's rules for a reviewer); otherwise 400 `no_approver`;
  3. adds the note, if there is one, as an open project note on the task (as a decision's note, with its frame);
  4. tells the new reviewer with an inbox row of a new kind, `version_checked` ("Work was passed to you for approval"), addressed by name and so not mutable (C-RP-30).
- **`GET versions/?checked=true|false`**, so the supervisor can take checked work first.
- A check stays on the version whatever is decided later. A new version starts unchecked.
- **Frontend:** a **Pass to supervisor** button on Dailies and the version page, for people who may decide but not approve. "Checked by" is shown on the version, on Dailies and in the supervisor's queue.

**Questions.**
- **Q-86-1. Who receives the work?** A (recommended): **the project's supervisor, unless the lead picks someone else** who may approve (`reviewer_id`). B: always the project's supervisor.
- **Q-86-2. Where does the lead's note go?** A (recommended): **an open project note on the task**, as a decision's note, so the artist reads it too. B: a text field on the version, which only reviewers read.
- **Q-86-3. Must the supervisor wait for the check?** A (recommended): **no.** The check is information, and a supervisor may still approve unchecked work. B: a version whose task a lead reviewed cannot be approved until it is checked.

**Why not in the frontend.** The frontend can already change the reviewer. But a record on the version that survives later changes, and a notice to the new reviewer, need the server.

**Tests.** The check, its fields, and the reviewer change in one transaction. Each refusal: not Pending Review, already checked, not the newest version, your own work, a task out of reach, a reviewer who cannot approve, no supervisor. The note becomes a project note with its frame. One `version_checked` row, which cannot be muted. `?checked=` filters. A new version starts unchecked. A decision after the check leaves it in place.

**Risk.** Low. One new route and two nullable columns. It changes nothing a decision does.

### CR-87: approving and reopening a shot is the supervisor's, and only once its tasks are approved (**fix**, **APPLIED**)

**Approved** by the owner on 2026-12-11. **Applied** on `feature/lead-check` (D-63, C-119; `docs/sync/backend-cr-86-87-verification.md`). Settled while building: the task check sits in `StatusService.transition_status`, so a `PATCH` of the shot's status to Approved is held back as the approve route is; system moves (`enforce=False`) are not.

Owner's decision of 2026-12-11: take the recommended fix.

**Problem.** `ShotService.approve_shot` is the supervisor's approval: it moves the shot to Approved, sets `supervisor_approved`, and marks every pipeline step Approved. The seeded **lead-artist** role holds `shot.approve` (CR-76's seeding note), so a lead can approve a shot even though they may not approve its tasks (CR-71, D-47). The shot then claims a supervisor approved it and that every step is done. The same code reopens an approved shot (CR-76), so a lead can also undo a supervisor's sign-off. And nothing checks the shot's tasks: a shot whose tasks are still being worked on is approved all the same.

**Evidence** (same capture, `_lead_check_cr86_87.json`; shot `LCK_SH010` has Animation in Pending Review and Compositing In Progress):
- `PATCH shots/{id}/ {"status": "Pending Review"}` then `POST shots/{id}/approve/` as the lead: 200. The shot is Approved with `supervisor_approved: true`, and its pipeline reads `animation`, `comp`, `fx`, `layout` and `lighting` all Approved.
- `GET tasks/?entity_id=<shot>` after that: Animation Pending Review, Compositing In Progress.
- `POST shots/{id}/reopen/ {"reason": …}` as the lead, on a shot the supervisor approved: 200. The shot is in Retake and `supervisor_approved` is false.

**Change.**
- **Seeding:** `shot.approve` leaves `PRODUCTION_LEAD_PERMISSIONS`, and `WITHDRAWN_GRANTS["lead-artist"]` gains `("shot.approve",)`, so a lead-artist role seeded before this change loses it on the next `init_platform` run, as CR-53 did for artists. The supervisor, production admin, org admin and platform admin keep it. Leads keep `shot.update`.
- **`approve_shot`** refuses with 409 `tasks_open` while any live task of the shot (not deleted, not archived) is not Approved, and names up to 10 of their codes: "Approve these tasks first: LCK_SH010_ANIM, LCK_SH010_COMP." A shot with no live task can still be approved.
- D-63 replaces D-52's note that leads may approve and reopen shots. The pre-deploy checklist says to run `init_platform`.
- **Frontend:** Approve shot and Reopen already follow `shot.approve`, so they disappear for leads. On a refused approval the shot page shows the server's sentence. The role smoke spec and the role matrix sample follow `init_platform`.

**Questions.** None: the owner took the recommendation (no `shot.approve` for leads, and approval waits for the tasks).

**Why not in the frontend.** Hiding the button leaves the right on the role, and the route still answers 200 to a script.

**Tests.** A lead's approve and reopen are 403 after `init_platform`, and an earlier-seeded role loses the right (the withdrawn grant). The supervisor's approval succeeds when every live task is Approved, and gets 409 `tasks_open` with the codes otherwise. Archived and deleted tasks do not count. A shot without tasks can be approved. The cached permission is cleared.

**Risk.** Medium: it takes access away from leads. A studio where leads close shots moves that to supervisors. Scripts that approve shots with tasks still open get a 409.

### CR-88: a lead approves the team's time in one action (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-11 with the recommended answers (Q-88-1, Q-88-2 and Q-88-3 = A).

**Applied** on `feature/lead-roadmap` (D-64, C-120): `TimelogService.bulk_approve`, the event `TimeApproved`, the kind `time_approved` (migration `notifications.0007`); the Time logs page's Approve and "Logged from" filter. Verification: `docs/sync/backend-cr-88-91-verification.md`.

Step L3 of the lead and supervisor workflow.

**Problem.** A lead approves time one log at a time: `POST timelogs/{id}/approve/` per row, from the Time logs page. A team of five logging a line a day is 25 requests and 25 clicks every week. And the person whose time was approved is not told.

**Evidence** (captured on the test database, 2026-12-11, `docs/sync/tools/test_capture_lead_roadmap.py` → `docs/sync/samples/production/_lead_roadmap_cr88_91.json`; Ana and Ben log three days each in the week of 2026-12-14, the lead one line of their own):
- `GET timelogs/?project&status=Submitted&start_date&end_date` as the lead: 7 rows.
- `POST timelogs/{id}/approve/`: 200, one row.
- `POST timelogs/{id}/approve/` on the lead's own line: 403 `separation_of_duties`, "You cannot approve a timelog you produced."
- `POST timelogs/bulk-approve/`: 405. The path is read as a time log id; there is no bulk route.
- `GET notifications/?unread=true` as Ana after her log was approved: nothing.

**Change.**
- **`POST timelogs/bulk-approve/`**, body `{"ids": [uuid, …]}`, at most 500 (CR-48's cap). It needs `timelog.approve`, as the single route does. Each log goes through `TimelogService.approve`, with its rules (Submitted only, not the caller's own, the first of two racing approvals wins), and only logs the caller may open are touched.
- The answer is `{"approved": [ids], "skipped": [{"id", "reason"}]}`. The reasons are `not_submitted`, `own_time` and `not_found` (out of reach or deleted). A log that is skipped never stops the others (Q-88-1).
- One inbox row per person whose time was approved, of a new kind `time_approved` ("Your time was approved"): "3 logs, 24 h, approved by Lead", mutable (Q-88-3).
- **Frontend:** on the Time logs page, a selection column and an **Approve selected** action, plus **Approve the week** for a lead's filter (person, week, Submitted). The skipped logs are listed with their reasons.

**Questions.**
- **Q-88-1. One log can't be approved: what happens to the rest?** A (recommended): **approve the others, and list the skipped ones with a reason**. The lead's own line or a log someone else just rejected shouldn't hold up the team's week. B: all or nothing (CR-48's rule for bulk writes), refused with the logs that blocked it.
- **Q-88-2. Reject in bulk too?** A (recommended): **no.** A rejection needs a reason that fits the log, so rejecting stays one by one. B: `bulk-reject` with one reason for every log.
- **Q-88-3. Is the person told?** A (recommended): **one row per person per action**, mutable, never one per log. B: no notice, as today.

**Why not in the frontend.** The frontend could loop over the single route, 25 requests a week. But there would be no single answer saying what was skipped and why, and no single notice per person.

**Tests.** Approves only Submitted logs in the caller's reach. The caller's own log is skipped as `own_time`. An already approved or rejected log is `not_submitted`. A log from another project out of reach, or deleted, is `not_found`. Over 500 ids is 400, and so are duplicate ids. Without `timelog.approve`, 403. A racing single approval wins once. One `time_approved` row per person, which can be muted. The status history has one row per log.

**Risk.** Low. One new route, built on the existing service, so every rule of a single approval holds. One new notification kind.

### CR-89: work that needs attention (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-11 with the recommended answers (Q-89-1, Q-89-2 and Q-89-3 = A).

**Applied** on `feature/lead-roadmap` (D-65, C-121): `AttentionSelector`, `GET projects/{id}/attention/`; the Needs attention page `/attention`. Verification: `docs/sync/backend-cr-88-91-verification.md`.

Step S1 of the lead and supervisor workflow.

**Problem.** Nothing lists work at risk. A supervisor finds versions waiting too long, tasks sent back again and again, and overdue work before a milestone by opening the Dailies queue, each task's history and the tasks list sorted by due date, one project at a time. The dashboard counts overdue tasks but doesn't list them, and doesn't count retakes at all.

**Evidence** (same capture; Ana's Animation task is sent back three times, Ben's Compositing task is three days overdue, a Turnover milestone is in four days):
- `GET tasks/{id}/status-history/`: 7 rows for Animation, three of them Retake. One request per task, and nothing counts them.
- `GET versions/?project&status=Pending Review&ordering=created_at`: the waiting version. It has a `created_at` but no time it entered review, and no filter by age.
- `GET tasks/?project&ordering=due_date`: the overdue task can be found only by sorting. There is no due-date filter.
- `GET scheduling/milestones/?project_id`: the milestone, with no link to tasks.
- `GET projects/{id}/dashboard/`: an `overdue` count, no list, no retakes.
- `GET projects/{id}/attention/`: 404.

**Change.**
- **`GET projects/{id}/attention/`**, read-only, for anyone who may read the project's tasks, and only the tasks and versions in their reach (a lead narrowed to a department sees that department's). It returns three lists, each at most 50 rows with a total:
  - **`waiting`**: Pending Review versions of live tasks waiting more than `waiting_days` (default 3), oldest first: code, task, reviewer, artist and `waiting_since`. `waiting_since` is when the version reached Pending Review, from the status history, or else its `created_at`.
  - **`retakes`**: live, unapproved tasks sent to Retake at least `retakes` times (default 3), counted from `StatusHistory` (`to_status = Retake`, restores not counted, as CR-69 counts): code, shot or asset, assignee, count, last retake.
  - **`overdue`**: tasks past their due date in a working status (Not Started, In Progress, Retake), overdue first: code, assignee, due date, days late.
- Beside the lists, **`next_milestone`** (name, due date): the project's next open milestone, so the page can say "3 overdue tasks, Turnover in 4 days".
- `waiting_days` and `retakes` are query parameters, from 1 to 30 (Q-89-1).
- **Frontend:** a **Needs attention** page (`/attention`) with the three lists and the project picker, linked from My Team and the sidebar, for holders of `task.view` with `version.view`.

**Questions.**
- **Q-89-1. Where are the limits set?** A (recommended): **defaults of 3 days and 3 retakes, changeable per request**, so the page can offer a choice without a setting. B: one studio setting under Settings.
- **Q-89-2. Retakes per task or per shot?** A (recommended): **per task**, as each task is someone's work and the list says who. B: per shot, summing its tasks.
- **Q-89-3. Overdue near a milestone:** milestones are not linked to tasks. A (recommended): **list every overdue task and show the next milestone beside the list.** B: only tasks due before the next milestone, which needs a milestone to be set.

**Why not in the frontend.** The retake counts need every task's status history: one request per task, hundreds on a show. And the age of a waiting version is in the status history, not the version. The server can read both in one query each.

**Tests.** Each list in the caller's reach only (another project, a department narrowing, a deleted project, an archived task). The limits and their bounds (0 and 31 are 400). `waiting_since` from the history, or `created_at` without one. A restore doesn't count as a retake, and an approved task leaves the list. Ordering, the 50-row cap with totals, the next milestone (none, completed, past). 404 for a project out of reach.

**Risk.** Low. Read-only, one new route, no model change.

### CR-90: one summary per Dailies session (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-11 with the recommended answers (Q-90-1, Q-90-2 and Q-90-3 = A).

**Applied** on `feature/lead-roadmap` (D-66, C-122): `production.SessionDecision` (migration `production.0026`), `SessionNotesService`, beat `production.send_session_notes`, the kind `dailies_notes` (migration `notifications.0007`); Dailies' Send notes to artists. Verification: `docs/sync/backend-cr-88-91-verification.md`.

Step S2 of the lead and supervisor workflow.

**Problem.** In a Dailies session the supervisor decides version after version from a playlist. Each decision writes its own notice to the artist (CR-72), and its note is a separate project note. An artist with three versions in a session gets three notices that arrive during the meeting, and has to piece together what was said from the inbox, the notes and each version.

**Evidence** (same capture; three of Ana's versions in the playlist RDM_THU, decided in turn: Retake with a note at frame 1012, Approve, Keep going with a note):
- `GET playlists/{id}/`: entries and share settings; no session, no state, nothing that says it was reviewed.
- Three `POST versions/{id}/decision/`: 200 each.
- `GET notifications/?unread=true` as Ana: 3 rows, `version_status` In Progress, Approved and Retake, one per decision. None says which session it came from, and none carries the note.
- `POST playlists/{id}/close/`: 404.

**Change.**
- **`POST versions/{id}/decision/`** takes an optional `playlist_id`, a playlist that lists the version. The decision itself is unchanged. The per-decision inbox rows for the artist (the version's and the task's) are held back and recorded as part of the session.
- **`POST playlists/{id}/send-notes/`** ends the session. It needs `version.update`, and is the person who decided or anyone who may update the playlist. It writes one inbox row per artist, of a new kind `dailies_notes` ("Notes from Dailies"), listing each of their versions with its decision, the note's text and its frame. The row is addressed by name and cannot be muted, as a decision is today. It answers how many people were told.
- **No notice is lost:** decisions held for an hour after the session's last one are sent the same way by an hourly beat job, `production.send_session_notes` (Q-90-2).
- A new table, `production.SessionDecision` (playlist, version, decision, note, actor, decided_at, sent_at), with a migration. The decisions stay in the status history as they are now.
- **Frontend:** Dailies opened from a playlist sends `playlist_id` with each decision, and shows **Send notes to artists** with the count waiting. The inbox and desktop notices (B6a, R1) show a `dailies_notes` row as one entry with its list.

**Questions.**
- **Q-90-1. Hold the decisions, or add a summary on top?** A (recommended): **hold them and send one summary per artist**, which is the step's point: fewer interruptions during the meeting and everything in one place. B: keep the per-decision notices and add the summary at the end. C: no new table: decisions carry `playlist_id` in their notices and the inbox groups them, but notices still arrive one by one.
- **Q-90-2. If nobody presses Send notes?** A (recommended): **sent automatically an hour after the session's last decision.** B: held until someone sends them.
- **Q-90-3. Who receives the summary?** A (recommended): **the version's artist and the task's assignee, once each**, as a decision notifies today. B: also the task's reviewer, when it isn't the person who decided.

**Why not in the frontend.** The frontend can't stop the server writing a notice per decision, and a summary sent when nobody presses the button needs the server's schedule.

**Tests.** A decision with `playlist_id` writes no per-decision row and records one held decision. A playlist that doesn't list the version is 400. Send notes writes one row per artist with every decision, the notes and the frames. Sending twice sends nothing new. The hourly job sends sessions idle for an hour, and only those. Without `playlist_id` nothing changes. Rows can't be muted. Parts of a split task (CR-72) are each listed. A later decision on the same version replaces the held one.

**Risk.** Medium. A new table and a beat job, and it changes when artists hear about decisions made in a session. Decisions without `playlist_id` behave as now.

### CR-91: the daily summary for leads and reviewers (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-11 with the recommended answers (Q-91-1, Q-91-2 and Q-91-3 = A).

**Applied** on `feature/lead-roadmap` (D-67, C-123): `NotificationSources.team_overdue` and `review_waiting`; the e-mail's "Late in your team" and the Today card. Verification: `docs/sync/backend-cr-88-91-verification.md`.

Step R2 of the lead and supervisor workflow. It extends CR-85.

**Problem.** The daily summary (CR-85) is about your own work: what came back, notes, your tasks due, and how many versions wait for your review. A lead's morning question is about the team, and the summary says nothing about it. A reviewer sees a count but not how long the oldest version has waited.

**Evidence** (same capture; Ben, on the lead's project, has a task three days overdue; one version waits for the supervisor):
- `GET notifications/summary/` as Ben: `due` lists his overdue task.
- The same as the lead: `{"came_back": [], "due": [], "notes": 0, "to_review": 0}`. Nothing about Ben's task.
- The same as the supervisor: `"to_review": 1`, with no age.
- `GET tasks/?project&status=In Progress&ordering=due_date` as the lead: the overdue task can be found only by reading the project's task list.

**Change.**
- `NotificationSummaryService.build` gains two sections, in the answer of `GET notifications/summary/` and in the e-mail.
- **`team_overdue`**: the overdue tasks (past due, in a working status) of the people the caller leads, up to 10 with a total: code, project code, assignee, due date. "The people the caller leads" is the same as My Team (L1): on each project where the caller holds `task.create`, their membership's department, or the whole project when the membership has no department (Q-91-1). The caller's own tasks stay in `due`.
- **`review_waiting`**: for the versions counted in `to_review`, `oldest_since` (when the oldest reached Pending Review, as CR-89 reads it) and `over_days`, how many have waited more than 2 days.
- An e-mail with only these sections is still sent: "nothing when empty" counts them too. The e-mail names codes and counts only (Q-85-2).
- The Today card on My Work, and on My Team, shows them.

**Questions.**
- **Q-91-1. Whose team?** A (recommended): **as My Team: on projects where you hold `task.create`, your department there, or the whole project without one.** B: only projects where you are the supervisor or hold `task.approve`.
- **Q-91-2. Names in the e-mail?** Q-85-2 keeps people's names out. A (recommended): **codes and due dates only, no assignee names, in the e-mail**; the Today card shows the names. B: assignee names in the e-mail too, amending Q-85-2.
- **Q-91-3. Who gets it?** A (recommended): **everyone who turned the summary on.** The sections are empty, and left out, for people who lead nobody. B: a separate switch for the team sections.

**Why not in the frontend.** The Today card could add team figures from the tasks list. But the e-mail is written on the server, and reaching a lead before they open StudioHub is the summary's point.

**Tests.** The team is the caller's department on a project where they hold `task.create`, or the whole project without a department. Nothing for an artist. Another department's tasks are not counted, nor another project's, nor a deleted project's. The caller's own tasks are not repeated. The 10-row cap with a total. `oldest_since` from the history. `over_days`. "Nothing when empty" counts the new sections. The e-mail has no names of people.

**Risk.** Low. Read-only additions to an existing summary, and opt-in as before.

### CR-92: a department lead sees who in their department is on the project (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-11 with the recommended answers: Q-92-1 = A (only the active, internal members who share the narrowing), Q-92-2 = A (any narrowed internal member with `project.view`). **Applied** on `feature/department-team` (D-68, C-124; ADR-0033 amended; `docs/sync/backend-cr-92-verification.md`). Settled while building: a narrowed member asking to add a member without `project.update` gets 403 from the permission check before the project check's 404, as any member does.

A follow-up to My Team (L1, frontend only, v4.44.0), from its verification's "Open, for the owner" (`docs/sync/my-team-verification.md`).

**Problem.** My Team shows a lead their department's open work person by person, and the people in the department who have **no** open task ("Free"), so the lead knows whom to give work to. "Free" is worked out from `GET projects/{id}/members/`. A lead whose membership names a department is the usual case. But that membership is *narrowed* (ADR-0033 D2, `selectors/internal_scope.py`), and the members route needs whole-project access (`ProjectScopeMixin` with `user_has_full_project_access`: an internal membership with no show and no department). The route answers such a lead 404, as for a project that doesn't exist. So My Team never asks, and tells these leads that nobody can be listed as free. Only a lead whose membership covers the whole project sees who is free.

**Evidence** (captured on the test database, `docs/sync/tools/test_capture_my_team.py` → `docs/sync/samples/production/_my_team_flow.json`; project `TEAM` has Ana and Ben in Animation and Cara in Compositing, all active and internal):
- The lead's `/auth/me` membership on `TEAM` names `department: "Animation"`.
- `GET /api/organizations/projects/{id}/members/` as that lead: **404** `not_found`, "Project … not found."
- The same request as Lena, a lead whose membership names no department: 200, every member with their department.
- The lead's plain task list is already narrowed to Animation and names the assignees of those tasks. Someone in Animation with no open task appears in no list the lead can read.

**Change.**
- **`GET projects/{id}/members/`** also answers an internal member whose membership on the project is narrowed (names a department, or is bound to a show) and who holds `project.view`, the right the route already asks for. Such a caller gets only the **active, internal members who share their narrowing**:
  - the same department, matched by `department` (case ignored) or `department_id`, as `internal_scope` matches a task's department (`department_tasks`);
  - and the same show, when the caller's membership is bound to one;
  - never a vendor's or client's member (they have no team on My Team either).
- The rows and fields are the ones the route already returns. Nothing changes for a caller with whole-project access.
- Unchanged: an external (vendor or client) member still gets 404; adding a member (`POST`), and reading, changing or removing one by id (CR-37) still need whole-project access; the project's other whole-project views stay closed to narrowed members.
- `internal_scope`'s docstring says that members are narrowed this way for a narrowed caller. A new decision records it next to ADR-0033 D2.
- **Frontend:** My Team asks for the members on a department membership too, and shows Free for those leads. The note saying why nobody is listed as free goes.

**Questions.**
- **Q-92-1. Which members does a narrowed caller see?** A (recommended): **the active, internal members who share their department (and show)**, exactly what My Team needs and nothing more. B: every member of the project, as for a whole-project member. That would show a department lead the other departments and the vendors, which the narrowing hides elsewhere.
- **Q-92-2. Who gets it?** A (recommended): **any narrowed internal member with `project.view`**, artists included. They see the colleagues in their own department, whose names they already meet on their department's tasks. B: only holders of `task.create` (leads), with 404 for the rest as today.

**Why not in the frontend.** No route the lead can read lists the project's members. The task list names only people who have a task, and the studio directory (`people/`) lists the studio's people, not who is on this project. "Free" means exactly the department's members without an open task.

**Tests.** A department-narrowed lead gets 200 with only the active, internal members of their department, matched by name and by id, in any case. A show-bound member gets the members of their show, and with both, the members who match both. Inactive, deleted, vendor and client members are left out. A whole-project member and an administrator get the whole list, as before. An external member still gets 404. `POST` and the by-id routes still refuse a narrowed member. Without `project.view`, 403. Frontend: My Team lists Free for a department lead from the captured answer.

**Risk.** Low. Read-only, on one route, and limited to people the caller works beside. Nothing a whole-project member, an administrator or an external member sees changes.

### CR-93: My Reviews, one place for everything waiting for review (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-11: Q-93-1 = B (My department lists everything waiting in the department, passed on or not), Q-93-2 = A, Q-93-3 = A. **Applied** on `feature/my-reviews` (D-69, C-125; `docs/sync/backend-cr-93-verification.md`). Settled while building:
- `task_department` needs no `.strip()` and `to_review=none` no `task__isnull=False`: the form field strips the value, and a version without a task already fails the join on `task__is_deleted`. Both were found by mutation checks and left out.
- "Waiting" is the version's age (`created_at`, which Submit for review sets), not its time in Pending Review from the status history as on Needs attention.
- Dailies plays a queue of My Reviews through `?queue=` and `?start=`, so a decision moves on to the next version of that queue.
- **Not built in this step:** the sidebar count (the sidebar has no counts anywhere; the page's tabs carry them) and a playlist made from ticked rows.

Step 1 of the review routing the owner asked for on 2026-12-11. Step 2 (a lead per department, a CG and a VFX supervisor, routing by asset or shot, with a migration) is a later CR.

**Problem.** A version reaches a reviewer only through its task's `reviewer`. Dailies lists `GET versions/?to_review=mine`: Pending Review versions whose task names the caller as reviewer. Two kinds of waiting work never reach anyone:
- **Work with no reviewer.** Submitting fills an empty reviewer from the project's default reviewers, then its supervisor (CR-75). A project with neither leaves the task without one, and its versions are on nobody's Dailies. Nothing warns anyone.
- **A department's work, for its lead.** A lead checks their department's work before the supervisor sees it (CR-86). But they see only the tasks that name them as reviewer. The version list can't give a whole-project lead their department's waiting work: its `department` filter reads the *version's* `department`, and Submit for review (CR-72) leaves that empty. The task's department is the one that counts, as for the narrowing (`internal_scope.department_tasks`).

**Evidence** (the development stack, read on 2026-12-11; a capture on the test database follows with the build):
- 73 versions are in Pending Review. **70 of them have a task with no reviewer**, so no Dailies lists them. Project MUS has no supervisor and no default reviewer.
- `MUS_YELLOWWHEATFLOWERRESLOW_TEXTURING_V002`, submitted from My Work today: version `department` is `""`, and its task's is `"Texturing & Look Dev"`. Every version made by Submit for review is like this. The six Pending Review versions whose department differs from their task's are four submitted ones (empty) and two older ones whose task has none.
- `GET versions/?department=Texturing & Look Dev&status=Pending Review` therefore misses everything submitted from My Work.
- `VersionFilterSet.to_review` accepts only `mine` (Q-RP-110). There is no way to ask for Pending Review versions whose task has no reviewer.
- A version's response carries `task_code` and `task_title` but not the task's department or reviewer. A queue can't say who reviews a row, or group rows by department, without one task request per row.

**Change** (read-only; no model, migration or permission change):
- **`GET versions/?to_review=none`**: Pending Review versions on a live, not archived task with **no reviewer**. It is read as `to_review=mine` is (`filter_to_review`): inside the rows the caller already reads, combined with the other filters, search and ordering. Any other value is still a 400 on the field.
- **`GET versions/?task_department=<name>`**: versions whose task's `department` is `<name>`, case ignored, as `department_tasks` matches a task's department by name. A version without a task is never matched. The existing `department` filter, on the version's own field, is unchanged.
- **Version responses** gain three read-only fields, all from the task already joined for `task_code`:
  - `task_department` (`""` without a task);
  - `task_reviewer_id` and `task_reviewer_name` (`null` and `""` when there is no reviewer).

  They show only what whoever reads the version can already read on its task.
- **Frontend: a My Reviews page (`/my-reviews`)**, for holders of `version.view` with `version.update`. Each tab is one list request, and each tab's count comes from `count` with `page_size=1`:

  | Tab | Request | Who sees the tab |
  |---|---|---|
  | **Assigned to me** | `to_review=mine&checked=false` | everyone with the page |
  | **Passed to me** | `to_review=mine&checked=true` (a lead checked it and sent it to me, CR-86) | everyone with the page |
  | **My department** | `status=Pending Review&task_department=<dept>` (Q-93-1, Q-93-3) | holders of `task.create` (leads and up) |
  | **No reviewer** | `to_review=none` | Q-93-2 |

  - Rows show the thumbnail, shot or asset, task, artist, version, the reviewer (or "No reviewer") and the time waiting, oldest first. A row waiting longer than three days is marked, as on Needs attention (CR-89).
  - Clicking a row opens the version in Dailies' workspace, with the queue's next version after a decision. Ticked rows can go to a new playlist for a dailies session.
  - On **No reviewer**, a holder of `task.update` sets the task's reviewer from the row (the existing `PATCH tasks/{id}/`). The row then leaves the tab and reaches that person's Assigned to me.
  - The sidebar shows `My Reviews (n)`, the Assigned to me count. Dailies stays as it is.

**Questions.**
- **Q-93-1. What does My department list?** A (recommended): **only the versions no lead has checked yet** (`checked=false`): what still waits for the lead. A passed version is in the supervisor's Passed to me. A "Show passed on" switch adds the rest. B: every Pending Review version of the department, checked or not.
- **Q-93-2. Who sees No reviewer?** A (recommended): **holders of `task.approve` or `project.update`** (supervisors and producers, who can fix the routing), each inside their reach. Leads see their department's unrouted work in My department anyway. The filter itself answers anyone who may read versions, since a task's empty reviewer is already visible on the task. B: everyone with the page.
- **Q-93-3. Which department is "mine"?** A (recommended): **the department of the caller's membership on the project. A whole-project lead picks one**, from their department's names on the project's members and on its waiting versions' tasks (`task_department`). That way it works on a project like MUS, whose members have no department yet. B: from the members' departments only, as My Team does. On MUS that offers nothing.

**Why not in the frontend.** The frontend can't find versions whose task has no reviewer, or whose task is in a department, without reading every task of the project: thousands of requests on MUS (19,000 open tasks). The task's department and reviewer are in one join the server already makes for `task_code`.

**Tests.**
- `to_review=none`:
  - only Pending Review versions on live, not archived tasks with no reviewer;
  - inside the caller's reach: a department-narrowed lead gets only their department's, an external member only theirs, another project never;
  - combined with `project`, `checked` and ordering;
  - a bad value is still 400.
- `task_department`:
  - by the task's department in any case;
  - a submitted version with an empty `department` is found;
  - a version without a task is not;
  - the version's own `department` filter is unchanged.
- The three response fields, with and without a task and reviewer; no extra query per row (`django_assert_max_num_queries` on a list of several versions).
- Frontend: each tab's request and count, the tabs each role sees, setting a reviewer from No reviewer, and the department picker on a project whose members have none.

**Risk.** Low. Read-only: one more `to_review` value, one filter and three response fields. Nothing a caller reads beyond what they read on the task today.

### CR-94: review routing by department and by asset or shot (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-12: Q-94-1 = A (one new field, `cg_supervisor`), Q-94-2 = A (a rule may name a department), Q-94-3 = A (the coordinator, CG supervisor and supervisor are told). **Applied** on `feature/review-routing` (D-70, C-126; `docs/sync/backend-cr-94-verification.md`). Settled while building:
- **The three pickers sit on the project's Reviewers tab**, not on its edit form. The edit form's fields get no project id, so they can't list the project's members, and a supervisor only stands in with a membership covering the whole project. The tab already lists the members and is where routing is set. It saves the three people with one `PATCH projects/{id}/`.
- **A CG supervisor who can't approve is a 400.** Pass to supervisor on an asset's task then answers 400 naming both supervisors, rather than handing the task to the supervisor without a word. The button names who receives it.
- **The write answer** of `PATCH projects/{id}/` gives `cg_supervisor` as an id, as it gives `supervisor`; `cg_supervisor_id` and `cg_supervisor_name` are on reads.
- **No `.strip()` in the rules service:** the field already strips the department. A deliberate break found the strip did nothing, so it was left out.
- **No desktop notice** for `review_unrouted`: it asks someone to route work, not to review it.
- **Samples captured again for the new fields:**
  - nine samples that pin a project's keys or the rules' answer: review colour, download, folder, sequence, slates, roll-up, shot grades, work folder and default reviewers;
  - three samples that pin the mutable kinds: review notifications, copy to review and version check;
  - the lead roadmap sample. Its Needs attention test now takes its day from that sample's milestone (four days after the capture), so a later capture can't break it.

Step 2 of the review routing the owner asked for on 2026-12-11. Step 1, My Reviews, is CR-93 (released in 4.45.0). This step decides **who a submitted version goes to**: first the department's lead, then the CG supervisor for an asset's task or the VFX supervisor for a shot's.

**Problem.** A version reaches its task's `reviewer`, and that reviewer comes from three places:
- **Submit and new tasks** fill an empty reviewer from the project's default reviewers (CR-75, `ReviewerPicker.pick`). The order is the rule for the task's type, then the rule for every other type, then `Project.supervisor`.
- **Pass to supervisor** (CR-86, `VersionCheckService._approver`) hands a lead's checked version to `Project.supervisor`.
- **Somebody sets it by hand** on the task, or from My Reviews' No reviewer tab (CR-93).

Three gaps follow:
1. **One supervisor per project.** Studios split the approval: a **CG supervisor** for assets (modelling, texturing, rigging, look dev) and a **VFX supervisor** for shots (layout, animation, lighting, FX, comp). Today every asset and every shot goes to the same person. The dashboard already labels that field "VFX Sup" (`DashboardHeader.tsx`).
2. **A lead per department means one rule per task type.** A rule names one task type. A department with several types needs one rule for each, set again whenever a type is added.
3. **Nobody can set the supervisor from the app.** `supervisor` and `coordinator` are written by `POST`/`PATCH projects/` (`ProjectCreateSerializer`, `ProjectUpdateSerializer`). But no project form in the frontend offers them (`structure/configs.tsx`), so a project made in the app never has a supervisor. Nothing stands in when no rule fits, and Pass to supervisor answers 400 `NO_SUPERVISOR`.

**Evidence** (the development stack, read only, 2026-12-12):
- Neither of the 2 live projects has a supervisor. MUS has no coordinator and no default reviewer rule.
- MUS has 49,701 live tasks: **4,628 on assets, 43,848 on shots, 1,225 on a sequence only**, none on the project alone.
- MUS departments with several task types: **Layout 4, Lighting 2, Rigging 2**. The seeded catalog's Compositing department has three: Compositing, Paint and Roto (`seed_catalog.TASK_TYPES`).
- Of the 73 versions waiting for review on 2026-12-11, 70 had a task with no reviewer (CR-93's evidence). CR-93's No reviewer tab now shows them, but nothing routes them.
- Submit for review already warns the artist when the task has no reviewer: "This task has no reviewer, so nobody is told" (`SubmitReview.tsx`). Nobody else is told.

**Change** (one production migration, plus one notifications migration under Q-94-3 = A):
- **A CG supervisor on the project** (Q-94-1):
  - a new field, `Project.cg_supervisor`: a nullable user, `SET_NULL`, like `supervisor`;
  - written as `cg_supervisor` by the same create and update routes. Like `supervisor`, it isn't checked on write: routing uses a person only if they fit (below);
  - project responses gain `cg_supervisor_id` and `cg_supervisor_name`.
- **A rule per department** (Q-94-2): `ProjectDefaultReviewer.department`, a name (blank by default), matched with the task's department in any case, as the narrowing does.
  - A rule names a task type, or a department, or neither (every other task). Naming both is a 400.
  - One rule per department and project, case ignored. The constraint for "neither" becomes `task_type IS NULL AND department = ''`.
  - A department rule's reviewer must fit as a type rule's does: an active internal member covering the whole project, or one narrowed to that department.
  - `GET`/`PUT projects/{id}/default-reviewers/` give each rule a `department` (`null` when it has none), and the `PUT` accepts it. A `PUT` without it still means a rule by type or for every other type.
- **The order for a task without a reviewer** (`ReviewerPicker.pick`, used by task create, submit and `apply`):
  1. the rule for the task's type;
  2. **the rule for the task's department** (new);
  3. the rule for every other task;
  4. **for an asset's task, the CG supervisor** (new);
  5. the supervisor.

  The assignee is never their own reviewer, and each step is skipped when its person doesn't fit, as today. `GET default-reviewers/` adds `cg_supervisor` beside `supervisor`: each is the person, or `null` when they couldn't stand in.
- **Pass to supervisor** (`POST versions/{id}/check/` without `reviewer_id`):
  - an asset's task goes to the CG supervisor when the project has one, otherwise to the supervisor;
  - a shot's or sequence's task goes to the supervisor;
  - the receiver still needs `task.approve` and must fit, as in CR-86;
  - the `NO_SUPERVISOR` message names the missing one ("no CG supervisor or supervisor").

  A named `reviewer_id` works as today.
- **No route at submit** (Q-94-3): when Submit for review leaves the task with no reviewer, the project's coordinator, CG supervisor and supervisor get a `review_unrouted` notice: "<version> waits for review with no reviewer". It goes to whichever of them are set and active, each once, never the artist. One notice is sent per submit. It can be muted, and it is sent after commit.
- **Frontend:**
  - The project's edit form gains **VFX supervisor**, **CG supervisor** and **Coordinator** pickers.
  - The Reviewers tab gains rules by department. It says who stands in for asset and for shot tasks, and warns when a named supervisor can't, for example without a membership covering the whole project.
  - Pass to supervisor names the receiver, for example "Pass to Mei (CG supervisor)", from the version's `asset_id` and the project's fields.
  - My Reviews, Dailies and Sign-off are unchanged.

**Questions.**
- **Q-94-1. How is the CG supervisor named?**
  - A (recommended): **one new field, `cg_supervisor`**. The existing `supervisor` is the VFX supervisor, as the dashboard already calls it. It reviews shots and sequences, and assets too while no CG supervisor is set, so a project that sets nothing works exactly as today.
  - B: two new fields, `cg_supervisor` and `vfx_supervisor`, with `supervisor` kept as the overall supervisor who stands in for both. That's one more field, and an order between three people.
- **Q-94-2. How is a department's lead named?**
  - A (recommended): **a rule may name a department instead of a task type**. A type's own rule still comes first, so a department can still give one type to someone else.
  - B: keep rules by task type. The Reviewers tab would get "for every type of this department", which writes one rule per type: frontend only, no new column. Types added later get no rule until someone sets it again.
- **Q-94-3. Who is told when a submit finds no reviewer?**
  - A (recommended): **the project's coordinator, CG supervisor and supervisor**, with a mutable `review_unrouted` notice (migration `notifications.0008`). That's whoever can set a reviewer or a rule. A project with none of them set tells nobody, which is why the coordinator gets a picker too.
  - B: nobody. The artist's existing warning and My Reviews' No reviewer tab are enough. No notifications migration.

**Why not in the frontend.** The routing happens on the server, at task create, at submit, at `apply` and at the check, so any client gets the same answer. The frontend can't give a task a reviewer by department or by asset at submit time: the artist isn't allowed to set the reviewer (CR-81, status only). And no frontend can store a CG supervisor or a department rule without a field for it.

**Tests.**
- **Picker:**
  - the order of the five steps;
  - a department rule matched in any case, with a type rule winning over it;
  - an asset's task getting the CG supervisor, and a shot's or sequence's task getting the supervisor;
  - the assignee skipped at every step;
  - a person who doesn't fit (inactive, narrowed elsewhere, vendor, show-bound) skipped;
  - a project with no CG supervisor working as before.
- **Rules:**
  - a rule naming a type and a department is 400;
  - a second rule for the same department is 400, case ignored;
  - a department rule's reviewer narrowed to another department is 400;
  - a `PUT` without `department` behaves as before;
  - `GET` gives `department` and `cg_supervisor`.
- **Check:**
  - Pass on an asset's task reaches the CG supervisor, or the supervisor when there is none;
  - Pass on a shot's task reaches the supervisor;
  - a CG supervisor without `task.approve` is 400;
  - a named `reviewer_id` is unchanged.
- **Submit:** with no route, each set and active person among coordinator, CG supervisor and supervisor gets one `review_unrouted` notice; the artist gets none; with a route, nobody gets it (Q-94-3 = A).
- **Projects:** `cg_supervisor` is written and read; `cg_supervisor_name` comes without an extra query per row.
- **Migration:** existing rules keep their meaning, and the bootstrap test's limit per app is raised.
- **Frontend:**
  - the project form's three pickers;
  - department rules on the Reviewers tab;
  - the receiver's name on Pass to supervisor for an asset and for a shot.
- **Captured** from the test database: a project with a CG supervisor, a VFX supervisor and department leads, as each role sees it.

**Risk.** Medium-low.
- A project that sets no CG supervisor and no department rule routes exactly as today: the new steps are skipped.
- Setting either changes who **new** tasks and submits go to. Tasks that already have a reviewer keep them: `apply` fills only empty reviewers, so only a change by hand moves them.
- Pass to supervisor on an asset's task goes to someone else once a CG supervisor is set: the receiver's name is shown on the button for that reason.
- No permission code changes.

### CR-95: the Today card on the toolbar's project (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-12: Q-95-1 = A (the e-mail keeps covering every project), Q-95-2 = A (the empty summary). **Applied** on `feature/today-by-project` (D-71, C-127; `docs/sync/backend-cr-95-verification.md`). Settled while building:
- **An empty `?project=`** is read as left out by the field itself, which isn't required. An explicit branch for it, and `allow_null`, were removed when a deliberate break showed they did nothing.
- **`SummaryService.build`'s `came_back` loop** named its project label `project`, which would have overwritten the new parameter. It is `label` now.

Follows the owner's rule of 2026-12-12: every production page shows the project chosen in the toolbar's switcher, and only that one (released in 4.47.0; `frontend/CLAUDE.md`, "The project comes from the toolbar"). My Work now lists the caller's tasks on that project, but its **Today** card still counts every project, because its route takes no project. The frontend can't narrow it: the card shows counts the server worked out (`notes`, `to_review`, `team_overdue.total`), not lists it could filter.

**Problem.** `GET notifications/summary/` (CR-85, CR-91; `SummaryService.build`) answers, for the caller, across every project they can reach:
- `came_back`: unread task and version rows moved to Retake or Approved, up to 20, each with `project_code`;
- `notes`: a count of unread note rows;
- `due`: tasks due by today that are still theirs to work on;
- `to_review` and `review_waiting`: how many versions wait for their review, and for how long;
- `team_overdue`: the late tasks of the people they lead.

On My Work, with the toolbar on project A, the card can say "3 to review" when all three are on project B. Its links then open Dailies on A, which shows none of them.

**Evidence** (the development stack, read only, 2026-12-12): 2 projects, and none of the 51 people with open tasks has them on both. So today the card's counts and the page agree in practice. The gap opens as soon as someone works on two projects, which is how a studio staffs people between shows.

**Change** (no migration, no new field in the answer):
- `GET notifications/summary/?project=<id>` narrows every section to that project:
  - `came_back` and `notes` by the inbox row's `project`;
  - `due`, `team_overdue`, `to_review` and `review_waiting` by the task's project.

  Each is still read inside the caller's reach, as today.
- **Without `project`** the answer is unchanged. The **daily e-mail** (beat `notifications.daily_summary`) keeps covering every project (Q-95-1).
- **A project the caller can't see, or one that doesn't exist,** answers the empty summary, as a list filtered by such a project answers no rows. A value that isn't a UUID is 400 on the field (Q-95-2).
- **Frontend:** the Today card sends the toolbar's project, keys its query by it, and reads it again on a switch. With no project chosen it isn't shown.

**Why no frontend workaround.** Three of the five sections are counts the server worked out under the reach rules (`notes`, `to_review`, `team_overdue.total`). Narrowing them in the browser would mean reading every row behind each count: the inbox, the review queue and the team's tasks, on every My Work load.

**Questions for the owner:**
- **Q-95-1, the daily e-mail.**
  - **A (recommended):** it keeps covering every project. It arrives outside the app, where there's no toolbar, and one e-mail a day is the point of the opt-in.
  - **B:** one e-mail per project with something in it.
- **Q-95-2, a project the caller can't see.**
  - **A (recommended):** the empty summary, as the list routes answer.
  - **B:** 404.

**Tests.**
- **Backend:**
  - each section narrowed by `project`, with rows on two projects;
  - no `project` gives today's answer;
  - an unreachable or unknown project gives the empty summary; a value that isn't a UUID is 400;
  - the e-mail still covers every project;
  - no extra query per section.
- **Frontend:**
  - the card asks with the toolbar's project and again after a switch;
  - it isn't shown without a project.
- **Captured** from the test database: a person with work on two projects, the summary read for each project and without one.

**Risk.** Low. The route is read only. Without `project` nothing changes, and the e-mail keeps its meaning under Q-95-1 = A. No permission code changes.

### CR-96: add directory people before they sign in, with the role they need (**feature**, **APPLIED**)

**Approved** by the owner on 2026-12-15: Q-96-1 = A, Q-96-2 = A, Q-96-3 = A. **Applied** on `feature/access-screen` (ADR-0039 decision 6 amended, API-ID-09; `docs/sync/backend-cr-96-verification.md`). Settled while building:
- **`own_account`:** a new status for the caller's own entry when a role is chosen. Nobody changes their own roles, so it is skipped and the rest goes on, rather than refusing the whole request.
- **A username that now names another entry** (the account linked to it belongs to an earlier entry) is `ambiguous`, as sign-in refuses it.
- **Giving a role here also needs `identity.role.update`,** the code `POST /roles/{id}/users/` needs, besides `identity.directory.manage`. Without a role, the default role is given, as at sign-in.
- **The role checks run before the directory is asked,** so a check (dry run) is refused the same way.
- **Two entries with the same e-mail in one request:** the second is `email_taken`.
- **An `exists` account that already holds the role** isn't given it again: there is no second audit row.
- **The 409 says** "Directory sign-in is off; an added account could not sign in."
- **The account-making code** moved from `DirectorySignIn.provision` into `DirectorySignIn.make_account`, used by both. Sign-in's behaviour and event text are unchanged.


Asked by the owner on 2026-12-15 ("the simplest way to assign roles to people"). It goes with the Access screen's **People** tab (`/access/people`, frontend only). That tab shows everyone with their roles and gives or removes a role for every ticked person in one action, using `POST`/`DELETE /roles/{id}/users/` per person.

**Problem.** A directory (LDAP) account exists only after its first sign-in (`DirectorySignIn.provision`, ADR-0039 decision 6). It gets the configured `default_role_code` (production: `artist`). `DirectoryAccountService.link` and `.sync` only touch accounts that already exist. So an administrator can't give a lead, supervisor or coordinator their role ahead of time. Each of them signs in, finds an artist's screens, and waits until someone notices and changes the role.

**Evidence** (production, read only, 2026-12-14):
- Directory sign-in is on. The only account is the local administrator, and nobody has signed in through the directory yet.
- The directory has 175 groups under `ou=Groups`, but they are shows and departments (`ASE`, `rsm`, `anim`, `lit`, `prod`, `it`…), not jobs. Person entries carry no title or department attribute.
- So the role can't be read from the directory. Someone has to name it.

**Change** (no migration, no new permission):
- **New route:** `POST /api/v1/identity/directory/add/`, `identity.directory.manage`, rated like `link`/`sync` (scope `sensitive`). Body:
  - `usernames`: 1–200 directory usernames, trimmed, duplicates dropped;
  - `role_id`: a role UUID, optional;
  - `dry_run`: boolean.
- **The service:** `DirectoryAccountService.add` asks the directory about every username before anything changes, so an outage changes nothing (503 `directory_unavailable`). It answers one row per username: `{username, status, email, display_name, dn}`. The status is one of:
  - `added`, or `would_add` on a dry run: an account is made exactly as a first sign-in makes it (`DirectorySignIn.provision`'s body, shared, not copied: profile, `ExternalIdentity`, no usable password, the People record after commit). The security event says an administrator added it.
  - `exists`: the entry is already linked to an account. With `role_id`, that account is given the role as well (Q-96-1).
  - `not_found`, `ambiguous` (more than one entry matches), `no_email`, `email_taken`: the entry's e-mail belongs to an account that isn't linked. It is never taken over here; **Link** on the Directory (LDAP) screen does that on purpose.
- **The role.** With `role_id`, the role is given through `RoleService.assign_user(actor=caller)`. Every rule of a single assignment still holds:
  - a system role needs a superuser (all seeded roles are system roles);
  - the caller must hold every permission the role grants;
  - nobody changes their own roles.

  A refusal leaves the whole request unchanged: it is checked once, before anything is made, as 403 or 400 on `role_id`. Without `role_id`, the configured default role is given, as at sign-in (Q-96-2).
- **Directory sign-in must be on:** 409 `directory_sign_in_off`, as `sync`. An account made while it is off couldn't sign in.
- **No partial writes:** one transaction for the accounts that are made. A dry run writes nothing.
- **Frontend:** the People tab's **Add from directory** dialog. Paste usernames (commas, spaces or lines), choose a role, and **Check** (dry run) shows each row's status. **Add** then makes the accounts.

**Why no frontend workaround.** The browser can't create a directory account. `POST /identity/users/` makes a local account with a password, which is exactly what ADR-0039 keeps directory people from having. Linking it afterwards (`…/link/`) needs one call per person and ends the account's sessions. It would also leave a local password set for a moment, and it can't be made atomic.

**Questions for the owner:**
- **Q-96-1, a username that already has an account.**
  - **A (recommended):** give that account the chosen role too, so one pasted list works whether people have signed in or not.
  - **B:** leave it alone and report `exists`.
- **Q-96-2, the role of a new account.**
  - **A (recommended):** the chosen role instead of the default; with no role chosen, the default.
  - **B:** the default and the chosen role.
- **Q-96-3, the limit.**
  - **A (recommended):** 200 usernames per request, one directory search each.
  - **B:** 500, as the bulk routes.

**Tests.**
- **Backend:**
  - each status;
  - a dry run writes nothing;
  - an outage half-way changes nothing (503);
  - sign-in off is 409;
  - a system role by a non-superuser is 403, and nothing is made;
  - a role the caller doesn't fully hold is 403;
  - the caller's own username is refused for a role;
  - the default role without `role_id`;
  - Q-96-1 for an existing account;
  - the People record is made after commit;
  - a later sign-in of an added account signs in to it, with no second account;
  - 201 usernames is 400.
- **Frontend:** the dialog parses the list, checks, then adds, shows each row's status and refreshes the People tab.
- **Captured** from the test database: a check and an add with each status.

**Risk.** Low to medium. New accounts appear only for entries the directory already lets sign in, and only on an administrator's request, with the role rules of a single assignment. Nothing about sign-in changes. The one new power: an administrator can make an account for someone who never asked for one. The entry could sign in anyway, and an unused account holds no session.

### CR-97: Background Jobs records every background task (**feature** + **fix**, **APPLIED**)

Asked by the owner on 2026-12-15 ("not able to see any jobs and tracks"; chose "record every task"). **Approved 2026-12-15 with Q-97-1 = A, Q-97-2 = A, Q-97-3 = A**, applied on `feature/task-jobs` (`docs/sync/backend-cr-97-verification.md`). The Tracks tab, which nothing ever fed, was removed on the frontend on `feature/task-jobs` (no backend change).

**Problem.** `/jobs` lists `audit.BackgroundJob` rows. Only two actions write one: **Submit** on a delivery and **Republish** on an export job (`BackgroundJobService.enqueue_and_run`, run inline in the request). The work that really runs in the background is never recorded, so nobody can see whether it ran or why it failed:
- review copies (`production.process_review_media` and `discard_review_media`, on the media queue);
- the daily summary e-mails;
- Dailies session notes;
- the 8 scheduled tasks of `CELERY_BEAT_SCHEDULE`.

**Evidence** (2026-12-15, read only): `background_jobs` has 0 rows on production and on the development database, though both run Celery workers and beat.

**Change** (one state-only migration):
- **The audit app listens to Celery's own signals** (`apps/audit/signals/celery_jobs.py`, connected in `AuditConfig.ready`). Core imports nothing from audit (ADR-0026), and no task changes. One row per task id:
  - `before_task_publish` (in the process that sends the task: web, beat or a worker) makes the row `queued` (Q-97-1), with the queue's name;
  - `task_prerun` makes it `started`, with `started_at` and the worker's host name. A row missing because it was sent from outside Django is made here;
  - `task_postrun` and `task_failure` make it `completed` (`progress` 100) or `failed`, with `completed_at` and the exception's class and message (2,000 characters, no traceback);
  - `task_retry` makes it `queued` again, with the reason in `error_message`.
- **Each row records:**
  - `job_type`: a new choice, `task`, on the column's choices. Migration `audit.0004` changes only the choices, no SQL;
  - `description`: the task's name, such as `notifications.daily_summary`;
  - `job_id`: Celery's task id;
  - `result_data`: `{"state": …}` only. Arguments and return values are never stored, because they can name people or files.
- **Recording never breaks a task.** A failed write is logged and the task goes on. Each write is one short `UPDATE` or `INSERT` outside the task's own transaction.
- **Retention:** `BACKGROUND_JOB_RETENTION_DAYS` (default 30, `0` keeps everything) is added to `audit.purge` (`RetentionService`), not append-only. The scheduled tasks alone make about 315 rows a day, about 9,500 in 30 days.
- **Cancel and Retry** on a task row answer 409 `not_supported` (Q-97-2): they would change only the row.

**Why no frontend workaround.** The browser can't see Celery: only the workers know a task ran.

**Found while reading, not changed here:**
- **The list's status filter offers "running"**, which the backend never writes (it writes `started` and `progress`). So **Cancel** never shows on a started job. Fixed on the frontend with this CR.
- **Retry and Cancel on the two inline job types** also only change the row: Retry "re-queues" a job nothing will pick up. Q-97-2.

**Questions for the owner:**
- **Q-97-1, queued rows.**
  - **A (recommended):** record a task when it is sent, so work waiting for a busy worker (review copies) shows as Queued.
  - **B:** only when a worker starts it.
- **Q-97-2, Cancel and Retry.**
  - **A (recommended):** refuse them (409) on every row, and remove the buttons, since none of them stops or re-runs anything.
  - **B:** refuse them only on task rows, and keep today's behaviour for delivery and export jobs.
- **Q-97-3, retention.**
  - **A (recommended):** 30 days.
  - **B:** 90 days, like tracks.

**Tests.**
- **Backend** (eager Celery and a real `apply_async` through the in-memory broker):
  - a task's row goes queued, then started, then completed;
  - a failing task's row is failed, with its message and no traceback;
  - a retry;
  - a task sent from outside Django gets a row at start;
  - no arguments or return values are stored;
  - a failed write leaves the task's result unchanged;
  - the purge removes rows older than the setting, and `0` keeps them;
  - Cancel and Retry are 409 under Q-97-2;
  - the existing delivery and export jobs are unchanged;
  - `apps/core/tests/test_bootstrap.py`'s per-app migration limit goes up for `audit`.
- **Frontend:** the status filter uses the backend's words, and no Cancel or Retry (Q-97-2 = A).
- **Captured:** a list with a completed, a failed and a queued task row.

**Risk.** Low.
- **Load:** one small write per state change, about 315 a day from the scheduled tasks plus one per review copy.
- **Tests:** every test that runs a task eagerly now writes rows. Any test that counts queries around a task needs its number raised, and is named in the verification.
- **A full table** is kept in check by the purge.

**Settled while building:**
- **Celery already shields a task from a receiver that fails:** `Signal.send` catches and logs it. The recorder's own catch keeps that quiet, and its savepoint is what matters: a failed write inside the sender's transaction would otherwise break that transaction. A test runs a task inside `transaction.atomic()` with a write that fails, then writes again.
- **A retry's reason reads "Retrying after RuntimeError: …"**, taken from the exception the `Retry` carries. The next start clears it, so a completed row shows no message.
- **A sender's late commit:** if a worker starts the task before the sender's transaction commits, the worker makes the row and the sender's insert, in its savepoint, updates it.
- **The worker's host name is the `worker_id`**, and the queue comes from the routing key (`celery`, or `media` for review copies).
- **Scope of the 30 days:** delivery Submit and export Republish rows are purged with the rest.
- **Retry and Cancel** keep their `audit.update` gate, answer 409 `not_supported` on every row, and the routes stay. `BackgroundJobService.retry_job`/`cancel_job` are removed.
- **Frontend:** a Job column (the task's name), Took, Message, the backend's six statuses, no row actions; `auditApi.backgroundJobs.cancel`/`retry` are removed.

---

### CR-98: "Last seen" is never recorded (**fix**, **APPLIED**)

Reported by the owner on 2026-12-16 ("Unable to see last seen in people tab"). **Approved 2026-12-16 with Q-98-1 = A**, applied on `fix/last-seen` (`docs/sync/backend-cr-98-verification.md`).

**Problem.** Access → People has a Last seen column, and the Account section a "Last seen" line. Both read `User.last_seen`, and both say "Never" for everyone. Nothing in the running code writes that field: `AuthenticationService.update_last_login` is the only writer, and nothing calls it.

**Evidence** (2026-12-16, read only). On production 0 of 3 active accounts have a `last_seen`, while 2 of them have sessions, the newest used on 2026-12-15 at 13:03 UTC. `git grep update_last_login` finds only its definition.

**Change:**
- **`SessionActivity.touch`** (`apps/identity/authentication/session_status.py`) also sets the person's `last_seen`. It already runs on every signed-in request and writes `UserSession.last_activity` at most once a minute per session. This adds one `UPDATE` by primary key at that same moment, through the queryset: no `post_save` signal, no `updated_at` change, and still never a failed request.
- **Migration `identity.0007`** (data only, no schema change) fills an empty `last_seen` from the person's newest session `last_activity`, so the column is right straight after the deploy. Its reverse does nothing.
- **The unused `AuthenticationService.update_last_login` is removed**, in its own commit.

No API field, route or permission changes, and the frontend needs no change.

**Why no frontend workaround.** The field is always `null` in the API, and the People tab cannot read other people's sessions.

**Question for the owner:**
- **Q-98-1, what counts as seen.**
  - **A (recommended):** using StudioHub in the browser. Personal access tokens and API keys don't count, because a script can use one while the person is away. Working only in the Nuke, Maya or Houdini panel therefore doesn't update it.
  - **B:** personal access tokens count too, so the panel does update it, and so does any script using the person's token. API keys still don't count.

**Tests.** A request after sign-in sets `last_seen`; a second within a minute writes nothing; a cache or database fault doesn't fail the request; `updated_at` stays and no user signal fires; a token request leaves it alone (A) or sets it (B); the migration fills empty values only.

---

### CR-99: a Redis outage neither fails a saved submit nor the whole site (**fix**, **APPLIED**)

Found on 2026-12-15 while running the browser smokes without Redis. The owner asked for a change request on 2026-12-16. **Approved 2026-12-16 with Q-99-1 = A**, applied on `fix/submit-queue-failure` (`docs/sync/backend-cr-99-verification.md`).

**Problem.** Redis holds both the cache and Celery's queue.
1. **A submit answers 500 although it worked.** `POST tasks/{id}/submit/` saves the version and moves the task, then queues the review copy after the commit (`review_media.enqueue`). When the queue can't be reached, that raises, so the artist sees an error. Submitting again makes a second version. The copy is never made: the row stays `queued` until the sweep fails it as a timeout a day later. The other callers of `enqueue` behave the same way: upload, retry, remake, a copy from storage, and completing a sequence.
2. **Every signed-in request answers 500 while Redis is down.** `SessionStatusCache.is_active` reads the cache with no fallback. The permission cache and the rate limits already have one (`PermissionCacheService`, `ResilientScopedRateThrottle`), so this is the one step that stops the site. Signing out fails for the same reason (`SessionStatusCache.invalidate`).

**Evidence** (2026-12-16, requests with a real session against the test database, Redis addresses pointing at a closed port):

| Down | `GET tasks/{id}/` | First submit | Second submit | Versions saved |
|---|---|---|---|---|
| The queue only | 200 | 500 | 500 | **2** |
| All of Redis | **500** | 500 | 500 | 0 |

So today the double submit needs the queue to fail while the cache answers, or Redis to stop between the session check and the end of the upload: a narrow window. Production's logs, kept since 2026-12-15, show no such error. **Fixing only the second problem would widen that window to the whole outage**, so they are proposed together.

**Change** (no migration, API field, route or permission change):
- **`enqueue`** logs a failed send as an error and returns. The submit answers 202 with the copy `queued`, as when the worker is busy.
- **The sweep** (`production.sweep_review_media`, every 10 minutes) sends again each copy that has been `queued` for 10 minutes, at most once an hour per copy. A copy whose message was lost is then made within about 20 minutes of Redis coming back. A second message is harmless: `ReviewMediaService.process` takes only a `queued` row, under a lock. After a day the copy still fails as today.
- **`SessionStatusCache.is_active`** reads the session row from the database when the cache fails, and logs a warning. The database is what the cache copies, so a revoked or expired session is still refused, and at once. If the database fails too, the request fails as today.
- **`SessionStatusCache.invalidate`** logs a warning and goes on. The session row already says it has ended, and a copy left in Redis expires within the 60 seconds it has today.

**Why no frontend workaround.** The browser can't tell a saved submit from a failed one.

**Not covered:**
- Signing in and renewing a session still need Redis: their rate limits refuse on purpose when it is down (`FailClosedScopedRateThrottle`), and an MFA code is checked through it. So people already signed in keep working only until their access token runs out, at most 30 minutes.
- A Redis that accepts connections and never answers still holds requests up; only a refused or failed connection is quick.
- While Redis is down, each signed-in request reads the session and the permissions from the database.

**Question for the owner:**
- **Q-99-1, what to fix.**
  - **A (recommended):** both. People already signed in then work through an outage of up to 30 minutes, and review copies are only late.
  - **B:** only the submit (`enqueue` and the sweep). An outage still stops every page.

**Tests.** The table above, with the expected 200, 202 and one version; a revoked and an expired session refused with the cache down; signing out with the cache down ends the session; the sweep sends a waiting copy again, not a fresh one, not twice within the hour, and not one that is being made; the day-old failure unchanged.

---

### CR-100: whoever creates a project is a member of it, administrators too (**fix**, **APPLIED**)

Reported by the owner on 2026-12-17: a newly created project is not in the toolbar's project dropdown, so nothing can be created in it, and "those who create new project should be added in that project by default". That request is the approval. Applied on `fix/project-creator-member` (`docs/sync/backend-cr-100-verification.md`).

**Problem.** `POST projects/` makes the creator a member, except an administrator (D-14: they reach every project anyway). The browser can only tell a superuser from `/auth/me/`, not someone who is an administrator **by role** (a role of ADMIN priority, such as `platform-admin`). For that person the toolbar, the project page and every permission check inside a project go by their memberships. So the project they just created is missing from the toolbar, its page says "Project Access Denied", and no sequence, shot, asset or task can be created in it: every create form takes its project from the toolbar.

**Evidence** (2026-12-17, read only). Production has two projects, both created by an administrator by role who is not a superuser, and neither has its creator as a member. `GET projects/` lists both to that person; `filterAccessibleProjects` then drops them.

**Change** (no setting, API field, route or permission change):
- **`ProjectViewSet._add_creator_membership`** adds every creator, administrators and superusers included, as "Production Admin" (a label that grants nothing, D-14).
- **Migration `production.0028`** (data only) adds the creator of each existing project who has no membership row there. A creator who was removed from the project, whose membership is suspended or ended, or whose account is inactive or deleted is left alone. Its reverse does nothing.

**Why no frontend workaround.** The browser has nothing that says the person reaches the project.

**Not covered:** an administrator by role who did not create the project: see CR-101.

---

### CR-101: administrators by role see every project in the browser (**APPLIED**)

Found while fixing CR-100. **Approved 2026-12-17 with Q-101-1 = A**, applied on `fix/project-creator-member` (`docs/sync/backend-cr-101-verification.md`).

**Problem.** The server lets an administrator by role read and change every project. The browser shows them only the projects they are a member of, for the reason in CR-100. So a project created by one administrator is missing from another's toolbar until somebody adds them as a member, and they cannot add themselves in the browser: the project's page refuses them too.

**Change.** `GET /auth/me/` gains one boolean, `all_projects`: true for superusers and holders of a role of ADMIN priority, which is `ProductionBaseSelector.is_platform_admin`, the rule the server already applies. The frontend's two membership checks (`isUserAssignedToProject`, `membershipAllows`) treat it as they treat a superuser's access to a project; permission codes are still checked. No migration, route or permission change, and nobody reaches anything the server refuses today.

**Question for the owner:**
- **Q-101-1, what an administrator by role sees in the toolbar.**
  - **A (recommended):** every project, as the server already allows.
  - **B:** only projects they are a member of, as now. Their own new projects appear through CR-100; for others, somebody adds them.


---

### CR-102: StudioHub Assistant, a chat that answers from this software's data and works in it (**APPROVED, phases 1 and 2 built**)

Asked for by the owner on 2026-12-17: a chat that answers only from StudioHub, holds a normal conversation, does what the person could do by hand, answers analytical questions, and is fast. The same day the owner set three rules: **a local model, fully offline; no direct database access, reading included; strictly by permission.** Phase 1, the service without a screen, is built on `feature/assistant` ([report](../assistant/phase-1-verification.md)), and so is phase 2, the chat panel with finding, listing and counting ([report](../assistant/phase-2-verification.md)).

**The design, the model test and the phases are in [`docs/assistant/PLAN.md`](../assistant/PLAN.md)**, which fits the owner's `AI_Requirements` pack to this repository.

**What it asks of the backend:**
- **No change to existing routes or rules.** The assistant is a separate service in `assistant/` that calls the API with the signed-in person's own access token. No StudioHub app imports it.
- **One permission,** `assistant.use`, seeded by `init_platform` (Q-102-4): platform-admin, org-admin, org-member, production-admin, vfx-supervisor, lead-artist, artist. **Applied.** CR-103 moved it to a role of its own, given per person. No backend view asks for it; the assistant does, and refuses vendor and client members whatever their role.
- **One read-only reporting endpoint,** `GET /api/v1/analytics/query/` (Q-102-2). Hours by person, department or week, and retakes by sequence, can't be had from the API today without reading every row. It gets its own change request before it is built.
- **Deployment:** new containers on two internal networks, neither of which reaches PostgreSQL or Redis, and a route in nginx.

**Evidence** (2026-12-17): 561 paths and 860 operations, 269 of them reads; unknown filters are ignored and unmatched names return no rows, so the assistant's tools use fixed filter lists and look names up first; production has an idle 16 GB RTX A4000.

**The former AI code is not reused.** `apps/intelligence`, removed on 2026-10-23 (`ebf1f4b4`), called no model: it matched words in the question. It asked only that the caller was signed in, and read every project.

**Questions for the owner:** Q-102-1 to Q-102-5, in section 9 of the plan. **Answered 2026-12-17: A for all five.**

---

### CR-103: the AI Assistant is ticked per person (**APPLIED**, role seeds only)

Asked for by the owner on 2026-12-17, after "open for everyone": a check on Access → People for who may use the assistant, "or create group". That request is the approval. Built on `feature/assistant-access` (`docs/sync/backend-cr-103-verification.md`).

**Problem.** `assistant.use` sits in every internal role (Q-102-4), so it can't be given to one artist and not another. `ASSISTANT_PEOPLE` can, but it is a line in a file on the server.

**Change** (no migration, route or API field):
- **A seeded system role `ai-assistant`,** "AI Assistant", priority MEMBER, which grants `assistant.use` and nothing else. It is given on top of a person's other roles.
- **`assistant.use` leaves the other seeded roles,** and `init_platform` withdraws it where an earlier run granted it. platform-admin keeps it: it holds the whole catalog.

**Frontend.** An "AI Assistant" check on each row of Access → People gives and removes that role, through the routes the tab already uses (`POST`/`DELETE /roles/{id}/users/`). "Give role…" does it for every ticked person at once.

**A role, not a group.** The People tab already lists, filters by and gives roles in bulk, and a group would need this role anyway to carry the permission. Attaching the role to a group works too, and the check then shows it as coming from the group.

**What follows from it:**
- **Nobody but administrators has it until ticked,** and a new person is ticked like anybody else.
- **Only a superuser can tick,** as for every seeded role, and nobody can tick themselves.
- **Vendors and clients stay refused** by the service, ticked or not.
- **`ASSISTANT_PEOPLE` stays** as the switch on the server: `everyone` there leaves the choice to the ticks.

**Why no frontend workaround.** While every role grants the permission, a tick could not take it away.

---

### CR-104: one reporting route, so that the assistant can add up hours, retakes and weeks (**APPLIED**; the assistant uses it from phase 3)

Phase 3 of the assistant ([`PLAN.md`](../assistant/PLAN.md), section 8). The owner chose the route itself on 2026-12-17 (Q-102-2 = A); this is the request that decision asked for. **Approved 2026-12-17 with A for Q-104-1 to Q-104-3**, applied on `feature/assistant-analytics` (`docs/sync/backend-cr-104-verification.md`).

**Problem.** The assistant answers "how many" with the totals of the list routes, one request per group. Three kinds of question can't be answered that way, and it says so today ("I can't add up logged hours yet"):

- **Hours** by person, department, sequence or week. `GET /timelogs/` lists entries and adds nothing up.
- **Retakes** by department, person, sequence or week. They are only in `production.StatusHistory`. `GET projects/{id}/attention/` (CR-89) counts them per task, for tasks not yet approved, and lists 50 at most.
- **Trends.** The dashboard's `velocity` (CR-69) has tasks finished per week, for a whole project and 12 weeks only.

**Why no workaround in the assistant.** It would have to read every time log and every task's history, page by page, for one number: slow, and wrong as soon as a page is missed. Reading the database is ruled out by the owner.

**Change.** One read-only route, `GET /api/v1/analytics/query/`, beside `analytics/kpis/` and `analytics/departments/`. No migration, no new permission code, no change to any existing route.

| `measure` | What it adds up | Date it goes by | Permission |
|---|---|---|---|
| `hours` | hours of time logs (Q-104-1) | the log's `date` | `timelog.view`; without `timelog.view_all` only the caller's own |
| `retakes` | moves of a task into Retake, a restore from Archived not counted (as CR-89) | `changed_at` | `task.view` |
| `completed_tasks` | tasks moved to a finished status, counted as `velocity` does (CR-69) | `changed_at` | `task.view` |
| `submitted_versions` | versions made | `created_at` | `version.view` |

- **`group_by`:** `none`, `department`, `person`, `sequence`, `project` or `week` (Monday start, the server's time zone, empty weeks given as 0). Department, sequence and project are the task's.
- **Filters:** `project`, `department`, `person`, `sequence` (ids, department by name), `start_date`, `end_date`, both days included. `group_by=week` without dates gives the last 12 weeks; 53 at most.
- **Answer:** `total`; `groups` (id, label, value), highest first, or in time order for weeks; `more`, the number of groups left out beyond 100, whose values still count in `total`; `since`, the first status change on record, for the two measures that read the history; the filters used, the time zone and the time of the answer.

**Strict, unlike the list routes.** An unknown parameter, value or id, or an empty one, is a 400 that names it. The list routes ignore an unknown filter and give no rows for an unmatched name, which in a figure would read as a confident wrong number.

**Who sees what.** It adds up only rows the caller can already open one by one:

- The same `scope_by_project_membership` as the lists, so a lead narrowed to a department gets that department's figures.
- History rows have no narrowing of their own, so retakes and completed tasks go through the caller's tasks.
- A total never includes rows the caller can't open, so taking one figure from another reveals nothing.
- Projects on which the caller is a vendor or client member are left out.
- Today that means: artists get their own hours only; leads, supervisors and production admins get the project's, as on the Time logs page.

**Speed.** One grouped query for each measure. The history has an index on project and time, time logs on their date. If the figures on a filled test database ask for another index, that migration is asked for separately.

**Gate.** At least 50 questions whose answers were worked out by hand from invented data, matched exactly: every measure and grouping, every role, a narrowed lead, a vendor, dates on the edge of a day and a week, corrections with negative hours, ties, and no rows at all.

**In the assistant, after the route:** the figures above, last week, this month and similar periods worked out by code and said in the answer, and a bar or line chart beside the table. It still writes no figure of its own.

**Not included:** averages and percentages, money (rates and budgets), forecasts, and hours against the estimate. They can follow once people ask for them.

**Questions for the owner:**
- **Q-104-1, which hours count.**
  - **A (recommended):** approved hours, as "Hours logged" on the task page, with the submitted ones still waiting given beside them as `pending`.
  - **B:** approved and submitted together.
- **Q-104-2, whose retake it is, per person.** The history doesn't record who had the task when it was sent back.
  - **A (recommended):** the task's present assignee, and the answer says so. A task handed on counts for the person who has it now.
  - **B:** no retakes per person; only by department, sequence, project and week.
- **Q-104-3, who may compare people.**
  - **A (recommended):** the existing permissions decide. Anybody who can open the tasks can also have retakes and completed tasks added up per person, artists included; they can count them by hand today.
  - **B:** figures per person need `timelog.view_all` for every measure, so artists get only their own.

---

### CR-105: a person's employee code (**APPLIED**)

Asked for on 2026-12-24: "In person add employee code". **Approved 2026-12-24 with A for Q-105-1 to Q-105-3**, applied on
`feature/person-form-dropdowns` (`docs/sync/backend-cr-105-verification.md`). The other half of that request, Seniority, Availability and
Timezone chosen from lists on the person form, needs no backend change and is on `feature/person-form-dropdowns`.

**Problem.** A person in the directory (`masterdata.Person`) has no employee code: no field holds the number HR gives
an employee, so people with the same name can only be told apart by e-mail, which is hidden without
`masterdata.person.view_sensitive`. The person's `role` is their position (`masterdata.Position`), not an id of the person.

**Evidence.** `apps/masterdata/models/person.py` has no such field; `PersonService.writable` and `PersonSerializer.Meta.fields`
list none; `migrations/0002_team_membership.py` is the newest masterdata migration. The dev database holds 2,176 person rows (deleted ones included), every one with an empty seniority, availability and time zone.

**Why no frontend workaround.** There is nowhere to keep it: `description` is free text that other people edit, and a
code must be unique and searchable.

**Change.**
- `Person.employee_code`: `CharField(max_length=30, blank=True, default="", db_index=True)`. Migration `masterdata.0003`
  adds it, with a unique constraint on `Lower("employee_code")` among live people when it is not empty, as `email` has
  (`masterdata_person_uq_employee_code_ci`). Every existing person starts with none.
- `PersonService`: `employee_code` in `writable` and `unique_ci`; `clean_field` strips it and takes 1 to 30 letters, digits,
  `-`, `_`, `/` and `.` (no spaces), or nothing. A code already in use (case ignored) is a 400 on `employee_code`, as an
  e-mail in use is today.
- `PersonSerializer`: `employee_code` in `fields`, writable.
- `PersonViewSet`: `employee_code` in `search_fields` and `ordering_fields`; `PersonFilter`: `?employee_code=` (exact, case
  ignored).
- Docs: `docs/masterdata/CONTRACTS.md` §5.5 (DOM-MD-PER-12); `apps/core/tests/test_bootstrap.py`'s masterdata migration
  count raised. As applied: the committed OpenAPI snapshot is far behind the backend (1,879 lines differ), so it was not
  regenerated; `employee_code` is added to the frontend's `Person` type by hand and pinned against a new capture,
  `samples/masterdata/_person_employee_code_cr105_flow.json`, as CR-33 did for teams.
- Frontend, after the route: an Employee code input on the person form, a column, sort and search on the People list,
  and the code on the person page and in the CSV export.

**Not included.** Filling the code from the directory (LDAP `employeeNumber`) on sign-in or sync; it can follow once the
owner says which attribute the studio's directory uses.

**Questions for the owner:**
- **Q-105-1, the code's form.**
  - **A (recommended):** as HR gives it (e.g. `MA0123`), 1 to 30 characters as above, unique with case ignored.
  - **B:** it starts with `EMP-`, added by the create form as CR-56 does for departments and teams.
- **Q-105-2, required or not.**
  - **A (recommended):** optional. The 2,176 person rows there today have none.
  - **B:** required on a new person only; existing people keep none until edited.
- **Q-105-3, who sees it.**
  - **A (recommended):** whoever can open the person, as their name and department.
  - **B:** only holders of `masterdata.person.view_sensitive`, as e-mail and phone.

---

### CR-106: an administrator sets the password of a local account (**APPLIED** on `feature/admin-set-password`)

Asked for on 2026-12-24: "allow admin to change user password which are not directory users". **Approved 2026-12-24 with A for Q-106-1 to Q-106-3.**

**Problem.** An administrator cannot give a local account (one that does not sign in with the studio directory) a new
password. `POST identity/users/{id}/reset-password/` and `…/force-password-change/` only set `must_change_password`
and end the sessions: the person still has to sign in with the password they had. A person who forgot it has only
"Forgot password?", whose e-mail does not reach `@madassemblage.com` addresses today (the relay refuses them), so they
are locked out until someone works in the database.

**Evidence.** `UserViewSet` (`api/viewsets/user.py`) has no action that takes a password for another user; its
`change_password` is the caller's own, with `old_password`. `UserPasswordService.set_password` (admin, no old password)
is called only when a user is created. `PasswordService.set_password` already refuses a directory account
(`password_managed_by_directory`, ADR-0039 decision 8), applies the policy and history (DOM-PWD-01), ends every
session (SEC-TOK-04) and records `PASSWORD_CHANGED`.

**Why no frontend workaround.** No route sets another person's password.

**Change.** No migration, no new permission code.
- `POST /api/v1/identity/users/{id}/set-password/ {"new_password", "confirm_password", "must_change"}`, with
  `identity.user.reset_password` (held by platform-admin and org-admin, `IDENTITY_ADMIN_PERMISSIONS`) and the
  target rule of SEC-AUTHZ-06 (`ADMINISTRATIVE_ACTIONS`: nobody sets the password of a superuser unless a superuser,
  or of someone holding permissions they lack). `sensitive` throttle.
- Through `UserPasswordService.set_password` → `PasswordService.set_password`: a directory account is a 400
  `password_managed_by_directory` with nothing changed; the policy and the last 5 passwords apply (400 on
  `new_password`); `confirm_password` must match (400); every session and refresh token of the person ends.
- `must_change` (Q-106-1): when true, `must_change_password` is set after the change, so the person chooses their own
  password at the next sign-in.
- The security event `PASSWORD_CHANGED` carries `metadata.origin = "admin"` and the actor's id, never the password.
- 200 `{"detail", "must_change"}`.
- Frontend, after the route: **Set password** on a person's Account tab for a local login (not shown for a directory
  login, as Reset password is not), a dialog with the new password twice and "Ask them to choose their own at next
  sign-in"; the policy's messages on the field.
- Docs: `docs/identity/CONTRACTS.md` (API-ID users actions, SEC-AUTHZ-06), the user guide page if the Account tab is
  described there.

**Not included.** Sending the new password anywhere (the administrator gives it to the person); setting passwords of
several people at once; directory accounts (their password is changed in the directory).

**As applied** (`docs/sync/backend-cr-106-verification.md`): the policy's and history's messages, which `PasswordService`
raises as Django's `ValidationError` and DRF answered as `non_field_errors`, are answered on `new_password` by the
view; the contract is API-ID-10. The assistant's guide has a page for it.

**Questions for the owner:**
- **Q-106-1, the next sign-in.**
  - **A (recommended):** `must_change` defaults to true and can be unticked: the administrator knows the password, so
    the person replaces it at once unless told otherwise.
  - **B:** always true, no choice.
  - **C:** defaults to false.
- **Q-106-2, one's own account.**
  - **A (recommended):** refused (400 `own_account`): one's own password is changed with the current one, on the
    account page.
  - **B:** allowed.
- **Q-106-3, who may do it.**
  - **A (recommended):** holders of `identity.user.reset_password` (platform-admin, org-admin), under SEC-AUTHZ-06.
  - **B:** superusers only.

---

### CR-107: a platform administrator sees every user (**APPLIED** on `fix/platform-admin-sees-users`)

Asked for on 2026-12-24 ("proper fix"), after CR-106's **Set password** did not show for a platform-admin on dev.
**Approved 2026-12-24 with A for Q-107-1.**

**Problem.** `UserSelector.get_queryset` shows every user only to superusers and staff (`is_staff`); anyone else
sees only themselves, whatever their roles (ADR-0034, org-removal B7). A platform-admin who is not staff, as on dev
(`platform-admin` + `artist`, `is_staff` false), holds `identity.user.reset_password`, `.update`, `.deactivate` and
the rest, yet `GET identity/users/{id}/` of anyone else is 404, so a person's **Account** tab loads nothing and
offers none of its buttons (Set password, Reset password, Deactivate, Sign out everywhere…), and every
`POST identity/users/{id}/<action>/` is 404 too. The role grants what the directory then hides.

**Evidence.** `apps/identity/selectors/user.py:49` (`if user.is_superuser or user.is_staff: return qs`). The dev
account: `identity.user.reset_password` true, `is_staff` false. CR-101 already treats a holder of an ADMIN-priority
role as reaching every project (`ProductionBaseSelector.is_platform_admin`, `/auth/me` `all_projects`). CR-106's tests
made the administrator staff, which is why they did not show it.

**Why no frontend workaround.** The record is not returned.

**Change.** No migration, no permission code, no setting.
- `UserSelector.get_queryset`: superusers, staff **and holders of an active, live ADMIN-priority role** (Q-107-1)
  see every user; anyone else still only themselves. Permission codes still decide what they may do
  (`identity.user.view` to read, each action its own), and SEC-AUTHZ-06 still decides on whom: nobody acts on a
  superuser unless a superuser, nor on someone holding permissions they lack.
- The ADMIN-priority check moves into identity (`RoleSelector.holds_admin_role(user)`, direct role assignments, the
  same rule as CR-101), and `ProductionBaseSelector._has_global_admin_role` calls it, so the two cannot drift.
- `is_staff` keeps its other meanings (the admin site, DOM-MFA-08); SEC-AUTHZ-07 is unchanged.
- Docs: ADR-0034 (the directory is platform-global for staff, superusers and ADMIN-priority role holders),
  `docs/identity/CONTRACTS.md` (API-ID users list/retrieve), CR-106's verification (the gap).
- Tests: a non-staff platform-admin lists and reads another user and sets their password; a non-staff org-admin,
  lead or artist with `identity.user.view` still sees only themselves; a deleted or inactive ADMIN role, or one on a
  deleted assignment, does not count; SEC-AUTHZ-06 still refuses a superuser target.

**Not included.** Roles given through a group (CR-101 does not count them either); the frontend, which needs nothing.

**As applied** (`docs/sync/backend-cr-107-verification.md`): as written; no deviation.

**Questions for the owner:**
- **Q-107-1, who sees every user.**
  - **A (recommended):** holders of an ADMIN-priority role (today `platform-admin`), as CR-101.
  - **B:** also anyone holding an administrative identity code (CR-62's definition: an `identity.*` code other than
    `.view`), which adds `org-admin`.

---

### CR-108: an administrator changes a login's first and last name (**APPLIED** on `feature/login-email`)

Asked for on 2026-12-24: "Also it happened with name field add firstname lastname instade so that we can change".
**Approved 2026-12-24 with A for Q-108-1 to Q-108-3.**

**Problem.** A person with a login takes their name from it, so the person form refuses a new name
(`Owned by the linked user account; change it there.`). The name is the login's profile (`first_name`, `last_name`,
`display_name`), and only the person themselves (`PATCH /auth/me` profile, My account → Profile) or a superuser
(`/identity/profiles/{id}/`, `ProfileSelector`: superusers and oneself) can change it. A platform-admin or org-admin
who is not a superuser cannot correct anyone's name.

**Evidence.** `apps/identity/selectors/profile.py` (`user.is_superuser` or the caller's own profile);
`UserBaseSerializer` has no name fields; the person's name is `display_name`, else `first_name last_name`
(`masterdata/services/identity_link.identity_values`), so changing first and last alone would not move it.
A directory login's names are rewritten from the directory at each sign-in (`DirectorySignIn._write_profile`).

**Why no frontend workaround.** No route lets an administrator write another person's profile.

**Change.** No migration, no permission code.
- `PATCH /api/v1/identity/users/{id}/` also takes `first_name` and `last_name` (each up to 100, trimmed), under its
  rules today: `identity.user.update` and SEC-AUTHZ-06. They are written to the login's profile, and
  `display_name` becomes "First Last", in the same transaction, so the linked person's name follows (the
  existing sync, after commit). Both empty is a 400 (a person needs a name).
- The users list, detail and `PATCH` answers carry `first_name` and `last_name`.
- A directory login: `first_name`/`last_name` are a 400 `name_managed_by_directory`, nothing changed (Q-108-2).
- Frontend (Q-108-1, Q-108-3): see the questions.
- Docs: `docs/identity/CONTRACTS.md` API-ID-01; DOM-MD-PER-10's note in `docs/masterdata/CONTRACTS.md`.

**Not included.** A person without a login keeps one **Name** (`Person` has no first and last name; splitting it
needs a migration).

**As applied** (`docs/sync/backend-cr-108-verification.md`): as written; `POST identity/users/` ignores the names.

**Questions for the owner:**
- **Q-108-1, where.**
  - **A (recommended):** the person form shows **First name** and **Last name** in place of Name for a person with a
    local login, loaded from and saved to the login, to holders of `identity.user.update`; anyone else sees them
    read-only with where to change them.
  - **B:** a **Change name** dialog on the Account tab, beside Change e-mail; the person form keeps Name read-only.
- **Q-108-2, a directory login.**
  - **A (recommended):** refused (`name_managed_by_directory`): the next sign-in would put the directory's name back.
  - **B:** allowed, and overwritten at the next sign-in.
- **Q-108-3, the e-mail on the same form.**
  - **A (recommended):** the person form's **Email** is editable too for a local login, saved to the login, so a
    person is corrected in one place; Change e-mail stays on the Account tab.
  - **B:** Email stays read-only on the form; Change e-mail on the Account tab only.

---

### CR-109: an administrator changes a directory login's name (**APPLIED** on `feature/directory-names`)

Asked for on 2026-12-24 ("cant change name it's readonly"), for a directory person after CR-108.
**Approved 2026-12-24 with A for Q-109-1 to Q-109-3.**

**Problem.** A directory login's first and last name are copied from the directory at every sign-in
(`DirectorySignIn.refresh` → `_write_profile`) and by the directory sync (`services/directory/accounts.py`), so CR-108
refuses them (`name_managed_by_directory`, Q-108-2 = A) and the person form shows them read-only. On dev, 481 of
the 490 active logins are directory logins, so for nearly everyone a wrong or unwanted name (spelling, a
preferred name, a name the directory holds in another form) cannot be corrected in StudioHub.

**Evidence.** `apps/identity/services/directory/sign_in.py:259-300` (`refresh`, `_write_profile`: every non-empty
directory value replaces the profile's); `accounts.py:291` (the sync's copy); CR-108's refusal in
`UserService._set_profile_names`.

**Why no frontend workaround.** Any name written to the profile is replaced at the next sign-in.

**Change.**
- `Profile.name_set_here` (boolean, default false; migration `identity.0008`): set when an administrator changes the
  first or last name through `PATCH identity/users/{id}/` (CR-108), cleared by `"name_from_directory": true`
  on the same route (Q-109-2).
- The sign-in refresh and the directory sync leave `first_name`, `last_name` and `display_name` alone while
  `name_set_here` is true; the e-mail is still copied from the directory (Q-109-3).
- CR-108's refusal of a directory login's names is lifted; the e-mail of a directory login stays refused on the
  person form (read-only, "from the studio directory").
- Every users answer carries `name_set_here`.
- Frontend: a directory person's Edit form shows **First name** and **Last name**, editable for holders of
  `identity.user.update`, with "Kept here: the directory's name no longer replaces it at sign-in"; a person whose
  name was set here gets **Use the directory's name again** (Q-109-2). Email stays read-only for a directory login.
- Docs: ADR-0039 decision 7 (what sign-in copies) amended; `docs/identity/CONTRACTS.md` SEC-LOGIN-07 and API-ID-01;
  `docs/masterdata/CONTRACTS.md` DOM-MD-PER-03.

**Not included.** A directory login's e-mail (it ties the account to its directory entry and is refreshed at sign-in;
changing it in StudioHub would be undone); changing the directory itself.

**Questions for the owner:**
- **Q-109-1, what the directory does afterwards.**
  - **A (recommended):** once an administrator sets a name, sign-in and the sync stop copying the name for that
    login (a flag on the profile; one migration); every other directory login is copied as now.
  - **B:** sign-in and the sync copy a name only into an empty profile, for everyone (no migration), so a name
    changed later in the directory never reaches StudioHub.
- **Q-109-2, going back.**
  - **A (recommended):** **Use the directory's name again** on the form clears the flag; the next sign-in or sync copies
    the directory's name.
  - **B:** no way back in the web application.
- **Q-109-3, the e-mail.**
  - **A (recommended):** still copied from the directory and read-only here.
  - **B:** editable and kept like the name.

**As applied** (`docs/sync/backend-cr-109-verification.md`): as written. `NameManagedByDirectory` is removed; the
box is **Use the studio directory's name again**, sent alone; `name_from_directory` is refused with a name and for a
local login; the directory login's e-mail is unchanged (the person form does not offer it).

---

### CR-110: a platform administrator gives and removes roles (**APPLIED** on `fix/platform-admin-gives-roles`)

Asked for on 2026-12-28 ("Platform admin also can change user role").
**Approved 2026-12-28 with A for Q-110-1 and Q-110-2.**

**Problem.** Every role `init_platform` seeds (`artist`, `lead-artist`, `vfx-supervisor`, `platform-admin`, …) is
`is_system=True`, and `RoleService.assign_user` and `unassign_user` call `_guard_system_mutation`, which lets only a
superuser touch a system role. So a platform-admin who is not a superuser holds `identity.role.update` and every
permission of those roles, yet **Give role** and **Remove role** on Access → People, the role page's Users and
CR-96's **Add from directory** with a role all answer 403 "System records may only be modified by a superuser."
Only the custom roles an administrator made can be given.

**Evidence.** `apps/identity/services/rbac.py:461` and `:516` (`_guard_system_mutation(role, actor)` in assign and
unassign); `apps/core/management/commands/init_platform.py:659` (`"is_system": True` for every seeded role).
`apps/identity/tests/security/test_cr96_directory_add.py::TestWhoMayAdd::test_a_system_role_needs_a_superuser_and_nothing_is_made`
passes on the test database today: a platform-admin giving `lead-artist` gets 403.

**Why no frontend workaround.** The backend refuses the write.

**Change.** No migration, no permission code, no setting.
- `assign_user` and `unassign_user` no longer call `_guard_system_mutation`. The system flag still protects the
  role itself: only a superuser renames it, edits its permissions, attaches it to a group or detaches it, and nobody deletes it
  (DOM-RBAC-03 unchanged).
- What still decides who may give or remove a role: the route's `identity.role.update` (among seeded roles, only
  platform-admin); DOM-RBAC-04, the actor holds every permission the role grants (assign today, **remove too**,
  Q-110-2); SEC-AUTHZ-06, `UserAdministrationGuard.require_may_administer(actor, user)` on both: only a superuser
  changes a superuser's roles, nobody changes the roles of someone holding permissions they lack (Q-110-2); not
  your own roles; DOM-RBAC-05, the last administrator keeps theirs; the security event and cache invalidation as now.
- CR-96's directory add gives the role through `assign_user`, so a platform-admin may give a system role there too;
  its up-front check follows.
- Docs: `docs/identity/CONTRACTS.md` (API-RBAC-03, API-ID-09's "a system role a superuser", DOM-RBAC-04,
  SEC-AUTHZ-06), the user guide page on giving roles if it says superuser.
- Tests: a non-superuser platform-admin gives and removes `lead-artist` (API and service) and adds a directory
  person with it; an org-admin is still 403 (no `identity.role.update`); a platform-admin cannot remove a role from
  a superuser or give/remove one on someone who holds more; editing a system role's permissions still needs a
  superuser; the CR-96 test above turns into "a platform-admin may give a system role".

**Not included.** System groups (membership and roles stay superuser-only: Q-110-1); the frontend, which needs
nothing.

**Questions for the owner:**
- **Q-110-1, what opens.**
  - **A (recommended):** giving and removing a role to a person only.
  - **B:** also adding people to and removing them from system groups (`GroupService.add_member`/`remove_member`).
- **Q-110-2, removing.**
  - **A (recommended):** removing a role needs what giving it needs: you hold everything the role grants, and the
    person does not hold more than you (so a platform-admin may remove `platform-admin` from another platform-admin,
    never from a superuser).
  - **B:** removing keeps today's rules (no check on the role or the person) apart from the system guard.

**As applied** (`docs/sync/backend-cr-110-verification.md`): as written. `UserAdministrationGuard` now asks
`PermissionResolver` directly so the RBAC service can use it without an import cycle. In CR-96's add, an existing
account that holds more than the caller makes the whole add 403 with nothing made.

---

### CR-111: StudioHub reads the Muster render farm (**APPROVED**, amended 2026-12-30, phase R1, read only; **backend built** on `feature/muster-farm`)

Asked for on 2026-12-28 ("we have muster server and cloud render servers, how would we integrate in studio hub";
then "lets first focus on local muster server"). The studio runs **Muster 9** with its web server on; artists
submit renders **from Maya** with Muster's own submitter. Cloud rendering is left for later.
**Approved 2026-12-28 with A for Q-111-1 to Q-111-5.** Building waits for the samples below.

**Problem.** StudioHub knows nothing about renders. A lead cannot see which shots are rendering, failed or done
without opening the Muster Console, an artist cannot see their render beside their task, and nothing links a
Muster job to the task, shot and project it belongs to. That link is what phase R2 (a finished render becomes a
version for review through CR-77's image-sequence submit) needs.

**Evidence.**
- No render job model or route exists. The only farm reference is the unused `PublishDestination.TYPE_RENDER_FARM`
  (`apps/publishing/models/__init__.py:344`).
- Muster 9's documentation ([RESTful HTTP API](https://www.vvertex.com/wiki900/doku.php?id=muster:9.0:restful_http_api)):
  the Dispatcher's web server answers JSON on port 9890 (HTTPS 9891) under `/api/`. `GET /api/login?username=&password=`
  gives an `authToken` that every later call carries in the query string. `GET /api/queue/list` lists jobs with
  `$filter`, `$select`, `$top`, `$skip`, `$orderby`. `/api/chunks/list` gives a job's chunks. Job fields include
  name, owner, status, progress, project, department, output folder and the template's attributes (the Maya
  template's `job_file` is the scene, plus `start_frame`/`end_frame`). Muster's Python library is not needed.
- **Not yet captured:** a real response from the studio's Dispatcher. The documentation gives no list of job status
  values and nothing for Muster 10. Before any code, a read-only Muster account is used to save `queue/list`,
  `chunks/list` and `templates/list` answers to `docs/sync/samples/rendering/`, and the status mapping and the
  matching below are checked against them.

**Why no frontend workaround.** The browser cannot reach the Dispatcher, and must not hold a farm password.

**Change** (a new app `apps/rendering`, the `identity` layout):
- **Connection.** `MusterConfiguration`, one row like `DirectoryConfiguration`: enabled (off by default), address,
  HTTPS and the certificate check, a service account, the password encrypted under a new
  `RENDER_FARM_ENCRYPTION_KEY` (fail closed without it, Q-111-4). Read and edited on a Settings screen with
  `render.farm.manage` (platform-admin), with **Test connection** answering a fixed sentence per cause as CR-63
  does. The password and the token are never logged and never returned.
- **Sync.** A Celery beat task `rendering.sync_muster` every minute (Q-111-3): signs in, reads the queue, writes one
  `RenderJob` per Muster job (Muster's id, name, owner, template, status, progress, frame range, scene file, output
  folder, submitted/started/finished times, last seen). A job gone from Muster is marked removed, not deleted. A
  Dispatcher that does not answer leaves the rows as they were, with the time of the last good sync shown. It talks
  to Muster through a small client on Python's standard library: no new dependency. Each run is a Background Job
  row (CR-97).
- **Link to StudioHub** (Q-111-1), in this order, the first that matches wins:
  1. the scene file lies under a project's work root and fits its work-folder pattern (CR-82), which gives the
     task;
  2. the output folder fits the project's render folder (CR-84);
  3. otherwise the job is **unlinked**: listed for farm managers only, never guessed.

  The owner is matched to an active StudioHub user by username, case ignored (Q-111-2). A job is linked again only
  while it has no task.
- **Who sees what** (Q-111-5). A linked job is seen by whoever may open its task (`scope_by_project_membership`,
  vendors and clients left out). The project's Farm page needs `render.view` (platform-admin, org-admin,
  production-admin, vfx-supervisor, lead-artist). Unlinked jobs need `render.farm.manage`.
- **Routes**, read only: `GET rendering/jobs/` (`?project=`, `?task=`, `?shot=`, `?status=`, `?owner=me`,
  `?linked=`), `GET rendering/jobs/{id}/`, `GET rendering/jobs/{id}/chunks/` (asked from Muster on demand), and
  `GET`/`PUT rendering/settings/` and `POST rendering/settings/test/`. Nothing is sent to Muster beyond reads.
- **Frontend.** A Farm page for the toolbar's project (running, queued, failed, done, with progress); a Renders
  block on the task and shot pages; a render chip on My Work; the Settings → Render farm screen; a user guide page.
- **Docs.** `docs/apps/rendering.md`, an ADR (an outside system's data in StudioHub, synced and never trusted for
  access), the deploy checklist (the key, the beat entry, network reach from the server to the Dispatcher).

**Not included.** Anything that changes Muster (submit, pause, retry, priority): phase R3. A finished render made
into a version for review: phase R2. Cloud rendering. Farm costs.

**Questions for the owner:**
- **Q-111-1, linking a job to a task.**
  - **A (recommended):** by the scene file's place under the project's work folder (CR-82), then the output folder
    under the render folder (CR-84); otherwise unlinked. Needs those patterns set on each project.
  - **B:** by a code the artist types into Muster's job name or project field, e.g. the task code.
- **Q-111-2, owners.**
  - **A (recommended):** Muster's owner username equals the StudioHub username (Muster signs in through the same
    directory).
  - **B:** a mapping table edited by a farm manager.
- **Q-111-3, how often.** **A (recommended):** every minute. **B:** every 15 seconds while a job is running.
- **Q-111-4, the password's key.** **A (recommended):** a new `RENDER_FARM_ENCRYPTION_KEY`. **B:** reuse
  `DIRECTORY_ENCRYPTION_KEY`.
- **Q-111-5, the Farm page.** **A (recommended):** `render.view` for the roles above; artists see their own jobs
  on My Work and their task. **B:** everyone internal sees the whole project's farm.

**As built so far** (2026-12-28, [`docs/apps/rendering.md`](../apps/rendering.md), ADR-0045): the app, its two
models and migration `rendering.0001`; the linking rules; `RenderJobService.apply`, which writes one complete read of
the queue given as `FarmJob` records, so nothing past the client knows Muster's field names; `GET rendering/jobs/`,
`GET rendering/jobs/{id}/`, `GET`/`PATCH rendering/settings/`; `render.view` and `render.farm.manage` (renamed from
`rendering.farm.manage` to sit beside `render.view`) seeded by `init_platform`; `RENDER_FARM_ENCRYPTION_KEY`. Publishing's
pattern language gained `read` (a path back into codes), offered through `publishing.work_paths`. Tests: 63 new, every
rule mutation-checked. **Waiting for the samples:** the Muster client, its status mapping, `POST rendering/settings/test/`,
`GET rendering/jobs/{id}/chunks/` and the beat task. **Not started:** the frontend.

**Amended 2026-12-30, by the owner, after reading the studio's Dispatcher** (`http://192.168.1.33:9890`, Muster
9, GET only; samples in [`docs/sync/samples/rendering/`](samples/rendering/), artists renamed):
- **Q-111-2 becomes "the artist in the job's name".** Jobs are submitted under shared logins (`admin` 5,795 jobs,
  `lite` 1,674); the artist is only in the name, `..._v003_1001_1067_haidar.ali_left_fog03_bty`. The owner is the
  last `first.last` part of the name, matched to the directory login of that username; without one, the farm login
  as before. Owner's words: "yes" to taking the owner from the job name.
- **Q-111-1 gains a first rule, the farm's own codes.** Muster's Shot field reads `gro/100/0230/Lighting`
  (project, sequence, shot, step) on 5,259 jobs, and previz jobs name them, `gro_shot_210_0920_previz_lyt_...`. The
  task is the shot's one live task whose department or task type is the step; the folder rules follow as before
  and need nothing set for this. Owner's words: "yes" to linking by Muster's Shot field.
- **Only the projects named, render jobs only.** The whole queue is 7,472 jobs (63 MB). Owner: "we just want the GRO
  project jobs not others", "only render jobs". `MusterConfiguration.projects` names the farm projects to follow
  (at least one before the sync is on); a job with an empty project follows by its name's prefix. A render job is a
  frame-based one (`packetType` 1); the command template's copy and movie jobs (8) are left out. Nothing else is
  stored.
- **Plain HTTP to a private IP address.** The Dispatcher serves HTTP only; HTTPS stays required for a name or a
  public address, since the sign-in carries the password in the address.
- **What the Dispatcher really does:** `$select`, and `$skip` with `$top`, work; `$filter` and `$orderby` are
  ignored; the queue comes oldest first; there is no `queue/get`; `chunks/list` ignored `jobId` (chunks stay
  unbuilt). Job status numbers, read from the queue and its chunks: 1 idle, 2 in progress, 4 with warnings, 8 with
  errors, 1024 completed, 2048 completed with warnings, 4096 completed with errors; `isPaused` apart. A wrong
  password answers `sign_in_refused`.
- On production, GRO was made to receive the jobs: 37 sequences, 399 shots, 414 tasks (Lighting, Scout, Previz),
  each assigned to its newest render's artist, the 28 artists added from the directory (CR-96).

**As built 2026-12-30** (on top of the part above; migration `rendering.0002`): the client
(`services/muster_client.py`, GET only, `MusterFault` reasons), the mapping (`services/muster_mapping.py`), the sync
(`services/sync.py`: the job fields every minute, about 5 MB; `attributes` only from the first job StudioHub does not
have; a failure writes nothing and leaves `last_sync_error`; an empty queue is not taken as every job removed), the
beat task `rendering.sync_muster` with a lock, `POST rendering/settings/test/` (`ok`, `reason`, `detail`), the farm-shot
linking rule, `projects`, `farm_sequence`/`farm_shot`. Checked against the real Dispatcher read only: 1,554 GRO render
jobs, every status mapped, an artist on 1,544. **Not built:** chunks. A run is
a Background Jobs row only when it fails (CR-112). **Frontend 2026-12-30:** Settings → Render farm
(`frontend/src/modules/rendering`, `src/api/rendering/farmSettings.ts`, pinned to
`samples/rendering/_render_farm_settings_flow.json` from `docs/sync/tools/test_capture_render_farm.py`); the task page's
Renders tab (`modules/rendering/components/TaskRenders.tsx`, `src/api/rendering/jobs.ts`, pinned to
`samples/rendering/_render_jobs_flow.json` from `docs/sync/tools/test_capture_render_jobs.py`); the Farm page `/farm`
(`modules/rendering/farm.tsx`, `render.view`, the toolbar's project, the same sample's `farm_*` answers); the shot
page's Renders tab (`?shot=`, the sample's `shot_jobs_*` answers); My Work's render chip (`owner=me&removed=false`, the
sample's `my_work_*` answers).

### CR-112: a frequent task's quiet runs stay off Background Jobs (**APPLIED** on `feature/muster-farm`)

Asked for on 2026-12-30 ("yes start with CR-112"), after CR-111's farm sync.

**Problem.** CR-97 records every Celery task run as a `BackgroundJob` row. The farm sync `rendering.sync_muster`
runs every minute (CR-111, Q-111-3): 1,440 rows a day, about 43,000 kept for `BACKGROUND_JOB_RETENTION_DAYS` (30).
They would bury the Background Jobs page, whose other tasks run hourly at most (beat's most frequent is
`production.sweep_review_media`, every 10 minutes), and the rows say nothing a person needs: the sync's own state
(`last_synced_at`, `last_sync_error`) is on Settings → Render farm.

**Evidence.** `apps/audit/signals/celery_jobs.py`: `on_publish`, `on_prerun`, `on_postrun`, `on_failure`,
`on_retry` and `on_revoked` all call `_record(task_id, name, ...)`; nothing leaves a task out. A farm that does not
answer is not a task failure: `MusterSyncService.run` catches it and writes `last_sync_error`, so the task completes.

**Change.**
- A setting `BACKGROUND_JOB_QUIET_TASKS` (`config/settings/components/audit.py`), a tuple of task names, default
  `("rendering.sync_muster",)`; the audit app reads it and names no other app's task in its code.
- In `_record`: for a task named there, nothing is written unless the write makes the row `failed` (`on_failure`,
  `on_postrun` with `FAILURE`), which makes the row as today. So a run that crashes (a bug, the database gone) is on
  the page with its error; a run that worked, waited or was retried is not. A quiet task's row that exists is left
  as it is.
- Tests in `apps/audit/tests/` (a quiet task's success leaves no row, its failure makes one with the error, another
  task unchanged); `docs/apps/` and CR-97's note updated.

**Why no frontend workaround.** A filter on the page would still keep 43,000 rows in the table and in the purge.

**Not included.** Counting or sampling quiet runs; changing the retention.

**Questions for the owner:**
- **Q-112-1, which runs of a quiet task are kept.**
  - **A (recommended):** only failed ones, as above.
  - **B:** none at all.
- **Q-112-2, where the list lives.**
  - **A (recommended):** the setting, defaulting to the farm sync, changeable per server by settings only.
  - **B:** a fixed list in the audit app.

**Approved 2026-12-30 with A for Q-112-1 and Q-112-2. Applied** the same day: `BACKGROUND_JOB_QUIET_TASKS`
(`config/settings/components/audit.py`, imported in `base.py`), the check in `celery_jobs._record`; 5 tests in
`apps/audit/tests/test_cr97_task_jobs.py` (`TestQuietTasks`), both rules mutation-checked.

### CR-113: the render jobs list pages (**APPLIED** on `feature/muster-farm`)

Asked for on 2026-12-30 ("next"), before CR-111's Farm page.

**Problem.** `GET rendering/jobs/` answers every job the caller may see in one bare array: the rendering viewsets
are `BaseViewSet`s, whose `PaginationMixin` sets `pagination_class = None`. GRO alone holds 1,554 jobs and gains
about 50 a day; a holder of `render.farm.manage` would get every one on every visit, and the Farm page would ask
again every minute while a job is running.

**Evidence.** `apps/core/api/mixins/pagination.py` (`pagination_class = None`); `apps/rendering/api/viewsets.py`
sets none; `samples/rendering/_render_jobs_flow.json` is a bare array. The routes that page set
`pagination_class = StandardPagination` (tasks, assets, deliveries, notifications, the audit lists).

**Change.**
- `RenderJobViewSet.pagination_class = StandardPagination`: `{count, next, previous, results}`, `page`, `page_size`
  (default 25, at most 500), as every paged list. Filters, search and ordering unchanged; `retrieve` unchanged.
- Backend tests: the list answers pages; `_ids` in `test_api.py` already reads `results`.
- Frontend (same branch): `renderJobsApi.list` returns a page; the task page's Renders tab uses `usePaginatedList` with
  `Pagination` and its every-minute refresh; the samples are captured again.

**Why no frontend workaround.** The browser cannot ask for less than the whole list.

**Nobody else reads it yet:** the route is new (CR-111) and only the Renders tab on this branch calls it.

**Question for the owner:**
- **Q-113-1, the default page size.**
  - **A (recommended):** the standard 25, like the other lists; the Renders tab and the Farm page offer the usual page
    sizes.
  - **B:** 100 for this route only.

**Approved 2026-12-30 with A. Applied** the same day: `RenderJobViewSet.pagination_class = StandardPagination`;
`TestPaging` in `apps/rendering/tests/test_api.py` (pages of 25, the second page, `page_size` asked and capped; both
fail without the change); the samples captured again, with two pages of two
(`samples/rendering/_render_jobs_flow.json`); `renderJobsApi.list` is a `listFetcher`, the Renders tab uses
`usePaginatedList` and `Pagination`, and a test checks it asks again after a minute only while a job can change.

### CR-114: restore brings back a deleted or archived login (**APPROVED** 2026-12-30, A/A/A)

Asked for on 2026-12-30, after swapnil.wani's login on the dev site could only be brought back from a shell.

**Problem.** Four faults in one place, each checked through the API as a platform administrator on the test database
(a throwaway probe, rolled back):

| Request | Today |
|---|---|
| `DELETE identity/users/{id}/` | 204; `is_deleted` true, **`is_active` left true** |
| `GET`, `POST …/restore/`, `POST …/activate/` on that login | **404** each; the list leaves it out |
| `POST identity/users/` with the deleted login's e-mail (any case) | **500**: an unhandled `ValueError("User with this email already exists.")` (an active login's e-mail is a 400) |
| `POST …/archive/`, then `POST …/restore/` | 200 "User restored successfully.", but the login **stays inactive** |

So no route can bring back a deleted login (the restore route is the one route meant for it, and it cannot find it);
its e-mail is taken for good, with a server error, and CR-96's **Add from directory** answers `email_taken` for that
person; and the Account tab's **Restore** ("Restore this archived login?") does nothing to an archived login. On the
dev site swapnil.wani was in the directory, his person record still pointed at his deleted login (so its Account
tab could only fail), and the only way back was `UserService.restore`/`activate` from a shell.

**Evidence.**
- `UserViewSet.get_object` reads `UserSelector.get_queryset`, which starts from `User.objects`, and `UserManager`
  answers `alive()` rows only (`apps/identity/managers/user.py`); `restore` is a detail action, so it looks among
  live logins only.
- `UserService.restore` is `SoftDeleteService.restore`: `is_deleted = False`, nothing else. `archive` is
  `_close_account` (`is_active = False`, sessions, tokens and keys ended) and leaves `is_deleted` false, so restoring
  an archived login changes nothing.
- `UserValidator.validate_email_unique` looks in `User.all_objects` and raises a bare `ValueError`; the serializer's
  own unique check looks at live logins only, so only a deleted login's e-mail reaches the `ValueError`.
- `SoftDeleteService.delete` sets `is_deleted` only; such a login cannot sign in (authentication reads live logins),
  but it stays "active".

**Change.**
1. **Find it.** For a caller who sees every user (a superuser, staff, or a holder of an ADMIN-priority role, CR-107's
   rule; anyone else is unchanged), `retrieve` and `restore` also find a deleted login, and the list takes
   `?deleted=true` (deleted logins only; the default stays live only). Every row carries `is_deleted`.
2. **Restore brings it back, able to sign in.** `restore` clears `is_deleted` and, when the login is inactive (archived,
   or deleted after being deactivated), activates it through `UserService.activate`: the tokens suspended with the
   account come back, a deliberately revoked one does not (as today). It keeps `identity.user.restore` and
   SEC-AUTHZ-06 (no login that outranks the caller). A live, active login answers 200 with nothing changed. (A 409
   for "another login took its e-mail meanwhile" was proposed here and left out when applied: the database's
   `uniq_identity_user_email_lower` covers deleted logins too, so it can never happen.)
3. **Delete closes it.** `DELETE` also runs `_close_account` (inactive; sessions, tokens and keys ended), so a deleted
   login is never "active".
4. **No 500.** `POST identity/users/` with a deleted login's e-mail is a 400 on `email`, code `email_taken_deleted`,
   so the screen can offer Restore. (Applied without the deleted login's `id` in the answer: the screen finds it with
   `?deleted=true&email=`, which only those who may restore it are answered, so the refusal tells nobody more than
   that the address is taken.)
- Backend tests for each line of the table above (each fails without its change); `docs/identity/CONTRACTS.md`
  API-ID-01 and SEC-AUTHZ-06's list unchanged in substance.
- Frontend (same branch): the Account tab reads a deleted login (`is_deleted`) and offers **Restore** only for a
  deleted or inactive login ("Restore this login so the person can sign in again?"), Deactivate/Archive only for an
  active one; a new login refused with `email_taken_deleted` offers to restore that login instead. The samples are
  captured again.

**Why no frontend workaround.** The browser cannot read or restore a login the API does not find, and cannot turn a
500 into a reason.

**Questions for the owner:**
- **Q-114-1, what restore does.**
  - **A (recommended):** undelete and, when inactive, activate: the person can sign in again in one step, as the
    screen promises.
  - **B:** undelete only; **Activate** stays a second step.
- **Q-114-2, where deleted logins show.**
  - **A (recommended):** on the person's Account tab (their person still points at the login) and in
    `?deleted=true` for scripts; no new screen.
  - **B:** also a **Deleted** filter on Access → People.
- **Q-114-3, `DELETE` closes the account (change 3).**
  - **A (recommended):** yes, as archive does.
  - **B:** leave `DELETE` as it is.

**Applied** 2026-12-30 on `fix/restore-deleted-accounts` (`docs/sync/backend-cr-114-verification.md`), as approved
(A/A/A) with the two corrections above. `UserSelector.get_queryset` (`retrieve` and `restore` reach deleted logins,
`?deleted=true` lists them, both only for `sees_everyone`), `UserService.restore` and `delete`,
`EmailTakenByDeletedLogin` (`apps/identity/exceptions/account.py`), `is_deleted` on every users answer; no migration.
Tests: `apps/identity/tests/security/test_cr114_restore_logins.py`; samples: `identity/_restore_logins_cr114_flow.json`
(`docs/sync/tools/test_capture_restore_logins_cr114.py`).
