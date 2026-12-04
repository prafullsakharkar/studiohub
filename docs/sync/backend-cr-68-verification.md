# CR-68 verification: archiving takes everything under a record along; the Archived items page

Branch `feature/archive-cascade` (from `main` 5db78265). Requested and approved by the owner on 2026-12-04. Entry: `docs/sync/backend-change-requests.md` CR-68. Decision: `docs/production/DECISIONS.md` D-44 (replaces D-13). Contracts: `docs/production/CONTRACTS.md` C-79 to C-83 (C-26/C-26a superseded).

## What changed

### Backend

| File | Change |
|---|---|
| `apps/production/services/archive_cascade.py` (new) | `tree()` (the rows under a record), `archive_tree()`, `restore_tree()`, `ensure_parents_live()`, `ArchiveCascadeMixin` (after the soft delete: archive the tree; before a restore: parent check; after it: the batch back) |
| `apps/production/services/{episode,sequence,shot,asset,task,version,timelog}.py` | `ArchiveCascadeMixin` first in the bases; episodes and sequences no longer call `ensure_no_live_children` |
| `apps/production/validators/hierarchy.py` | Only the asset rule (C5) remains |
| `apps/production/services/bulk.py` | `bulk_restore` reports a refused item as `blocked` |
| `apps/production/models/*` (11), `migrations/0020_cr68_archive_batch.py` | `archive_batch_id` (nullable, indexed, not editable) on Episode, Sequence, Shot, Asset, Task, Version, Timelog, ShotAsset, PlaylistEntry, ReviewItem, ProjectNote |
| `apps/production/selectors/archive_admin.py` (new) | The page's rows across every project, `archived_with` resolved |
| `apps/production/services/archive_admin.py` (new) | Restore (entity restore plus status) and purge (tree deepest first, protectors found by Django's collector and deleted first; dry run rolled back; one audit row) |
| `apps/production/api/views/archive_admin.py`, `api/serializers/archive_admin.py` (new), `api/urls.py` | `GET /api/v1/production/archive/`, `POST …/restore/`, `POST …/purge/`, all `production.purge` |
| `apps/production/constants/permissions.py`, `apps/core/management/commands/init_platform.py` | `ArchiveAdminPermissions.PURGE = "production.purge"`, seeded; platform-admin only (it holds the full catalog) |

### Frontend

| File | Change |
|---|---|
| `src/api/production/archive.ts` (new) | Typed routes, row and purge shapes from `_archive_cr68.json`, `purgeLabel` |
| `src/modules/settings/pages/ArchivedItemsPage.tsx` (new) | The page: search, type, project, "Also show rows archived with a parent", Restore, Delete permanently (dry-run counts, typed code) |
| `src/modules/settings/{index.ts,SystemNav.tsx}`, `src/layouts/Sidebar.tsx`, `src/routes/AppRoutes.tsx`, `src/core/permissions/{routePermissionsRegistry,backendCodes}.ts` | Route `/settings/system/archive` under `production.purge`; links in the sidebar SETTINGS section and the system-sections bar |
| `src/modules/directory/{types.ts,DirectoryListPage.tsx}` | `deleteNote`: a sentence added to the archive confirmation |
| `src/modules/production/structure/lists.tsx`, `work/{shots,assets,tasks}.tsx`, `shots/pages/ShotWorkspacePage.tsx`, `assets/pages/AssetWorkspacePage.tsx` | The archive confirmations say what is archived along (the sequence one no longer says "One that still has live children is refused") |

### Samples and tools

`docs/sync/tools/test_capture_archive_cr68.py` writes `docs/sync/samples/production/_archive_cr68.json` (archive a sequence, a refused restore of its shot, the page's list with and without the rows a parent took along, a 403, a dry run, the purge, the empty list after it). `docs/sync/samples/_misc/permissions.json` gains `production.purge`.

## Tests

### Backend: `apps/production/tests/test_cr68_archive_cascade.py` (20)

- Archive: a sequence through `archive`, `DELETE` and `bulk-archive` archives its shot, both tasks, the published version, the approved time log, the playlist entry, the review item, the asset link and the note, all with the sequence's id; the episode above is untouched; nothing is listed afterwards; an episode takes its sequences, their shots and a shot of the episode with no sequence, and not another episode's shot; a shot alone takes its tasks, versions and links but not its sequence or the sequence's task; a published version alone and an asset used by a live shot are still refused.
- Restore: the sequence brings back exactly its batch (a shot archived on its own before stays archived, the version is still published); a shot or the sequence's task under the archived sequence is a 400 "Restore SQ1 first." (`bulk-restore`: `blocked`); a clash with a live asset link refuses the whole restore.
- Page: 403 on all three routes for a production admin; only platform-admin holds `production.purge`; the list spans projects the admin is not a member of, names what took a row along, filters by type, project and search; restore from the page brings the status out of Archived; a live record cannot be purged; the dry run deletes nothing and counts what the purge then deletes (sequence, shot, two tasks, the published file, the delivery version ref); a purge leaves nothing of the tree, keeps the delivery, the episode and another version, and writes one audit row with the counts; a project purge takes its versions and deliveries.

Mutation-checked, 14 breakages, all caught: no cascade; restore ignoring the batch; no parent check; a clash not caught; the sequence's tasks left out; an episode's loose shots left out; a dry run that deletes; a live record purged; no audit row; the status left Archived; the list open to everyone; the purge open to everyone; rows a parent took along listed as roots; a refused bulk restore not caught.

Changed tests: `test_sequence_episode.py` loses the D-13 class (the refusal no longer exists); `test_core/test_bootstrap.py` allows production 20 migrations; `deliveries/tests/integration/test_pipeline_flow.py` expects the shot's published version to be archived with it (still published, its files and the delivery still readable).

### Frontend

- `src/modules/settings/__tests__/archivedItems.test.tsx` (6), on the captured responses: the roots with project and who archived them; the rows a parent took along and what took them; the type filter; a restore and the backend's refusal sentence; Delete permanently shows the dry run's counts, refuses without the typed code (only the dry run was sent), then purges and the list is empty; the system-sections link only with `production.purge`.
- `src/layouts/__tests__/SidebarAccessGate.test.tsx`: nine system screens; `settings.view` does not get the archived items; `production.purge` gets them alone.
- Mutation-checked, 8 breakages, all caught: no typed-code check; the toggle ignored; no dry run; the refresh rerunning the dry run on the deleted record (a real bug found by the test and fixed: the page refreshes lists only); the archived-with column hidden; a restore of the wrong type; the link ungated; the type filter under the wrong name.

### Gates

- Backend: `ruff check .` clean; `manage.py check` clean; `basedpyright` 0 errors on the new files; `ruff format` adds no violation (four changed files were already unformatted on `main`). Targeted files: 1,116 passed; then the whole of `apps/production`, `apps/deliveries`, `apps/publishing`, `apps/scheduling` and `apps/notifications`: 4,391 passed.
- Frontend: `pnpm typecheck` clean; `biome check src --diagnostic-level=error` 0 errors; `pnpm test` 204 files, 2,278 tests passed; `pnpm build` OK; `unreachable.mjs` lists only tests, `*RowKeys.ts` and helpers.

## Deploying

Run `manage.py migrate` (adds the column, no data change) and `manage.py init_platform` (seeds `production.purge` for platform-admin). Rows archived before the migration have no batch: each restores alone, as before.
