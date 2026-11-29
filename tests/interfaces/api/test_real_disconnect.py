"""A real uvicorn server and a patient who goes away mid-stream: the lease goes at once.

A disconnect reaches the turn in one of two ways (ruling R9):

- normal: the patient's socket closes while the turn waits for the counselor. Starlette
  cancels the response, and the cancellation runs into the turn stream.
- writes paused: the patient stops reading, the socket buffers fill and uvicorn pauses
  writing. FastAPI's SSE producer is then waiting to hand on an event, with the route
  generator parked at its `yield`, and only cancels that producer when the socket
  closes; nobody closes the route generator.

The request must close the turn stream itself in both cases (design §7.8). Until it
did, the second case released the lease only when the garbage collector finalized
the parked generators, which a traceback holding the frame can delay for as long as
it lives. So each test turns that finalization off: the lease must be released
without it.
"""

import asyncio
import socket
import sys
from collections.abc import AsyncGenerator, AsyncIterator, Mapping
from contextlib import asynccontextmanager, suppress
from typing import Final
from uuid import UUID

import httpx
import pytest
import uvicorn
from fastapi import FastAPI

from tests.interfaces.api.conftest import ApiSetup

pytestmark = pytest.mark.asyncio

# Upper bounds only; every wait ends as soon as its condition holds.
WAIT: Final = 10.0
RELEASE: Final = 5.0


class EndlessCounselor:
    """The first call streams `first` and then never finishes: in `chunks` mode it streams
    large tokens as fast as it can, otherwise it waits. Later calls answer at once."""

    def __init__(self, *, chunks: bool) -> None:
        self._chunks = chunks
        self.calls = 0

    def stream(self, b_input: Mapping[str, object]) -> AsyncIterator[str]:
        self.calls += 1
        return self._play(self.calls)

    async def _play(self, call: int) -> AsyncIterator[str]:
        if call > 1:
            yield "second"
            return
        yield "first"
        if not self._chunks:
            await asyncio.Event().wait()
        while True:
            await asyncio.sleep(0)
            yield "x" * 65536


class Keeper:
    """The asyncgen finalizer: keeps the unfinished async generators the collector finds,
    unclosed, until the end of the test. Cleanup that relies on finalization does not
    happen while it is installed."""

    def __init__(self) -> None:
        self.kept: list[AsyncGenerator[object, object]] = []

    def __call__(self, generator: AsyncGenerator[object, object]) -> None:
        self.kept.append(generator)


@asynccontextmanager
async def no_asyncgen_finalization() -> AsyncIterator[None]:
    """Install the keeper from inside the running test. A fixture would not do: pytest-asyncio
    restores the hooks of the loop it runs the test in, after the fixtures are set up."""
    keeper = Keeper()
    previous = sys.get_asyncgen_hooks()
    sys.set_asyncgen_hooks(firstiter=previous.firstiter, finalizer=keeper)
    try:
        yield
    finally:
        sys.set_asyncgen_hooks(firstiter=previous.firstiter, finalizer=previous.finalizer)
        for generator in keeper.kept:
            with suppress(BaseException):
                await generator.aclose()


@asynccontextmanager
async def serving(app: FastAPI) -> AsyncIterator[tuple[uvicorn.Server, int]]:
    async with no_asyncgen_finalization(), _serving(app) as served:
        yield served


@asynccontextmanager
async def _serving(app: FastAPI) -> AsyncIterator[tuple[uvicorn.Server, int]]:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    config = uvicorn.Config(
        app, log_config=None, access_log=False, lifespan="off", timeout_graceful_shutdown=5
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        async with asyncio.timeout(WAIT):
            while not server.started:
                await asyncio.sleep(0.01)
        yield server, port
    finally:
        server.should_exit = True
        async with asyncio.timeout(WAIT):
            await task
        sock.close()


async def first_token(
    port: int, session_id: UUID
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """Post a first turn on a raw socket and read until the first token arrives."""
    assert isinstance(sys.get_asyncgen_hooks().finalizer, Keeper)  # the guard is on
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(
        f"POST /api/v1/sessions/{session_id}/turns HTTP/1.1\r\nHost: test\r\n"
        "Content-Type: application/json\r\nContent-Length: 2\r\n\r\n{}".encode()
    )
    await writer.drain()
    received = b""
    async with asyncio.timeout(WAIT):
        while b"event: token" not in received:
            chunk = await reader.read(4096)
            assert chunk, received
            received += chunk
    assert received.startswith(b"HTTP/1.1 200")
    return reader, writer


def writes_paused(server: uvicorn.Server) -> bool:
    flows = (getattr(connection, "flow", None) for connection in server.server_state.connections)
    return any(flow is not None and flow.write_paused for flow in flows)


async def assert_released_and_next_turn_runs(api: ApiSetup, port: int, session_id: UUID) -> None:
    async with asyncio.timeout(RELEASE):
        while (await api.setup.stored(session_id)).processing_token is not None:
            await asyncio.sleep(0.02)
    stored = await api.setup.stored(session_id)
    assert stored.turn_count == 0  # the interrupted turn was discarded (Q20)
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=WAIT) as client:
        response = await client.post(f"/api/v1/sessions/{session_id}/turns", json={})
    assert response.status_code == 200
    assert "event: done" in response.text
    assert (await api.setup.stored(session_id)).turn_count == 1


async def test_disconnect_while_waiting_for_the_counselor_releases_the_lease(
    api: ApiSetup,
) -> None:
    session = await api.put()
    app = api.app(counselor=EndlessCounselor(chunks=False))
    async with serving(app) as (_server, port):
        _reader, writer = await first_token(port, session.id)
        writer.transport.abort()
        await assert_released_and_next_turn_runs(api, port, session.id)


async def test_disconnect_while_writes_are_paused_releases_the_lease(api: ApiSetup) -> None:
    session = await api.put()
    app = api.app(counselor=EndlessCounselor(chunks=True))
    async with serving(app) as (server, port):
        _reader, writer = await first_token(port, session.id)
        # Stop reading until the server can write no more.
        async with asyncio.timeout(WAIT):
            while not writes_paused(server):
                await asyncio.sleep(0.01)
        writer.transport.abort()
        await assert_released_and_next_turn_runs(api, port, session.id)
