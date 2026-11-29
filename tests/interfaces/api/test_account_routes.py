"""`/account/session` and `/account/api-keys` (phase 5 design §3.3, §7, §15.1, §15.2;
ruling R14). Web sessions only, CSRF on every change, JSON bodies only."""

import dataclasses
import json
from datetime import datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from limits import RateLimitItemPerHour
from limits.storage import MemoryStorage

from openit.application.auth import NewSession
from openit.domain.types import PatientId, Tokens
from openit.interfaces.api.app import create_api
from openit.interfaces.api.auth import CSRF_HEADER, SESSION_COOKIE
from openit.interfaces.api.rate_limit import RateLimits
from openit.interfaces.logging import configure_logging
from tests.interfaces.api.conftest import ROLE, ApiSetup, client_for

pytestmark = pytest.mark.asyncio

ALICE = "alice-sub"
BOB = "bob-sub"
PENDING = "pending-sub"
KEYS = "/account/api-keys"


async def _session(api: ApiSetup, sub: str = ALICE, roles: tuple[str, ...] = (ROLE,)) -> NewSession:
    api.idp.add_user(sub, roles=roles)
    return await api.auth.start_session(api.idp.login(sub), sub, None)


def _cookie(session: NewSession) -> dict[str, str]:
    return {"Cookie": f"{SESSION_COOKIE}={session.session_id}"}


def _headers(session: NewSession) -> dict[str, str]:
    """The headers of a change made by the session's own page."""
    return {**_cookie(session), CSRF_HEADER: session.csrf_token}


async def _labels(api: ApiSetup, sub: str = ALICE) -> list[str]:
    return [key.label for key in await api.api_keys.list(PatientId(sub))]


def _is_problem(response: httpx.Response, status: int, title: str) -> bool:
    return (
        response.status_code == status
        and response.headers["content-type"] == "application/problem+json"
        and response.json()["title"] == title
    )


async def test_account_session_returns_csrf(api: ApiSetup) -> None:
    session = await _session(api)
    pending = await _session(api, PENDING, roles=())
    async with client_for(api.authenticating_app()) as client:
        mine = await client.get("/account/session", headers=_cookie(session))
        anonymous = await client.get("/account/session")
        unapproved = await client.get("/account/session", headers=_cookie(pending))

    assert mine.status_code == 200
    assert mine.json() == {
        "csrf_token": session.csrf_token,
        "account_console_url": None,
        # The server's own limits (30 minutes idle, 12 hours at most), for the page's timer.
        "idle_timeout_seconds": 30 * 60,
        "expires_in_seconds": 12 * 60 * 60,
    }
    assert mine.headers["cache-control"] == "no-store"
    assert anonymous.status_code == 401
    assert unapproved.status_code == 403


async def test_api_key_routes_issue_list_revoke(api: ApiSetup) -> None:
    session = await _session(api)
    async with client_for(api.authenticating_app()) as client:
        issued = await client.post(KEYS, json={"label": "  노트북  "}, headers=_headers(session))
        listed = await client.get(KEYS, headers=_cookie(session))
        client_id = issued.json()["client_id"]
        bearer = {"Authorization": f"Bearer {api.idp.key_token(client_id)}"}
        used = await client.get("/api/v1/sessions", headers=bearer)
        revoked = await client.delete(f"{KEYS}/{client_id}", headers=_headers(session))
        after = await client.get("/api/v1/sessions", headers=bearer)
        emptied = await client.get(KEYS, headers=_cookie(session))

    assert issued.status_code == 201
    body = issued.json()
    assert set(body) == {"client_id", "secret", "label", "created_at"}
    assert body["label"] == "노트북"
    assert body["secret"]
    assert datetime.fromisoformat(body["created_at"]) == api.setup.clock.now()
    assert issued.headers["cache-control"] == "no-store"
    assert listed.status_code == 200
    assert listed.json() == [
        {"client_id": client_id, "label": "노트북", "created_at": body["created_at"]}
    ]
    assert body["secret"] not in listed.text
    assert used.status_code == 200
    assert revoked.status_code == 204
    assert revoked.content == b""
    assert after.status_code == 401
    assert emptied.json() == []


