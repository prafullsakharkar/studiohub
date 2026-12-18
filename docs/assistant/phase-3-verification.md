# Assistant, phase 3: analytics (CR-102)

Built 2026-12-18 on `feature/assistant-analytics`, with the reporting route it reads ([CR-104](../sync/backend-cr-104-verification.md), D-74, C-130). Plan: [PLAN.md](PLAN.md). **Not released:** production runs phase 2.

## What a person gets

Beside what phase 2 answers ([phase-2-verification.md](phase-2-verification.md)):

- **Adds up** hours, retakes, completed tasks and submitted versions, in total or by department, person, sequence, project or week. StudioHub adds them up (`GET analytics/query/`), as the person, over what they may open.
- **Over a period** the person names: today, yesterday, this or last week, this or last month, the last 7 or 30 days, this year. The model picks one from that list; code works out its days in the studio's time zone (weeks start on Monday) and the answer names them: "last week (7 to 13 Dec 2026)". A question without a period says "all time".
- **A chart** beside the table: bars for up to 15 groups, a line for weeks. One series, one colour, no legend; the table under it has every figure.
- **Hours** are the approved ones; those waiting for approval are said beside them (Q-104-1). An artist, who may see only their own hours, is told so; another person's hours are refused without a figure.
- **Retakes and completed tasks by person** go by who has the task now (Q-104-2), and the table's heading says "Assigned to". When the status history starts after the period's first day, the answer says when it starts. When weeks of completed tasks add up to more than the total, it says why.

## What keeps a figure from being wrong

- The model only chooses. The period is on a fixed list, and it counts only if the person wrote it ("last week", "this month"). One they did not write is left out, as a filter is, and the answer says "all time". If they named a time that is not on the list ("in March", "the last two weeks"), the answer says which periods it can do and gives no figure.
- Every name is looked up before it is used (department, person, sequence, project), and the route refuses an unknown, empty or repeated parameter (CR-104).
- Counts of tasks, shots and versions as they are now take no period: "tasks this week" is refused rather than answered with today's count. "Versions last week" and "versions per week" are the versions submitted then.

## The gate: 50 or more questions match hand-written answers exactly

**Met.**

- **The route:** 65 questions about an invented studio, their answers written down by hand before the route was run, all matched ([CR-104](../sync/backend-cr-104-verification.md)).
- **The whole way, through the assistant:** `assistant/live/test_live.py` runs the real backend on the throwaway test database, signs people in through the real login, and asks through the service with each question's action. 11 new questions and people (a supervisor, a department lead, an artist, an administrator, an artist of another project), with time logs and status changes days before today. The figures, the days in the sentence and the refusals were written by hand from the seed; all matched the first time.

## Checks run here

- **Service:** 198 tests, with neither model nor network. Periods across a year, a month and a Monday; the days in words; what counts as naming a time; the route's parameters (the test StudioHub refuses an unknown, empty or repeated one, as the real route does); own hours; a refused person; groups left out; the chart.
- **Deliberate breaks, all caught:** the dates not sent (live test: 7.5 hours instead of 5.5), the "only your own hours" sentence dropped (live test), any period taken as written, no time ever named, weeks drawn as bars, versions over a period counted as they are now, last week a day too long, a chart for one row (panel test).
- **Web application:** type check, 2,717 tests, build, no lint errors. The panel's tests are pinned to answers recorded from the service against the real backend (`docs/sync/samples/assistant/_chat_flow.json`, now with an hours answer).
- **Chart colours:** cyan `#0891b2` on white and sky `#0ea5e9` on the dark panel, both through the palette checks (lightness band, chroma, 3:1 contrast). Axis and value text are in a text colour, never the bars'.
- **Closed networks:** `assistant/proof/run.sh` passes.
- **Model, `qwen3.8:27b`,** **on the production server's card** (RTX A4000), 2026-12-18, in a throwaway container on the assistant's model network with this branch's code; the running assistant was not touched (`assistant/evals/results/phase-3/`).
  - **The 32 new questions** (periods, hours, retakes, completed tasks, submitted versions): **32 right.**
  - **The 200 of phase 2:** **190 right** (192 in phase 2, on this machine's processor). Counts 30 of 32 (29), unclear questions 22 of 30 (25). Each question was asked once, on another machine: a difference of two or three is within chance. No wrong change proposed.
  - **Follow-ups:** 48 of 50 (42 of 44 in phase 2), the six new ones about periods all right ("hours logged last week", "and this week?", "per person"). The two misses: "only comp" written out as Compositing (the person gets the right list), and "retakes in GOA" as a first question now chooses the retake figure, which phase 3 answers.
  - **None of the 10 misses gives a wrong figure.** "Late in FX" chose a project FX, which the code reads as the department (phase 2); "best artist by approved tasks" chose completed tasks with a status, which the code refuses; "shots by status" lists the shots; seven unclear questions are declined or asked back.
  - **Speed:** half within 2.9 s, 95% within 3.9 s, the slowest 4.5 s; slower than phase 2's 2.3 s because the card slowed itself down (below).
- **The cards' heat.** Production's card went from 39 °C to 98 °C in 9½ minutes of questions without a break, slowing itself from 1,920 to 735 MHz, its fan at 100%; the run stopped there by design and went on, from where it stopped, after the card had cooled. This machine's card, which shares its Ollama with another program, reached 98 °C within a minute and could not be used. Neither card can answer without a break for long: whether a pilot's pace keeps them below that is not measured.

## Known limits

- **A person without a display name** is shown by their e-mail in a table by person: that is the name the route gives (as Needs attention does).
- **Periods are a fixed list.** "In March", "last quarter" or two given dates are refused, not guessed.

## Not done

- **Speed on the production card.** The route took at most 0.75 s on 200,000 time logs here; the model's part is phase 2's. A whole answer to a signed-in person on that server is still not measured.
- **A real browser with the real model.** The chart was checked in the panel's tests (jsdom) and its colours by the palette checks, not yet looked at in a browser in light and dark mode.
- **The cards' cooling,** above: for IT.
