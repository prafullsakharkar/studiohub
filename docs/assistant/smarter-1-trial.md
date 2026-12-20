# A smarter assistant, stage 1: the trial (CR-102)

Run 2026-12-19 and 20 on `feature/assistant-agent-trial`. It is on no site: the questions and their runner are in `assistant/trial/`, which the service does not import and its image does not hold. The loop itself moved into the service in stage 2, switched off. Every name in it is invented.

## Why

Today's version picks one action per message, so every new kind of question needs new code. The owner asked for an assistant that understands what is wanted. The trial answers one question: can the local model, on the card we have, look things up step by step and get the answer right?

## How it works

- **A loop of at most six steps.** The model looks something up, reads the result, then looks again, asks, or answers. It can also hand over: to a change, to the user guide, or as not about StudioHub.
- **Two look-ups instead of an action per question:** records (filter, group, add up, sort) and figures over a period. Which records and fields exist is cut from StudioHub's own API description.
- **Code does the arithmetic.** Counts and totals are worked out outside the model. A figure or code in its answer that stands in no result is sent back once, and then its sentence is left out.
- **What reaches the model:** codes, names, statuses, dates and hours, at most 15 rows a look-up. Never notes, descriptions, comments, file contents, e-mail addresses or money.

## Result

26 questions that need several look-ups or a comparison, against an invented studio whose right answers are computed. Model `qwen3.8:27b` on production's card.

| | Smarter, first run | Smarter, second run | Today's version |
|---|---|---|---|
| Right | 25 of 26 | **26 of 26** | 6 of 26 |
| Model time, half of the questions | 12.5 s | 12.3 s | 2.4 s |
| Model time, slowest | 25 s | 24.6 s | 4.5 s |
| Most text in one request (8,192 fit) | 2,315 tokens | 2,229 tokens | |

- **The miss in the first run** was the worst kind, a wrong figure given with confidence: "did compositing log more hours than lighting last week?" was answered from the hours of tasks *due* last week. Code now refuses that sum and points to the figures over a period, and the model's instructions say which to use. In the second run it used the right figures by itself, so the refusal is proven by a test, not yet by the model.
- **Six steps were needed once.** Most questions took two or three.

Each answer, with its steps, is in `assistant/trial/results/`. The tests show that every question can be answered with the look-ups, and 23 deliberate breaks were all caught. The guard added after the first run has its own test.

## What this does not prove

- **The questions were written by the one who built it,** and chosen to need several steps, which today's version is not made for. The second run is also after a correction made for one of them. The fair test is 100 questions by people who have not seen the code.
- **Nothing is changed by it.** Two of the 26 count as right because the model recognised a change. Making it is stage 3.
- **The people, roles and permissions are not tested.** The trial reads an invented studio, not StudioHub as a signed-in person.
- **A right sentence can be lost.** For "critical tasks nobody is working on" the model wrote that three of the four were approved. The three stood in no result, so the sentence was left out and only the table was shown, in both runs.
- **It is five times slower,** so simple questions stay on the fast route.

## Next

Stage 2: [reading on the dev site](smarter-2-reading.md), as the signed-in person, through StudioHub's own routes. It needs the 100 questions from three to five people of the pilot group.
