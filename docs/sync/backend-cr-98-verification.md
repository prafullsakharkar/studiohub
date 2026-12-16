# CR-98: "Last seen" is recorded: verification

Branch `fix/last-seen`, from develop `e6afb1b6`. The owner reported on 2026-12-16 "Unable to see last seen in people tab", and approved CR-98 the same day with **Q-98-1 = A**: using StudioHub in the browser counts; personal access tokens (so the Nuke, Maya and Houdini panel) and API keys don't.

One migration, `identity.0007`, data only. No API field, route or permission changes, and no frontend change.

## Why everyone said "Never"

Nothing wrote `User.last_seen`. Its only writer, `AuthenticationService.update_last_login`, had no caller. On production 0 of 3 active accounts had a value, while 2 of them had sessions.

## The change

- **`SessionActivity.touch`** sets the person's `last_seen` beside the session's `last_activity`, at most once a minute per session. It uses the queryset, so no `User` signal fires and `updated_at` stays. A cache or database fault skips the write and never fails the request.
- **`identity.0007_cr98_fill_last_seen`** fills empty values from the person's newest session. Values already there are kept; a person without a session stays "Never". Its reverse does nothing.
- **`update_last_login`** is removed, in its own commit.

## Checked

- **New tests:** `apps/identity/tests/security/test_last_seen.py`, 7 tests. Before the change the 4 that describe it failed.
- **Mutations, each caught:** every account updated; no once-a-minute limit; `updated_at` changed too; the migration overwriting known values; the migration taking the oldest session.
- **`apps/identity`, `apps/core` and the person service tests:** 2,076 passed. `ruff check`, `manage.py check` and `makemigrations --check` are clean.
- **In a browser,** against the throwaway backend: an artist and a manager signed in, and Access → People showed a date and time for those two and "Never" for the other twelve.

## Known limits

- The value can be up to a minute behind.
- Someone who works only in the DCC panel isn't shown as seen (Q-98-1 = A).