async def test_api_key_routes_reject_bearer(api: ApiSetup) -> None:
    api.idp.add_user(ALICE, roles=(ROLE,))
    issued = await api.api_keys.issue(PatientId(ALICE), "laptop")
    bearer = {"Authorization": f"Bearer {api.idp.key_token(issued.client_id)}"}
    async with client_for(api.authenticating_app()) as client:
        responses = [
            await client.get("/account/session", headers=bearer),
            await client.get(KEYS, headers=bearer),
            await client.post(KEYS, json={"label": "second"}, headers=bearer),
            await client.delete(f"{KEYS}/{issued.client_id}", headers=bearer),
        ]

    assert [response.status_code for response in responses] == [401] * 4
    assert all("set-cookie" not in response.headers for response in responses)
    assert await _labels(api) == ["laptop"]


async def test_api_key_changes_need_csrf(api: ApiSetup) -> None:
    session = await _session(api)
    issued = await api.api_keys.issue(PatientId(ALICE), "laptop")
    async with client_for(api.authenticating_app()) as client:
        responses = [
            await client.post(KEYS, json={"label": "second"}, headers=_cookie(session)),
            await client.post(
                KEYS,
                json={"label": "second"},
                headers={**_cookie(session), CSRF_HEADER: "wrong"},
            ),
            # A token inside the JSON body is not read.
            await client.post(
                KEYS,
                json={"label": "second", "csrf_token": session.csrf_token},
                headers=_cookie(session),
            ),
            await client.delete(f"{KEYS}/{issued.client_id}", headers=_cookie(session)),
        ]

    assert [response.status_code for response in responses] == [403] * 4
    assert await _labels(api) == ["laptop"]


async def test_api_key_limit_is_409(api: ApiSetup) -> None:
    session = await _session(api)
    async with client_for(api.authenticating_app()) as client:
        made = [
            (
                await client.post(KEYS, json={"label": f"k{n}"}, headers=_headers(session))
            ).status_code
            for n in range(5)
        ]
        sixth = await client.post(KEYS, json={"label": "k5"}, headers=_headers(session))

    assert made == [201] * 5
    assert _is_problem(sixth, 409, "API 키 한도 초과")
    assert len(await _labels(api)) == 5


async def test_revoking_an_unknown_or_foreign_key_is_404(api: ApiSetup) -> None:
    session = await _session(api)
    api.idp.add_user(BOB, roles=(ROLE,))
    theirs = await api.api_keys.issue(PatientId(BOB), "bob's")
    async with client_for(api.authenticating_app()) as client:
        unknown = await client.delete(f"{KEYS}/key-nothing", headers=_headers(session))
        foreign = await client.delete(f"{KEYS}/{theirs.client_id}", headers=_headers(session))
        unstorable = await client.delete(f"{KEYS}/key-%00", headers=_headers(session))

    assert _is_problem(unknown, 404, "API 키를 찾을 수 없음")
    assert _is_problem(foreign, 404, "API 키를 찾을 수 없음")
    assert unknown.json() == foreign.json()
    assert unstorable.status_code == 422
    assert await _labels(api, BOB) == ["bob's"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"label": ""},
        {"label": "   "},
        {"label": "x" * 65},
        {"label": "a\x00b"},
        {"label": "a\nb"},
        {"label": 7},
        {"label": None},
    ],
    ids=str,
)
async def test_bad_label_is_422(api: ApiSetup, body: dict[str, object]) -> None:
    session = await _session(api)
    async with client_for(api.authenticating_app()) as client:
        response = await client.post(KEYS, json=body, headers=_headers(session))

    assert _is_problem(response, 422, "잘못된 요청")
    assert await _labels(api) == []
    assert await api.idp.list_key_clients() == []


