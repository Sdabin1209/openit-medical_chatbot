from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import timedelta
from typing import Annotated
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi import Depends
from limits.storage import MemoryStorage

from openit.adapters.clock import SystemClock
from openit.application.api_keys import ApiKeyService
from openit.application.auth import AuthService
from openit.application.errors import (
    InvalidUtterance,
    NoActiveQuestionnaire,
    QuestionnaireVersionConflict,
    SessionBusy,
    SessionNotActive,
    SessionNotFound,
    TurnOutOfDate,
)
from openit.domain.revisit import ItemNotRevisitable
from openit.domain.types import PatientId
from openit.interfaces.api.app import create_api
from openit.interfaces.api.auth import api_patient
from openit.interfaces.api.rate_limit import RateLimits
from openit.interfaces.api.services import Services
from tests.support.fake_identity import FakeIdentityProvider
from tests.support.memory_uow import memory_uow_factory


def _services(readiness: Callable[[], Awaitable[dict[str, bool]]] | None = None) -> Services:
    async def ok() -> dict[str, bool]:
        return {"database": True, "vllm_a": True, "vllm_b": True}

    factory, idp, clock = memory_uow_factory(), FakeIdentityProvider(), SystemClock()
    return Services(
        sessions=MagicMock(),
        turns=MagicMock(),
        auth=AuthService(factory, idp, clock),
        api_keys=ApiKeyService(factory, idp, clock),
        readiness=readiness or ok,
        rate_limits=RateLimits(MemoryStorage()),
        api_key_issue_max_session=timedelta(minutes=10),
        suggestions=MagicMock(),
    )


async def _client(app: object) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)  # type: ignore[arg-type]
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.mark.asyncio
async def test_request_id_kept_or_replaced() -> None:
    app = create_api(_services())
    async for client in _client(app):
        kept = await client.get("/healthz", headers={"X-Request-ID": "abc.DEF_1-2"})
        assert kept.headers["X-Request-ID"] == "abc.DEF_1-2"
        for bad in ("has space", "x" * 65, "한글"):
            try:
                replaced = await client.get("/healthz", headers={"X-Request-ID": bad})
            except UnicodeEncodeError:
                continue
            new = replaced.headers["X-Request-ID"]
            assert new != bad
            assert len(new) == 32
            int(new, 16)
        missing = await client.get("/healthz")
        assert len(missing.headers["X-Request-ID"]) == 32


@pytest.mark.asyncio
async def test_default_patient_dependency_is_401_problem() -> None:
    app = create_api(_services())

    @app.get("/who")
    async def who(patient: Annotated[PatientId, Depends(api_patient)]) -> str:
        return patient

    async for client in _client(app):
        response = await client.get("/who")
    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["WWW-Authenticate"] == "Bearer"
    body = response.json()
    assert body["type"] == "/problems/not-authenticated"
    assert body["status"] == 401


@pytest.mark.asyncio
async def test_patient_dependency_can_be_replaced() -> None:
    async def fixed() -> PatientId:
        return PatientId("p1")

    app = create_api(_services(), patient_dependency=fixed)

    @app.get("/who")
    async def who(patient: Annotated[PatientId, Depends(api_patient)]) -> str:
        return patient

    async for client in _client(app):
        response = await client.get("/who")
    assert response.status_code == 200
    assert response.json() == "p1"


@pytest.mark.asyncio
async def test_healthz_ok_without_auth() -> None:
    app = create_api(_services())
    async for client in _client(app):
        response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_readyz_ok_and_503_names_failed_check() -> None:
    async def down() -> dict[str, bool]:
        return {"database": True, "vllm_a": False, "vllm_b": True}

    async for client in _client(create_api(_services())):
        ok = await client.get("/readyz")
    assert ok.status_code == 200
    assert ok.json() == {
        "status": "ok",
        "checks": {"database": True, "vllm_a": True, "vllm_b": True, "keycloak": True},
    }
    async for client in _client(create_api(_services(down))):
        bad = await client.get("/readyz")
    assert bad.status_code == 503
    assert bad.json() == {
        "status": "unavailable",
        "checks": {"database": True, "vllm_a": False, "vllm_b": True, "keycloak": True},
    }


@pytest.mark.asyncio
async def test_lifespan_sets_services_when_not_given() -> None:
    from contextlib import asynccontextmanager

    from fastapi import FastAPI

    services = _services()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.services = services
        yield

    app = create_api(lifespan=lifespan)
    async with app.router.lifespan_context(app):
        async for client in _client(app):
            response = await client.get("/readyz")
    assert response.status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "status", "type_uri"),
    [
        (SessionNotFound(), 404, "/problems/session-not-found"),
        (SessionBusy(), 409, "/problems/session-busy"),
        (SessionNotActive(), 409, "/problems/session-not-active"),
        (TurnOutOfDate(), 409, "/problems/turn-out-of-date"),
        (ItemNotRevisitable("Q3"), 409, "/problems/item-not-revisitable"),
        (InvalidUtterance("empty"), 422, "/problems/invalid-utterance"),
        (NoActiveQuestionnaire(), 503, "/problems/no-questionnaire"),
        (QuestionnaireVersionConflict("u", "1"), 500, "about:blank"),
        (RuntimeError("internal secret"), 500, "about:blank"),
    ],
)
async def test_application_errors_map_to_problems(
    error: Exception, status: int, type_uri: str
) -> None:
    app = create_api(_services())

    @app.get("/boom")
    async def boom() -> None:
        raise error

    async for client in _client(app):
        response = await client.get("/boom")
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["type"] == type_uri
    assert body["status"] == status
    assert body["title"]
    assert body["detail"]
    assert "internal secret" not in response.text


