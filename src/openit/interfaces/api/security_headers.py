"""Security headers on every response (phase 6 design §5.4; ASVS 3.4.3, 3.4.4, 3.4.5).

Pure ASGI middleware like `NoStoreMiddleware`, outside Starlette's ServerErrorMiddleware,
so the 500 it builds carries them too. The API docs load their page from a CDN, so while
they are served their paths get no CSP."""

from typing import Final

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

CONTENT_SECURITY_POLICY: Final = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
    "form-action 'self'"
)
# Data answers are never documents: `sandbox` keeps one that a browser is made to render
# from running anything (ASVS 3.2.1). HTML and static assets keep the policy above as is.
_SANDBOXED_TYPES: Final = frozenset(
    {"application/json", "application/problem+json", "text/event-stream"}
)


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp, *, without_policy: frozenset[str] = frozenset()) -> None:
        self.app = app
        # The paths of the API docs, when the app serves them.
        self.without_policy = without_policy

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        with_policy = scope["path"] not in self.without_policy

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if with_policy:
                    media_type = headers.get("content-type", "").split(";")[0].strip().lower()
                    headers["Content-Security-Policy"] = (
                        f"{CONTENT_SECURITY_POLICY}; sandbox"
                        if media_type in _SANDBOXED_TYPES
                        else CONTENT_SECURITY_POLICY
                    )
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
            await send(message)

        await self.app(scope, receive, send_with_headers)
