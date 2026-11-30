"""Shared test fixtures: a tiny configurable HTTP server."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

Body = bytes | str | dict[str, Any] | list[Any] | Callable[[bytes], bytes]


@dataclass
class Route:
    status: int
    body: Body
    content_type: str


class MockServer:
    def __init__(self) -> None:
        self.routes: dict[tuple[str, str], Route] = {}
        self.request_log: list[tuple[str, str, bytes]] = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                payload = self.rfile.read(length) if length else b""
                path = self.path.split("?")[0]
                server.request_log.append((method, path, payload))
                route = server.routes.get((method, path))
                if route is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                body = route.body(payload) if callable(route.body) else route.body
                if isinstance(body, (dict, list)):
                    body = json.dumps(body).encode()
                elif isinstance(body, str):
                    body = body.encode()
                self.send_response(route.status)
                self.send_header("Content-Type", route.content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                self._serve("GET")

            def do_POST(self) -> None:
                self._serve("POST")

            def log_message(self, *_: Any) -> None:
                return

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._httpd.server_port}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def set(self, method: str, path: str, status: int, body: Body, content_type: str = "application/json") -> None:
        self.routes[(method, path)] = Route(status=status, body=body, content_type=content_type)

    def close(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()


@pytest.fixture
def mock_server() -> Iterator[MockServer]:
    server = MockServer()
    try:
        yield server
    finally:
        server.close()
