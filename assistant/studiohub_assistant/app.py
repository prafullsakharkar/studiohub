"""
The web service, under ``/assistant/v1``.

    GET    health/live, health/ready
    GET    me                     204 when the assistant is offered to the caller
    POST   chat                   {"message", "conversation_id"?, "project_id"?, "file"?} -> one JSON object a line:
                                  {"step": ...} while it works, then {"answer": ..., "conversation_id": ...}
                                  or {"error": ...}. While it waits for its turn, the step comes again with
                                  "ahead", how many questions have to end first, each time that changes.
                                  "looking" with "what" is a further look-up, when one action was not enough
                                  "file" is {"name", "rows": [{"row", "cells"}]}, a spreadsheet's lines (sheet.py)
                                  An answer with a card to confirm comes with "proposal_id", once.
    POST   changes/{proposal_id}/confirm, changes/{proposal_id}/cancel
                                  -> {"answer": ...} with the card where it ended, and with a new card and
                                  "proposal_id" when the record changed first; pressed again, where it ended.
                                  404 gone, 409 still being carried out, 410 expired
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
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from contextlib import aclosing, asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from studiohub_assistant.bulk import Proposer
from studiohub_assistant.changes import carry_out
from studiohub_assistant.choose import REMEMBERED, choose
from studiohub_assistant.config import Settings
from studiohub_assistant.follow import follow
from studiohub_assistant.further import answer_from, first_stands, follows_on, goes_further, goes_on, unsettled
from studiohub_assistant.guide import Topic, look_up
from studiohub_assistant.loop import Outcome, work_out
from studiohub_assistant.model import ModelClient, ModelError, Moved
from studiohub_assistant.plans import Planner, asks_change
from studiohub_assistant.reads import Answer, Plan
from studiohub_assistant.sheet import File, FromFile
from studiohub_assistant.store import Claimed, Store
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
from studiohub_assistant.tools import Action, AddNote, FindRecord, LogTime, is_write, parse

BASE = "/assistant/v1"
MOST_BYTES = 16_384
# With a file: what the web server lets through under this address (infrastructure/docker/nginx).
MOST_BYTES_OF_FILE = 2 * 1024 * 1024
log = logging.getLogger("assistant")

# A code and nothing else, such as SH010 or SH010_COMP_v003, is opened without asking the model.
_CODE = re.compile(r"(?=[^\s]*\d)[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)*")


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None
    # The project in the toolbar: its id, or its code when the page's address has the code.
    project_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    file: File | None = None


_STATUS = {SignInNeeded.code: 401, NotOffered.code: 403, Unsettled.code: 403, Hidden.code: 404}
_PROPOSAL = re.compile(r"[A-Za-z0-9_-]{32}")
_UNCLAIMED = {"gone": 404, "used": 409, "expired": 410}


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
        if len(body) > MOST_BYTES_OF_FILE:
            return _error("too_long", 413)
    try:
        question = Question.model_validate_json(body)
    except ValidationError:
        question = None
    if len(body) > MOST_BYTES and (question is None or question.file is None):
        return _error("too_long", 413)
    if question is None:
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
    looked: dict[str, Any] = {}
    thought = 0.0
    try:
        yield _line(step="choosing" if question.file is None else "reading")
        action: Action | None = None
        page = None
        made: list[tuple[Action, Topic | None, bool]] = []
        plans = app.state.settings.look_further and app.state.settings.plan_changes
        store: Store = app.state.store
        before = store.messages(person.id, str(question.conversation_id)) if question.conversation_id else None
        given = [message["answer"] for message in (before or [])[-REMEMBERED:]]
        short = None if question.file else follow(question.message, earlier, given)
        if question.file:
            # A file needs no choice: code reads it, and the model never hears of it.
            chosen = "file"
        elif isinstance(short, Answer):
            chosen = "follow"
        elif short:
            action = short
        elif _CODE.fullmatch(question.message):
            action = FindRecord(action="find_record", kind="shot", name=question.message[:80])
        else:
            async with aclosing(
                _meanwhile(lambda tell: _choose(app.state.model, question.message, earlier, tell), made)
            ) as moves:
                async for ahead in moves:
                    yield _line(step="choosing", ahead=ahead)
            action, page, _ = made[0]
        if action:
            chosen, thought = action.action, time.monotonic() - started  # type: ignore[attr-defined]
            yield _line(step="reading")
        project = None
        if question.project_id:
            try:
                project = await api.get(f"projects/{question.project_id}/")
            except Hidden:
                project = None
        words = [*(said for said, _ in earlier), question.message]
        reader: FromFile | Planner = FromFile(api, person, project, words, app.state.settings.time_zone, page, given)
        if question.file:
            answer = await reader.file(question.file)
            asked = reader.action
        elif isinstance(short, Answer):
            answer, asked = short, earlier[-1][1]
        else:
            answer = await reader.answer(action)
            asked = action.model_dump()
            # ``made``: the model chose it, and not code that knew a lone code or a short reply.
            wants = changes = plans and bool(made) and (made[0][2] or asks_change(question.message))
            beyond = plans and await reader.worth_more()
            answers = plans and not question.file and goes_on(words, given)
            further = made and goes_further(action, page, answer, words, given, beyond=beyond, wants=wants)
            if app.state.settings.look_further and (further or answers):
                planner = None
                if plans:
                    planner = Planner(api, person, project, words, app.state.settings.time_zone, None, given)
                    planner.asked = [*unsettled(words, given), question.message]
                changes = changes or answers
                ended: list[Outcome | str] = []
                async with aclosing(
                    _meanwhile(lambda tell: _further(app, api, person, project, words, tell, planner, changes), ended)
                ) as steps:
                    async for step in steps:
                        yield _line(**step)
                if isinstance(done := ended[0], Outcome):
                    looked = {"further": done.end, "steps": len(done.steps)}
                    thought += done.model_seconds
                    taken = answer_from(done, person.sees_part)
                    if taken and not (reader.plan and done.end != "proposed"):
                        answer, reader = taken, planner or reader
                    elif not reader.plan:
                        answer = first_stands(answer, done.end)
                else:
                    looked = {"further": done}
                    answer = answer if reader.plan else first_stands(answer)
        outcome = "proposed" if reader.plan else "answered" if answer.answered else "not answered"
        kept, message = store.add(
            person.id,
            str(question.conversation_id) if question.conversation_id else None,
            question.message,
            asked,
            answer.as_dict(),
        )
        more = {}
        if reader.plan:
            # The id goes to this browser once: it is not in the conversation, so a reloaded card can't be confirmed.
            proposal = store.propose(person.id, message, asdict(reader.plan), asked, _id_of(project))
            more["proposal_id"] = proposal
        yield _line(answer=answer.as_dict(), conversation_id=kept, **more)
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
        log.info(json.dumps({**line, **looked, **times}))


async def _meanwhile[Told, Made](
    work: Callable[[Callable[[Told], None]], Coroutine[Any, Any, Made]], made: list[Made]
) -> AsyncIterator[Told]:
    """
    Runs ``work`` as a task of its own and yields what it tells meanwhile; what it made ends up in ``made``.

    Close it (``aclosing``): leaving the page ends the generator alone, and the model's work, or the place in the
    line, has to end with it.
    """
    told: asyncio.Queue[tuple[Told] | None] = asyncio.Queue()
    task = asyncio.create_task(work(lambda one: told.put_nowait((one,))))

    def ended(task: asyncio.Task) -> None:
        # Looked at here, or asyncio logs the failure's own words when the person has left meanwhile.
        if not task.cancelled():
            task.exception()
        told.put_nowait(None)

    task.add_done_callback(ended)
    try:
        while (one := await told.get()) is not None:
            yield one[0]
        made.append(await task)
    finally:
        task.cancel()


async def _further(
    app: Starlette, api: StudioHub, person: Person, project: dict[str, Any] | None, said: list[str],
    tell: Callable[[dict[str, Any]], None], planner: Planner | None, changing: bool,
) -> Outcome | str:  # fmt: skip
    """The step-by-step answer, or what failed: whatever it is, the first answer is there already."""
    try:
        return await work_out(
            app.state.model, api, said[-1],
            me=person.name, my_id=person.id, project=project,
            seconds=app.state.settings.look_further_seconds,
            part=person.sees_part.get(str((project or {}).get("code"))),
            today=datetime.now(ZoneInfo(app.state.settings.time_zone)).date(),
            earlier=planner.asked[:-1] if planner and changing else follows_on(said),
            planner=planner, changing=changing,
            moved=lambda ahead: tell({"step": "choosing", "ahead": ahead}),
            reading=lambda what: tell({"step": "looking", "what": what}),
        )  # fmt: skip
    except (ModelError, StudioHubError) as error:
        return error.code
    except Exception as error:
        return f"failed: {type(error).__name__}"


async def _choose(
    model: ModelClient, message: str, earlier: list, moved: Moved | None = None
) -> tuple[Action, Topic | None, bool]:
    """
    What the person wants, the guide's page for it, and whether it is a change, also when code turned that into a
    question: one or two questions to the model, in one turn.
    """
    async with model.turn(moved):
        choice = await choose(model, message, earlier=earlier)
        meant = choice.replaced or choice.action
        changes = is_write(meant) and not isinstance(meant, LogTime | AddNote)  # time and notes are no part of a plan
        return *await look_up(model, choice, message, follows=bool(earlier)), changes


async def confirm(request: Request, api: StudioHub, person: Person) -> Response:
    return await _decide(request, api, person, go=True)


async def cancel(request: Request, api: StudioHub, person: Person) -> Response:
    return await _decide(request, api, person, go=False)


async def _decide(request: Request, api: StudioHub, person: Person, *, go: bool) -> Response:
    proposal = str(request.path_params["proposal"])
    if not _PROPOSAL.fullmatch(proposal):
        return _error("gone", 404)
    store: Store = request.app.state.store
    claimed = store.claim(person.id, proposal)
    if claimed == "used":
        # A second press, or a retry after a lost answer: where the first one ended, and nothing written again.
        message = store.message_of(person.id, proposal)
        ended = store.answer_of(person.id, message) if message is not None else None
        if ended and (ended.get("card") or {}).get("state") not in {None, "offered"}:
            return JSONResponse({"answer": ended})
    if isinstance(claimed, str):
        return _error(claimed, _UNCLAIMED[claimed])
    answer = store.answer_of(person.id, claimed.message)
    if answer is None or not answer.get("card"):
        return _error("gone", 404)
    plan = Plan(**claimed.plan)
    state, result = await carry_out(api, plan) if go else ("cancelled", "Cancelled: nothing was changed.")
    answer["card"] = {**answer["card"], "state": state, "result": result}
    more = {}
    if state == "changed":
        offered = await _offer_again(request, api, person, claimed)
        if offered is not None:
            again, plan_again = offered
            answer = {**again, "text": f"{result} {again['text']}"}
            more["proposal_id"] = store.propose(
                person.id, claimed.message, asdict(plan_again), claimed.action, claimed.project
            )
    store.settle(person.id, claimed.message, answer)
    # Never the values or the record: which change, by whom, and where it ended.
    line = {"event": "change", "person": person.id, "action": claimed.action.get("action"), "outcome": state}
    log.info(json.dumps(line))
    return JSONResponse({"answer": answer, **more})


async def _offer_again(
    request: Request, api: StudioHub, person: Person, claimed: Claimed
) -> tuple[dict[str, Any], Plan] | None:
    """
    A new card from the record as it is now, after it changed under the old one.

    Not for several records: which ones are meant can be different by now, so the person asks again.
    """
    if claimed.plan.get("rows") or claimed.plan.get("made") or claimed.plan.get("steps"):
        return None
    try:
        project = await api.get(f"projects/{claimed.project}/") if claimed.project else None
    except Hidden:
        project = None
    reader = Proposer(api, person, project, [], request.app.state.settings.time_zone)
    answer = await reader.answer(parse(claimed.action))
    return (answer.as_dict(), reader.plan) if reader.plan else None


def _id_of(project: dict[str, Any] | None) -> str | None:
    return str(project["id"]) if project and project.get("id") else None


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
            Route(f"{BASE}/changes/{{proposal}}/confirm", _as_person(confirm), methods=["POST"]),
            Route(f"{BASE}/changes/{{proposal}}/cancel", _as_person(cancel), methods=["POST"]),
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
