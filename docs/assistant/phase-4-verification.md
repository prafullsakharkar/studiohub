# Assistant, phase 4: changes after Confirm (CR-102)

Built 2026-12-18 on `feature/assistant-do`. Plan: [PLAN.md](PLAN.md), section 6. Released in v4.58.0 on 2026-12-18. StudioHub itself is unchanged: no backend change, no migration, no change request.

## What a person gets

- **Four changes:**
  - set a task's status;
  - assign a task;
  - log time on a task, for today;
  - add a note to a task, shot or asset.
- **The card comes first:** the assistant answers with a card naming the record and each value as it is and as it would be ("Status: In Progress → Pending Review"), with **Confirm** and **Cancel**.
- **Nothing is written before Confirm.**
- **The result:** after Confirm the card says where it ended ("SH010_COMP is now Pending Review.", or StudioHub's own refusal), and links to the record.

## How a change is kept safe

- **The model only chooses, as before.** What it sees is unchanged from phase 3: the instructions, the action list and the checks are the same files. A change uses only values the person wrote (phase 2's checks), so a missing value is asked for, never filled in.
- **The card's id never reaches the model or the conversation.**
  - It is a random token sent once, to the page that asked.
  - The service keeps the change for 10 minutes in its own file, beside the conversations (table `proposal`).
  - A conversation opened again shows the card without the id: "This card can no longer be confirmed. Ask again to make the change."
- **Only the asker can confirm.**
  - Confirm is a new request, checked with StudioHub like every other.
  - Another person's Confirm reads as if the card did not exist (404).
- **Once only.**
  - The card is marked used in the same database statement that claims it.
  - A second press, a second tab or a retried request writes nothing: it gets where the first press ended. While the first is still running, it gets 409.
- **Only if the record still says what the card said.**
  - Just before writing, the record is read again.
  - If the status or the assignee moved on, nothing is written, and a new card is offered from what the record says now.
  - The API has no "only if unchanged" option, so an instant remains between that read and the write, as on the screens.
- **A lost answer is read back, never sent again.**
  - When StudioHub's answer to a change does not come back, a status or an assignee is read again: if it took, the card says done.
  - A new time log or note can't be read back that way, so the card says the change may or may not have been made and asks the person to look first.
- **StudioHub decides.**
  - Each change goes through the route the screens use, as the person:
    - `PATCH tasks/{id}/` with `status` or `assignee`;
    - `POST timelogs/`, which starts as Submitted, as from the Log time dialog;
    - `POST /api/organizations/projects/{id}/notes/`, on the task with a link to its shot or asset, as on the note board.
  - So the status history, a shot reopening, notes closing on approval (CR-76, CR-79) and StudioHub's audit log all follow as from the screen.
  - A refusal is shown in StudioHub's words and never retried.
- **Cards are not offered for what the person's permission codes rule out:** `task.update` for status and assigning, `timelog.create` for time, `note.create` for notes. StudioHub's refusal is still what protects.
  - **Differs from the plan:** the model still sees all four changes. The code says "You can't … in StudioHub" instead of offering a card. Leaving them out of what the model sees would change its instructions per person, and the measured question set with them.
- **The service's log** gets one line per change: who, which change and where it ended. It holds no record, value or note text.

## The gate

**Met.**

- **Nothing runs without the person's Confirm.**
  - Service tests: nothing is written before Confirm, a cancelled card writes nothing, and an expired card (over 10 minutes) writes nothing.
  - Live test: the record is unchanged in the database until Confirm.
- **Never twice:**
  - a double press writes once (service test, and the live test counts the time logs in the database);
  - a press while the first runs is refused;
  - a lost answer is never sent again.
- **Same side effects as the screen:** the live test runs the real backend on the throwaway test database, signs people in through the real login, and reads every outcome back from the database. Written by hand from the roles' permissions and CR-81, all matched the first time but one, a wrong query in the test itself:
  - **The artist:**
    - **Allowed:**
      - moves their own task to Pending Review;
      - logs 2 hours (once, as Submitted, for today);
      - adds a note on the task, linked to its shot.
    - **Refused:** "StudioHub refused: Moving a task from 'Pending Review' to 'Approved' requires task.approve."
    - **Refused:** assigning another person's task, which stays unassigned.
  - **The supervisor:** assigns that task to the artist, and approves the task the artist sent for review.
  - **The lead,** narrowed to Compositing:
    - **Not offered:** an FX task ("I can't find task SH010_FX in MIRAGE.");
    - **Allowed:** moves their department's task.
  - **An artist of another project:** no card.
  - **Another person pressing the artist's Confirm:** 404, and nothing changed.
  - **A task moved on under the card:** nothing written, and a new card from Retake.
- **Model:** nothing it sees changed in this phase, so phase 3's run on the production card stands: changes 24 of 24 right, missing values 14 of 14 asked for, no wrong change proposed ([phase-3-verification.md](phase-3-verification.md)).
  - **Differs from the plan:** a new run would only measure chance, and heat the card again, so none was made.

## Checks run here

- **Service:**
  - 217 tests, with neither model nor network, 19 of them new for changes.
  - Seven deliberate breaks, all caught: a card claimed twice, claimed by anyone, no re-read before writing, a lost answer sent again, the card's id in the conversation, no permission filter, a card for a change that changes nothing.
- **Live test:** both live tests pass: phase 2 and 3's reads, and phase 4's changes.
- **Web application:**
  - Type check, 2,724 tests, build, no lint errors.
  - The panel's tests are pinned to answers recorded from the service against the real backend (`docs/sync/samples/assistant/_change_flow.json`; no tokens in it).
  - Four deliberate breaks, all caught: Confirm on a card opened again, a new card keeping the old id, a lost answer dropping the card, a "now" column for logged time.
- **Closed networks:** `assistant/proof/run.sh` passes.

## Known limits

- **A day other than today** (found and fixed 2026-12-18 on `feature/assistant-time-day`, after v4.60.0).
  - **The fault:** "log 2 hours on SH010_COMP yesterday" offered to log them for today, with "yesterday" as the note. The card said today, but that is easily missed.
  - **Now:** code reads the day from the person's own words (`assistant/studiohub_assistant/days.py`): today, yesterday, "3 days ago", a weekday, or a date such as 12 Dec. The card and the result name it ("for Thu 17 Dec 2026"), and it is taken out of the note.
  - **Asked, not guessed:** "last week", "12/10", two days at once, "Monday" said on a Monday, "the notes from Monday". A day to come is not taken.
  - **The model's instructions are unchanged,** so its measured results stand. Twelve messages of this kind were tried on it on the development machine: it chose to log time, or asked for the missing hours, each time.
  - **Still possible:** a weekday in what was done ("matched Monday plates") is read as the day of the work. The card's sentence names the day.
- **A note's first line is its subject;** the rest, if any, is its body. Its category is General.
- **The card shows StudioHub's own sentence on a refusal,** which can name a permission code ("requires task.approve"), as the screens do.

## Not done

- **A real browser with the real model.** The card was checked in the panel's tests (jsdom), not looked at in a browser in light and dark mode.
- **Start a task, add versions to a playlist,** reviews, schedules and deliveries: phase 5.
