"""Credentials per route (phase 5 design §6, §8, §9, §15.1, §15.2, §15.18; ruling R10).

`/api/v1` takes a bearer token only, the web routes take the session cookie only and
check CSRF on unsafe methods before the session is touched, and every authentication
failure is a problem detail with one log line that names its kind and nothing else.
"""

import asyncio
import dataclasses
import json
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
import pytest
from fastapi import Depends, FastAPI, Request

from openit.application.auth import NewSession, WebIdentity
from openit.application.errors import RateLimited
from openit.domain.types import PatientId, StoredWebSession
from openit.interfaces.api import health
from openit.interfaces.api.app import create_api
from openit.interfaces.api.auth import (
    SESSION_COOKIE,
    csrf_token_from,
    web_patient,
    web_session_optional,
)
from openit.interfaces.logging import configure_logging
from tests.domain.turn.fakes import FakeCounselor
from tests.interfaces.api.conftest import ROLE, ApiSetup, client_for
from tests.interfaces.api.test_turns_api import parse

pytestmark = pytest.mark.asyncio

ALICE = "alice-sub"
BOB = "bob-sub"
PENDING = "pending-sub"
REVOKED = "revoked-sub"


def _with_probes(app: FastAPI) -> FastAPI:
    """Web routes standing in for `/account/*` and `/auth/logout` (Task 10 adds them)."""

    @app.get("/account/probe")
    async def probe_get(identity: Annotated[WebIdentity, Depends(web_patient)]) -> str:
        return identity.patient

    @app.api_route("/account/probe", methods=["POST", "PUT", "PATCH", "DELETE"])
    async def probe_unsafe(identity: Annotated[WebIdentity, Depends(web_patient)]) -> str:
        return identity.patient

    @app.post("/auth/probe-logout")
    async def probe_logout(
        stored: Annotated[StoredWebSession | None, Depends(web_session_optional)],
    ) -> bool:
        return stored is not None

    @app.post("/auth/probe-csrf")
    async def probe_csrf(request: Request) -> str | None:
        return await csrf_token_from(request)

    @app.get("/api/v1/limited")
    async def limited() -> None:
        raise RateLimited(7)

    return app


def _app(api: ApiSetup) -> FastAPI:
    return _with_probes(api.authenticating_app())


async def _login(api: ApiSetup, sub: str, roles: tuple[str, ...] = (ROLE,)) -> NewSession:
    api.idp.add_user(sub, roles=roles)
    return await api.auth.start_session(api.idp.login(sub), sub, None)


def _cookie(session: NewSession) -> dict[str, str]:
    return {"Cookie": f"{SESSION_COOKIE}={session.session_id}"}


async def _bearer(api: ApiSetup, sub: str) -> dict[str, str]:
    """An API key of `sub`'s, issued through the service, as an Authorization header."""
    issued = await api.api_keys.issue(PatientId(sub), "laptop")
    return {"Authorization": f"Bearer {api.idp.key_token(issued.client_id)}"}


def _deletes_session_cookie(response: httpx.Response) -> bool:
    for header in response.headers.get_list("set-cookie"):
        name, _, rest = header.partition("=")
        if name != SESSION_COOKIE:
            continue
        attributes = {part.strip().lower() for part in rest.split(";")[1:]}
        return {"max-age=0", "path=/", "secure", "httponly", "samesite=lax"} <= attributes
    return False


def _is_problem(response: httpx.Response, status: int, title: str) -> bool:
    return (
        response.status_code == status
        and response.headers["content-type"] == "application/problem+json"
        and response.json()["title"] == title
        and response.json()["status"] == status
    )


