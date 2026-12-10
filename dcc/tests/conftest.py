"""Shared pieces: the package on sys.path, the captured answers, and a real HTTP server serving them on 127.0.0.1."""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

DCC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DCC))
SAMPLES = DCC.parent / "docs" / "sync" / "samples"


def captured() -> dict:
    """``docs/sync/samples/identity/_dcc_token_flow.json`` (``docs/sync/tools/test_capture_dcc_token.py``)."""
    return json.loads((SAMPLES / "identity" / "_dcc_token_flow.json").read_text())


class Server:
    """Answers ``(method, path)`` from ``routes`` (path with its query string, or without); 404 otherwise."""

    def __init__(self):
        self.routes: dict = {}
        self.requests: list = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                server.requests.append({"method": self.command, "path": self.path, "headers": dict(self.headers), "body": json.loads(raw) if raw else None})
                found = server.routes.get((self.command, self.path)) or server.routes.get((self.command, self.path.split("?")[0]))
                status, body = found if found else (404, {"detail": "Not found.", "error": {"code": "not_found"}})
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PATCH = _answer

            def log_message(self, *args):
                pass

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def answer(self, method: str, path: str, flow_key: str):
        """Serve a captured answer: its status and body."""
        row = captured()[flow_key]
        self.routes[(method, path)] = (row["status"], row["body"])


@pytest.fixture
def server():
    srv = Server()
    yield srv
    srv.http.shutdown()
    srv.http.server_close()


@pytest.fixture
def flow():
    return captured()
