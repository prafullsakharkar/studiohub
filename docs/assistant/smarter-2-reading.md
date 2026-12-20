# A smarter assistant, stage 2: reading on the dev site (CR-102)

Built 2026-12-20 on `feature/assistant-agent-trial`, after the [trial](smarter-1-trial.md). On the dev site only: it is off unless `ASSISTANT_LOOK_FURTHER` is set, and only `compose.dev.yml` sets it.

## What changes for people

| Asked | Before | Now |
|---|---|---|
| "Which shots have no lighting task?" | All shots, or "the user guide has nothing on that yet" | The shots, looked up in two steps |
| "Which sequence has the most overdue tasks?" | "Not that way yet" | Counted per sequence |
| "And in SQ020?" after such an answer | Read as a new question | Goes on from it |

- While it works, the panel names what it is looking up.
- Under the answer, **How I looked this up** lists each step in plain words, so a wrong condition can be seen.

## When it takes over

Today's route always answers first and stays the quick one. The steps are taken when:

1. it had no answer, or asked something back;
2. the question ties two kinds of record together ("shots that have no comp task") or compares;
3. a short reply goes on from a step-by-step answer.

Never for a change, for what is off the subject, for a "how do I" question, or when the guide has a page. If the steps fail, find nothing or turn out to be about a change, the first answer stands. If that answer may hold only a part of the question, it says so. Of the 261 known questions, the second rule matches six: one change, one off the subject, and four plain counts by group, which are left to the quick route.

## How it stays safe

1. **It only reads,** as the signed-in person, through StudioHub's own lists.
2. **The model is shown** codes, names, statuses, dates and hours, 15 rows a step. Fields not on the list in `records.py` can't be asked for.
3. **Code counts and adds up.** A figure or code that stands in no result is sent back once, and then the sentence is replaced by one made from the rows. Counts by status are given with every list, so a true sentence such as "three are approved" is no longer lost, as it was in the trial.
4. **"Me" goes by the person's id,** not by a name two people can share.
5. **Somebody who is shown a part of a project** (a department or a show) is told so in the answer: "no lighting task" may only mean that they can't see it.
6. **At most six steps,** and after 24 seconds the next one has to be the last (60 on the dev site, whose card is slower: `ASSISTANT_LOOK_FURTHER_SECONDS`). With nothing found by then it gives up rather than ask something back.
7. **The log** says how many steps and how it ended, never the question or a name.

## Checks

| Check | Result |
|---|---|
| The assistant's tests | 768 passed, 68 of them new |
| Deliberate breaks in the new code | 35 tried, all caught (11 only after tests were added) |
| Against a real StudioHub, as an administrator, a supervisor, a lead and an artist | Passed: each sees their own reach, an artist only their own hours, nobody a deleted project. The allowed fields match StudioHub's own description |
| The earlier live checks (changes, files, episodes) | Passed |
| The panel's tests | 51 passed, with answers recorded from the real run |
| Three trial questions with the real model, on the development card | Two answered right, among them the sentence the trial lost. The third was not finished: the card reached 93 °C after almost every step. One answer of six steps took 55 seconds there, against 25 at most on production's card |

The live checks write the model's steps out by hand. They prove the look-ups and who sees what, not what the model chooses.

## Still to do before it can replace today's version

- **Measure it with the model** as it is now: the 26 trial questions, the 261 known ones, the follow-ups and the "how do I" questions.
- **100 questions by three to five people** of the pilot group who have not seen the code.
- **A large project:** every record of a kind is read for a question, 500 at a time. How long that takes with thousands of tasks is not measured yet.