async def test_api_routes_take_bearer_only(api: ApiSetup) -> None:
    session = await _login(api, ALICE)
    bearer = await _bearer(api, ALICE)
    async with client_for(_app(api)) as client:
        with_key = await client.get("/api/v1/sessions", headers=bearer)
        cookie_only = await client.get("/api/v1/sessions", headers=_cookie(session))
        bad_bearer_with_cookie = await client.get(
            "/api/v1/sessions", headers={"Authorization": "Bearer nope", **_cookie(session)}
        )
        not_bearer = [
            await client.get("/api/v1/sessions", headers={"Authorization": value})
            for value in ("Basic YTpi", "Bearer", "Bearer ", bearer["Authorization"][7:])
        ]

    assert with_key.status_code == 200
    assert with_key.json() == []
    assert cookie_only.status_code == 401
    assert bad_bearer_with_cookie.status_code == 401
    assert [response.status_code for response in not_bearer] == [401] * 4


async def test_account_routes_take_cookie_only(api: ApiSetup) -> None:
    session = await _login(api, ALICE)
    api.idp.add_user(BOB, roles=(ROLE,))
    bob_bearer = await _bearer(api, BOB)
    async with client_for(_app(api)) as client:
        bearer_only = await client.get("/account/probe", headers=bob_bearer)
        cookie = await client.get("/account/probe", headers=_cookie(session))
        both = await client.get("/account/probe", headers={**bob_bearer, **_cookie(session)})

    assert bearer_only.status_code == 401
    assert cookie.status_code == 200
    assert cookie.json() == ALICE
    # The Authorization header is never read on a web route.
    assert both.json() == ALICE


async def test_cookie_post_needs_csrf_bearer_does_not(api: ApiSetup) -> None:
    session = await _login(api, ALICE)
    bearer = await _bearer(api, ALICE)
    cookie = _cookie(session)
    csrf = session.csrf_token
    logged_in_at = api.setup.clock.current
    api.setup.clock.current += timedelta(minutes=10)
    async with client_for(_app(api)) as client:
        refused = [
            await client.post("/account/probe", headers=cookie),
            await client.post("/account/probe", headers={**cookie, "X-CSRF-Token": "wrong"}),
            await client.post("/account/probe", headers=cookie, data={"csrf_token": "wrong"}),
            # The header, when present, is the one checked.
            await client.post(
                "/account/probe",
                headers={**cookie, "X-CSRF-Token": "wrong"},
                data={"csrf_token": csrf},
            ),
            # Only a form carries the field; a JSON body does not count.
            await client.post("/account/probe", headers=cookie, json={"csrf_token": csrf}),
        ]
        # A forged request does not count as activity (ruling R10).
        untouched = await api.auth.session_for_logout(session.session_id)
        unknown = await client.post(
            "/account/probe",
            headers={"Cookie": f"{SESSION_COOKIE}=unknown", "X-CSRF-Token": csrf},
        )
        accepted = [
            await client.post("/account/probe", headers={**cookie, "X-CSRF-Token": csrf}),
            await client.post("/account/probe", headers=cookie, data={"csrf_token": csrf}),
            await client.post("/account/probe", headers=cookie, files={"csrf_token": (None, csrf)}),
            await client.get("/account/probe", headers=cookie),
        ]
        touched = await api.auth.session_for_logout(session.session_id)
        api_post = await client.post("/api/v1/sessions", headers={**bearer, **cookie})

    assert all(_is_problem(response, 403, "승인되지 않음") for response in refused)
    assert untouched is not None
    assert untouched.last_seen_at == logged_in_at
    assert unknown.status_code == 401
    assert [response.status_code for response in accepted] == [200] * 4
    assert touched is not None
    assert touched.last_seen_at == api.setup.clock.current
    assert api_post.status_code == 201


