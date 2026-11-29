"""The 500 of an unhandled exception carries the same headers as any other response, and
its log line the request ID (phase 5 design §8; ruling R12). The middleware that adds
them sits outside Starlette's ServerErrorMiddleware, which builds that response."""

import dataclasses
import json

import pytest

from openit.interfaces.api.app import create_api
from openit.interfaces.logging import configure_logging
from tests.interfaces.api.conftest import ApiSetup, client_for

pytestmark = pytest.mark.asyncio

SECRET = "PATIENT SECRET WORDS"


def _failures(text: str) -> list[tuple[str, str | None]]:
    """The error kind and request ID of each unhandled-exception line."""
    lines = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
    return [
        (line["error_kind"], line.get("request_id"))
        for line in lines
        if line["event"] == "unhandled_exception"
    ]


async def test_unhandled_500_has_request_id(
    api: ApiSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    app = create_api(api.services())

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError(SECRET)

    capsys.readouterr()
    async with client_for(app) as client:
        given = await client.get("/boom", headers={"X-Request-ID": "abc-123"})
        generated = await client.get("/boom")

    for response in (given, generated):
        assert response.status_code == 500
        assert response.headers["content-type"] == "application/problem+json"
        assert response.headers["Cache-Control"] == "no-store"
    assert given.headers["X-Request-ID"] == "abc-123"
    new_id = generated.headers["X-Request-ID"]
    assert len(new_id) == 32
    text = capsys.readouterr().err
    assert _failures(text) == [
        ("internal:RuntimeError", "abc-123"),
        ("internal:RuntimeError", new_id),
    ]
    assert SECRET not in text


async def test_unhandled_500_on_a_health_probe_has_no_no_store(api: ApiSetup) -> None:
    async def broken() -> dict[str, bool]:
        raise RuntimeError(SECRET)

    app = create_api(dataclasses.replace(api.services(), readiness=broken))
    async with client_for(app) as client:
        response = await client.get("/readyz", headers={"X-Request-ID": "probe-1"})

    assert response.status_code == 500
    assert response.headers["X-Request-ID"] == "probe-1"
    assert "Cache-Control" not in response.headers
