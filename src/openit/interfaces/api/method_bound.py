"""Bound the HTTP method that the metrics label by (phase 7a design, item 7).

A client may send any method token. The instrumentator labels each request with it, so
every made-up method would add a series to every metric. Any method outside the standard
ones becomes `OTHER` before the metrics see it; it is answered 405 either way, and the
standard methods route as they did. Pure ASGI middleware."""

from typing import Final

from starlette.types import ASGIApp, Receive, Scope, Send

STANDARD_METHODS: Final = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
OTHER: Final = "OTHER"


class BoundMethodMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in STANDARD_METHODS:
            scope = {**scope, "method": OTHER}
        await self.app(scope, receive, send)
