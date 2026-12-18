"""
Run the question set against a local model and write the figures down.

    uv run python -m evals.run --url http://127.0.0.1:11434 --model qwen3.8:27b --machine "name, GPU" --out results/
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from evals import answers
from evals.followups import Processor
from evals.questions import matches, rows
from studiohub_assistant.choose import NoChoice, choose
from studiohub_assistant.config import Settings
from studiohub_assistant.model import ModelClient, ModelError
from studiohub_assistant.tools import is_write


def at(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(len(ordered) * share))], 2) if ordered else 0.0


async def questions(
    client: ModelClient, limit: int | None, sets: list[str] | None = None, progress: Path | None = None
) -> dict[str, Any]:
    """
    Each answer is added to ``progress`` as it comes, and a run started again with the same file asks only what is
    left: a run stopped by the card's heat, or anything else, loses nothing.
    """
    asked = [one for one in rows() if not sets or one["set"] in sets][:limit]
    done: dict[str, dict[str, Any]] = {}
    if progress and progress.exists():
        lines = [json.loads(text) for text in progress.read_text().splitlines() if text.strip()]
        done = {line["id"]: line for line in lines}
    for n, row in enumerate(asked, 1):
        if row["id"] in done:
            continue
        started = time.monotonic()
        try:
            choice = await choose(client, row["message"])
            chosen = choice.action.model_dump(exclude_none=True)
            first = (choice.replaced or choice.action).model_dump(exclude_none=True)
            changes = is_write(choice.action)
        except NoChoice:
            chosen, first, changes = {"action": "nothing usable"}, {"action": "nothing usable"}, False
        except ModelError as error:
            chosen, first, changes = {"action": error.code}, {"action": error.code}, False
        line = {"id": row["id"], "chosen": chosen, "first": first, "changes": changes,
                "seconds": round(time.monotonic() - started, 2)}  # fmt: skip
        done[row["id"]] = line
        if progress:
            with progress.open("a") as file:
                file.write(json.dumps(line, ensure_ascii=False) + "\n")
        right = matches(chosen, row["expected"])
        print(f"{n}/{len(asked)} {row['id']} {'right' if right else 'MISS'} {line['seconds']} s", flush=True)

    score: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    before = wrong_changes = 0
    seconds, misses = [], []
    for row in asked:
        line = done[row["id"]]
        seconds.append(line["seconds"])
        right = matches(line["chosen"], row["expected"])
        before += matches(line["first"], row["expected"])
        for key in (row["set"], "held" if row["held"] else "tuned", "total"):
            score[key][0] += right
            score[key][1] += 1
        if not right:
            wrong_changes += line["changes"]
            misses.append({"id": row["id"], "held": row["held"], "message": row["message"], "chose": line["chosen"]})
    return {
        "score": dict(score),
        "right_before_checks": before,
        "wrong_changes_proposed": wrong_changes,
        "seconds": {"half": at(seconds, 0.5), "95%": at(seconds, 0.95), "slowest": at(seconds, 1)},
        "misses": misses,
    }


async def writing(client: ModelClient) -> dict[str, Any]:
    first, total, speed, bad = [], [], [], []
    for question, data, must, must_not in answers.CASES:
        try:
            reply = await client.ask(answers.messages(question, data), max_tokens=250)
        except ModelError as error:
            bad.append({"question": question, "problems": [error.code]})
            continue
        first.append(reply.first_word_seconds or reply.seconds)
        total.append(reply.seconds)
        if reply.answer_tokens > 5:
            speed.append(reply.answer_tokens / max(0.01, reply.seconds - (reply.first_word_seconds or 0)))
        if found := answers.problems(question, data, reply.text, must, must_not):
            bad.append({"question": question, "answer": reply.text, "problems": found})
    return {
        "right": len(answers.CASES) - len(bad),
        "of": len(answers.CASES),
        "first_word_seconds": at(first, 0.5),
        "whole_answer_seconds": at(total, 0.5),
        "tokens_per_second": at(speed, 0.5),
        "problems": bad,
    }


async def together(settings: Settings, people: int) -> dict[str, Any]:
    """The same moment, several people: how long the first and the last of them wait."""
    client = ModelClient(settings.model_copy(update={"max_running": people}))
    asked = [row["message"] for row in rows() if row["set"] == "count"][:people]
    try:

        async def one(message: str) -> float:
            started = time.monotonic()
            await choose(client, message)
            return time.monotonic() - started

        waits = await asyncio.gather(*(one(message) for message in asked), return_exceptions=True)
    finally:
        await client.close()
    good = [wait for wait in waits if isinstance(wait, float)]
    return {"people": people, "answered": len(good), "first": at(good, 0), "last": at(good, 1)}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--cpu", action="store_true", help="leave the graphics card alone")
    parser.add_argument("--model", required=True)
    parser.add_argument("--machine", required=True, help="where the model runs, written into the result")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--sets", help="only these sets of questions, comma-separated, e.g. count,added_up")
    args = parser.parse_args()
    sets = args.sets.split(",") if args.sets else None
    unknown = set(sets or ()) - {row["set"] for row in rows()}
    if unknown:
        parser.error(f"no such set: {', '.join(sorted(unknown))}")
    name = args.model.replace(":", "-").replace("/", "-").lower() + ("-" + "-".join(sets) if sets else "")
    args.out.mkdir(parents=True, exist_ok=True)
    settings = Settings(model_url=args.url, model=args.model, silence_timeout=300, total_timeout=300)
    client = (Processor if args.cpu else ModelClient)(settings)
    try:
        started = time.monotonic()
        await choose(client, "Show me shot SH999")
        loaded = round(time.monotonic() - started, 1)
        result = {
            "model": args.model,
            "machine": args.machine,
            "date": time.strftime("%Y-%m-%d"),
            "first_question_seconds": loaded,
            **({"sets": sets} if sets else {}),
            "questions": await questions(client, args.limit, sets, args.out / f"{name}.progress.jsonl"),
        }
        if not args.cpu:
            result["writing"] = await writing(client)
            result["together"] = [await together(settings, people) for people in (3, 6)]
    finally:
        await client.close()
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{name}.json"
    path.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    asked = result["questions"]
    print(args.model, json.dumps(asked["score"]), "before checks", asked["right_before_checks"], "wrong changes", asked["wrong_changes_proposed"], asked["seconds"])  # fmt: skip
    if not args.cpu:
        print({k: v for k, v in result["writing"].items() if k != "problems"}, result["together"])
    print("->", path)


if __name__ == "__main__":
    asyncio.run(main())