async def test_only_a_json_body_is_taken(api: ApiSetup) -> None:
    session = await _session(api)
    async with client_for(api.authenticating_app()) as client:
        form = await client.post(KEYS, data={"label": "x"}, headers=_headers(session))
        text = await client.post(
            KEYS,
            content=b'{"label": "x"}',
            headers={**_headers(session), "Content-Type": "text/plain"},
        )
        lone_surrogate = await client.post(
            KEYS,
            content=b'{"label": "\\ud800"}',
            headers={**_headers(session), "Content-Type": "application/json"},
        )

    assert [form.status_code, text.status_code, lone_surrogate.status_code] == [422] * 3
    assert await _labels(api) == []


def _request_content_types(app: FastAPI) -> set[str]:
    paths = app.openapi()["paths"]
    return {
        content_type
        for path, operations in paths.items()
        if path.startswith(("/account", "/auth"))
        for operation in operations.values()
        for content_type in operation.get("requestBody", {}).get("content", {})
    }


async def test_no_web_route_declares_a_form_or_file(api: ApiSetup) -> None:
    # Ruling R14: FastAPI would read such a body before the session is authenticated.
    app = api.authenticating_app()
    assert set(app.openapi()["paths"]) >= {"/account/session", KEYS, "/auth/logout"}
    assert _request_content_types(app) == {"application/json"}


async def test_api_key_issue_limited_per_patient(api: ApiSetup) -> None:
    session = await _session(api)
    other = await _session(api, BOB)
    services = dataclasses.replace(
        api.services(),
        rate_limits=RateLimits(MemoryStorage(), {"api_key_issue": RateLimitItemPerHour(2)}),
    )
    async with client_for(create_api(services)) as client:
        made = [
            (
                await client.post(KEYS, json={"label": f"k{n}"}, headers=_headers(session))
            ).status_code
            for n in range(2)
        ]
        limited = await client.post(KEYS, json={"label": "k2"}, headers=_headers(session))
        theirs = await client.post(KEYS, json={"label": "k"}, headers=_headers(other))
        listed = await client.get(KEYS, headers=_cookie(session))

    assert made == [201, 201]
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers
    assert theirs.status_code == 201
    # Equal creation times: the order between the two is not told.
    assert sorted(key["label"] for key in listed.json()) == ["k0", "k1"]


async def test_issue_needs_a_recent_login(
    api: ApiSetup, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    session = await _session(api)
    headers = _headers(session)
    refreshes: list[str] = []
    real_refresh = api.idp.refresh

    async def spy(refresh_token: str) -> Tokens | None:
        refreshes.append("refreshed")
        return await real_refresh(refresh_token)

    monkeypatch.setattr(api.idp, "refresh", spy)
    async with client_for(api.authenticating_app()) as client:
        # Past the access token's life, so this request refreshes the tokens.
        api.setup.clock.current += timedelta(minutes=9)
        recent = await client.post(KEYS, json={"label": "a"}, headers=headers)
        refreshed_before_old = list(refreshes)
        capsys.readouterr()
        api.setup.clock.current += timedelta(minutes=2)
        old = await client.post(KEYS, json={"label": "b"}, headers=headers)
        listed = await client.get(KEYS, headers=headers)

    assert recent.status_code == 201
    # A token refresh happened since the login, and it did not renew the login.
    assert refreshed_before_old == ["refreshed"]
    assert old.status_code == 403
    assert old.json()["type"] == "/problems/reauthentication-required"
    assert "auth:reauthentication" in [
        json.loads(line)["error_kind"]
        for line in capsys.readouterr().err.splitlines()
        if line.startswith("{") and "error_kind" in line
    ]
    assert [key["label"] for key in listed.json()] == ["a"]


async def test_account_session_gives_the_console_url(api: ApiSetup) -> None:
    session = await _session(api)
    url = "https://auth.example.test/realms/openit/account"
    app = create_api(api.services(), account_console_url=url)
    async with client_for(app) as client:
        response = await client.get("/account/session", headers=_cookie(session))

    assert response.json()["account_console_url"] == url
