# CR-99: a Redis outage neither fails a saved submit nor the whole site: verification

Branch `fix/submit-queue-failure`, from develop `d33f9436`. Approved by the owner on 2026-12-16 with **Q-99-1 = A**: both the submit and the session check.

No migration, setting, API field, route or permission change, and no frontend change.

## The change

- **`review_media.enqueue`** logs a failed send (`review_media_not_queued`) and returns `False` instead of raising. All its callers gain by it: submit, upload, retry, remake, a copy from storage, and completing a sequence.
- **`ReviewMediaService.sweep`** (every 10 minutes) sends a copy `queued` for 10 minutes again, at most once an hour each. A send that fails is tried at the next sweep. `process` takes only a `queued` row under a lock, so a repeat does nothing. A copy `queued` for a day still fails as a timeout.
- **`SessionStatusCache.is_active`** reads the session row when the cache fails, and logs `cache_error`. Revoked, expired and missing sessions are refused as before.
- **`SessionStatusCache.invalidate`** logs a cache fault and goes on, so signing out or revoking a session works.

## Before and after

A real session, with the Redis addresses pointing at a closed port:

| Down | Request | Before | After |
|---|---|---|---|
| The queue only | submit | 500, version saved | 202, version saved, copy `queued` |
| All of Redis | `GET tasks/{id}/` | 500 | 200 |
| All of Redis | submit | 500, nothing saved | 202, version saved, copy `queued` |
| All of Redis | a revoked or expired session | 500 | 401 |
| All of Redis | sign out | 500 | the session ends |

**Found on the way:** a failed send also skipped everything waiting for the same commit, such as the notice to the coordinator that nobody can review the work (CR-94). It goes out now.

## Checked

- **New tests, 14:** `apps/production/tests/test_cr99_redis_outage.py` and `apps/identity/tests/security/test_session_cache_outage.py`.
- **Mutations, each caught:** the cache fault letting everyone in; the eviction raising; `enqueue` raising; no hourly limit; a failed send not tried again; every status sent again; a copy sent again at once.
- **`apps/identity`, `apps/core`, `apps/audit`, `apps/notifications` and the review media tests:** 3,259 passed. `ruff check`, `manage.py check` and `makemigrations --check` are clean, and there is no new type error.

## Known limits

- Signing in and renewing a session still need Redis: their rate limits refuse on purpose without it. People already signed in keep working until their access token runs out, at most 30 minutes.
- A Redis that accepts connections and never answers still holds requests up.
- A send that failed leaves its row on the Background Jobs page as Queued (CR-97 records a task just before it is sent). The copy's later job has its own row.
