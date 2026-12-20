"""A minimal ASGI client, so the app can be exercised without a new dependency.

FastAPI's ``TestClient`` needs httpx, which the project does not depend on.
These helpers drive the same ASGI callable uvicorn drives: enough for routing,
middleware and request bodies, and nothing more.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from urllib.parse import urlencode

from app.main import app


@dataclass
class Response:
    """The parts of an HTTP response the tests assert on."""

    status_code: int
    body: bytes
    headers: dict[str, str]

    def json(self) -> dict:
        """Decode a JSON body."""
        return json.loads(self.body)

    @property
    def text(self) -> str:
        """Decode a text body."""
        return self.body.decode("utf-8")


def request(
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    query: dict[str, str] | None = None,
    body: bytes = b"",
) -> Response:
    """Send one request through the ASGI app and collect the response."""
    query_string = urlencode(query or {}).encode("ascii")
    scope = {
        "type": "http",
        # ASGI 2.4 lets FileResponse stream its body directly. Below 2.4
        # Starlette streams alongside receive() and stops on the immediate
        # disconnect this one-shot harness reports, yielding an empty body.
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query_string,
        "root_path": "",
        "headers": [
            (name.lower().encode("latin-1"), value.encode("latin-1"))
            for name, value in (headers or {}).items()
        ],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }
    incoming = [{"type": "http.request", "body": body, "more_body": False}]
    sent: list[dict] = []

    async def receive() -> dict:
        if incoming:
            return incoming.pop(0)
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        sent.append(message)

    asyncio.run(app(scope, receive, send))

    start = next(m for m in sent if m["type"] == "http.response.start")
    payload = b"".join(
        m.get("body", b"") for m in sent if m["type"] == "http.response.body"
    )
    response_headers = {
        name.decode("latin-1").lower(): value.decode("latin-1")
        for name, value in start["headers"]
    }
    return Response(start["status"], payload, response_headers)
