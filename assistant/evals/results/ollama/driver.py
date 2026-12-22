"""Model tests on production's card against a trial Ollama: one question at a time, the card's heat read from a file."""

import asyncio
import importlib
import json
import pathlib
import sys
import time

from studiohub_assistant.model import ModelClient

URL, MODEL, OUT = "http://assistant-model:11434", "qwen3.8:27b", pathlib.Path("/out")
MACHINE = "production server, RTX A4000 16 GB, Ollama " + sys.argv[2]
COOL, HOT = 82, 90
FEED = pathlib.Path("/temps/now")
hottest = 0


def degrees() -> int:
    global hottest
    for _ in range(20):
        try:
            if time.time() - FEED.stat().st_mtime < 10:
                t = int(FEED.read_text())
                hottest = max(hottest, t)
                return t
        except (ValueError, OSError):
            pass
        time.sleep(0.2)
    return 100  # no reading: treated as hot, so nothing is asked


real = ModelClient.ask


async def ask(self, messages, **options):
    while True:
        while degrees() > COOL:
            await asyncio.sleep(2)
        job = asyncio.ensure_future(real(self, messages, **options))
        while not job.done():
            if degrees() >= HOT:
                job.cancel()
                break
            await asyncio.wait({job}, timeout=1)
        try:
            reply = await job
        except asyncio.CancelledError:
            print("stopped for heat", flush=True)
            await asyncio.sleep(10)
            continue
        with (OUT / "asks.jsonl").open("a") as file:
            line = {
                "part": PART,
                "seconds": round(reply.seconds, 2),
                "prompt": reply.prompt_tokens,
                "answer": reply.answer_tokens,
            }
            file.write(json.dumps({**line, "degrees": degrees()}) + "\n")
        return reply


PART = sys.argv[1]
ModelClient.ask = ask
for name in ("trial.run", "evals.how_to"):
    module = importlib.import_module(name)
    if hasattr(module, "degrees"):
        module.degrees = degrees
    module.COOL, module.HOT = COOL, HOT
if PART == "questions":
    import collections

    import evals.run as run

    # A fair sample: every 3rd question of each set, and every question 0.34.4 missed.
    MISSED = set(json.loads(pathlib.Path("/eval/baseline_misses.json").read_text()))
    whole_list = run.rows

    def sample():
        seen, keep = collections.Counter(), []
        for row in whole_list():
            if seen[row["set"]] % 3 == 0 or row["id"] in MISSED:
                keep.append(row)
            seen[row["set"]] += 1
        return keep

    run.rows = sample

    async def nothing(*a, **k):
        return {"skipped": "not measured again"}

    run.writing, run.together = nothing, nothing
    sys.argv = ["run", "--url", URL, "--model", MODEL, "--machine", MACHINE, "--out", "/out/questions"]
elif PART == "followups":
    import evals.followups as run

    sys.argv = ["run", "--url", URL, "--model", MODEL]
elif PART == "how_to":
    import random
    import types

    import evals.how_to as run

    # The list is shuffled the same way each time (seed 1): its first 80 are a fair sample of the 280.
    class Sample(random.Random):
        def shuffle(self, x):
            super().shuffle(x)
            del x[80:]

    run.random = types.SimpleNamespace(Random=Sample)

    sys.argv = [
        "run",
        "--url",
        URL,
        "--model",
        MODEL,
        "--whole",
        "--out",
        "/out/how-to/how-to",
        "--hot",
        str(HOT),
        "--cool",
        str(COOL),
    ]
else:
    import trial.whole as run

    sys.argv = ["run", PART, "--url", URL, "--model", MODEL, "--machine", MACHINE, "--out", "/out/whole"]
asyncio.run(run.main())
print("hottest", hottest, flush=True)
