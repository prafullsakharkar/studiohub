# A smarter assistant, stage 3: changes of several steps, on the dev site (CR-102)

Built 2026-12-20 on `feature/assistant-plans`, after [stage 2](smarter-2-reading.md). Off unless `ASSISTANT_PLAN_CHANGES` is set (it also needs `ASSISTANT_LOOK_FURTHER`), and only `compose.dev.yml` sets it. **Not measured with the model yet.**

## What changes for people

| Asked | Before | Now |
|---|---|---|
| "Make a new sequence SQ060 in EP102 with the same shots as SQ050" | "I can't tell what “shots” means here" | One card: the sequence, then its shots |
| "Make a comp task for every shot that has none" | "StudioHub has no kind of task called “has”" | One card with the tasks |
| "Approve the comp task of SH005 and then the shot" | "Which task do you mean? Please give its code." | One card, in that order |
| "Assign SH005_COMP to Bo, high priority, due tomorrow" | A card for the assignment alone, without a word about the rest | One card with all three |

- The card lists every record under the step it belongs to. Nothing is saved before **Confirm**.
- **Before you confirm** names what to look at: a value the person did not write, a word that found no use, and a step StudioHub can only check when it runs.
- The steps run in order. If StudioHub refuses one, the steps before it stay, and the card says what was made, where it stopped and what was not tried.

It works on episodes, sequences, shots, assets and tasks: new records, and a new status, and for tasks also a person, priority or due date. At most 5 steps, 50 records a step and 100 a card. Never from chat: deleting, renaming, roles, settings, passwords. Hours and notes keep their own card.

## When it takes over

The quick route still answers first. The steps are taken for a change when it could do only a part of it, when its rules did not understand the words, or when a name it looked for is not a code or belongs to another kind of record ("the lighting tasks in EP101"). A code that is nowhere is still answered at once, and so is a missing value ("Who should it go to?").

## How it stays safe

1. **The person's words decide whether a change can be proposed,** before any record is read. For a question the model is not given that step at all, so no text in a record can bring a change about. The instructions for questions are word for word those measured in stage 2.
2. **The model names look-ups, not records.** Code takes the rows of that look-up and lists every one.
3. **A new status, person, priority or day must be in the person's words.** Otherwise the model is told once, and then it has to ask.
4. **A code the person wrote that no step uses,** or an "except" without a condition, is sent back once. After that the card says it.
5. **StudioHub decides.** Every step that can be checked is tried first with its dry run, as the person, and its reason is given in its own words. Confirm uses the same routes, as the person.
6. **All records to change are read again** before the first step. If one is different from the card, nothing is changed.
7. **A lost answer is looked up, never sent again.** New records get the ids StudioHub gives them.
8. **No sentence of the model's counts as a change:** when it answers instead of proposing, "I changed nothing." is added by code.

## StudioHub's own rules show

"Approved" follows only Pending Review. "Approve all the shots where every task is approved" is therefore refused for shots that are still In Progress, with StudioHub's reason. The assistant does not add the step in between by itself, because the person did not ask for it.

## Found on the way, also in 4.61.0

These are wrong in the version people use today, and are corrected on this branch whether the switch is on or off:

1. "Put the shots whose tasks are approved on hold" was read as the **approved shots**, and "set the comp tasks on shots that are on hold to retake" as the **tasks on hold**. The card lists the records, so it could be seen, but it was the wrong list. It now says that it can't pick them that way.
2. "Assign SH005_COMP to Bo, high priority, due tomorrow" offered the assignment and did not say that the rest was left out. It now does.

## Checks

| Check | Result |
|---|---|
| The assistant's tests | 909 passed, 123 of them new |
| Deliberate breaks in the new code | 31 tried, all caught (4 only after tests were added; a fifth showed a check that was not needed) |
| 22 requests (`assistant/trial/changes.py`), with the model's steps written by hand | All 22 right, judged by the records after Confirm: 16 changes, and 6 for which no card may be offered |
| Against a real StudioHub, as a supervisor and an artist | Passed: new records of three kinds standing on each other, an approval that is possible only after the step before it, a step refused in the middle, nothing for the artist |
| The earlier live checks | Passed |
| The web application's tests | 2,763 passed, 4 of them new, with answers recorded from the real run |

The steps in these checks are written by hand. They prove what a proposal can do and what it can't, **not how often the model proposes the right one**. That takes a run of the 22 requests with the real model:

```bash
uv run python -m trial.whole changes --machine "…" --out trial/results/stage3-first
```

The invented studio of that run does not have StudioHub's workflow rules; the live check does.

## Still to do

- The run above, and the known questions once more for what goes further now.
- The 100 questions by three to five people of the pilot group, which stage 2 waits for as well.
