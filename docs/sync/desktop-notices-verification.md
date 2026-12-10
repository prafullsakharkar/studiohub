# Desktop notices when work comes back (B6a): verification

Branch `feature/desktop-notices` (from `develop` 39a3a390). Step B6a of the artist workflow, frontend only: no backend change, so no change request. The daily summary (B6b) needs one and is not part of this.

## What changed

- `modules/notifications/desktopNotices.ts` (new):
  - `cameBack`: a `task_status` or `version_status` row whose `to_status` is Retake or Approved.
  - `noticeOf`: "Sent back: <code>" or "Approved: <code>", the row's own sentence with the project code, and a tag per row so two tabs showing the same row show one notice.
  - `newSince` and `newestOf`, which compare server times as text.
  - The person's choice in this browser: `studiohub_desktop_notices_on:<user id>` and `…_seen:<user id>` in localStorage, with a change event for this tab and the `storage` event for others. Turning on forgets the stored position.
- `modules/notifications/DesktopNotices.tsx` (new):
  - `DesktopNotices`, mounted in the header beside the bell, renders nothing. When the person turned notices on and the browser allows them, it asks for the 20 newest unread rows every minute (`UNREAD_POLL_MS`), **also while the tab is hidden**; the bell's count still asks only while it is visible (Q-RP-36).
  - The first answer after turning on only stores where to start, so rows already waiting are not announced. After that, each new row that came back gets a notice: the newest 3, plus one "N more of your work came back" that opens `/notifications`. The bell's count is refreshed.
  - A click focuses the tab, opens the row's record (`notificationPath`), marks it read and closes the notice.
  - `DesktopNoticesSwitch`, on the notifications page above "What to tell me": **Tell me on the desktop when my work is sent back or approved**. It asks the browser's permission on the first click. A refusal, a blocked site or a browser without notices is said in a status line, and the switch stays off.
- `layouts/Header.tsx`, `NotificationsPage.tsx`, `modules/notifications/index.ts`: mount and export.

Why these two kinds: a Dailies decision tells the artist once, by the version's row (the task's own move is quiet, CR-72), and a task moved on its own page by the task's row, so neither doubles up. A review decided Approved (`review_decision`) is the review's row, not the artist's work, and makes no notice.

## Evidence

`docs/sync/tools/test_capture_desktop_notices.py` → `docs/sync/samples/notifications/_desktop_notices_flow.json` (test database, handlers after commit):
- the artist submits, and the supervisor sends the version back with a note, the lead's split part with it;
- the artist submits again, and the supervisor approves;
- the artist's unread inbox: version v002 to Approved, then v001 to Retake, and no task row;
- the lead's unread inbox: their part's task to Retake;
- both people's `/auth/me`, and a read.

## Tests

`modules/notifications/__tests__/desktopNotices.test.tsx`, 13 tests:
- which rows: the captured ones, the other kinds of a real inbox, a review decided Approved;
- what a notice says;
- the first answer only marks where to start; new rows announced on the next answer; asking every minute while hidden;
- a click opens, marks read and closes;
- a real mixed inbox makes one notice; the newest 3 of 5 plus one more;
- nothing asked while off or blocked;
- the switch: asks and turns on, forgetting the old position; refused stays off; a browser without notices; per person.

Mutation-checked: 19 changes, every one caught. The first pass left four survivors and each got a test:
- any kind counted;
- turning on keeping the old position;
- polling stopping while hidden;
- the first answer announcing waiting rows. That one survived only because `'…' > null` is false in JavaScript; the code now compares with `''`, so the guard is what stops it.

Frontend gates: `pnpm typecheck`, `pnpm test` (2515 passed), `pnpm build`, `biome check src` (0 errors), and the unreachable check (only test helpers). The switch's messages are a `status`, not an `alert`, because they can stand from page load.

## Not covered

jsdom has no `Notification`; the tests use a stand-in. A real browser shows notices only on a secure origin (https or localhost), and the dev stack on `http://localhost` qualifies.
