"""`/auth/login`, `/auth/callback` and `/auth/logout` (phase 5 design §3.2, §5, §15.6,
§15.7, §15.17, §15.18; rulings R9, R13).

Authlib talks to a fake OpenID provider over HTTP. The browser's Keycloak address is a
name that resolves nowhere, and the server-to-server address is the fake's, so the
tests also show which calls use which.
"""

import base64
import dataclasses
import json
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Final, Literal
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from limits import RateLimitItemPerMinute
from limits.storage import MemoryStorage
from pydantic import SecretStr

from openit.application.auth import NewSession
from openit.domain.types import StoredWebSession
from openit.interfaces.api.app import create_api
from openit.interfaces.api.auth import CSRF_HEADER, SESSION_COOKIE
from openit.interfaces.api.login import LoginCache, OidcSettings
from openit.interfaces.api.rate_limit import RateLimits
from openit.interfaces.logging import configure_logging
from tests.interfaces.api.conftest import ROLE, ApiSetup, client_for
from tests.support.fake_oidc import FakeOidcProvider

pytestmark = pytest.mark.asyncio

ALICE = "alice-sub"
APP_URL = "https://test"
# The browser's Keycloak address; nothing resolves it, so only the browser may use it.
PUBLIC_URL = "https://auth.example.test"
ISSUER = f"{PUBLIC_URL}/realms/openit"
CLIENT_ID = "openit-web"
CLIENT_SECRET = "web-secret-value"
LOGIN_COOKIE = "__Host-openit_login"
MARKER = "attacker-marker"


@dataclasses.dataclass
class Login:
    api: ApiSetup
    oidc: FakeOidcProvider
    app: FastAPI

    def browser(self) -> httpx.AsyncClient:
        """A browser on the app: it keeps cookies, Secure ones included."""
        transport = httpx.ASGITransport(app=self.app, raise_app_exceptions=False)
        return httpx.AsyncClient(transport=transport, base_url=APP_URL)

    async def authorize(self, location: str) -> str:
        """Follow the redirect to the provider; return the callback URL it sends back."""
        public = urlsplit(location)
        at_fake = f"{self.oidc.base_url}{public.path}?{public.query}"
        async with httpx.AsyncClient() as http:
            response = await http.get(at_fake)
        assert response.status_code == 302
        return response.headers["location"]

    async def start(self, browser: httpx.AsyncClient, target: str | None = None) -> str:
        """Log in up to the callback URL, without calling it."""
        params = {} if target is None else {"next": target}
        response = await browser.get("/auth/login", params=params)
        assert response.status_code == 302
        return await self.authorize(response.headers["location"])

    async def log_in(self, browser: httpx.AsyncClient, target: str | None = None) -> httpx.Response:
        return await browser.get(await self.start(browser, target))

    async def stored(self, session_id: str) -> StoredWebSession | None:
        return await self.api.auth.session_for_logout(session_id)


def _oidc_settings(internal_url: str) -> OidcSettings:
    return OidcSettings(
        public_url=PUBLIC_URL,
        internal_url=internal_url,
        realm="openit",
        client_id=CLIENT_ID,
        client_secret=SecretStr(CLIENT_SECRET),
        public_base_url=APP_URL,
        session_secret=SecretStr("test-session-secret"),
    )


@pytest_asyncio.fixture
async def login(api: ApiSetup) -> AsyncIterator[Login]:
    # The callback stamps the tokens with the real time; keep the services' clock there.
    api.setup.clock.current = datetime.now(UTC)
    api.idp.add_user(ALICE, roles=(ROLE,))
    async with FakeOidcProvider(
        api.idp, issuer=ISSUER, client_id=CLIENT_ID, client_secret=CLIENT_SECRET
    ) as oidc:
        app = create_api(api.services(), oidc=_oidc_settings(oidc.base_url))
        yield Login(api=api, oidc=oidc, app=app)


