# Assistant, phase 5: several records in one change (CR-102)

Built 2026-12-19 on `feature/assistant-bulk-changes`, after v4.60.2. Plan: [PLAN.md](PLAN.md).

## Why

The assistant changed one record at a time and could create nothing. The owner reported that "multiple create / update is not working" in the chat. It was missing, not broken.

## What it does now

| Ask | Card |
|---|---|
| "Set SH010_COMP, SH020_COMP and SH030_COMP to In Progress" | The three tasks, each with its status now and after |
| "Assign all unassigned lighting tasks in SQ010 to Priya" | Every task that matches, by code |
| "Set the due date of these to 24 Dec", after a list | The tasks of that list |
| "Create shots SH010 to SH050 in SQ010, step 10" | Five shots with their whole codes |
| "Create comp and lighting tasks for SH010 and SH020" | Four tasks, without those that are there already |

- **Change several:** the status, person, priority or due date of tasks, two of them together if asked, and the status of shots. A priority or a due date can now be set on one task too.
- **Create:** sequences, shots, assets and tasks, one kind at a time. A new record gets its code and its place, an asset also its name and category. Anything else ("frames", "due Friday", "assigned to Bo") is said, and filled in on the record's page.
- **At most 50 records** in one card.
- **Still one at a time:** logging time and adding notes. **Not from chat:** deleting and archiving.

## How it stays safe

1. **The model only chooses the action** and the new value. Which records are meant is read from the person's own words by code (`assistant/studiohub_assistant/many.py`).
2. **Every word has to be accounted for.** One that is no code, place, department, kind of task, person, status, priority or day stops the change, and is named: "I can't tell what "older" means here, so I prepared nothing." A word skipped in silence could change records nobody meant.
3. **StudioHub checks first.** Its own dry run (CR-48) runs before the card, as the person, and saves nothing. What it would refuse is left out of the card, with its reason.
4. **The card names every record.** Nothing is written before Confirm, and only the person who asked can confirm, once.
5. **All or nothing.** On Confirm each record is read again. If one has changed since, nothing is written. The rest is one request that StudioHub saves whole or not at all.
6. **A lost answer is never sent again.** The records are read back, and the card says whether the change is there.

No change to StudioHub's backend was needed.

## Checks

| Check | Result |
|---|---|
| The assistant's tests | 541 passed, 114 of them new |
| Deliberate breaks in the new code | 19 tried, 18 caught (3 only after tests were added). The last changes nothing, because a second guard does the same |
| Against a real StudioHub, as an artist, a lead, a supervisor and an administrator (`assistant/live/test_live.py`) | Passed, read back from the database. The artist's card held only their own task; the lead, limited to one department, reached only that department's tasks |
| 50 tasks in one Confirm, on the test server | 7 seconds: half to read them again, half to write |
| Seventy-six natural wordings through the code | None misread. The needless refusals among them were fixed, but for the ones under "Known limits" |
| The panel's tests | 2,734 passed, with answers recorded from the real run (`docs/sync/samples/assistant/_bulk_flow.json`) |
| The model, on the development card | Not measured yet: 62 questions on changes are being asked, then the whole set once. Another program keeps the card near its heat limit, so the run pauses |

## Known limits

- **Refused, though clear to a person:** "except", "not assigned to", "without a due date", "older than", "the first three". The answer names the word it stopped at.
- **A day that could be two is asked about:** "Friday", said on a Friday.
- **Tasks are coded as StudioHub's templates code them**, such as `MIRAGE_SH010_COMP`. Shots follow the way the project already numbers them: with the sequence's code in front, or without.
- **When a record has changed before Confirm**, no new card is offered: ask again.
