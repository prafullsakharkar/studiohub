# CR-52 verification: files on a version, review, shot, asset or task

Branch `feature/record-attachments` (from `develop` 6fae94f4). Approved by the owner on 2026-12-08. Entry: `docs/sync/backend-change-requests.md` CR-52. Decision D-46 (`docs/production/DECISIONS.md`), contracts C-86 to C-88 (`docs/production/CONTRACTS.md`).

## Deploying

One migration (`core.0003`, two columns and an index, no data change) and one new permission code: run `manage.py migrate`, then `manage.py init_platform` (seeds `file.delete` for production-admin, vfx-supervisor and org-admin). Rebuild the django and nginx images. No setting or dependency. nginx already accepts attachment uploads up to 520 MB.

## What changed

| File | Change |
|---|---|
| `apps/core/models/attachment.py`, `migrations/0003_cr52_attachment_record.py` | `entity_type`, `entity_id`, an index on the pair |
| `apps/core/services/attachment_records.py` (new) | What core asks about records, through the provider `core.attachment_records` |
| `apps/production/selectors/attachment_records.py` (new), `providers.py` | Production's answers: the five kinds of record, who may open them, `file.delete` |
| `apps/core/{selectors,api/serializers,api/viewsets}/attachment.py` | Visibility, the record check, filters, `created_by_name`, who edits and deletes |
| `apps/core/events/attachment_events.py`, `apps/audit/events/handlers.py` | The audit row names the record |
| `apps/production/services/archive_admin.py` | A permanent delete takes the records' files along |
| `apps/production/constants/permissions.py`, `init_platform.py` | `file.delete` |
| `frontend/src/api/core/attachments.ts`, `src/components/attachments/RecordAttachments.tsx` (new) | The Attachments tab: list, add (several at once), download, delete |
| The shot, asset, task, version and review pages | The tab |

## Tests

- Backend `test_cr52_record_attachments.py` (27): each kind of record, outsiders, the view code, vendor and client members, a member who left, archive and restore, the list without a record, refused records, editing, deleting, the audit row, no provider, and the permanent delete with its dry run. Also run: all of `apps/core` and `apps/audit`, the CR-68, role matrix, scoped credential and restricted session tests. Not the full suite.
- Frontend: `RecordAttachments.test.tsx` (6) and the asset page. Gates: typecheck, Biome (0 errors), 2,328 tests in 208 files, build.
- Mutation-checked, 9 backend changes, all caught.
- Not run: the live browser smoke.

## Samples

`docs/sync/samples/core/_attachments_cr52.json` (`docs/sync/tools/test_capture_attachments_cr52.py`, pytest test database).

## Known limits

- No "internal only" files: a vendor or client who can open the record sees them (D-46).
- The server's existing limits hold: 512 MB a file, 60 uploads an hour and 5 GB in all per person, and a list of accepted file types.
- Files of an archived record still count towards their uploader's 5 GB.
- Episodes, sequences, playlists and projects have no attachments.
