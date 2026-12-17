"""No test may reach the network: any attempt fails the test, loopback included (the model server is faked)."""

from __future__ import annotations

import socket
from typing import Any

import pytest


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    attempts: list[Any] = []

    def refuse(_: socket.socket, address: Any) -> None:
        attempts.append(address)
        raise OSError(f"a test tried to reach {address}")

    def no_lookup(host: Any, *_: Any, **__: Any) -> None:
        attempts.append(host)
        raise OSError(f"a test tried to look up {host}")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", no_lookup)
    yield attempts
    assert attempts == [], "this test tried to use the network"
