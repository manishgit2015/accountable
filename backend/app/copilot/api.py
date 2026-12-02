"""The copilot's only way to data: `GET` requests to the app's own API, in-process (R137, ADR-029, SEC-20).

Each request goes through httpx's ASGI transport into the same app, with the signed-in person's own token and the
app's own Host, so it passes the same sign-in check, validation and logging as a request from the screens (SEC-2,
SEC-22). Only `GET`, and only the read endpoints of sections 5.3 and 5.5: anything else is refused before it's
sent (SEC-21). A question makes at most 8 calls (R138).
"""

from __future__ import annotations

import re
from typing import Any

import httpx

MAX_CALLS = 8

# The read endpoints the copilot may call (R137): the four lists, a record, a timeline, a delete impact, the
# dashboard and the search. Never /api/copilot, /api/me or the test endpoints.
READ_PATHS = (
    re.compile(r"/api/(organizations|contacts|deals|activities)"),
    re.compile(r"/api/(organizations|contacts|deals)/[1-9][0-9]*"),
    re.compile(r"/api/(organizations|contacts|deals)/[1-9][0-9]*/(timeline|delete-impact)"),
    re.compile(r"/api/dashboard"),
    re.compile(r"/api/search"),
)


class ApiRefused(Exception):
    """A call the copilot may not make: not a `GET`, or not one of the read endpoints (R137, SEC-21)."""


class TooManyCalls(Exception):
    """The question needs more than MAX_CALLS API calls (R138)."""


class SignedOut(Exception):
    """The API refused the person's token (401): the session ended while the copilot was answering (R108)."""


def is_read_path(path: str) -> bool:
    return any(pattern.fullmatch(path) for pattern in READ_PATHS)


class ApiReader:
    """`GET`s to the app's own API as one person. `app` is the ASGI app, `host` its own Host header value."""

    def __init__(self, app: Any, token: str, host: str, max_calls: int = MAX_CALLS) -> None:
        self._transport = httpx.ASGITransport(app=app)
        self._headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        self._base = f"http://{host}"
        self._max_calls = max_calls
        self.calls = 0

    async def request(self, method: str, path: str, params: dict[str, str] | None = None) -> tuple[int, Any]:
        """The status and JSON body of one read. Refuses anything but a read before sending it."""
        if method != "GET" or not is_read_path(path):
            raise ApiRefused(f"{method} {path}")
        if self.calls >= self._max_calls:
            raise TooManyCalls
        self.calls += 1
        async with httpx.AsyncClient(transport=self._transport, base_url=self._base, headers=self._headers) as client:
            response = await client.get(path, params=params)
        if response.status_code == 401:
            raise SignedOut
        try:
            body = response.json()
        except ValueError:
            body = None
        return response.status_code, body

    async def get(self, path: str, params: dict[str, str] | None = None) -> tuple[int, Any]:
        return await self.request("GET", path, params)
