"""
The web service, under ``/assistant/v1``.

    GET    health/live, health/ready
    GET    me                     204 when the assistant is offered to the caller
    POST   chat                   {"message", "conversation_id"?, "project_id"?} -> one JSON object a line:
                                  {"step": ...} while it works, then {"answer": ..., "conversation_id": ...}
                                  or {"error": ...}
    GET    conversations, conversations/{id}
    DELETE conversations/{id}

    uvicorn studiohub_assistant.app:create_app --factory
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from studiohub_assistant.choose import choose
from studiohub_assistant.config import Settings
from studiohub_assistant.model import ModelClient, ModelError
from studiohub_assistant.reads import Reader
from studiohub_assistant.store import Store
from studiohub_assistant.studiohub import (
    Hidden,
    NotOffered,
    Person,
    SignInNeeded,
    StudioHub,
    StudioHubError,
    Unsettled,
    connect,
)
from studiohub_assistant.tools import Action, FindRecord

BASE = "/assistant/v1"
MOST_BYTES = 16_384
log = logging.getLogger("assistant")

# A code and nothing else, such as SH010 or SH010_COMP_v003, is opened without asking the model.
_CODE = re.compile(r"(?=[^\s]*\d)[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)*")


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None
    # The project in the toolbar: its id, or its code when the page's address has the code.
    project_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")


_STATUS = {SignInNeeded.code: 401, NotOffered.code: 403, Unsettled.code: 403, Hidden.code: 404}


def _error(code: str, status: int) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status)


def _api(request: Request) -> StudioHub:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    # One header value made of visible characters: nothing else may travel on to StudioHub.
    if scheme.lower() != "bearer" or not re.fullmatch(r"[\x21-\x7e]{1,8192}", token):
        raise SignInNeeded("no token")
    address = request.headers.get("x-real-ip")
    return StudioHub(request.app.state.http, token, client_address=address)


def _as_person(view: Callable[[Request, StudioHub, Person], Awaitable[Response]]) -> Callable[[Request], Any]:
    """Every route but health: the token is checked with StudioHub on each request, never remembered."""

    async def checked(request: Request) -> Response:
        try:
            api = _api(request)
            person = await api.person()
            if not request.app.state.settings.is_for(person.email):
                raise NotOffered("not one of the people it is open to yet")
        except StudioHubError as error:
            return _error(error.code, _STATUS.get(error.code, 503))
        response = await view(request, api, person)
        response.headers["Cache-Control"] = "no-store"
        return response

    return checked


async def live(_: Request) -> JSONResponse:
    """The service itself is up (the container's health check)."""
    return JSONResponse({"status": "ok"})


async def ready(request: Request) -> JSONResponse:
    """It can answer: the model server is reachable and has the model. Says nothing about which or where."""
    up = await request.app.state.model.ready()
    return JSONResponse({"status": "ok" if up else "unavailable"}, status_code=200 if up else 503)


async def me(request: Request, api: StudioHub, person: Person) -> Response:
    return Response(status_code=204)


async def conversations(request: Request, api: StudioHub, person: Person) -> Response:
    return JSONResponse({"results": request.app.state.store.mine(person.id)})


async def conversation(request: Request, api: StudioHub, person: Person) -> Response:
    store: Store = request.app.state.store
    asked = str(request.path_params["id"])
    if request.method == "DELETE":
        return Response(status_code=204) if store.delete(person.id, asked) else _error(Hidden.code, 404)
    found = store.messages(person.id, asked)
    return _error(Hidden.code, 404) if found is None else JSONResponse({"id": asked, "messages": found})


async def chat(request: Request, api: StudioHub, person: Person) -> Response:
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > MOST_BYTES:
            return _error("too_long", 413)
    try:
        question = Question.model_validate_json(body)
    except ValidationError:
        return _error("invalid", 400)
    earlier = []
    if question.conversation_id:
        earlier = request.app.state.store.turns(person.id, str(question.conversation_id))
        if earlier is None:
            return _error(Hidden.code, 404)
    lines = _answer(request.app, api, person, question, earlier)
    # X-Accel-Buffering: nginx passes each line on at once. Leaving the page ends the stream, and so the model's work.
    return StreamingResponse(lines, media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"})


async def _answer(
    app: Starlette, api: StudioHub, person: Person, question: Question, earlier: list
) -> AsyncIterator[str]:
    started = time.monotonic()
    chosen = outcome = "stopped"
    thought = 0.0
    try:
        yield _line(step="choosing")
        action: Action
        if _CODE.fullmatch(question.message):
            action = FindRecord(action="find_record", kind="shot", name=question.message[:80])
        else:
            action = (await choose(app.state.model, question.message, earlier=earlier)).action
        chosen, thought = action.action, time.monotonic() - started  # type: ignore[attr-defined]
        yield _line(step="reading")
        project = None
        if question.project_id:
            try:
                project = await api.get(f"projects/{question.project_id}/")
            except Hidden:
                project = None
        words = "\n".join([*(said for said, _ in earlier), question.message])
        answer = await Reader(api, person, project, words, app.state.settings.time_zone).answer(action)
        outcome = "answered" if answer.answered else "not answered"
        kept = app.state.store.add(
            person.id,
            str(question.conversation_id) if question.conversation_id else None,
            question.message,
            action.model_dump(),
            answer.as_dict(),
        )
        yield _line(answer=answer.as_dict(), conversation_id=kept)
    except (ModelError, StudioHubError) as error:
        outcome = error.code
        yield _line(error=error.code)
    except Exception as error:
        # The type alone: a message could repeat the question or a record.
        outcome = f"failed: {type(error).__name__}"
        yield _line(error="failed")
    finally:
        # Never the question, the answer or a name.
        line = {"event": "question", "person": person.id, "action": chosen, "outcome": outcome}
        times = {"model_seconds": round(thought, 2), "seconds": round(time.monotonic() - started, 2)}
        log.info(json.dumps({**line, **times}))


def _line(**what: Any) -> str:
    return json.dumps(what, ensure_ascii=False) + "\n"


def create_app(
    settings: Settings | None = None, *, model: ModelClient | None = None, http: httpx.AsyncClient | None = None
) -> Starlette:
    settings = settings or Settings()
    if not log.handlers:
        log.addHandler(logging.StreamHandler())
        log.setLevel(logging.INFO)
        log.propagate = False

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        app.state.store.forget_old()
        warming = asyncio.create_task(app.state.model.warm()) if settings.warm_up else None
        yield
        if warming:
            warming.cancel()
        await app.state.model.close()
        await app.state.http.aclose()
        app.state.store.close()

    app = Starlette(
        routes=[
            Route(f"{BASE}/health/live", live),
            Route(f"{BASE}/health/ready", ready),
            Route(f"{BASE}/me", _as_person(me)),
            Route(f"{BASE}/chat", _as_person(chat), methods=["POST"]),
            Route(f"{BASE}/conversations", _as_person(conversations)),
            Route(f"{BASE}/conversations/{{id:uuid}}", _as_person(conversation), methods=["GET", "DELETE"]),
        ],
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.model = model or ModelClient(settings)
    app.state.http = http or connect(settings)
    app.state.store = Store(settings.data_file, settings.keep_days)
    return app