async def test_401_clears_session_cookie(api: ApiSetup) -> None:
    """Only a failed cookie login deletes the cookie it came with (ruling R13)."""
    expiring = await _login(api, ALICE)
    inactive = await _login(api, BOB)
    api.idp.disable(BOB)
    unknown_cookie = {"Cookie": f"{SESSION_COOKIE}=x"}
    async with client_for(_app(api)) as client:
        cleared = [
            await client.get("/account/probe", headers=unknown_cookie),
            await client.post("/account/probe", headers=unknown_cookie),
            await client.get("/account/probe", headers=_cookie(inactive)),
        ]
        api.setup.clock.current += timedelta(minutes=31)
        cleared.append(await client.get("/account/probe", headers=_cookie(expiring)))
        untouched = [
            # A web route without the cookie, as a cross-site POST arrives.
            await client.get("/account/probe"),
            await client.post("/account/probe"),
            # The API never touches cookies, so a link to it logs nobody out.
            await client.get("/api/v1/sessions"),
            await client.get("/api/v1/sessions", headers=_cookie(expiring)),
            await client.get(
                "/api/v1/sessions", headers={"Authorization": "Bearer nope", **unknown_cookie}
            ),
        ]

    for response in cleared + untouched:
        assert _is_problem(response, 401, "로그인이 필요함")
        assert response.headers["WWW-Authenticate"] == "Bearer"
    assert all(_deletes_session_cookie(response) for response in cleared)
    assert [response.headers.get_list("set-cookie") for response in untouched] == [[]] * 5


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
async def test_unsafe_methods_need_csrf(api: ApiSetup, method: str) -> None:
    session = await _login(api, ALICE)
    cookie = _cookie(session)
    async with client_for(_app(api)) as client:
        refused = await client.request(method, "/account/probe", headers=cookie)
        accepted = await client.request(
            method, "/account/probe", headers={**cookie, "X-CSRF-Token": session.csrf_token}
        )

    assert _is_problem(refused, 403, "승인되지 않음")
    assert accepted.status_code == 200


def _multipart(*parts: tuple[str, str, str], boundary: str = "b") -> bytes:
    """A multipart body of (field name, extra disposition, value) parts."""
    body = "".join(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"{extra}\r\n\r\n{value}\r\n'
        for name, extra, value in parts
    )
    return f"{body}--{boundary}--\r\n".encode()


