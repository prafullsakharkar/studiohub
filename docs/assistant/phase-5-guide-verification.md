# Assistant, phase 5, first part: "how do I" answers (CR-102)

Built 2026-12-18 on `feature/assistant-how-to`. Plan: [PLAN.md](PLAN.md). Released in v4.59.0 on 2026-12-18. StudioHub itself is unchanged: no backend change, no migration, no change request.

## What a person gets

- Ask "how do I submit an image sequence?" and the answer is a page of a short user guide: its steps, with the names on screen in bold, and a link to where it starts.
- **49 pages** (46 when built; "Create or update many records at once" and "Create an episode or a sequence" added 2026-12-19, "Set someone else's password" 2026-12-24, CR-106): an artist's work, submitting and reviewing, leading and coordinating, and a person's own account.
- A page that needs rights the person's roles don't have says so first, and has no link.
- When the guide has nothing on a question, the assistant says that, rather than guessing.
- **The panel's width can be changed:** drag its left edge, or use the arrow keys on it, from 340 px to half of the screen. The browser remembers it. On a phone the panel fills the screen as before.

## How it works

- **The guide is in the service:** `assistant/studiohub_assistant/guide/*.md`, so it is released with the application it describes.
- **The model chooses a page and writes nothing.** Once the first choice is "how do I", a second, short question shows the model the pages' titles and other names, and it names one page or none. The text is the page's own.
- **A refusal or a question back looks in the guide too.** If the first choice was to refuse, a fitting page becomes the answer; without one the refusal stays. If it was to ask something back, the question stays, with the page folded under it. A question asked because a value is missing ("log my time on SH010_COMP") doesn't look.
- **The first question to the model is unchanged,** so it chooses lists, counts and changes as measured in phases 2 and 3.
- **No second model.** The plan had foreseen an embedding model for the guide. Matching the question's words against the pages was tried instead and dropped: 92 of 93 questions by the pages' own author, but 24 of 138 written by someone who had not seen the pages. The chat model does it instead, so nothing more has to fit on the graphics card.

## What keeps the guide true

- **Every name in bold is checked against the screens.** A test reads the web application's source and fails when a page names a button, tab or label that is not there. CI runs it, so renaming a button means correcting the guide.
- Every link and every permission code in a page is checked the same way.
- **What each role is told** was checked against the real backend with real sign-ins: pages an artist, a lead, a supervisor and an administrator can act on, and pages beyond them, written down by hand first. All matched (`assistant/live/test_live.py`).

The steps themselves were written from the screens' source. A test can't tell whether the steps are in the right order or the explanation is good: **a person who uses StudioHub should read the guide.**

## Checks run here

- **Service:** 323 tests, with neither model nor network, 106 of them new, most of them one for each page.
- **Live test:** passes, with the guide per role.
- **Web application:** type check, 2,729 tests, build, no lint errors. The panel's tests are pinned to answers recorded from the service (`docs/sync/samples/assistant/_guide_flow.json`).
- **Thirteen deliberate breaks,** all caught: roles ignored, a link on a page beyond the person, a follow-up without its subject, "no page" turned into a page, a made-up page accepted, a button that does not exist, the wrong words in bold, points numbered, the link's name lost, a refusal not looked up, a missing value looked up, a refusal lost when there is no page, the folded page without its title.

## The model

`qwen3.8:27b`, 231 questions: 93 written with the guide, and 138 the model wrote from the pages' titles alone, with the right pages settled before the first run. Files: `assistant/evals/results/phase-5/`.

| | Own 93 | Model's 138 |
|---|---|---|
| Whole way, before the second look (production's card) | 85 | 86 |
| Of those that reached the guide | 85 of 86 | 86 of 97 |
| **With the second look (worked out, see below)** | **91** | **120** |

- **What was wrong:** the page was mostly chosen well, but the first choice refused 22 of the questions and asked something back on another 22, so the guide was never opened.
- **The second look, measured alone** on the development machine: 19 of the 22 refused and 21 of the 22 asked back came out right. **All 40 off-topic questions got no page,** so they are still refused.
- **The last row is put together** from those two runs. The whole way has not been run again with the second look, and the second look was designed after seeing these misses, so expect somewhat less from new questions. "Right" counts a page folded under a question.
- **Time on production's card:** half of the guide answers within 4.0 s, nine in ten within 4.6 s, the slowest 6.4 s. The first choice alone took 2.4 s at the half, even straight after a guide question, so the second prompt does not hold up ordinary ones. A refusal or a question back now costs the second question too, about 2 s.
- **What is still wrong, 20 of 231:** 12 where the guide was opened (4 found nothing, 8 got another page, mostly a near neighbour such as submitting and passing on); 4 that got a list or a count instead, which also answers most of them ("What's on my plate today?"); and 4 the second look missed.

## Known limits

- **English only,** as the rest of the assistant.
- **One page for each question.** A question about two things gets the page for one of them.
- **A "how do I" answer, a refusal and a question back ask the model twice,** so they take longer than the others.
