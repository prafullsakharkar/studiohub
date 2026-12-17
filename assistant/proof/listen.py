"""A stand-in: answers on the ports of StudioHub, the model server, PostgreSQL and Redis."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


class Answer(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = json.dumps({"models": [{"name": "stand-in:1b"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: object) -> None:
        pass


for port in (8000, 11434, 5432, 6379):
    Thread(target=ThreadingHTTPServer(("0.0.0.0", port), Answer).serve_forever).start()  # noqa: S104