def _set_cookie(response: httpx.Response, name: str) -> tuple[str, dict[str, str]] | None:
    """The value and lower-cased attributes of the Set-Cookie of `name`, if any."""
    for header in response.headers.get_list("set-cookie"):
        cookie, *attributes = header.split(";")
        found, _, value = cookie.partition("=")
        if found.strip() != name:
            continue
        pairs = (attribute.strip().partition("=") for attribute in attributes)
        return value, {key.lower(): rest.lower() for key, _, rest in pairs}
    return None


def _query(url: str) -> dict[str, str]:
    return {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}


def _with_query(url: str, **changes: str) -> str:
    parts = urlsplit(url)
    return parts._replace(query=urlencode({**_query(url), **changes})).geturl()


def _is_callback_problem(response: httpx.Response) -> bool:
    return (
        response.status_code == 303
        and response.headers["location"] == "/login-error"
        and _set_cookie(response, SESSION_COOKIE) is None
    )


def _log_lines(text: str) -> list[dict[str, str]]:
    return [json.loads(line) for line in text.splitlines() if line.startswith("{")]


def _error_kinds(text: str) -> list[str]:
    return [line["error_kind"] for line in _log_lines(text) if "error_kind" in line]


def _sessions_started(login: Login, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    started: list[str] = []
    real = login.api.auth.start_session

    async def spy(*args: object, **kwargs: object) -> NewSession:
        started.append("started")
        return await real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(login.api.auth, "start_session", spy)
    return started


async def test_login_redirects_to_the_public_authorize_endpoint(login: Login) -> None:
    async with login.browser() as browser:
        response = await browser.get("/auth/login", params={"next": "/after-login"})

    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith(f"{ISSUER}/protocol/openid-connect/auth?")
    query = _query(location)
    assert query["client_id"] == CLIENT_ID
    assert query["redirect_uri"] == f"{APP_URL}/auth/callback"
    assert query["response_type"] == "code"
    assert query["scope"] == "openid"
    assert query["code_challenge_method"] == "S256"
    assert all(query[name] for name in ("state", "nonce", "code_challenge"))
    assert response.headers["cache-control"] == "no-store"

    cookie = _set_cookie(response, LOGIN_COOKIE)
    assert cookie is not None
    value, attributes = cookie
    assert attributes == {
        "path": "/",
        "max-age": "600",
        "httponly": "",
        "samesite": "lax",
        "secure": "",
    }
    # The cookie only marks the browser: the nonce, the verifier and `next` stay server side.
    data = value.split(".")[0]
    session = json.loads(base64.b64decode(data))
    assert list(session) == [f"_state_keycloak_{query['state']}"]
    assert list(session[f"_state_keycloak_{query['state']}"]) == ["exp"]


async def test_login_nonce_has_256_bits_and_differs_each_time(login: Login) -> None:
    """ASVS 11.5.1: Authlib's own nonce is about 119 bits, so the app makes it."""
    async with login.browser() as browser:
        first = _query((await browser.get("/auth/login")).headers["location"])["nonce"]
        second = _query((await browser.get("/auth/login")).headers["location"])["nonce"]

    assert first != second
    for nonce in (first, second):
        assert len(base64.urlsafe_b64decode(nonce + "=" * (-len(nonce) % 4))) == 32


async def test_login_asks_keycloak_to_authenticate_again(login: Login) -> None:
    """ASVS 7.6.2: a live SSO session alone must not make an app session."""
    async with login.browser() as browser:
        response = await browser.get("/auth/login")

    assert _query(response.headers["location"])["prompt"] == "login"


async def test_login_callback_sets_session_cookie_and_redirects(login: Login) -> None:
    async with login.browser() as browser:
        callback = await login.start(browser, "/sessions/1?tab=2")
        before = datetime.now(UTC)
        response = await browser.get(callback)
        after = datetime.now(UTC)
        account = await browser.get("/account/session")

    assert response.status_code == 303
    assert response.headers["location"] == "/sessions/1?tab=2"
    cookie = _set_cookie(response, SESSION_COOKIE)
    assert cookie is not None
    session_id, attributes = cookie
    # No Max-Age and no Expires: the server enforces the lifetime.
    assert attributes == {"path": "/", "httponly": "", "samesite": "lax", "secure": ""}

    stored = await login.stored(session_id)
    assert stored is not None
    assert stored.sub == ALICE
    issued = login.oidc.issued[0]
    assert stored.tokens.access_token == issued["access_token"]
    assert stored.tokens.refresh_token == issued["refresh_token"]
    assert stored.tokens.id_token == issued["id_token"]
    lifetime = timedelta(seconds=300 - 10)
    assert before + lifetime <= stored.tokens.access_expires_at <= after + lifetime

    # The token call carried the PKCE verifier; it reached the internal address.
    assert login.oidc.token_requests[0]["code_verifier"]
    assert account.status_code == 200
    body = account.json()
    assert body["csrf_token"] == stored.csrf_token
    assert body["account_console_url"] is None


async def test_login_without_next_redirects_to_the_root(login: Login) -> None:
    async with login.browser() as browser:
        response = await login.log_in(browser)

    assert response.status_code == 303
    assert response.headers["location"] == "/"


async def test_callback_replaces_the_session_the_browser_had(login: Login) -> None:
    async with login.browser() as browser:
        first = _set_cookie(await login.log_in(browser), SESSION_COOKIE)
        second = _set_cookie(await login.log_in(browser), SESSION_COOKIE)

    assert first is not None and second is not None
    assert first[0] != second[0]
    assert await login.stored(first[0]) is None
    assert await login.stored(second[0]) is not None


async def test_callback_state_mismatch_or_replay_is_400(
    login: Login, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    started = _sessions_started(login, monkeypatch)
    async with login.browser() as browser:
        callback = await login.start(browser)
        mismatched = await browser.get(_with_query(callback, state=MARKER))
        without_state = await browser.get("/auth/callback", params={"code": MARKER})
        async with login.browser() as other_browser:
            other = await other_browser.get(callback)
        exchanged_before = len(login.oidc.token_requests)
        good = await browser.get(callback)
        replayed = await browser.get(callback)

    assert _is_callback_problem(mismatched)
    assert _is_callback_problem(without_state)
    # A callback in a browser that did not start the login is refused (RFC 6749 §10.12)
    # and does not cancel the login, which still completes below.
    assert _is_callback_problem(other)
    assert exchanged_before == 0
    assert good.status_code == 303
    assert _is_callback_problem(replayed)
    assert len(login.oidc.token_requests) == 1
    assert started == ["started"]
    output = capsys.readouterr().err
    assert _error_kinds(output) == ["auth:callback"] * 4
    assert MARKER not in output
    assert MARKER not in mismatched.text + without_state.text


@pytest.mark.parametrize("with_state", [True, False])
async def test_idp_error_parameter_is_400_and_never_echoed(
    login: Login,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    with_state: bool,
) -> None:
    configure_logging()
    started = _sessions_started(login, monkeypatch)
    async with login.browser() as browser:
        callback = await login.start(browser)
        params = {"error": MARKER, "error_description": f"<script>{MARKER}</script>"}
        if with_state:
            params["state"] = _query(callback)["state"]
        response = await browser.get("/auth/callback", params=params)

    assert _is_callback_problem(response)
    assert MARKER not in response.text
    output = capsys.readouterr().err
    assert _error_kinds(output) == ["auth:callback"]
    assert MARKER not in output
    assert login.oidc.token_requests == []
    assert started == []


@pytest.mark.parametrize("change", [{"code": "not-a-code"}, {"code": ""}])
async def test_token_exchange_failure_is_400(
    login: Login,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    change: dict[str, str],
) -> None:
    configure_logging()
    started = _sessions_started(login, monkeypatch)
    async with login.browser() as browser:
        callback = await login.start(browser)
        response = await browser.get(_with_query(callback, **change))

    assert _is_callback_problem(response)
    output = capsys.readouterr().err
    # The class of the failure, and nothing of its message (ruling R18).
    assert _error_kinds(output) == ["auth:callback:OAuthError"]
    assert "invalid_grant" not in output
    assert started == []


async def test_unreachable_token_endpoint_is_400(
    api: ApiSetup,
    login: Login,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging()
    started = _sessions_started(login, monkeypatch)
    # Nothing listens on port 1.
    app = create_api(api.services(), oidc=_oidc_settings("http://127.0.0.1:1"))
    down = dataclasses.replace(login, app=app)
    async with down.browser() as browser:
        response = await down.log_in(browser)

    assert _is_callback_problem(response)
    output = capsys.readouterr().err
    assert _error_kinds(output) == ["auth:callback:ConnectError"]
    assert "127.0.0.1" not in output
    assert started == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"nonce": "another-nonce"},
        {"nonce": None},
        {"iss": "https://auth.example.test/realms/other"},
        # The internal address is not the issuer.
        {"iss": "http://keycloak:8080/realms/openit"},
        {"iss": None},
        {"aud": "another-client"},
        {"aud": ["another-client", "openit-backend"]},
        {"aud": None},
        {"azp": "another-client"},
        {"exp": 1_000_000},
        {"exp": None},
        {"sub": None},
        {"sub": ""},
        {"sub": 7},
    ],
    ids=str,
)
async def test_id_token_nonce_and_iss_checked(
    login: Login,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    overrides: dict[str, object],
) -> None:
    configure_logging()
    started = _sessions_started(login, monkeypatch)
    login.oidc.claim_overrides = overrides
    async with login.browser() as browser:
        response = await login.log_in(browser)

    assert _is_callback_problem(response)
    [kind] = _error_kinds(capsys.readouterr().err)
    assert kind.startswith("auth:callback:")
    assert started == []


