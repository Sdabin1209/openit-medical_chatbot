import asyncio
import json
import socket

import httpx
import pytest
import uvicorn

from openit.interfaces.api.app import create_api
from openit.interfaces.logging import ALLOWED_FIELDS, configure_logging


@pytest.mark.asyncio
async def test_real_uvicorn_logs_are_json_without_tracebacks(
    capfd: pytest.CaptureFixture[str],
) -> None:
    app = create_api()

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("PATIENT SECRET WORDS")

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    # Default log_config: uvicorn installs its own handlers when the Config is built.
    configure_logging()  # the state before the server starts
    server = uvicorn.Server(uvicorn.Config(app))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not server.started:
            await asyncio.sleep(0.01)
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            assert (await client.get("/boom")).status_code == 500
            assert (await client.get("/healthz")).status_code == 200
    finally:
        server.should_exit = True
        await task
        sock.close()
    out = capfd.readouterr()
    text = out.out + out.err
    assert "PATIENT SECRET WORDS" not in text
    assert "Traceback" not in text
    assert "GET /healthz" not in text
    lines = [line for line in text.splitlines() if line.strip()]
    assert lines, text
    # uvicorn prints two startup lines before the app's lifespan can take over its loggers;
    # they carry only a process id. Everything after that must be JSON with allowed keys.
    first_json = next(i for i, line in enumerate(lines) if line.startswith("{"))
    assert first_json <= 2
    for line in lines[first_json:]:
        assert set(json.loads(line)) <= ALLOWED_FIELDS
