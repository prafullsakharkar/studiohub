"""
The web service. Phase 1 serves only its own health: no question can be asked through it yet.

    uvicorn studiohub_assistant.app:create_app --factory
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from studiohub_assistant.config import Settings
from studiohub_assistant.model import ModelClient


async def live(_: Request) -> JSONResponse:
    """The service itself is up (the container's health check)."""
    return JSONResponse({"status": "ok"})


async def ready(request: Request) -> JSONResponse:
    """It can answer: the model server is reachable and has the model. Says nothing about which or where."""
    model: ModelClient = request.app.state.model
    up = await model.ready()
    return JSONResponse({"status": "ok" if up else "unavailable"}, status_code=200 if up else 503)


def create_app(settings: Settings | None = None, *, model: ModelClient | None = None) -> Starlette:
    client = model or ModelClient(settings or Settings())

    @asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        yield
        await client.close()

    app = Starlette(
        routes=[Route("/assistant/v1/health/live", live), Route("/assistant/v1/health/ready", ready)],
        lifespan=lifespan,
    )
    app.state.model = client
    return app