@pytest.mark.parametrize(
    "age",
    [
        pytest.param(3600, id="an hour old"),
        pytest.param(20, id="within the 30 s once allowed"),
        pytest.param(6, id="just past the clock skew"),
        pytest.param(None, id="missing"),
    ],
)
async def test_authentication_from_before_the_login_is_refused(
    login: Login,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    age: int | None,
) -> None:
    """ASVS 7.6.2: `prompt=login` travels through the browser and can be taken out, so
    the ID token must show an authentication made for this login."""
    configure_logging()
    started = _sessions_started(login, monkeypatch)
    login.oidc.claim_overrides = {"auth_time": None if age is None else int(time.time()) - age}
    async with login.browser() as browser:
        response = await login.log_in(browser)

    assert _is_callback_problem(response)
    assert _error_kinds(capsys.readouterr().err) == ["auth:callback:StaleAuthentication"]
    assert started == []


# 3, not 5: `auth_time` is a whole second and the login starts a little after this one.
@pytest.mark.parametrize("age", [0, 3])
async def test_authentication_within_the_clock_skew_logs_in(login: Login, age: int) -> None:
    login.oidc.claim_overrides = {"auth_time": int(time.time()) - age}
    async with login.browser() as browser:
        response = await login.log_in(browser)

    assert response.status_code == 303
    assert _set_cookie(response, SESSION_COOKIE) is not None


