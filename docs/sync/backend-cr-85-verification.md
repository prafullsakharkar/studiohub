# CR-85: a daily summary of your work: verification

Branch `feature/daily-summary` (from `develop` aae3fce6; proposed in 9b6c1e04 and 690486f5). Step B6b of the artist workflow, approved by the owner on 2026-12-10 with the recommended answers (Q-85-1 = A: an e-mail each person turns on; Q-85-2 = A: codes, statuses, dates and counts; Q-85-3 = A: working days from 08:00 in the studio's time zone; Q-85-4 = A: what came back, unread notes, tasks due or overdue, versions to review). It amends Q-RP-7 for this one message. D-61, C-117.

## Deploying

One migration, `notifications.0005` (two columns on the preferences table). A new beat entry, `notifications-daily-summary` (hourly at :25), so restart **celery-beat** with the new image. No setting or permission code; `init_platform` is not needed. The e-mails go through the configured mailer (`EMAIL_*`, `DEFAULT_FROM_EMAIL`); set `FRONTEND_BASE_URL` for the My Work link. Nobody gets an e-mail until they turn the summary on.

## What changed

**Backend:**
- `notifications/models/preference.py`: `daily_summary` (off) and `summary_at`; `migrations/0005_cr85_daily_summary.py`.
- `notifications/services/summary.py` (new), `SummaryService`:
  - `build(user, today, since)`: what came back, unread notes, due tasks and versions to review, in the person's reach (`InboxSelector.visible(as_request(user))` and production's selectors).
  - `message`: the subject and plain text, codes and counts only.
  - `run(now)`: the studio's local time and working day; from 08:00, each person who turned it on, once per studio day; nothing when empty; one failure logged and retried next hour.
- `notifications/tasks/summary.py` (new): `notifications.daily_summary`; `config/settings/components/celery.py`: the beat entry.
- `notifications/services/preferences.py`: `daily_summary`, `save_daily_summary`. `notifications/api/serializers.py` and `viewsets.py`:
  - preferences answer `daily_summary`; a `PUT` takes `muted_kinds`, `daily_summary` or both, atomically, and an empty one is 400;
  - `GET notifications/summary/` (`SummarySerializer`).
- `production/selectors/notification_sources.py`: `due_tasks(user, today)` (Not Started, In Progress, Retake; due by today; overdue first; in reach; at most 20) and `to_review_count(user)` (as `to_review=mine`).
- `scheduling/selectors/notification_sources.py`: `studio_now(now)`, the default calendar's local time and whether it is a working day (its weekdays, Monday to Friday when it names none, and its non-optional holidays).
- `apps/core/tests/test_bootstrap.py`: notifications' migration limit raised to 5. `test_rp11_review_notifications.py`: the preferences answer now includes `daily_summary`.

**Frontend:**
- `api/notifications/notifications.ts`:
  - `NotificationPreferences.daily_summary`;
  - the types `NotificationSummary`, `SummaryCameBack` and `SummaryDue`;
  - the routes `saveDailySummary` and `summary`, and the query key `keys.summary`.
- Row keys: `NOTIFICATIONSUMMARY_KEYS`, `SUMMARYCAMEBACK_KEYS` and `SUMMARYDUE_KEYS`; `NOTIFICATIONPREFERENCES_KEYS` gains `daily_summary`.
- `modules/notifications/DailySummarySwitch.tsx` (new): "Every morning", **E-mail me a summary on working days**, on the notifications page. It saves at once, and a refusal is said in a line under it. `hooks.ts`: `useSaveDailySummary`.
- `modules/production/work/TodaySummary.tsx` (new), the **Today** card at the top of My Work:
  - counts: came back, due today, overdue, unread notes (linking to `/notifications`) and to review (linking to `/dailies`);
  - what came back, linked to its task or version, and what is overdue, linked to its task, with the date;
  - hidden on a quiet day or when it cannot be read.

## Evidence

- Before: `docs/sync/tools/test_capture_daily_summary.py` → `docs/sync/samples/notifications/_daily_summary_cr85.json` (kept):
  - four separate requests;
  - the task list has no due-date filter;
  - nothing to turn on;
  - `GET notifications/summary/` was 404.
- After: the same tool → `_daily_summary_flow.json`:
  - the preferences off, turned on, and an empty change refused (400);
  - the artist's summary: the version sent back, and the task due today;
  - the supervisor's summary: 1 to review; the lead's summary: quiet;
  - the e-mail the job sent at 09:00 UTC (`email_to_artist`: subject `StudioHub: 1 back, 1 due today`, one line per item, no note text).
- Recaptured because the preferences gained a key (checked: `daily_summary` is the only key added): `_review_notifications_flow.json`.

## Tests

- `apps/notifications/tests/test_cr85_daily_summary.py`, 23 tests:
  - building: what came back (task and version, not other moves, read rows or other kinds); unread notes; due tasks (still theirs, by today, overdue first, not others', not undated); versions to review (not archived tasks); nothing out of reach, a deleted project included; the since window;
  - the message: codes, statuses and dates only; the link; notes and reviews in words;
  - the job: one e-mail per person who turned it on; off by default; once a day across hourly runs and again the next day, without repeating; not before 08:00 nor at the weekend; the calendar's time zone, weekdays and holidays; nothing when empty, and not asked again; inactive, deleted or address-less people; a failure does not stop the others and is retried;
  - the API: the preference round trip keeping the muted kinds; an empty or bad change refused with nothing half-saved; the summary is the caller's own, and 401 signed out.
  - Mutation-checked: 28 changes, every one caught. On the first pass the inactive and deleted filter survived, because reach already empties a summary for them; it now has its own test with a summary that has something in it.
- `apps/notifications`, `apps/scheduling`, `apps/core/tests/test_bootstrap.py` and `test_contract.py`: 852 passed and the 2 RP-11 preference tests needed `daily_summary` in their expectation; after that fix `apps/notifications` passed (193). `apps/production`, `apps/notifications` and the bootstrap test, after the last change: 2940 passed. `ruff check .`, `manage.py check` and `makemigrations --check` are clean; basedpyright: 0 errors in the changed files.
- Frontend: `modules/production/work/__tests__/todaySummary.test.tsx`, 9 tests:
  - the captured keys;
  - the e-mail's content;
  - the card: counts, links, overdue with the date, an approval, a task link, the review and notes links, quiet or unreadable hidden;
  - the switch: off until turned on, sending only `daily_summary`; turning off; a refusal.
  - Mutation-checked: 11 changes, every one caught (turning off got its test after surviving).
  - `myWork.test.tsx` answers the summary with the captured quiet day.
- Frontend gates: `pnpm typecheck`, `pnpm test` (2524 passed), `pnpm build`, `biome check src` (0 errors), and the unreachable check (only test helpers).
