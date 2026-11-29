"""A scriptable fake OpenAI-compatible server for tests.

A real uvicorn server on a free local port, so the real ``AsyncOpenAI`` client talks to it
over HTTP. Tests queue replies; each request to /v1/chat/completions consumes one, in order.
"""

import asyncio
import json
import socket
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any, Self

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

MODEL_NAME = "fake-model"


class MidStreamDisconnectError(Exception):
    """Raised inside the streaming body so uvicorn drops the connection."""


@dataclass
class FakeReply:
    chunks: list[str]
    finish_reason: str = "stop"
    status: int = 200
    fail_after_chunks: int | None = None
    error_after_chunks: int | None = None
    first_delay: float = 0.0
    chunk_delay: float = 0.0
    prompt_tokens: int = 10
    # A non-stream reply's whole JSON body, sent as is instead of one built from the fields.
    body: dict[str, Any] | None = None
    # With a 3xx `status`, the Location of a redirect.
    location: str | None = None


@dataclass
class FakeOpenAIServer:
    requests: list[dict[str, Any]] = field(default_factory=list)
    # The methods of the requests that reached `redirect_url`.
    redirected: list[str] = field(default_factory=list)
    # When set, /v1/models answers 401 unless the request carries `Bearer <api_key>`,
    # like vLLM started with --api-key.
    api_key: str | None = None
    _replies: list[FakeReply] = field(default_factory=list)
    _server: uvicorn.Server | None = None
    _task: asyncio.Task[None] | None = None
    _port: int = 0

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._port}/v1"

    @property
    def redirect_url(self) -> str:
        """Where a scripted redirect can send a client, to see whether it follows."""
        return f"http://127.0.0.1:{self._port}/redirected"

    def queue(self, *replies: FakeReply) -> None:
        self._replies.extend(replies)

    async def __aenter__(self) -> Self:
        app = Starlette(
            routes=[
                Route("/health", self._health),
                Route("/v1/models", self._models),
                Route("/v1/chat/completions", self._completions, methods=["POST"]),
                Route("/redirected", self._redirected, methods=["GET", "POST"]),
            ]
        )
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self._port = sock.getsockname()[1]
        config = uvicorn.Config(app, log_level="critical", lifespan="off")
        self._server = uvicorn.Server(config)
        self._task = asyncio.create_task(self._server.serve(sockets=[sock]))
        while not self._server.started:
            if self._task.done():
                self._task.result()
                raise RuntimeError("fake OpenAI server stopped before it started")
            await asyncio.sleep(0.005)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        assert self._server is not None
        assert self._task is not None
        self._server.should_exit = True
        await self._task

    async def _health(self, request: Request) -> Response:
        return Response("ok")

    async def _models(self, request: Request) -> Response:
        if (
            self.api_key is not None
            and request.headers.get("Authorization") != f"Bearer {self.api_key}"
        ):
            return _error(401, "invalid api key")
        return Response("ok")

    async def _redirected(self, request: Request) -> Response:
        self.redirected.append(request.method)
        return Response("followed")

    async def _completions(self, request: Request) -> Response:
        body = await request.json()
        self.requests.append(body)
        if not self._replies:
            return _error(500, "fake server has no queued reply for this request")
        reply = self._replies.pop(0)
        if reply.first_delay and (reply.status != 200 or not body.get("stream")):
            await asyncio.sleep(reply.first_delay)
        if reply.location is not None:
            return Response(status_code=reply.status, headers={"Location": reply.location})
        if reply.status != 200:
            return _error(reply.status, f"scripted error {reply.status}")
        if body.get("stream"):
            include_usage = bool((body.get("stream_options") or {}).get("include_usage"))
            return StreamingResponse(_sse(reply, include_usage), media_type="text/event-stream")
        return JSONResponse(reply.body if reply.body is not None else _completion(reply))


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse(
        {"error": {"message": message, "type": "fake_error", "param": None, "code": status}},
        status_code=status,
    )


def _usage(reply: FakeReply) -> dict[str, int]:
    completion = len(reply.chunks)
    return {
        "prompt_tokens": reply.prompt_tokens,
        "completion_tokens": completion,
        "total_tokens": reply.prompt_tokens + completion,
    }


def _completion(reply: FakeReply) -> dict[str, Any]:
    return {
        "id": "chatcmpl-fake",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": MODEL_NAME,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "".join(reply.chunks)},
                "finish_reason": reply.finish_reason,
            }
        ],
        "usage": _usage(reply),
    }


def _chunk(delta: dict[str, Any], finish_reason: str | None) -> bytes:
    payload = {
        "id": "chatcmpl-fake",
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": MODEL_NAME,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }
    return f"data: {json.dumps(payload)}\n\n".encode()


async def _sse(reply: FakeReply, include_usage: bool) -> AsyncIterator[bytes]:
    if reply.first_delay:
        await asyncio.sleep(reply.first_delay)
    yield _chunk({"role": "assistant", "content": ""}, None)
    last = len(reply.chunks) - 1
    for i, text in enumerate(reply.chunks):
        if reply.error_after_chunks is not None and i >= reply.error_after_chunks:
            break
        if reply.fail_after_chunks is not None and i >= reply.fail_after_chunks:
            raise MidStreamDisconnectError
        if i > 0 and reply.chunk_delay:
            await asyncio.sleep(reply.chunk_delay)
        yield _chunk({"content": text}, reply.finish_reason if i == last else None)
    if reply.error_after_chunks is not None:
        # vLLM's in-stream error: an error object in a data frame, then [DONE], inside HTTP 200.
        error = {
            "error": {
                "object": "error",
                "message": "scripted in-stream error",
                "type": "InternalServerError",
                "param": None,
                "code": 500,
            }
        }
        yield f"data: {json.dumps(error)}\n\n".encode()
        yield b"data: [DONE]\n\n"
        return
    if reply.fail_after_chunks is not None and reply.fail_after_chunks >= len(reply.chunks):
        raise MidStreamDisconnectError
    if not reply.chunks:
        yield _chunk({}, reply.finish_reason)
    if include_usage:
        usage = {
            "id": "chatcmpl-fake",
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": MODEL_NAME,
            "choices": [],
            "usage": _usage(reply),
        }
        yield f"data: {json.dumps(usage)}\n\n".encode()
    yield b"data: [DONE]\n\n"