@pytest.mark.parametrize("flaw", ["sign_with_unknown_key", "omit_id_token"])
async def test_id_token_signature_and_presence_checked(
    login: Login, monkeypatch: pytest.MonkeyPatch, flaw: str
) -> None:
    started = _sessions_started(login, monkeypatch)
    setattr(login.oidc, flaw, True)
    async with login.browser() as browser:
        response = await login.log_in(browser)

    assert _is_callback_problem(response)
    assert started == []


@pytest.mark.parametrize("alg", ["none", "HS256", "RS512"])
async def test_id_token_algorithm_is_restricted(
    login: Login,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    alg: Literal["none", "HS256", "RS512"],
) -> None:
    configure_logging()
    started = _sessions_started(login, monkeypatch)
    login.oidc.forged_alg = alg
    async with login.browser() as browser:
        response = await login.log_in(browser)

    assert _is_callback_problem(response)
    # Refused for the algorithm, not for some other fault of the token.
    assert _error_kinds(capsys.readouterr().err) == ["auth:callback:UnsupportedAlgorithmError"]
    assert started == []


@pytest.mark.parametrize(
    "target",
    [
        "//evil.example",
        "https://evil.example/",
        "/\\evil.example",
        "\\\\evil.example",
        "/a\\b",
        "/\t/evil.example",
        "/a\r\nSet-Cookie: x=1",
        "/a\x00",
        "/a\x7f",
        "/a\x85",
        "javascript:alert(1)",
        "evil.example",
        "",
    ],
    ids=repr,
)
async def test_next_rejects_external_targets(login: Login, target: str) -> None:
    async with login.browser() as browser:
        response = await login.log_in(browser, target)

    assert response.status_code == 303
    assert response.headers["location"] == "/"


