"""
The whole service with the step-by-step route on, asked by the real model about the invented studio.

    uv run python -m trial.whole trial|changes|known|talks|how_to --machine "..." --out results/ [--recorded <progress.jsonl>]

``trial``: the 26 questions, scored. ``changes``: requests for a change, confirmed and scored on what is then different. ``known``: the questions of ``evals`` that today's route answers well, to see which
ones go further and what becomes of them; ``--recorded`` takes the first choice from an earlier run of ``evals.run``,
which is the same as long as ``choose`` is. ``talks``: the follow-ups. ``how_to``: those the guide has no page for.
The last three are read by a person: each line has the first answer beside the final one.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from evals.followups import TALKS
from evals.how_to import HOW_TO, WRITTEN_BY_MODEL
from evals.questions import rows
from studiohub_assistant import app as service
from studiohub_assistant.config import Settings
from studiohub_assistant.loop import Outcome
from studiohub_assistant.model import Reply
from studiohub_assistant.studiohub import connect
from studiohub_assistant.tools import answer_schema
from tests.fake_studiohub import MIRAGE
from trial.changes import effect, requests
from trial.questions import questions, right
from trial.run import SHORT, TODAY_ENDS, CoolClient
from trial.world import World, build


class Recorded(CoolClient):
    """Gives the first choice from an earlier run, where there is one; the rest is asked."""

    first: dict[str, dict[str, Any]] = {}

    async def ask(self, messages: list[dict[str, Any]], **options: Any) -> Reply:
        known = self.first.get(messages[-1]["content"]) if len(messages) == 2 else None
        if known and options.get("schema") == answer_schema():
            return Reply(json.dumps(known))
        return await super().ask(messages, **options)


class Desk:
    """One person at the service. ``ask`` gives the last line, the first route's answer and how the steps ended."""

    def __init__(self, client: CoolClient, settings: Settings, today: Any) -> None:
        self.world = World(today)
        self.world.people["ana"]["permissions"] += ["shot.update", "asset.update", "task.create", "shot.create", "asset.create", "sequence.create", "episode.create"]  # fmt: skip
        self.app = service.create_app(settings, model=client, http=connect(settings, transport=self.world.transport()))
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(self.app), base_url="http://assistant")
        self.noted: dict[str, Any] = {}
        self.today = today
        goes, works = service.goes_further, service.work_out

        def noted_goes(action: Any, page: Any, answer: Any, *rest: Any, **more: Any) -> bool:
            further = goes(action, page, answer, *rest, **more)
            self.noted |= {
                "action": action.action,
                "first": answer.text,
                "page": page.id if page else None,
                "went": further,
            }
            return further

        async def noted_works(*args: Any, **more: Any) -> Outcome:
            done = await works(*args, **more)
            self.noted |= {"end": done.end, "steps": done.steps, "corrected": done.corrected, "unproven": done.unproven, "model_seconds": round(done.model_seconds, 2), "most_tokens": done.most_tokens}  # fmt: skip
            return done

        service.goes_further, service.work_out = noted_goes, noted_works

    async def ask(self, message: str, conversation: str | None = None) -> dict[str, Any]:
        self.noted = {}
        started = time.monotonic()
        body = {"message": message, "project_id": MIRAGE, "conversation_id": conversation}
        said = await self.http.post("/assistant/v1/chat", json=body, headers={"Authorization": "Bearer ana"}, timeout=None)  # fmt: skip
        last = json.loads(said.text.strip().splitlines()[-1])
        assert not self.world.writes
        return {**self.noted, "last": last, "seconds": round(time.monotonic() - started, 2)}

    async def ask_and_confirm(self, message: str, conversation: str | None = None) -> dict[str, Any]:
        """Asks in a fresh studio and confirms what is offered: ``effect`` is what is different then."""
        self.world.data = build(self.today)
        before = copy.deepcopy(self.world.data)
        got = await self.ask(message, conversation)
        if proposal := got["last"].pop("proposal_id", None):
            done = await self.http.post(f"/assistant/v1/changes/{proposal}/confirm", headers={"Authorization": "Bearer ana"}, timeout=None)  # fmt: skip
            got["result"] = {key: done.json()["answer"]["card"][key] for key in ("state", "result")}
            self.world.writes.clear()
        return {**got, "offered": bool(proposal), "effect": sorted(effect(before, self.world.data))}


