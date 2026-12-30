# CR-97: Background Jobs records every background task: verification

Branch `feature/task-jobs`, from develop 4577c908. The owner reported on 2026-12-15 "not able to see any jobs and tracks", and approved CR-97 the same day:
- **Q-97-1 = A:** a task is recorded when it is sent;
- **Q-97-2 = A:** Retry and Cancel are refused on every row, and their buttons are gone;
- **Q-97-3 = A:** rows are kept 30 days.

One migration, `audit.0004`, which only changes choices and runs no SQL. No new permission code.

## Why the pages were empty

On 2026-12-15, `background_jobs` and `tracks` had 0 rows on production and on the development database.
- **Background Jobs:** only delivery Submit and export Republish wrote rows, inline. Celery's work never did: review copies, daily summaries, session notes and the 8 scheduled tasks.
- **Tracks:** nothing in the app ever sends a usage event.

## Frontend: the Tracks tab is gone (no backend change)

These are two commits, so the dead code is removed in its own:
- **c4cfc296:** `/jobs` shows Background Jobs only. The sidebar entry is "Background Jobs", guarded by `background_jobs.view` alone, and `/tracks` opens the background jobs.
- **7c89c3c8:** `TracksPage`, `tracksConfig`, `auditApi.tracks` and `TrackEvent` are removed. They had no caller left. The backend route `/api/v1/audit/tracks/` is unchanged.

## Backend

**`apps/audit/signals/celery_jobs.py`** listens to Celery's signals and is connected in `AuditConfig.ready`. Core and the tasks are unchanged. It keeps one `BackgroundJob` row per task id, with `job_type="task"` and `description` = the task's name:

| Signal | Row |
|---|---|
| `before_task_publish`, in the sending process | `queued`, with the queue (the routing key: `celery`, or `media` for review copies). Made, or updated when a retry sends the task again. |
| `task_prerun` | `started`, with `started_at` and the worker's host name; a retry's reason is cleared. Made here when the sender had no Django (or its receivers off). |
| `task_failure` | `failed`, with `completed_at` and `"<Exception>: <message>"` (2,000 characters, no traceback) |
| `task_retry` | `queued`, with "Retrying after <Exception>: <message>" |
| `task_postrun` | `completed` (`progress` 100) or `failed`; `result_data = {"state": …}` |
| `task_revoked` | `cancelled`, with "Expired before it ran.", "Stopped while running." or "Revoked." |

- **Never stored:** arguments and return values.
- **Each write:** an `UPDATE` by task id, or, if there is no row, an `INSERT` in its own savepoint. An `IntegrityError` there means the other side has made the row meanwhile, and becomes an update.
- **Any error** is logged as a warning and dropped. Celery's `Signal.send` would also catch it; the savepoint is what keeps a sender's transaction usable.

**Retention:** `BACKGROUND_JOB_RETENTION_DAYS` (default 30; `0` keeps every row).
- Read in `config/env.py` and set in `config/settings/components/audit.py`. `config/settings/base.py` imports it by name, and it is in `infrastructure/compose/.env.example`.
- `audit.purge` removes these rows as a fifth target. The table is not append-only, so no trigger flag is needed.
- The inline delivery and export rows are purged with the rest.

**Retry and Cancel:**
- `POST background-jobs/{uuid}/retry/` and `…/cancel/` keep their `audit.update` gate and answer **409 `not_supported`**: "A background job cannot be retried or cancelled from here: this page only records what ran. Run the work again from where it started."
- The routes stay, so `test_contract`'s list is unchanged. The `JobActionNotSupported` exception lives in the viewset module.
- `BackgroundJobService.retry_job` and `cancel_job` are removed (dead).

**Migration `audit.0004_background_job_task_type`:** adds `("task", "Task")` to `job_type`'s choices. `sqlmigrate` shows `(no-op)`. `apps/core/tests/test_bootstrap.py` allows audit 4 migrations.

## Frontend: the Background Jobs list

