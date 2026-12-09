# CR-74 verification: a deleted project's deliveries, files and schedules leave the lists

Branch `fix/deleted-project-leftovers` (from `develop` 3c58ab93). Approved by the owner on 2026-12-09, Q-74-1 = A, Q-74-2 = A. Entry: `docs/sync/backend-change-requests.md` CR-74. Decision D-50 (`docs/production/DECISIONS.md`), contract C-98 (`docs/production/CONTRACTS.md`).

## Deploying

No migration, setting, dependency or permission code, and no frontend change. Rebuild the django image (and restart the Celery workers, which run the same code).

## What changed

- `ProductionBaseSelector.visible_project_ids` leaves out deleted projects; `include_deleted=True` keeps them, and the audit log's `AuditScope` asks for that.
- CR-73's filter is public as `ProductionBaseSelector.without_deleted_projects`. These selectors apply it before their membership filter, so administrators lose the rows too: `DeliverySelector`, `MilestoneSelector`, `PublishSelector`, `PublishedFileSelector` and the inbox's published-file source, `PathTemplateSelector`, `TaskTemplateSelector`, and the calendar's `ViewerScope` (`filter_events`, `sees_event`). Rows without a project stay.
- `VersionSelector.resolve_visible` answers `None` for a deleted project's version. Found by the tests: a superuser could still register a file on one. It is used by file registration and publish job creation only.
- Schedule rows load their event's project with the row (`select_related("event__project")`), because `sees_event` reads it.

## Tests

- `apps/production/tests/test_cr74_deleted_project_leftovers.py` (14):
  - every record type listed and opened as production admin, VFX supervisor and superuser, before the delete, after it and after the restore;
  - milestone and delivery edits and a publish job action are 404, and nothing changes;
  - no file and no job on a deleted project's version, and both work again after the restore;
  - another project's records and studio-wide rows stay;
  - every event visibility, its creator included;
  - the inbox, for a member and a superuser;
  - the audit scope keeps the project;
  - the schedule's `select_related`.
- All of `apps/production`, `notifications`, `publishing`, `deliveries`, `scheduling`, `audit` and `core`: 5,249 passed.
- Mutation-checked: 13 changes, all caught. The first run left the inbox's file filter uncaught, because only a member was tested; a superuser recipient was added. The `select_related` in `services/booking.py` is a query-count change only and is not covered.
- ruff check clean; `manage.py check` and `makemigrations --check` clean. No browser run: no screen changed.

## Known limits

- Capacity is unchanged (Q-74-2 = A): bookings on a deleted project's tasks still count, and a member who is not an administrator sees them as "Booked on another project". An administrator still sees the task's title on such a booking.
- `ProductionBaseSelector.user_has_project_access` is unchanged and still answers yes for a deleted project; the routes covered here reach a record through the selectors above, or through `resolve_visible`, before it is asked. Other callers of it were not reviewed for deleted projects.