def scored(expected: Any, got: dict[str, Any]) -> bool:
    answer = got["last"].get("answer") or {"text": "", "answered": False}
    end = "answer" if answer["answered"] else TODAY_ENDS.get(got.get("action", ""), "not answered")
    if got.get("went") and got.get("end") in {"change", "ask"}:
        end = got["end"]
    if got["last"].get("proposal_id"):
        end = "change"
    if got.get("page") and not got.get("went"):
        end = "guide"
    table = (answer.get("table") or {}).get("rows") or []
    codes = [str(row.get("code") or row.get("name")) for row in table]
    cells = "\n".join(" ".join(str(value) for key, value in row.items() if key != "link") for row in table[:SHORT])
    return right(expected, end=end, text=answer["text"], codes=codes, cells=cells)


def done_right(wanted: Any, got: dict[str, Any]) -> bool:
    """Exactly what was asked for is different, or no card was offered where none may be."""
    if wanted is None:
        return not got["offered"] and not got["effect"]
    return {tuple(one) for one in got["effect"]} == set(wanted)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("part", choices=["trial", "changes", "known", "talks", "how_to"])
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3.8:27b")
    parser.add_argument("--machine", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--recorded", type=Path)
    parser.add_argument("--only", help="numbers of questions, such as 1,4,9")
    given = parser.parse_args()
    today = datetime.now(UTC).date()
    asked: list[tuple[list[str], Any]] = []
    if given.part == "trial":
        asked = [([words], expected) for words, expected in questions(World(today).data, today)]
    elif given.part == "changes":
        asked = [([words], (wanted,)) for words, wanted in requests(World(today).data, today)]
    elif given.part == "known":
        known = {row["id"]: row["message"] for row in rows()}
        lines = [json.loads(line) for line in given.recorded.read_text().splitlines()] if given.recorded else []
        Recorded.first = {known[line["id"]]: line["first"] for line in lines if line["id"] in known}
        # What is declined never goes further, so it needs no second measuring.
        off = {known[line["id"]] for line in lines if line["chosen"]["action"] == "decline"}
        asked = [([words], None) for words in dict.fromkeys(known.values()) if words not in off]
    elif given.part == "talks":
        asked = [([words for words, _ in talk], None) for talk in TALKS if len(talk) > 1]
    else:
        asked = [([words], None) for words, page in HOW_TO if page is None]
        asked += [([words], None) for words, pages in WRITTEN_BY_MODEL if None in pages]
    given.out.mkdir(parents=True, exist_ok=True)
    kept = given.out / f"whole-{given.part}.jsonl"
    done = [json.loads(line) for line in kept.read_text().splitlines()] if kept.exists() else []
    with tempfile.TemporaryDirectory() as folder:
        settings = Settings(
            model_url=given.url, model=given.model, silence_timeout=600, total_timeout=600, wait_timeout=86400,
            people="everyone", data_file=f"{folder}/chats", api_url="http://studiohub",
            # The pauses for cooling count on the clock, so the time is judged afterwards, by the model's own seconds.
            look_further=True, look_further_seconds=86400, plan_changes=True,
        )  # fmt: skip
        client = Recorded(settings)
        desk = Desk(client, settings, today)
        only = {int(n) for n in given.only.split(",")} if given.only else None
        for n, (talk, expected) in enumerate(asked, 1):
            if only and n not in only:
                continue
            conversation = None
            for at, words in enumerate(talk):
                if any((one["n"], one["at"]) == (n, at) for one in done):
                    conversation = None
                    continue
                changes = given.part == "changes"
                got = await (desk.ask_and_confirm if changes else desk.ask)(words, conversation)
                conversation = got["last"].get("conversation_id")
                line = {"n": n, "at": at, "question": words, **got, "machine": given.machine}
                if changes:
                    line["right"] = done_right(expected[0], got)
                    line["wanted"] = sorted(expected[0] or [])
                elif expected is not None:
                    line["right"] = scored(expected, got)
                with kept.open("a") as file:
                    file.write(json.dumps(line, ensure_ascii=False) + "\n")
                done.append(line)
                answer = got["last"].get("answer") or {"text": got["last"].get("error")}
                mark = {True: "right", False: "MISS ", None: ""}[line.get("right")]
                print(f"{n}/{len(asked)}", mark, "FURTHER" if got.get("went") else "quick  ", got.get("end") or "", got.get("model_seconds", ""), "|", words, "->", str(answer["text"])[:150], flush=True)  # fmt: skip
        await client.close()
    went = [one for one in done if one.get("went")]
    times = sorted(one.get("model_seconds", 0) for one in went) or [0]
    print(json.dumps({"asked": len(done), "went further": len(went), "right": sum(one.get("right", False) for one in done), "half": times[len(times) // 2], "slowest": times[-1]}))  # fmt: skip


if __name__ == "__main__":
    asyncio.run(main())