async def test_next_is_bounded(login: Login) -> None:
    longest = "/" + "a" * 2047
    async with login.browser() as browser:
        kept = await login.log_in(browser, longest)
        dropped = await login.log_in(browser, longest + "a")

    assert kept.headers["location"] == longest
    assert dropped.status_code == 303
    assert dropped.headers["location"] == "/"


async def test_auth_routes_limited_per_address(api: ApiSetup, login: Login) -> None:
    services = dataclasses.replace(
        api.services(),
        rate_limits=RateLimits(MemoryStorage(), {"auth": RateLimitItemPerMinute(2)}),
    )
    app = create_api(services, oidc=_oidc_settings(login.oidc.base_url))
    limited = dataclasses.replace(login, app=app)
    async with limited.browser() as browser:
        callback = await limited.start(browser)
        second = await browser.get("/auth/login")
        third = await browser.get("/auth/login")
        refused_callback = await browser.get(callback)
    far_transport = httpx.ASGITransport(app=app, client=("192.0.2.9", 1))
    async with httpx.AsyncClient(transport=far_transport, base_url=APP_URL) as far:
        elsewhere = await far.get("/auth/login")

    assert second.status_code == 302
    assert third.status_code == 429
    assert refused_callback.status_code == 429
    assert login.oidc.token_requests == []
    assert elsewhere.status_code == 302


async def test_login_routes_absent_without_oidc(api: ApiSetup) -> None:
    async with client_for(create_api(api.services())) as client:
        started = await client.get("/auth/login")
        called = await client.get("/auth/callback")
        logged_out = await client.post("/auth/logout")

    assert started.status_code == 404
    assert called.status_code == 404
    assert logged_out.status_code == 204


async def test_login_cache_is_truthy_when_empty_and_expires() -> None:
    now = [0.0]
    cache = LoginCache(timer=lambda: now[0])

    # Authlib asks `if self.cache:` and would put the state in the cookie otherwise.
    assert bool(cache) is True
    await cache.set("k", "v", 3600)
    assert await cache.get("k") == "v"
    now[0] = 599.0
    assert await cache.get("k") == "v"
    now[0] = 601.0
    assert await cache.get("k") is None
    await cache.set("k", "v", 3600)
    await cache.delete("k")
    await cache.delete("k")
    assert await cache.get("k") is None


async def test_oidc_settings_repr_hides_secrets() -> None:
    text = repr(_oidc_settings("http://keycloak:8080"))

    assert CLIENT_SECRET not in text
    assert "test-session-secret" not in text


# --- Logout ------------------------------------------------------------------------

_DELETED: Final = {
    "max-age": "0",
    "path": "/",
    "secure": "",
    "httponly": "",
    "samesite": "lax",
}


async def _session(api: ApiSetup, sub: str = ALICE) -> NewSession:
    api.idp.add_user(sub, roles=(ROLE,))
    return await api.auth.start_session(api.idp.login(sub), sub, None)


def _cookie(session: NewSession) -> dict[str, str]:
    return {"Cookie": f"{SESSION_COOKIE}={session.session_id}"}