@pytest.mark.asyncio
async def test_request_validation_error_is_422_problem() -> None:
    app = create_api(_services())

    @app.get("/n")
    async def n(value: int) -> int:
        return value

    async for client in _client(app):
        response = await client.get("/n", params={"value": "x"})
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["status"] == 422


@pytest.mark.asyncio
async def test_unknown_route_is_problem_json() -> None:
    async for client in _client(create_api(_services())):
        response = await client.get("/nope")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["status"] == 404


@pytest.mark.asyncio
async def test_method_not_allowed_is_problem_json() -> None:
    async for client in _client(create_api(_services())):
        response = await client.post("/healthz")
    assert response.status_code == 405
    assert response.headers["content-type"] == "application/problem+json"
    assert "GET" in response.headers["Allow"]


CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
    "form-action 'self'"
)


@pytest.mark.asyncio
async def test_security_headers_on_success_and_500() -> None:
    app = create_api(_services(), expose_api_docs=True)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("x")

    async for client in _client(app):
        ok = await client.get("/healthz")
        missing = await client.get("/nowhere")
        failed = await client.get("/boom")
        docs = await client.get("/docs")

    for response in (ok, missing, failed):
        # JSON and problem+json answers are never documents, so they are sandboxed too.
        assert response.headers["Content-Security-Policy"] == CSP + "; sandbox"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Referrer-Policy"] == "no-referrer"
    assert failed.status_code == 500
    # The docs page loads its script from a CDN, so no policy; the other two stay.
    assert docs.status_code == 200
    assert "Content-Security-Policy" not in docs.headers
    assert docs.headers["X-Content-Type-Options"] == "nosniff"
    assert docs.headers["Referrer-Policy"] == "no-referrer"


@pytest.mark.asyncio
async def test_docs_paths_keep_the_policy_while_the_docs_are_off() -> None:
    async for client in _client(create_api(_services())):
        docs = await client.get("/docs")
        redoc = await client.get("/redoc")

    for response in (docs, redoc):
        assert response.status_code == 404
        assert response.headers["Content-Security-Policy"] == CSP + "; sandbox"


@pytest.mark.asyncio
async def test_problem_types() -> None:
    from fastapi import Request
    from pydantic import BaseModel

    from openit.application.errors import (
        ApiKeyLimitReached,
        ApiKeyNotFound,
        CsrfMismatch,
        IdentityUnavailable,
        NotApproved,
        NotAuthenticated,
        RateLimited,
        ReauthenticationRequired,
    )

    class Body(BaseModel):
        n: int

    raised: dict[str, Exception] = {
        "not-authenticated": NotAuthenticated("inactive"),
        "not-approved": NotApproved(),
        "csrf": CsrfMismatch(),
        "reauthentication-required": ReauthenticationRequired(),
        "session-not-found": SessionNotFound(),
        "session-busy": SessionBusy(),
        "session-not-active": SessionNotActive(),
        "turn-out-of-date": TurnOutOfDate(),
        "item-not-revisitable": ItemNotRevisitable("Q3"),
        "invalid-utterance": InvalidUtterance("x"),
        "api-key-limit": ApiKeyLimitReached(),
        "api-key-not-found": ApiKeyNotFound(),
        "rate-limited": RateLimited(3),
        "identity-unavailable": IdentityUnavailable(),
        "no-questionnaire": NoActiveQuestionnaire(),
    }
    app = create_api(_services())

    @app.get("/raise/{kind}")
    async def raise_it(kind: str, request: Request) -> None:
        raise raised[kind]

    @app.post("/invalid")
    async def invalid(body: Body) -> None:
        return None

    async for client in _client(app):
        for kind in raised:
            response = await client.get(f"/raise/{kind}")
            assert response.json()["type"] == f"/problems/{kind}", kind
        validation = await client.post("/invalid", json={})
        assert validation.json()["type"] == "/problems/invalid-request"
        other = await client.get("/nowhere")
        assert other.json()["type"] == "about:blank"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("media_type", "sandboxed"),
    [
        ("application/json", True),
        ("application/problem+json", True),
        ("text/event-stream", True),
        ("text/html", False),
        ("text/javascript", False),
    ],
)
async def test_sandbox_only_on_data_responses(media_type: str, sandboxed: bool) -> None:
    from starlette.responses import Response

    app = create_api(_services())

    @app.get("/typed")
    async def typed() -> Response:
        return Response("x", media_type=media_type)

    async for client in _client(app):
        response = await client.get("/typed")

    expected = CSP + "; sandbox" if sandboxed else CSP
    assert response.headers["Content-Security-Policy"] == expected
