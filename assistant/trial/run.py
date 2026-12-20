"""
The trial's questions, asked of the loop and of today's assistant, both scored on what the person would get.

    uv run python -m trial.run --machine "dev workstation" --out <folder> [--today-too] [--only 3,7]

The model is asked only with the graphics card at or below ``COOL`` degrees and is stopped at ``HOT``, then asked the
same step again once it is cool; the times count the model's own work, not the waiting. Every answer is written down at once, so a stopped run goes on where it was.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import subprocess
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

from studiohub_assistant.choose import choose
from studiohub_assistant.config import Settings
from studiohub_assistant.loop import work_out
from studiohub_assistant.model import ModelClient, ModelError, Reply
from studiohub_assistant.reads import Reader
from studiohub_assistant.studiohub import StudioHub
from tests.fake_studiohub import MIRAGE
from trial.questions import Right, questions, right
from trial.world import World

COOL, HOT = 85, 93
SHORT = 12  # rows of a table a person takes in at a glance
PROJECT = {"id": MIRAGE, "code": "MIRAGE", "name": "Mirage", "workflow_type": "episodic"}
# Today's actions, as the ends the questions name.
TODAY_ENDS = {"decline": "not_studiohub", "search_help": "guide", "ask_person": "ask"}


def degrees() -> int:
    command = ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader"]
    return int(subprocess.run(command, capture_output=True, text=True, check=True).stdout.split()[0])  # noqa: S603


class CoolClient(ModelClient):
    """Asks with a cool card only. A step stopped for heat is asked again; the steps before it are kept."""

    stops = 0

    async def ask(self, messages: list[dict[str, Any]], **options: Any) -> Reply:
        while True:
            while degrees() > COOL:
                await asyncio.sleep(3)
            job = asyncio.ensure_future(super().ask(messages, **options))
            while not job.done():
                if degrees() >= HOT:
                    job.cancel()
                    break
                await asyncio.wait({job}, timeout=1)
            try:
                return await job
            except asyncio.CancelledError:
                self.stops += 1
                print("stopped for heat", flush=True)
                await asyncio.sleep(10)


def connect(world: World) -> StudioHub:
    return StudioHub(httpx.AsyncClient(base_url="http://studiohub", transport=world.transport()), "ana")


async def with_the_loop(client: ModelClient, question: str, today: date) -> dict[str, Any]:
    started = time.monotonic()
    world = World(today)
    done = await work_out(client, connect(world), question, me="Ana Iyer", project=PROJECT, today=today)
    assert not world.writes
    rows = done.table.rows if done.table else []
    key = "name" if done.table and done.table.kind == "people" else "code"
    groups = "\n".join(f"{name} {value}" for name, value in done.table.groups[:SHORT]) if done.table else ""
    cells = "\n".join(" ".join(str(value) for word, value in row.items() if not word.startswith("_")) for row in rows)
    return {
        "end": done.end, "text": done.text, "codes": [str(row[key]) for row in rows],
        "cells": f"{groups}\n{cells if len(rows) <= SHORT else ''}", "steps": done.steps, "corrected": done.corrected,
        "unproven": done.unproven, "model_seconds": round(done.model_seconds, 2), "most_tokens": done.most_tokens,
        "seconds": round(time.monotonic() - started, 2),
    }  # fmt: skip


async def as_today(client: ModelClient, question: str, today: date) -> dict[str, Any]:
    started = time.monotonic()
    world = World(today)
    api = connect(world)
    choice = await choose(client, question)
    reader = Reader(api, await api.person(), PROJECT, [question], "UTC")
    answer = await reader.answer(choice.action)
    name = choice.action.model_dump()["action"]
    end = "change" if reader.plan else TODAY_ENDS.get(name, "answer" if answer.answered else "not answered")
    rows = answer.table.rows if answer.table else []
    cells = "\n".join(" ".join(str(value) for value in row.values()) for row in rows[:SHORT])
    return {
        "end": end, "text": answer.text, "codes": [str(row.get("code") or row.get("name")) for row in rows], "cells": cells,
        "steps": [choice.action.model_dump(exclude_none=True)], "model_seconds": round(choice.reply.seconds, 2),
        "most_tokens": choice.reply.prompt_tokens + choice.reply.answer_tokens, "seconds": round(time.monotonic() - started, 2),
    }  # fmt: skip


def score(expected: Right, got: dict[str, Any]) -> bool:
    return right(expected, **{key: got[key] for key in ("end", "text", "codes", "cells")})


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3.8:27b")
    parser.add_argument("--machine", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", default="")
    parser.add_argument("--today-too", action="store_true")
    given = parser.parse_args()
    today = datetime.now(UTC).date()
    asked = list(enumerate(questions(World(today).data, today), 1))
    if given.only:
        asked = [one for one in asked if str(one[0]) in given.only.split(",")]
    given.out.mkdir(parents=True, exist_ok=True)
    client = CoolClient(
        Settings(model_url=given.url, model=given.model, silence_timeout=600, total_timeout=600, wait_timeout=86400)
    )
    total = {}
    for name, ask in {"loop": with_the_loop, **({"today": as_today} if given.today_too else {})}.items():
        kept = given.out / f"{name}-{re.sub(r'\W+', '-', given.model)}-{today}.jsonl"
        done = {line["n"]: line for line in map(json.loads, kept.read_text().splitlines())} if kept.exists() else {}
        for n, (question, expected) in asked:
            if n not in done:
                try:
                    got = await ask(client, question, today)
                except ModelError as error:
                    got = {"end": error.code, "text": "", "codes": [], "cells": "", "steps": [], "model_seconds": 0, "seconds": 0, "most_tokens": 0}  # fmt: skip
                done[n] = {"n": n, "question": question, **got, "right": score(expected, got), "machine": given.machine}
                with kept.open("a") as file:
                    file.write(json.dumps(done[n], ensure_ascii=False) + "\n")
            one = done[n]
            print(name, "right" if one["right"] else "MISS ", f"{one['model_seconds']:6.1f} s {len(one['steps'])} steps", one["question"], "->", one["end"], one["text"][:140], flush=True)  # fmt: skip
        mine = [done[n] for n, _ in asked]
        times = sorted(one["model_seconds"] for one in mine)
        total[name] = {"right": sum(one["right"] for one in mine), "of": len(mine), "half": times[len(times) // 2], "slowest": times[-1], "most_tokens": max(one["most_tokens"] for one in mine)}  # fmt: skip
    print(json.dumps(total, indent=1))
    await client.close()


if __name__ == "__main__":
    asyncio.run(main())