def _deletes_session_cookie(response: httpx.Response) -> bool:
    cookie = _set_cookie(response, SESSION_COOKIE)
    if cookie is None:
        return False
    attributes = {name: value for name, value in cookie[1].items() if name != "expires"}
    return attributes == _DELETED


async def test_logout_requires_csrf_and_works_for_revoked_user(api: ApiSetup) -> None:
    session = await _session(api)
    stored = await api.auth.session_for_logout(session.session_id)
    assert stored is not None
    api.idp.revoke(ALICE, ROLE)
    cookie = _cookie(session)
    async with client_for(api.authenticating_app()) as client:
        without = await client.post("/auth/logout", headers=cookie)
        wrong = await client.post("/auth/logout", headers={**cookie, CSRF_HEADER: "wrong"})
        kept = await api.auth.session_for_logout(session.session_id)
        done = await client.post(
            "/auth/logout", headers={**cookie, CSRF_HEADER: session.csrf_token}
        )

    assert [without.status_code, wrong.status_code] == [403, 403]
    assert _set_cookie(without, SESSION_COOKIE) is None
    assert kept is not None
    assert done.status_code == 204
    assert done.content == b""
    assert _deletes_session_cookie(done)
    assert await api.auth.session_for_logout(session.session_id) is None
    # The provider's session ended too.
    assert await api.idp.refresh(stored.tokens.refresh_token) is None


async def test_logout_takes_the_csrf_form_field_and_ignores_session_age(api: ApiSetup) -> None:
    session = await _session(api)
    api.setup.clock.current += timedelta(days=2)
    api.idp.disable(ALICE)
    async with client_for(api.authenticating_app()) as client:
        done = await client.post(
            "/auth/logout", headers=_cookie(session), data={"csrf_token": session.csrf_token}
        )

    assert done.status_code == 204
    assert await api.auth.session_for_logout(session.session_id) is None


async def test_logout_without_a_session_is_a_no_op(api: ApiSetup) -> None:
    stale = {"Cookie": f"{SESSION_COOKIE}=no-such-session"}
    async with client_for(api.authenticating_app()) as client:
        no_cookie = await client.post("/auth/logout")
        unknown = await client.post("/auth/logout", headers=stale)
        get = await client.get("/auth/logout", headers=stale)

    assert no_cookie.status_code == 204
    # A cross-site POST carries no cookie; its answer must not delete one (ruling R13).
    assert _set_cookie(no_cookie, SESSION_COOKIE) is None
    assert unknown.status_code == 204
    assert _deletes_session_cookie(unknown)
    assert get.status_code == 405


