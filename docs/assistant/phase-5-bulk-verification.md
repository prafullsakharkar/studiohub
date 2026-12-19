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
- **Create:** episodes, sequences, shots, assets and tasks, one kind at a time. A new record gets its code and its place, an asset also its name and category, and one episode, sequence or shot a name if given ("called Pilot"). Anything else ("frames", "due Friday", "assigned to Bo") is said, and filled in on the record's page.
- **At most 50 records** in one card.
- **Still one at a time:** logging time and adding notes. **Not from chat:** deleting and archiving.

## Episodes and short replies (added later on 2026-12-19)

The owner tried it on an episodic project: "create episode E001" was answered with "I can't find episode E001". Episodes could be made from a file only, so the model took it for a sequence. The same conversation showed four more gaps. All are closed on `feature/assistant-create-episodes`:

| Written | Answer now |
|---|---|
| "create episode E001" | A card for the episode. The word after "create" decides the kind, whatever the model chose |
| "new sequence 001" on an episodic project | "Which episode should the sequence go into?", with the ones there are. "EP101" is then enough |
| "create shots 0010 to 0050 in sequence 001 in episode E002", when neither is there | The episode is offered first. After each Confirm, "go on" brings the sequence, then the shots |
| "create it" | What was asked for just before |
| "yes", with a card waiting | That only Confirm changes anything |
| "20/12/2026" as a due date | Taken. "5/1/2027" could be two days, so it is asked about |

New codes follow the project's own numbering (`MUS_100_001_0010`). In a project with nothing yet, a bare number takes the code of its episode or sequence in front, because "0010" comes back in every sequence. The card shows the whole code.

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
| Episodes and short replies | The assistant's tests: 635 passed. 24 deliberate breaks, all caught (6 after tests were added). Against a real StudioHub: an episode, its sequence and its shots, one after the other, read back from the database |
| The model, on production's card, 2026-12-19 | The 232 earlier questions: 224 right (222 last time). The 29 new ones, about several records and creating: 26. Follow-ups: 57 of 59, with the same two harmless misses as before (the 50 earlier ones had 48). "How do I": 55 of 56. Choosing an action took 2.3 s at the half, 3.6 s at most (the seconds in the result files include pauses for cooling). Results: `assistant/evals/results/phase-5/` |
| The three misses among the new questions, put through the code | No wrong card. "Give SH010_FX and SH020_FX to me": the model named one task, the card holds both. "Create the props Dragon Egg and Magic Sword": the right card. "Start all my not started tasks": asks which tasks are meant |

## Known limits

- **Refused, though clear to a person:** "except", "not assigned to", "without a due date", "older than", "the first three". The answer names the word it stopped at.
- **"Start all my not started tasks"** is asked back on when the model adds the person to the change. Naming the tasks by their codes always works. To be fixed after 4.61.0.
- **A day that could be two is asked about:** "Friday", said on a Friday.
- **Tasks are coded as StudioHub's templates code them**, such as `MIRAGE_SH010_COMP`. Shots follow the way the project already numbers them: with the sequence's code in front, or without.
- **When a record has changed before Confirm**, no new card is offered: ask again.
