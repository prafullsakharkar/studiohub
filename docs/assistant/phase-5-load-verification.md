# Assistant, phase 5: many people, and things going wrong (CR-102)

Run 2026-12-18 on `feature/assistant-load`. Plan: [PLAN.md](PLAN.md). Released in v4.59.1 on 2026-12-18. Repeat it with `uv run python -m load.run` from `assistant/`.

The service runs as a real process and is asked over real connections. The model and StudioHub are stand-ins: the model's answers one question at a time and takes as long as `qwen3.8:27b` took on production's card (2.4 s to choose, 1.6 s more for a page of the guide). Two questions in five are "how do I", which ask the model twice.

## One fault found and fixed

A "how do I" question went back to the end of the queue for its second question to the model, or was told the assistant is busy if the queue had filled up meanwhile: after as much as 24 s of waiting. It now keeps its turn until both are answered (`ModelClient.turn`), and a person is told "busy" at once or not at all. v4.59.0 has this fault; v4.58.0 asked the model once.

## How many people

One question is answered at a time, 8 wait behind it, and the rest are told to ask again in a moment.

| Everybody at the same moment | Answered | Half within | Slowest |
|---|---|---|---|
| 3 | 3 | 8 s | 11 s |
| 6 | 6 | 16 s | 21 s |
| 9 | 9 | 18 s | 33 s |
| 15 | 9, and 6 told "busy" at once | 19 s | 33 s |
| 25 | 9, and 16 told "busy" at once | 19 s | 34 s |

| Ten minutes | Answered | Half within | Slowest |
|---|---|---|---|
| 10 people, each asking about a minute after the last answer | 106 of 106 | 5 s | 14 s |
| 20 people, the same | 173 of 173 | 12 s | 27 s |
| 40 people, each about two minutes after | 172 of 190 | 23 s | 34 s |
| 40 people, each about a minute after | 181 of 332 | 30 s | 35 s |

**So the card serves about 18 questions a minute.** Up to 20 people asking once a minute are all answered; with 40, many are sent away. The times are up to about a second too long, because the run is played ten times faster and this machine's own work is multiplied with it.

## What a person sees while waiting

Added after v4.59.1, on `feature/assistant-waiting`, not released. The panel used to say "Working out what you need…" for the whole wait, up to about 30 s. It now says **"Waiting: 2 questions ahead of yours…"**, counts down as others are answered or leave, and goes back to "Working out what you need…" when the turn comes. Nobody ahead: nothing changes.

- The service sends the step it already sent, `choosing`, again with `ahead`, each time the number changes (`Queue.turn`, `moved`). A page opened before the update ignores the number.
- It is a number only: not who is ahead, nor what they asked. It counts questions, so a person's own question in another tab counts too.
- No time is promised: how long an answer takes depends on the question and on the card's heat.
- Eight deliberate breaks in the service and the panel were all caught, and the panel was looked at in a real browser in light and dark mode.

## Things going wrong

All 17 checks pass (16 in v4.59.1; the one for the waiting message came after it):

- **Leaving:** closing the page stops the model when it is working on that question, and takes the question out of the queue when it is waiting.
- **The model killed half way, or down:** the person is told at once, a code such as SH010 still opens its record, and answers come back by themselves once it is up.
- **StudioHub down:** the person is told, nobody is signed out, and answers come back by themselves.
- **The assistant killed half way:** the browser sees it. After the restart, conversations are there, and a card from before can still be confirmed. Confirm pressed five times at once wrote the change once.
- **The log** holds no question, name or token, and no traceback.

## Not covered

- **The real model under load:** heat slows production's card after several minutes of questions without a pause, and then each answer takes longer than here.
- **StudioHub's own speed with many people:** its stand-in answers in 0.1 s.
- **A full disk,** and the server itself restarting.