async def test_logout_logs_when_the_provider_does_not_end_the_session(
    api: ApiSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    session = await _session(api)
    api.idp.unreachable = True
    headers = {**_cookie(session), CSRF_HEADER: session.csrf_token}
    async with client_for(api.authenticating_app()) as client:
        response = await client.post("/auth/logout", headers=headers)

    assert response.status_code == 204
    assert _deletes_session_cookie(response)
    assert await api.auth.session_for_logout(session.session_id) is None
    output = capsys.readouterr().err
    assert _error_kinds(output) == ["auth:idp_unavailable"]
    assert ALICE not in output
    assert session.session_id not in output


async def test_successful_logout_logs_nothing(
    api: ApiSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    session = await _session(api)
    headers = {**_cookie(session), CSRF_HEADER: session.csrf_token}
    async with client_for(api.authenticating_app()) as client:
        response = await client.post("/auth/logout", headers=headers)

    assert response.status_code == 204
    assert _error_kinds(capsys.readouterr().err) == []


# --- The session's CSRF token, whatever the approval (ruling R26) -------------------


@pytest.mark.parametrize("revoked", [False, True], ids=["never approved", "revoked"])
async def test_unapproved_user_fetches_the_token_and_logs_out(api: ApiSetup, revoked: bool) -> None:
    api.idp.add_user(ALICE, roles=(ROLE,) if revoked else ())
    session = await api.auth.start_session(api.idp.login(ALICE), ALICE, None)
    stored = await api.auth.session_for_logout(session.session_id)
    assert stored is not None
    if revoked:
        api.idp.revoke(ALICE, ROLE)
    async with client_for(api.authenticating_app()) as client:
        refused = await client.get("/account/session", headers=_cookie(session))
        fetched = await client.get("/auth/session", headers=_cookie(session))
        done = await client.post(
            "/auth/logout",
            headers={**_cookie(session), CSRF_HEADER: fetched.json()["csrf_token"]},
        )

    assert refused.status_code == 403
    assert fetched.status_code == 200
    assert fetched.json() == {"csrf_token": session.csrf_token}
    assert fetched.headers["cache-control"] == "no-store"
    assert _set_cookie(fetched, SESSION_COOKIE) is None
    assert done.status_code == 204
    assert await api.auth.session_for_logout(session.session_id) is None
    # The provider's session ended too.
    assert await api.idp.refresh(stored.tokens.refresh_token) is None


async def test_session_token_ignores_age_and_is_no_activity(api: ApiSetup) -> None:
    session = await _session(api)
    before = await api.auth.session_for_logout(session.session_id)
    api.setup.clock.current += timedelta(days=2)
    async with client_for(api.authenticating_app()) as client:
        fetched = await client.get("/auth/session", headers=_cookie(session))

    assert fetched.json() == {"csrf_token": session.csrf_token}
    assert await api.auth.session_for_logout(session.session_id) == before


async def test_session_token_401_deletes_only_a_cookie_that_did_not_match(
    api: ApiSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    async with client_for(api.authenticating_app()) as client:
        # A request without the cookie, as a cross-site one arrives (ruling R13).
        without = await client.get("/auth/session")
        empty = await client.get("/auth/session", headers={"Cookie": f"{SESSION_COOKIE}="})
        unknown = await client.get(
            "/auth/session", headers={"Cookie": f"{SESSION_COOKIE}=no-such-session"}
        )

    for response in (without, empty, unknown):
        assert response.status_code == 401
        assert response.json()["title"] == "로그인이 필요함"
    assert without.headers.get_list("set-cookie") == []
    assert empty.headers.get_list("set-cookie") == []
    assert _deletes_session_cookie(unknown)
    assert _error_kinds(capsys.readouterr().err) == [
        "auth:no_credentials",
        "auth:no_credentials",
        "auth:unknown_session",
    ]


async def test_session_token_is_not_limited_per_address(api: ApiSetup) -> None:
    # Like logout, which needs it: a bucket filled by login tries must not stop a
    # logout (ruling R17).
    session = await _session(api)
    services = dataclasses.replace(
        api.services(),
        rate_limits=RateLimits(MemoryStorage(), {"auth": RateLimitItemPerMinute(1)}),
    )
    async with client_for(create_api(services)) as client:
        answers = [await client.get("/auth/session", headers=_cookie(session)) for _ in range(3)]

    assert [response.status_code for response in answers] == [200] * 3


async def test_failed_callback_goes_to_login_error(login: Login) -> None:
    async with login.browser() as browser:
        response = await browser.get("/auth/callback", params={"code": MARKER})

    assert response.status_code == 303
    assert response.headers["location"] == "/login-error"
    assert MARKER not in response.text + response.headers["location"]


async def test_logout_clears_site_data_only_with_the_cookie(api: ApiSetup) -> None:
    session = await _session(api)
    headers = {**_cookie(session), CSRF_HEADER: session.csrf_token}
    stale = {"Cookie": f"{SESSION_COOKIE}=no-such-session"}
    async with client_for(api.authenticating_app()) as client:
        without = await client.post("/auth/logout")
        refused = await client.post("/auth/logout", headers=_cookie(session))
        unknown = await client.post("/auth/logout", headers=stale)
        done = await client.post("/auth/logout", headers=headers)

    assert "clear-site-data" not in without.headers
    assert "clear-site-data" not in refused.headers
    assert unknown.headers["clear-site-data"] == '"cache", "storage"'
    assert done.headers["clear-site-data"] == '"cache", "storage"'
