"""`Cache-Control: no-store` on every response but the health probes (phase 5 design §8,
§15.18; ASVS 14.3.2). The one exception is a successful asset of the web build: its file
names carry a content hash, so it is cached for good (phase 6 design §4). Pure ASGI
middleware, so streaming responses pass through untouched."""

from typing import Final

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_UNMARKED_PATHS: Final = frozenset({"/healthz", "/readyz"})
ASSETS_PREFIX: Final = "/assets/"
_IMMUTABLE: Final = "public, max-age=31536000, immutable"


class NoStoreMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in _UNMARKED_PATHS:
            await self.app(scope, receive, send)
            return

        async def send_no_store(message: Message) -> None:
            if message["type"] == "http.response.start":
                is_asset = scope["path"].startswith(ASSETS_PREFIX) and message["status"] == 200
                MutableHeaders(scope=message)["Cache-Control"] = (
                    _IMMUTABLE if is_asset else "no-store"
                )
            await send(message)

        await self.app(scope, receive, send_no_store)