`backgroundJobsConfig` changes:
- **Columns:** Created, **Job** (`description`, else the type), Status, **Took** (`jobDuration`, through `formatNumber`), **Message** (`error_message`), Worker.
- **Status filter:** the six words the backend writes: queued, started, progress, completed, failed, cancelled. It used to offer `running`, which the backend never writes, so a started job never showed Cancel.
- **No row actions.**

`auditApi.backgroundJobs` is the list only. `BackgroundJob.status` names the backend's words.

## Evidence

**Captured:** `docs/sync/tools/test_capture_task_jobs_cr97.py` writes `docs/sync/samples/audit/_task_jobs_cr97_flow.json`.
- **Three rows:** `production.process_review_media` queued on `media`; `exports.render_package` failed with "OSError: No space left on device writing EXP-0001"; the real `audit.purge` completed.
- **Plus** the failed filter, a detail, and the two 409s.
- **Host name:** the tool writes `worker-1` in place of the machine's host name.

**Backend tests:** `apps/audit/tests/test_cr97_task_jobs.py`, 16 tests.
- a run is one completed row;
- a failure carries its message and no traceback;
- arguments and return values are not stored;
- a sent task is queued, and the same row then completes;
- a retry's reason, then completion on the same row;
- revoked is cancelled;
- the inline export jobs are unchanged;
- a failed write leaves the task alone;
- a database error leaves the sender's transaction usable;
- retention: 30 days, and `0` keeps the rows;
- Retry and Cancel are 409 on failed and queued rows, and still gated;
- **a real worker thread** (`celery.contrib.testing.worker.start_worker`, in-memory broker, `transaction=True` on the test database): queued before the worker runs, then completed with the worker's host, and a failure.

**Updated tests:**
- `test_retention.py`: the counts name `background_jobs`.
- `test_audit_viewsets.py`: the two Retry/Cancel tests became one 409 test.
- `logPages.test.tsx`, served from the captured sample: names, message, no Retry/Cancel and only GETs; the status filter sends `started`; `jobDuration`.
- `auditWorkspaces.test.tsx`: `/tracks` opens the background jobs.
- `audit.live.test.tsx` (manual): no Retry/Cancel on the seeded jobs.

**Mutation checks**, each run against the CR-97 tests:

| Mutation | Result |
|---|---|
| no savepoint around the insert | caught (the transaction test) |
| publish not recorded | caught (3) |
| the return value stored | caught (4) |
| the traceback stored | caught (2) |
| the recorder's own `except` narrowed | **survives**: Celery's `Signal.send` catches a receiver's error itself (`celery/utils/dispatch/signal.py`), so no task can see it. The catch is kept: it logs a warning in place of Celery's exception log. |

## Gates

**Backend:**
- `apps/audit`, `test_bootstrap`, `test_contract` and RP-5's review media tests: **401 passed**.
- Earlier, with deliveries and the publishing job tests: 1,110 passed, the 4 expected failures since updated.
- **Test order:** the CR-97 tests pass before and after RP-5's (both share kombu's pool registries).
- `ruff check` is clean. The new files and the files that were formatted are formatted; the others keep their old lines.
- `basedpyright` reports **0 errors in the new files**; the changed older files have no new errors.
- `manage.py check` is clean, and `makemigrations --check` finds no changes.

**Frontend:**
- `pnpm typecheck` passes, and `biome check src --diagnostic-level=error` finds no errors.
- **`pnpm test`: 232 files, 2,684 passed.**
- `pnpm build` succeeds.
- `unreachable` shows tests and helpers only.

## Deploying

- **Migration:** `audit.0004` runs no SQL. The deploy's migrate step applies it.
- **The workers and beat need the new code:** they record, since the receivers connect in each process's `AuditConfig.ready`. A web process that sends a task records it as queued.
- **Nothing to set:** the default is 30 days.
- **Rows start with the deploy:** there is no history before it.

**Amended by CR-112 (2026-12-30):** a task named in `BACKGROUND_JOB_QUIET_TASKS` (by default `rendering.sync_muster`,
every minute) is recorded only when a run fails; its runs that work, wait, retry or are revoked write no row.
