"""
The service as a real process over real connections, with many people asking and with things going wrong.

    uv run python -m load.run                    # both, about four minutes
    uv run python -m load.run failures           # or: load

Neither a model nor StudioHub is needed: both are stand-ins on this machine. The model's stand-in answers one question
at a time, as Ollama is set up in production, and takes as long as ``qwen3.8:27b`` took on production's card on
2026-12-18 (2.4 s to choose, 1.6 s more to pick a page of the guide). ``--speed 10`` plays everything ten times faster,
the service's own limits included; the times printed
are the real ones again, and about a second too long, because this machine's own work is multiplied too.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route

from studiohub_assistant.config import Settings
from tests.fake_studiohub import MIRAGE, FakeStudioHub

CHOOSE, PICK, READ = 2.4, 1.6, 0.1
LIST = ("my tasks", {"action": "list_tasks", "assignee": "me"})
GUIDE = ("how do I log time", {"action": "search_help", "query": "log time"})
TASK = ("set SH020_COMP to in progress", {"action": "set_task_status", "task": "SH020_COMP", "status": "In Progress"})


def free_port() -> int:
    with socket.socket() as one:
        one.bind(("127.0.0.1", 0))
        return int(one.getsockname()[1])


class Server:
    """A stand-in on a port of its own, which can be taken down and brought back."""

    def __init__(self, app: Starlette) -> None:
        self.app, self.port = app, free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.up()

    def up(self) -> None:
        config = uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="critical", lifespan="off")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        while not self._server.started:
            time.sleep(0.01)

    def down(self) -> None:
        # Open connections are cut, as when the process is killed: uvicorn itself would let them finish.
        for connection in list(self._server.server_state.connections):
            self._server.servers[0].get_loop().call_soon_threadsafe(connection.transport.abort)
        self._server.should_exit = self._server.force_exit = True
        self._thread.join()


class StandInModel:
    def __init__(self, speed: float) -> None:
        self.speed, self.slow = speed, 1.0
        self.asked = self.working = self.finished = 0
        self._one: asyncio.Lock | None = None
        self.server = Server(Starlette(routes=[Route("/api/chat", self.chat, methods=["POST"])]))

    async def chat(self, request: Request) -> Response:
        body = await request.json()
        self.asked += 1
        picking = "page" in body["format"].get("properties", {})
        words = body["messages"][-1]["content"]
        choice = {"page": "log-time"} if picking else next(a for w, a in (LIST, GUIDE, TASK) if w in words)
        return StreamingResponse(self._write(PICK if picking else CHOOSE, json.dumps(choice)))

    async def _write(self, seconds: float, text: str) -> AsyncIterator[str]:
        self._one = self._one or asyncio.Lock()
        async with self._one:
            self.working += 1
            try:
                # Word by word, so that a connection cut half way is noticed as the real one notices it.
                for at in range(0, len(text), 4):
                    await asyncio.sleep(seconds * self.slow / self.speed / (len(text) / 4))
                    yield json.dumps({"message": {"content": text[at : at + 4]}, "done": False}) + "\n"
                yield json.dumps({"message": {"content": ""}, "done": True, "done_reason": "stop"}) + "\n"
                self.finished += 1
            finally:
                self.working -= 1


class StandInStudioHub:
    def __init__(self, speed: float, people: int) -> None:
        self.hub = FakeStudioHub()
        # Each their own person, with Ana's tasks and rights.
        ana = self.hub.people["ana"]
        for n in range(people):
            self.hub.people[f"p{n}"] = {**ana, "id": f"40000000-0000-4000-8000-{n:012d}"}
        self.wait = READ / speed
        self.server = Server(Starlette(routes=[Route("/{path:path}", self.answer, methods=["GET", "POST", "PATCH"])]))

    async def answer(self, request: Request) -> Response:
        sent = httpx.Request(
            request.method, str(request.url), headers=request.headers.raw, content=await request.body()
        )
        await asyncio.sleep(self.wait)
        got = self.hub(sent)
        return Response(got.content, got.status_code, media_type="application/json")


class Service:
    """The assistant, started as its container starts it."""

    def __init__(self, folder: Path, model: StandInModel, hub: StandInStudioHub, speed: float, **more: Any) -> None:
        usual = Settings()
        timed = ("silence_timeout", "total_timeout", "wait_timeout", "pause_seconds")
        settings = {name: getattr(usual, name) / speed for name in timed} | more
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}/assistant/v1"
        self.log = folder / "service.log"
        self._env = {
            **os.environ,
            "ASSISTANT_MODEL_URL": model.server.url,
            "ASSISTANT_API_URL": hub.server.url,
            "ASSISTANT_PEOPLE": "everyone",
            "ASSISTANT_DATA_FILE": str(folder / "chats.sqlite3"),
            **{f"ASSISTANT_{name.upper()}": str(value) for name, value in settings.items()},
        }
        self.up()

    def up(self) -> None:
        command = [sys.executable, "-m", "uvicorn", "studiohub_assistant.app:create_app", "--factory"]
        command += ["--host=127.0.0.1", f"--port={self.port}", "--no-access-log", "--log-level=warning"]
        with self.log.open("a") as log:
            self._process = subprocess.Popen(command, env=self._env, stdout=log, stderr=log)  # noqa: S603
        for _ in range(200):
            try:
                if httpx.get(f"{self.url}/health/live").status_code == httpx.codes.OK:
                    return
            except httpx.HTTPError:
                time.sleep(0.05)
        raise RuntimeError(self.log.read_text())

    def down(self, *, kill: bool = False) -> None:
        (self._process.kill if kill else self._process.terminate)()
        self._process.wait()


@asynccontextmanager
async def everything(speed: float, people: int = 1, **more: Any) -> AsyncIterator[tuple]:
    with tempfile.TemporaryDirectory() as folder:
        model, hub = StandInModel(speed), StandInStudioHub(speed, people)
        service = Service(Path(folder), model, hub, speed, **more)
        limits = httpx.Limits(max_connections=None)
        try:
            async with httpx.AsyncClient(base_url=service.url, timeout=300, limits=limits) as http:
                yield model, hub, service, http
        finally:
            service.down()
            model.server.down()
            hub.server.down()


async def ask(
    http: httpx.AsyncClient, who: str, words: str, heard: list | None = None, **more: Any
) -> tuple[dict, float]:
    """The last line of the answer, and how long it took. ``heard``: how many were ahead, each time it changed."""
    started = time.monotonic()
    body = {"message": words, "project_id": MIRAGE, **more}
    last: dict = {}
    async with http.stream("POST", "/chat", json=body, headers={"Authorization": f"Bearer {who}"}) as answer:
        async for line in answer.aiter_lines():
            last = json.loads(line)
            if heard is not None and "ahead" in last:
                heard.append(last["ahead"])
    return last, time.monotonic() - started


# -- many people --------------------------------------------------------------------------------------------------


def figures(name: str, results: list[tuple[dict, float]], speed: float) -> None:
    waits = sorted(seconds * speed for last, seconds in results if "answer" in last)
    failed = Counter(last.get("error", "no answer") for last, _ in results if "answer" not in last)
    late = sorted(seconds * speed for last, seconds in results if "answer" not in last)
    half, most = (waits[len(waits) // 2], waits[-1]) if waits else (0, 0)
    told = f", told after {late[0]:.0f} to {late[-1]:.0f} s" if late else ""
    answered = f"{len(waits):4} of {len(results):4} answered   half {half:5.1f} s   slowest {most:5.1f} s"
    print(f"  {name:34} {answered}   {dict(failed) or ''}{told}")


def mixed(n: int) -> list[str]:
    """Two questions in five are about how something is done, and ask the model twice."""
    return [(GUIDE if i % 5 in (1, 3) else LIST)[0] for i in range(n)]


async def load(speed: float, **more: Any) -> None:
    print("Everybody at the same moment:")
    for people in (1, 3, 6, 9, 15, 25):
        async with everything(speed, people, **more) as (_, _, _, http):
            words = mixed(people)
            figures(
                f"{people} people", await asyncio.gather(*(ask(http, f"p{n}", words[n]) for n in range(people))), speed
            )
    print("Over ten minutes, each person asking again some time after the last answer:")
    for people, pause in ((10, 60), (20, 60), (40, 120), (40, 60)):
        async with everything(speed, people, **more) as (_, _, _, http):
            results: list[tuple[dict, float]] = []
            chance = random.Random(1)  # noqa: S311
            end = time.monotonic() + 600 / speed

            async def person(
                n: int,
                pause: int = pause,
                results: list = results,
                chance: Any = chance,
                http: Any = http,
                end: float = end,
            ) -> None:
                await asyncio.sleep(chance.uniform(0, pause) / speed)
                while time.monotonic() < end:
                    results.append(await ask(http, f"p{n}", chance.choice(mixed(5))))
                    await asyncio.sleep(chance.expovariate(1 / pause) / speed)

            await asyncio.gather(*(person(n) for n in range(people)))
            figures(f"{people} people, about {pause} s between", results, speed)


# -- things going wrong -------------------------------------------------------------------------------------------


async def until(true: Any, seconds: float = 5) -> bool:
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        await asyncio.sleep(0.01)
    return bool(true())


async def failures(speed: float) -> int:
    wrong = 0

    def check(what: str, good: bool, seen: Any = "") -> None:
        nonlocal wrong
        wrong += not good
        print(f"  {'ok   ' if good else 'WRONG'} {what}{'' if good else f': {seen}'}")

    async with everything(speed, 12) as (model, hub, service, http):
        print("Leaving:")
        model.slow = 4
        first = asyncio.create_task(ask(http, "p0", LIST[0]))
        await until(lambda: model.working)
        behind = asyncio.create_task(ask(http, "p1", LIST[0]))
        await asyncio.sleep(0.2)
        behind.cancel()
        await asyncio.sleep(0.2)
        first.cancel()
        check("a page closed while the model works stops the model", await until(lambda: not model.working))
        await asyncio.sleep(0.3)
        check("a page closed while waiting never reaches the model", model.asked == 1, model.asked)
        model.slow = 1
        last, _ = await ask(http, "p2", LIST[0])
        check("the next person is answered", "answer" in last, last)

        print("Waiting:")
        line = [asyncio.create_task(ask(http, "p0", LIST[0]))]
        await until(lambda: model.working)
        told: list[list[int]] = [[], []]
        for n, heard in enumerate(told, 1):
            line.append(asyncio.create_task(ask(http, f"p{n}", LIST[0], heard)))
            await until(lambda heard=heard: heard)
        await asyncio.gather(*line)
        check("told how many are ahead, down to nobody", told == [[1, 0], [2, 1, 0]], told)

        print("The model:")
        model.slow = 4
        cut = asyncio.create_task(ask(http, "p0", LIST[0]))
        await until(lambda: model.working)
        await asyncio.to_thread(model.server.down)
        last, _ = await cut
        check("killed half way: the person is told", last == {"error": "model_unavailable"}, last)
        last, seconds = await ask(http, "p0", LIST[0])
        check("down: told at once", last == {"error": "model_unavailable"} and seconds < 1, (last, seconds))
        last, _ = await ask(http, "p0", "SH010_COMP")
        check("down: a code alone still opens its record", "answer" in last, last)
        await ask(http, "p0", LIST[0])
        model.slow = 1
        model.server.up()
        end = time.monotonic() + 40 / speed
        while "answer" not in (last := (await ask(http, "p0", LIST[0]))[0]) and time.monotonic() < end:
            await asyncio.sleep(1 / speed)
        check("back: answers again by itself within 40 s", "answer" in last, last)

        print("StudioHub:")
        working = asyncio.create_task(ask(http, "p0", LIST[0]))
        await until(lambda: model.working)
        await asyncio.to_thread(hub.server.down)
        last, _ = await working
        check("down while the model works: the person is told", last == {"error": "studiohub_unavailable"}, last)
        answer = await http.get("/me", headers={"Authorization": "Bearer p0"})
        check("down: nobody is taken for signed out", answer.status_code == 503, answer.status_code)
        hub.server.up()
        last, _ = await ask(http, "p0", LIST[0])
        check("back: answers at once", "answer" in last, last)

        print("The assistant itself:")
        last, _ = await ask(http, "p3", TASK[0])
        proposal, kept = last.get("proposal_id"), last.get("conversation_id")
        half = asyncio.create_task(ask(http, "p4", LIST[0]))
        await until(lambda: model.working)
        await asyncio.to_thread(service.down, kill=True)
        try:
            last, _ = await half
            broke = not last.get("answer")
        except httpx.HTTPError:
            broke = True
        check("killed half way: the browser sees it", broke, last)
        await asyncio.to_thread(service.up)
        me = {"Authorization": "Bearer p3"}
        found = await http.get(f"/conversations/{kept}", headers=me)
        check("started again: conversations are kept", found.status_code == 200, found.status_code)
        before = len(hub.hub.writes)
        presses = await asyncio.gather(*(http.post(f"/changes/{proposal}/confirm", headers=me) for _ in range(5)))
        codes = sorted(answer.status_code for answer in presses)
        written = len(hub.hub.writes) - before
        check("a card from before, Confirm pressed five times at once: written once", written == 1, (written, codes))
        check("and every press gets an answer", set(codes) <= {200, 409} and 200 in codes, codes)
        log = service.log.read_text()
        check(
            "no question, name or token in the log",
            not any(w in log for w in (LIST[0], "SH020", "Ana", "Bearer")),
            log[-400:],
        )
        check("no traceback in the log", "Traceback" not in log, log[-1500:])
    return wrong


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("what", nargs="?", choices=("load", "failures"))
    parser.add_argument("--speed", type=float, default=10)
    parser.add_argument("--waiting", type=int, help="people who may wait, in place of the service's own number")
    args = parser.parse_args()
    if args.what != "failures":
        await load(args.speed, **({"max_waiting": args.waiting} if args.waiting is not None else {}))
    return await failures(args.speed) if args.what != "load" else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