async def test_unreadable_or_oversized_form_is_a_csrf_failure(
    api: ApiSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    session = await _login(api, ALICE)
    token = ("csrf_token", "", session.csrf_token)
    multipart = "multipart/form-data; boundary=b"
    urlencoded = "application/x-www-form-urlencoded"
    bodies: list[tuple[str, bytes]] = [
        (multipart, b"garbage"),
        ("multipart/form-data", _multipart(token)),  # no boundary
        # A lone surrogate, which a plain UTF-8 encode cannot take.
        (f"{multipart}; charset=unicode_escape", _multipart(("csrf_token", "", "\\ud800"))),
        (multipart, _multipart(token, ("attachment", '; filename="a.txt"', "x"))),
        (multipart, _multipart(token, ("filler", "", "x" * 4097))),
        (multipart, _multipart(token, *[("filler", "", "x")] * 20)),
        (urlencoded, f"csrf_token={session.csrf_token}&filler={'x' * 4097}".encode()),
        (urlencoded, f"csrf_token={session.csrf_token}{'&filler=x' * 20}".encode()),
    ]
    capsys.readouterr()
    async with client_for(_app(api)) as client:
        responses = [
            await client.post(
                "/account/probe",
                headers={**_cookie(session), "Content-Type": content_type},
                content=body,
            )
            for content_type, body in bodies
        ]

    assert [response.status_code for response in responses] == [403] * len(bodies)
    assert all(_is_problem(response, 403, "승인되지 않음") for response in responses)
    lines = [
        json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")
    ]
    kinds = [line["error_kind"] for line in lines if "error_kind" in line]
    assert kinds == ["auth:csrf"] * len(bodies)


async def test_csrf_token_from_reads_header_or_form_field(api: ApiSetup) -> None:
    async with client_for(_app(api)) as client:
        given = [
            await client.post("/auth/probe-csrf", headers={"X-CSRF-Token": "from-header"}),
            await client.post("/auth/probe-csrf", data={"csrf_token": "from-form"}),
            await client.post("/auth/probe-csrf", json={"csrf_token": "from-json"}),
            await client.post("/auth/probe-csrf"),
        ]

    assert [response.json() for response in given] == ["from-header", "from-form", None, None]


async def test_revoked_is_403_without_distinguishing(api: ApiSetup) -> None:
    pending_session = await _login(api, PENDING, roles=())
    pending_bearer = await _bearer(api, PENDING)
    revoked_session = await _login(api, REVOKED)
    revoked_bearer = await _bearer(api, REVOKED)
    api.idp.revoke(REVOKED, ROLE)
    async with client_for(_app(api)) as client:
        responses = [
            await client.get("/account/probe", headers=_cookie(pending_session)),
            await client.get("/account/probe", headers=_cookie(revoked_session)),
            await client.get("/api/v1/sessions", headers=pending_bearer),
            await client.get("/api/v1/sessions", headers=revoked_bearer),
        ]

    assert all(_is_problem(response, 403, "승인되지 않음") for response in responses)
    assert len({response.text for response in responses}) == 1


async def test_session_optional_skips_approval(api: ApiSetup) -> None:
    revoked = await _login(api, REVOKED)
    api.idp.revoke(REVOKED, ROLE)
    async with client_for(_app(api)) as client:
        with_cookie = await client.post("/auth/probe-logout", headers=_cookie(revoked))
        without = await client.post("/auth/probe-logout")
        unknown = await client.post(
            "/auth/probe-logout", headers={"Cookie": f"{SESSION_COOKIE}=unknown"}
        )

    assert with_cookie.json() is True
    assert without.json() is False
    assert unknown.json() is False


async def test_idp_down_is_503_fail_closed(api: ApiSetup) -> None:
    session = await _login(api, ALICE)
    bearer = await _bearer(api, ALICE)
    api.idp.unreachable = True
    async with client_for(_app(api)) as client:
        responses = [
            await client.get("/api/v1/sessions", headers=bearer),
            await client.get("/account/probe", headers=_cookie(session)),
            await client.post(
                "/account/probe",
                headers={**_cookie(session), "X-CSRF-Token": session.csrf_token},
            ),
        ]

    assert all(_is_problem(response, 503, "인증 서버 응답 없음") for response in responses)


async def test_rate_limited_is_429_with_retry_after(api: ApiSetup) -> None:
    async with client_for(_app(api)) as client:
        response = await client.get("/api/v1/limited")

    assert response.status_code == 429
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["Retry-After"] == "7"


async def test_no_store_on_authenticated_responses(api: ApiSetup) -> None:
    api.idp.add_user(ALICE, roles=(ROLE,))
    bearer = await _bearer(api, ALICE)
    stored = await api.put()
    async with client_for(_app(api)) as client:
        marked = [
            await client.get("/api/v1/sessions", headers=bearer),
            await client.get("/api/v1/sessions"),
            await client.get("/nope"),
        ]
        health = [await client.get("/healthz"), await client.get("/readyz")]
    async with client_for(api.app(counselor=FakeCounselor(["안녕", "하세요"]))) as client:
        turn = await client.post(f"/api/v1/sessions/{stored.id}/turns", json={})

    assert [response.headers.get("Cache-Control") for response in marked] == ["no-store"] * 3
    assert [response.headers.get("Cache-Control") for response in health] == [None, None]
    # The stream still streams, with the header on its start.
    assert turn.headers["Cache-Control"] == "no-store"
    assert parse(turn)[-1] == ("done", {"reply": "안녕하세요", "status": "active"})


async def test_docs_hidden_by_default(api: ApiSetup) -> None:
    async with client_for(create_api(api.services())) as client:
        hidden = [await client.get(path) for path in ("/docs", "/redoc", "/openapi.json")]
    async with client_for(create_api(api.services(), expose_api_docs=True)) as client:
        shown = [await client.get(path) for path in ("/docs", "/redoc", "/openapi.json")]

    assert [response.status_code for response in hidden] == [404] * 3
    assert [response.status_code for response in shown] == [200] * 3


async def test_readyz_includes_keycloak(api: ApiSetup) -> None:
    async def ready() -> dict[str, bool]:
        return {"database": True, "vllm_a": True, "vllm_b": True}

    app = create_api(dataclasses.replace(api.services(), readiness=ready))
    async with client_for(app) as client:
        up = await client.get("/readyz")
        api.idp.unreachable = True
        down = await client.get("/readyz")

    assert up.status_code == 200
    assert up.json()["checks"] == {
        "database": True,
        "vllm_a": True,
        "vllm_b": True,
        "keycloak": True,
    }
    assert down.status_code == 503
    assert down.json() == {
        "status": "unavailable",
        "checks": {"database": True, "vllm_a": True, "vllm_b": True, "keycloak": False},
    }


async def test_readiness_bound_is_two_seconds() -> None:
    assert health.READINESS_TIMEOUT_SECONDS == 2.0


async def test_readyz_keycloak_check_that_hangs_counts_as_down(
    api: ApiSetup, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def hang() -> bool:
        await asyncio.Event().wait()
        return True

    monkeypatch.setattr(api.idp, "ping", hang)
    monkeypatch.setattr(health, "READINESS_TIMEOUT_SECONDS", 0.05)
    async with client_for(create_api(api.services())) as client:
        # Under the real bound of 2 s, this outer one would end the request first.
        async with asyncio.timeout(1):
            response = await client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["checks"] == {"keycloak": False}


async def test_web_identity_dependency_can_be_replaced(api: ApiSetup) -> None:
    async def fixed() -> WebIdentity:
        return WebIdentity(
            patient=PatientId("p9"),
            csrf_token="c",
            authenticated_at=datetime(2026, 1, 1, tzinfo=UTC),
        )

    app = _with_probes(create_api(api.services(), web_identity_dependency=fixed))
    async with client_for(app) as client:
        response = await client.post("/account/probe")

    assert response.json() == "p9"


async def test_auth_failures_log_error_kind_only(
    api: ApiSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    session = await _login(api, ALICE)
    expiring = await _login(api, BOB)
    pending = await _login(api, PENDING, roles=())
    bearer = await _bearer(api, ALICE)
    stray = await api.idp.create_key_client(ALICE, "stray")
    unknown_key = {"Authorization": f"Bearer {api.idp.key_token(stray.client_id)}"}
    random_token = "random-token-value"
    secrets_seen = [
        ALICE,
        BOB,
        PENDING,
        session.session_id,
        session.csrf_token,
        expiring.session_id,
        pending.session_id,
        bearer["Authorization"][7:],
        unknown_key["Authorization"][7:],
        stray.client_id,
        random_token,
    ]
    capsys.readouterr()
    async with client_for(_app(api)) as client:
        statuses = [
            await client.get("/api/v1/sessions"),
            await client.get(
                "/api/v1/sessions", headers={"Authorization": f"Bearer {random_token}"}
            ),
            await client.get("/api/v1/sessions", headers=unknown_key),
            await client.get("/account/probe", headers={"Cookie": f"{SESSION_COOKIE}=unknown"}),
            await client.get("/account/probe", headers=_cookie(pending)),
            await client.post(
                "/account/probe", headers={**_cookie(session), "X-CSRF-Token": random_token}
            ),
            await client.get("/api/v1/limited"),
        ]
        api.setup.clock.current += timedelta(minutes=31)
        statuses.append(await client.get("/account/probe", headers=_cookie(expiring)))
        api.idp.unreachable = True
        statuses.append(await client.get("/api/v1/sessions", headers=bearer))

    assert [response.status_code for response in statuses] == [
        401, 401, 401, 401, 403, 403, 429, 401, 503,
    ]  # fmt: skip
    text = capsys.readouterr().err
    lines = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
    kinds = [
        (line["level"], line["error_kind"])
        for line in lines
        if str(line.get("error_kind", "")).startswith("auth:")
    ]
    assert kinds == [
        ("warning", "auth:no_credentials"),
        ("warning", "auth:inactive"),
        ("warning", "auth:unknown_key"),
        ("warning", "auth:unknown_session"),
        ("warning", "auth:not_approved"),
        ("warning", "auth:csrf"),
        ("warning", "auth:rate_limited"),
        ("warning", "auth:session_expired"),
        ("warning", "auth:idp_unavailable"),
    ]
    bodies = "".join(response.text for response in statuses)
    for value in secrets_seen:
        assert value not in text
        assert value not in bodies
