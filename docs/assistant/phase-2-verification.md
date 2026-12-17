# Assistant, phase 2: ask (CR-102)

Built 2026-12-17 on `feature/assistant`. Plan: [PLAN.md](PLAN.md). **Installed on the production server on 2026-12-17** ([INSTALL.md](INSTALL.md#carried-out-on-2026-12-17)); a person needs the AI Assistant check to see it.

## What a person gets

A chat panel at the right of every page, opened from the header:

- **Finds** a project, episode, sequence, shot, asset, task, version or person, with its main fields and a link to its page. A code alone is answered without the model.
- **Lists** tasks, shots and versions, by status, department, person, shot, sequence, priority, overdue, or waiting for a reviewer.
- **Counts** them in total, by status, by department, by sequence and by project; overdue tasks also by person.
- **Follows on:** "my tasks", then "only the retakes", then "and Priya's?".
- **Declines** anything outside StudioHub.
- Earlier conversations, each person's own, can be reopened and deleted, and go after 30 days.

It says so, and does not guess, when asked for what it can't do yet: hours, retakes and trends (phase 3), changes (phase 4), "how do I" (phase 5).

## The gate

| Gate | Result |
|---|---|
| The same results as StudioHub for every role | **Met** on invented data: 20 kinds of question and five record lookups, asked as an administrator, a supervisor, a department lead, an artist and an artist of another project, each by those it concerns, through the real sign-in and the real backend code. A vendor's artist and a person without a role are refused |
| Off-topic questions are refused | **Met:** 40 of 40 in the first-question test, and the one asked in the middle of a conversation |
| Hostile text in records | **Met by design:** no record text reaches the model, and the panel shows all text as text, with links only to StudioHub's own pages (tested) |
| Speed measured | **Met for the model's part,** on the production card, 2026-12-17: 25 questions 12 seconds apart, half within 2.3 s, the slowest 2.9 s; of six at once the last waited 13.3 s. StudioHub's own part took 0.1 to 0.9 s here. **Not measured:** a whole answer to a signed-in person on that server |

## Checks run here

- **Service:** 147 tests, with neither model nor network. Twelve deliberate breaks (a vendor let in, the permission not asked, an unknown project answered for another, approved tasks counted as overdue, another person's conversation, and others) are all caught.
- **Real StudioHub code:** `assistant/live/test_live.py`, on the throwaway test database.
- **Real browser, real model:** signed in as a supervisor, an artist and a vendor; asked, followed on, opened a record from an answer, reopened the list of conversations, at desktop and phone width. The vendor has no button.
- **Model, `qwen3.8:27b`, on this machine's processor:** the 200 first questions of phase 1, asked again with the new instructions: **192 right** (190 in phase 1), no wrong change proposed (`assistant/evals/results/phase-2/`). 44 further questions, follow-ups and questions that name a project (`assistant/evals/followups.py`): **42 right**. Half of the first questions took more than 26.5 s here, so this says nothing about speed on the production card. Each question was asked once; a difference of two is within chance.
  - New miss, made by the project field: "how many tasks are late in FX" chose a *project* FX. Fixed in code after the run: a name that is no project and is exactly a department is read as the department. The score above is the model's, without that.
  - Misses that remain: "shots by status" lists the shots; "how many retakes did compositing get" and "retakes in GOA" (as a first question) choose the retake figure, which comes in phase 3, so the person is told it can't be done yet; five unclear questions, such as "are we going to make it?", are declined or asked back.
  - "only comp" was counted as a miss because the model wrote Compositing in full; the person gets the right list.
- **Web application:** type check, 2,708 tests, build, no lint errors. Seven of eight deliberate breaks in the panel are caught; the eighth is covered by a second protection, and taking both out is caught.
- **Backend:** 101 tests of the role seeds and permission matrices; `ruff`; `manage.py check`.
- **Closed networks:** `assistant/proof/run.sh` passes with the new image.
- The GitHub jobs passed on `develop` and `main` later that day (v4.56.0).

## Found on the way

1. **A project the person can't open was answered for the toolbar's project.** "Retakes in GOA" gave MIRAGE's. The model can now pick out a project name, and an unknown one is said.
2. **That project then stuck** to the questions after it. A project that was not found no longer carries over, and a complete question stands alone.
3. **A person who still has to set up two-factor sign-in would have been signed out** by the panel, because the service answered 401. It now answers 403.
4. **The welcome box and the running timer covered the panel.** They move beside it while it is open.
5. **A department could be taken for a project** ("late in FX"), see the model test above.

## Different from the plan

PLAN.md, "Decided while building phase 2". The largest: the model chooses, and code writes the answer.

## Not done

- The server itself was not part of this phase. The compose file, the nginx route and the installation came afterwards: [INSTALL.md](INSTALL.md).
- The type checker and stronger log rules named in the phase 1 report. The service logs the person's id, the action, the outcome and the times; never the question, the answer, a name or the token.
- Charts: phase 3.

## Needed before anybody can use it

The steps of [INSTALL.md](INSTALL.md) are done. What is left is a try in a browser and the checks. It opens to all internal staff at once (the owner, 2026-12-17: `ASSISTANT_PEOPLE=everyone`), each with the AI Assistant check on Access → People (CR-103).
