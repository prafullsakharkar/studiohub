"""
The local model server's client (Ollama's ``/api/chat``).

Nothing here retries: a question is cheap to ask again and a second run doubles the wait of everyone behind it.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

import httpx

from studiohub_assistant.config import Settings


class ModelError(Exception):
    """The model gave no usable answer. ``code`` is stable; ``retryable`` says whether asking again can help."""

    code = "model_error"
    retryable = True


class ModelUnavailable(ModelError):
    code = "model_unavailable"


class ModelBusy(ModelError):
    code = "model_busy"


class ModelTimeout(ModelError):
    code = "model_timeout"


class AnswerCutOff(ModelError):
    """The answer reached its length limit: what arrived is incomplete and must not be acted on."""

    code = "answer_cut_off"


@dataclass(slots=True)
class Reply:
    text: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    seconds: float = 0.0
    first_word_seconds: float | None = None
    prompt_tokens: int = 0
    answer_tokens: int = 0


# Told how many questions have to end before this one's turn, each time that changes. 0: its turn has come.
Moved = Callable[[int], None]


@dataclass(slots=True, eq=False)
class _Place:
    moved: Moved | None
    told: int = 0


class Queue:
    """At most ``running`` at once and ``waiting`` behind them; the rest are told to come back."""

    def __init__(self, running: int, waiting: int, wait_timeout: float) -> None:
        self._slots = asyncio.Semaphore(running)
        self._limit = waiting
        self._timeout = wait_timeout
        self._free = running
        # In the order the turns are given: a semaphore serves first come, first served.
        self._line: list[_Place] = []

    @property
    def waiting(self) -> int:
        return len(self._line)

    @asynccontextmanager
    async def turn(self, moved: Moved | None = None) -> AsyncIterator[None]:
        if self._slots.locked() and self.waiting >= self._limit:
            raise ModelBusy("too many people are waiting")
        place = _Place(moved)
        self._line.append(place)
        self._tell()
        try:
            async with asyncio.timeout(self._timeout):
                await self._slots.acquire()
            self._free -= 1
        except TimeoutError as error:
            raise ModelBusy("waited too long for a turn") from error
        finally:
            self._line.remove(place)
            self._tell()
        try:
            yield
        finally:
            self._free += 1
            self._slots.release()
            self._tell()

    def _tell(self) -> None:
        for before, place in enumerate(self._line):
            ahead = max(0, before + 1 - self._free)
            if ahead != place.told:
                place.told = ahead
                if place.moved:
                    place.moved(ahead)


# Set while a question holds its turn (``ModelClient.turn``): what it asks the model then does not queue again.
_HOLDS_TURN: ContextVar[bool] = ContextVar("holds_turn", default=False)


class ModelClient:
    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._settings = settings
        self._queue = Queue(settings.max_running, settings.max_waiting, settings.wait_timeout)
        self._failures = 0
        self._paused_until = 0.0
        # trust_env=False: a proxy set in the environment would carry the question out of the studio.
        # follow_redirects stays off for the same reason.
        self._http = httpx.AsyncClient(
            base_url=settings.model_url,
            timeout=httpx.Timeout(settings.silence_timeout, connect=3.0),
            trust_env=False,
            follow_redirects=False,
            transport=transport,
        )

    async def close(self) -> None:
        await self._http.aclose()

    @asynccontextmanager
    async def turn(self, moved: Moved | None = None) -> AsyncIterator[None]:
        """
        One turn for everything inside: a question that asks the model twice waits once.

        Without it the second time goes to the back of the queue, or is refused when the queue has filled up
        meanwhile. Hold it in a coroutine, not in a generator, which may be closed in another context.
        """
        async with self._queue.turn(moved):
            token = _HOLDS_TURN.set(True)
            try:
                yield
            finally:
                _HOLDS_TURN.reset(token)

    async def ready(self) -> bool:
        """Whether the server answers and has the configured model installed."""
        try:
            response = await self._http.get("/api/tags", timeout=3.0)
            response.raise_for_status()
            names = {model["name"].lower() for model in response.json()["models"]}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return False
        wanted = self._settings.model.lower()
        return wanted in names or f"{wanted}:latest" in names

    async def warm(self, *, again_after: float = 15.0) -> None:
        """Have the model loaded, trying until the server is up: otherwise the first person waits about 20 s for it."""
        # The same context as a question's: the server loads the model again for another one.
        body = {
            "model": self._settings.model,
            "messages": [],
            "options": {"num_ctx": self._settings.context_tokens},
        }
        while True:
            try:
                response = await self._http.post("/api/chat", json=body, timeout=self._settings.total_timeout)
                if response.status_code == httpx.codes.OK:
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(again_after)

    async def ask(self, messages: list[dict[str, Any]], **options: Any) -> Reply:
        """The whole answer at once (see ``stream`` for the options)."""
        reply = Reply()
        async for _ in self.stream(messages, reply=reply, **options):
            pass
        return reply

    async def stream(
        self,
        messages: list[dict[str, Any]],
        *,
        reply: Reply | None = None,
        schema: dict[str, Any] | None = None,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int | None = None,
        extra_options: dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        """
        The answer's text as it is written; ``reply`` collects it with its figures.

        ``schema`` limits what the model can write to that JSON schema. Leaving the loop early (the person
        pressed Stop or closed the page) closes the connection, which stops the model.
        """
        reply = reply if reply is not None else Reply()
        if time.monotonic() < self._paused_until:
            raise ModelUnavailable("the model server failed repeatedly; waiting before the next try")
        body: dict[str, Any] = {
            "model": self._settings.model,
            "messages": messages,
            "stream": True,
            "think": False,
            "options": {
                "temperature": 0,
                "seed": 1,
                "num_ctx": self._settings.context_tokens,
                "num_predict": max_tokens or self._settings.max_answer_tokens,
                **(extra_options or {}),
            },
        }
        if schema is not None:
            body["format"] = schema
        if tools is not None:
            body["tools"] = tools

        async with nullcontext() if _HOLDS_TURN.get() else self._queue.turn():
            started = time.monotonic()
            deadline = asyncio.get_running_loop().time() + self._settings.total_timeout
            finished = False
            try:
                async with self._http.stream("POST", "/api/chat", json=body) as response:
                    if response.status_code == httpx.codes.SERVICE_UNAVAILABLE:
                        raise ModelBusy("the model server's queue is full")
                    if response.status_code != httpx.codes.OK:
                        # The body can repeat the question: keep it out of the message, and so out of the logs.
                        raise ModelUnavailable(f"the model server answered {response.status_code}")
                    lines = response.aiter_lines()
                    while True:
                        # The limit covers waiting for the model only, never the caller's own work between two words.
                        async with asyncio.timeout_at(deadline):
                            line = await anext(lines, None)
                        if line is None:
                            break
                        if not line.strip():
                            continue
                        part = json.loads(line)
                        if part.get("error"):
                            raise ModelUnavailable("the model server reported an error while answering")
                        message = part.get("message") or {}
                        calls, text = message.get("tool_calls") or [], message.get("content") or ""
                        if (calls or text) and reply.first_word_seconds is None:
                            reply.first_word_seconds = time.monotonic() - started
                        reply.tool_calls += calls
                        if text:
                            reply.text += text
                            yield text
                        if part.get("done"):
                            finished = True
                            reply.prompt_tokens = part.get("prompt_eval_count") or 0
                            reply.answer_tokens = part.get("eval_count") or 0
                            if part.get("done_reason") == "length":
                                raise AnswerCutOff("the answer reached its length limit")
            except ModelUnavailable:
                self._failed()
                raise
            except (TimeoutError, httpx.TimeoutException) as error:
                self._failed()
                raise ModelTimeout("the model took too long") from error
            except (httpx.HTTPError, ValueError) as error:
                self._failed()
                raise ModelUnavailable("the model server could not be reached or understood") from error
            finally:
                reply.seconds = time.monotonic() - started
            if not finished:
                self._failed()
                raise ModelUnavailable("the model server stopped in the middle of an answer")
            self._failures = 0

    def _failed(self) -> None:
        self._failures += 1
        if self._failures >= self._settings.failures_before_pause:
            self._failures = 0
            self._paused_until = time.monotonic() + self._settings.pause_seconds
