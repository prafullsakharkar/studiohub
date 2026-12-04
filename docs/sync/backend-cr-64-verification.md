# CR-64: verification

The production web server no longer runs out of database connections. Under uvicorn (ASGI) each request used to leave its PostgreSQL connection open for ten minutes (`CONN_MAX_AGE` 600); now the ASGI launcher closes it at the end of each request. Branch `fix/asgi-db-connections`, on top of `feature/docker-frontend` (the check that found it needs the web application served by nginx).

## What changed

**Backend** (no migration, no new dependency)
- `config/env.py`: `DB_CONN_MAX_AGE` (`db_conn_max_age`), integer seconds, default `600`, never negative.
- `config/settings/components/database.py`: `CONN_MAX_AGE` reads it instead of the fixed `600` (PostgreSQL only, as before). `CONN_HEALTH_CHECKS` stays on.
- `infrastructure/docker/django/start-prod.sh`: `export DB_CONN_MAX_AGE="${DB_CONN_MAX_AGE:-0}"` before `exec uvicorn`. Every deployment that starts the image's default command gets 0, whatever compose file starts it; a value set in the environment still wins.
- Not changed: the Celery services (`compose.prod.yml` gives them their own `command`, so they never run the launcher) and `runserver` keep 600, and reuse their connection as before.
- `.env.example`, `backend/.env.example` and `infrastructure/compose/.env.example` name the setting and say to leave it unset.

**Frontend**: nothing.

## The behaviour (tests)

`apps/core/tests/test_database_connections.py`, 7 tests.
- The setting: 600 by default; `0` and `60` from the environment; `-1` refused.
- `DATABASES["default"]["CONN_MAX_AGE"]` is the setting's value.
- The launcher, run for real with stand-in `python` and `uvicorn` commands: uvicorn starts with `DB_CONN_MAX_AGE=0`, and with `30` when the environment sets 30.

Mutation-checked: each of the 3 breakages below made one test fail.
- The launcher's `export` line removed.
- `database.py` back to a fixed number.
- `ge=0` dropped.

## Checks

- `ruff check .`: clean.
- `manage.py check` (`DJANGO_ENV=testing`): the 2 usual warnings about keys absent from the local environment, nothing new.
- The new test file: formatted, basedpyright 0 errors and 0 warnings.
- `config/env.py` was already unformatted before this change; none of the lines `ruff format` would change are new.
- The new tests and `apps/core/tests/security/test_internal_tls.py` (which builds the same settings): 19 passed. Targeted tests only, as the project rules ask.

**The production compose stack** (`compose.yml` + `compose.prod.yml`, project `studiohub-check`, every image built from this branch, fresh volumes, `bootstrap`, admin with password change and TOTP). Same load as in the CR: 36 full page loads by one signed-in user, each a token refresh plus the page's API calls.

| | Before (CR-64 evidence) | After |
|---|---|---|
| Uvicorn's `DB_CONN_MAX_AGE` (`/proc/1/environ`) | (600, fixed) | 0 |
| Celery, media worker, beat | 600 | 600 |
| Client connections after pass 1 | 50 idle | 1 (the `psql` asking) |
| After pass 2 | refused: `too many clients already` | 1 |
| `POST /api/v1/auth/refresh/` | 500 on pass 2 | 200 every time (72) |
| Server errors in the Django log | `OperationalError` on every request | 0 |
| Refresh median | about 103 ms | 100 ms (111 calls) |

The browser check of the web application then passed 11 of 11: sign-in with MFA, 35 pages loaded in full, deep-link reload, full load of `/dashboard`, sign-out, no CSP violation, no page error, no 5xx. After it: 1 client connection. The stack was then removed with its volumes, generated secrets and images.

## Not done

- **psycopg's pool**, the next step if a new connection per request ever costs too much: it needs the `psycopg[pool]` extra (a new dependency) and must stay out of the Celery prefork workers. Nothing measured asks for it: the refresh median did not change.
- **The refresh-token race** noted in CR-64 (a full load cut off during its refresh leaves the browser with a rotated, blacklisted token): untouched, needs its own CR if users see it.
- The full backend suite was not run (targeted tests only).
