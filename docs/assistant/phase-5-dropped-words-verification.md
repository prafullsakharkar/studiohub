# Assistant, phase 5: no part of a question is left out in silence (CR-102)

Built 2026-12-18 on `feature/assistant-dropped-words`, after v4.60.1; released in v4.60.2. Plan: [PLAN.md](PLAN.md).

## The fault

The model picks one action from a short list. When a person asked for something the action has no field for, that part was left out and nobody was told. Forty everyday requests were tried on `qwen3.8:27b`. Among what came back:

| Asked | Answered before |
|---|---|
| "Log 2 hours for Priya on SH010_COMP" | A card for the asker's own time, with "for Priya" as the note |
| "My tasks due this week" | All of the person's tasks |
| "Unassigned tasks", "tasks that are not approved" | Every task |
| "Hours logged on SH010" | The whole project's hours |
| "How many shots are not approved" | Only the shots not started |
| "Assign SH010_COMP to Priya and set it to in progress" | A card for the first change, nothing about the second |

## Now

Code reads the person's own words once more (`assistant/studiohub_assistant/extras.py`). The model's instructions and its list of actions are unchanged, so its measured results stand.

**The right list, where StudioHub has the data:**
- tasks due today, tomorrow, this week or next week, or two of these that follow on ("today or tomorrow"); a week is Monday to Sunday in the studio's time zone
- tasks assigned to nobody
- tasks, shots and versions that are not approved ("open", "unfinished", "left")
- two statuses or two priorities at once
- tasks or hours in a sequence, and tasks or versions on a shot, when the model left its code out
- the versions a person made ("my versions", "versions by Priya"); a word for reviewing ("waiting for", "to review") still means the reviewer
- the newest version of a shot or a task

"Notes on SH010" still opens the shot, and now says that its notes are on its page.

**Said, where it can't be done:** averages and percentages; hours or retakes of one shot; a split two ways at once, or by shot or month; two periods, departments or people at once; another due date ("by Friday"); a shot by due date, person or priority; "except"; "more than 10 hours".

**For a change:**
- Time for another person is refused: "I can log only your own time, not Priya Rao's."
- "Don't", and "remove" beside time or a note, give no card.
- When more than one change is asked, the card says it makes only the one.

## Checks

| Check | Result |
|---|---|
| The assistant's tests | 427 passed, 49 of them new |
| Every question of the measured sets and the follow-up talks, with its expected action | Nothing refused and nothing added, but for "is anyone free this week?", which is now told that tasks can't be shown for a time |
| 31 deliberate breaks in the new code | 31 caught (4 only after tests were added for them) |
| Against a real StudioHub, as an admin, a supervisor, a lead and an artist (`assistant/live/test_live.py`) | Passed: lists by the person's own reach, and an artist refused time for somebody else |
| The answers the model gave on 2026-12-18, replayed through the new code | Each gives the right list or says what can't be done |
| Ten more requests on the real model, on the development card, pausing at 93 °C | Nine answered; from them came "tasks in comp and lighting", "notes on SH010" and "due today or tomorrow", now right or said. The tenth, "retakes this week versus last week", was ended by the pause and not asked again; code refuses two periods whatever the model picks |

## Known limits

- **The words are a fixed list, in English.** A wording it doesn't know can still be left out. The sentence above a list says what was counted.
- **It can refuse needlessly:** "log 2 hours on SH010_COMP, don't count the render" is read as "don't".
- **Lists picked by code read every row first,** up to 10,000. Beyond that the assistant says it can't.
- **The card for one change of two** says that it is for one, but not which part is left.
