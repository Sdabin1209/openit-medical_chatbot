"""KeycloakIdentityProvider (phase 5 design §3.1, §6, §7, §15.4, §15.7, §15.10, §15.14).

The `integration` tests run on the deploy realm in a real Keycloak (tests/support/
keycloak.py) and pin what the app relies on: live roles in introspection, revocation
reaching web sessions and API keys at once, key clients, refresh and logout. The other
tests drive the adapter's HTTP handling (admin-token cache, 401 retry, errors) over a
mock transport, since a real Keycloak does not fail on demand.
"""

import asyncio
import json
import secrets
import socket
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio

from openit.adapters.clock import SystemClock
from openit.adapters.keycloak import KeycloakIdentityProvider
from openit.application.api_keys import ApiKeyService
from openit.application.auth import AuthService
from openit.application.errors import NotApproved
from openit.domain.ports import IdentityProviderError
from openit.domain.types import PatientId, StoredApiKey, Tokens
from tests.support.keycloak import (
    AUDIENCE_SCOPE,
    BACKEND_CLIENT_ID,
    PATIENT_ROLE,
    REDIRECT_URI,
    WEB_CLIENT_ID,
    FormBrowser,
    KeycloakRealm,
    callback_code,
    jwt_claims,
    pkce_pair,
)
from tests.support.memory_uow import memory_uow_factory

PASSWORD = "correct horse battery staple"
_TIMEOUT = 10.0

integration = pytest.mark.integration


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


def _web_login(keycloak: KeycloakRealm, username: str, password: str) -> dict[str, Any]:
    """openit-web's token response for a real login: authorization code with PKCE."""
    verifier, challenge = pkce_pair()
    params = {
        "client_id": WEB_CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": "openid",
        "state": secrets.token_urlsafe(16),
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    with FormBrowser(keycloak.url) as browser:
        page = browser.get(keycloak.auth_endpoint, params)
        assert page.status_code == 200, page.text
        sent = browser.submit(page, "kc-form-login", {"username": username, "password": password})
        code = callback_code(browser.settle(sent))
    assert code is not None
    exchanged = httpx.post(
        keycloak.token_endpoint,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": verifier,
        },
        auth=(WEB_CLIENT_ID, keycloak.web_client_secret),
        timeout=_TIMEOUT,
    )
    assert exchanged.status_code == 200, exchanged.text
    body: dict[str, Any] = exchanged.json()
    return body


def _tokens(body: dict[str, Any]) -> Tokens:
    return Tokens(
        access_token=body["access_token"],
        refresh_token=body["refresh_token"],
        id_token=body.get("id_token"),
        access_expires_at=datetime.now(UTC) + timedelta(seconds=body["expires_in"]),
    )


@pytest_asyncio.fixture
async def provider(keycloak: KeycloakRealm) -> AsyncIterator[KeycloakIdentityProvider]:
    idp = KeycloakIdentityProvider(
        keycloak.url,
        keycloak.realm,
        WEB_CLIENT_ID,
        keycloak.web_client_secret,
        BACKEND_CLIENT_ID,
        keycloak.backend_client_secret,
    )
    yield idp
    await idp.close()


def _revoke_patient(keycloak: KeycloakRealm, sub: str) -> None:
    keycloak.admin.delete_realm_roles_of_user(sub, [keycloak.admin.get_realm_role(PATIENT_ROLE)])


# --- Against the real realm ---


@integration
@pytest.mark.asyncio
async def test_introspection_live_roles(
    keycloak: KeycloakRealm, provider: KeycloakIdentityProvider
) -> None:
    username = _name("live")
    sub = keycloak.make_user(username, PASSWORD, roles=(PATIENT_ROLE,))
    token = keycloak.user_token(username, PASSWORD)["access_token"]

    seen = await provider.introspect(token)
    assert seen.active is True
    assert seen.sub == sub
    assert PATIENT_ROLE in seen.roles
    status = await provider.user_status(sub)
    assert status is not None
    assert status.enabled is True
    assert PATIENT_ROLE in status.roles

    _revoke_patient(keycloak, sub)

    # The same, unexpired token: still active, but the roles are the roles now.
    seen = await provider.introspect(token)
    assert seen.active is True
    assert PATIENT_ROLE not in seen.roles
    status = await provider.user_status(sub)
    assert status is not None
    assert PATIENT_ROLE not in status.roles
    # Effective roles: the default composite's roles are there too.
    assert "uma_authorization" in status.roles

    assert await provider.user_status(str(uuid4())) is None
    assert (await provider.introspect("not a token")).active is False


@integration
@pytest.mark.asyncio
async def test_introspection_sub_matches_login_sub(
    keycloak: KeycloakRealm, provider: KeycloakIdentityProvider
) -> None:
    """Task 4 ruling R4: a web session is checked against the sub that logged in, so
    introspection must name it for an openit-web login token."""
    username = _name("websub")
    sub = keycloak.make_user(username, PASSWORD, roles=(PATIENT_ROLE,))
    body = _web_login(keycloak, username, PASSWORD)

    seen = await provider.introspect(body["access_token"])
    assert seen.active is True
    assert seen.sub == sub
    assert seen.client_id == WEB_CLIENT_ID
    assert PATIENT_ROLE in seen.roles


@integration
@pytest.mark.asyncio
async def test_role_removal_blocks_web_and_key_at_once(
    keycloak: KeycloakRealm, provider: KeycloakIdentityProvider
) -> None:
    username = _name("both")
    sub = keycloak.make_user(username, PASSWORD, roles=(PATIENT_ROLE,))
    uow_factory = memory_uow_factory()
    clock = SystemClock()
    auth = AuthService(uow_factory, provider, clock)
    keys = ApiKeyService(uow_factory, provider, clock)

    web = await auth.start_session(_tokens(_web_login(keycloak, username, PASSWORD)), sub, None)
    issued = await keys.issue(PatientId(sub), "laptop")
    try:
        key_token = keycloak.client_token(issued.client_id, issued.secret)["access_token"]
        assert (await auth.authenticate_session(web.session_id)).patient == sub
        assert await auth.authenticate_bearer(key_token) == sub

        _revoke_patient(keycloak, sub)

        with pytest.raises(NotApproved):
            await auth.authenticate_session(web.session_id)
        with pytest.raises(NotApproved):
            await auth.authenticate_bearer(key_token)
    finally:
        await keys.revoke(PatientId(sub), issued.client_id)


@integration
@pytest.mark.asyncio
async def test_disable_user_makes_tokens_inactive(
    keycloak: KeycloakRealm, provider: KeycloakIdentityProvider
) -> None:
    username = _name("disable")
    sub = keycloak.make_user(username, PASSWORD, roles=(PATIENT_ROLE,))
    user_token = keycloak.user_token(username, PASSWORD)["access_token"]
    web_token = _web_login(keycloak, username, PASSWORD)["access_token"]
    assert (await provider.introspect(user_token)).active is True

    keycloak.admin.update_user(sub, {"enabled": False})

    assert (await provider.introspect(user_token)).active is False
    assert (await provider.introspect(web_token)).active is False
    status = await provider.user_status(sub)
    assert status is not None
    assert status.enabled is False


@integration
@pytest.mark.asyncio
async def test_key_client_create_use_delete(
    keycloak: KeycloakRealm, provider: KeycloakIdentityProvider
) -> None:
    owner = keycloak.make_user(_name("owner"), PASSWORD, roles=(PATIENT_ROLE,))
    label = "home server"

    created = await provider.create_key_client(owner, label)
    try:
        assert created.client_id.startswith("key-")
        stored = keycloak.admin.get_client(created.client_uuid)
        assert stored["clientId"] == created.client_id
        # Ruling R8: ownership and label live only in our table, not at Keycloak.
        assert stored["name"] == created.client_id
        assert label not in json.dumps(stored)
        assert "openit.owner_sub" not in stored.get("attributes", {})
        assert owner not in json.dumps(stored)
        assert stored["serviceAccountsEnabled"] is True
        assert stored["standardFlowEnabled"] is False
        assert stored["directAccessGrantsEnabled"] is False
        assert stored["publicClient"] is False
        assert (created.client_id, created.client_uuid) in await provider.list_key_clients()
        # ASVS 10.4.11: the audience scope and nothing else.
        assert stored["fullScopeAllowed"] is False
        assert stored["defaultClientScopes"] == [AUDIENCE_SCOPE]
        assert stored["optionalClientScopes"] == []

        token = keycloak.client_token(created.client_id, created.secret)["access_token"]
        claims = jwt_claims(token)
        # No roles, account audience, profile, email, client address or other claim.
        assert set(claims) == {"aud", "azp", "exp", "iat", "iss", "jti", "scope", "sub", "typ"}
        assert claims["aud"] == BACKEND_CLIENT_ID
        assert claims["scope"] == ""
        seen = await provider.introspect(token)
        assert seen.active is True
        assert seen.client_id == created.client_id
        assert seen.roles == frozenset()
        # And the key cannot ask for more.
        for scope in ("roles", "profile", "email", "offline_access"):
            refused = httpx.post(
                keycloak.token_endpoint,
                data={"grant_type": "client_credentials", "scope": scope},
                auth=(created.client_id, created.secret),
                timeout=_TIMEOUT,
            )
            assert refused.status_code == 400, scope
            assert refused.json()["error"] == "invalid_scope"
    finally:
        await provider.delete_client(created.client_uuid)

    assert (await provider.introspect(token)).active is False
    assert all(uuid != created.client_uuid for _, uuid in await provider.list_key_clients())
    # Deleting an unknown client counts as deleted.
    await provider.delete_client(created.client_uuid)


@integration
@pytest.mark.asyncio
async def test_list_key_clients_pages_and_keeps_only_key_clients(
    keycloak: KeycloakRealm,
) -> None:
    idp = KeycloakIdentityProvider(
        keycloak.url,
        keycloak.realm,
        WEB_CLIENT_ID,
        keycloak.web_client_secret,
        BACKEND_CLIENT_ID,
        keycloak.backend_client_secret,
        page_size=2,
    )
    owner = keycloak.make_user(_name("pager"), PASSWORD)
    # A client whose clientId has "key-" inside but not at the start.
    other_uuid = keycloak.admin.create_client({"clientId": _name("not-key-"), "enabled": False})
    created = [await idp.create_key_client(owner, f"key {n}") for n in range(3)]
    try:
        listed = await idp.list_key_clients()
        for key in created:
            assert (key.client_id, key.client_uuid) in listed
        assert all(client_id.startswith("key-") for client_id, _ in listed)
        assert all(uuid != other_uuid for _, uuid in listed)
    finally:
        for key in created:
            await idp.delete_client(key.client_uuid)
        keycloak.admin.delete_client(other_uuid)
        await idp.close()


@integration
@pytest.mark.asyncio
async def test_refresh_and_end_session(
    keycloak: KeycloakRealm, provider: KeycloakIdentityProvider
) -> None:
    username = _name("refresh")
    sub = keycloak.make_user(username, PASSWORD, roles=(PATIENT_ROLE,))
    body = _web_login(keycloak, username, PASSWORD)

    before = datetime.now(UTC)
    refreshed = await provider.refresh(body["refresh_token"])
    assert refreshed is not None
    assert refreshed.access_token != body["access_token"]
    assert refreshed.id_token is not None
    # Access tokens live 300 s; the adapter keeps a 10 s margin.
    lifetime = refreshed.access_expires_at - before
    assert timedelta(seconds=280) <= lifetime <= timedelta(seconds=291)
    seen = await provider.introspect(refreshed.access_token)
    assert seen.active is True
    assert seen.sub == sub

    await provider.end_session(refreshed.refresh_token)

    assert await provider.refresh(refreshed.refresh_token) is None
    assert await provider.refresh(body["refresh_token"]) is None
    assert (await provider.introspect(refreshed.access_token)).active is False
    # Ending a session that has already ended is done, not an error.
    await provider.end_session(refreshed.refresh_token)
    # A refresh token that is not one is refused, not an error.
    assert await provider.refresh("not a refresh token") is None


@integration
@pytest.mark.asyncio
async def test_end_session_with_a_spent_refresh_token_ends_it(
    keycloak: KeycloakRealm, provider: KeycloakIdentityProvider
) -> None:
    """Refresh tokens rotate, and a logout does not take the session's refresh lock, so
    it may send the token a refresh has just spent. The login still ends."""
    username = _name("spent")
    keycloak.make_user(username, PASSWORD, roles=(PATIENT_ROLE,))
    body = _web_login(keycloak, username, PASSWORD)
    refreshed = await provider.refresh(body["refresh_token"])
    assert refreshed is not None
    assert refreshed.refresh_token != body["refresh_token"]

    await provider.end_session(body["refresh_token"])

    assert (await provider.introspect(refreshed.access_token)).active is False
    assert await provider.refresh(refreshed.refresh_token) is None


@integration
@pytest.mark.asyncio
async def test_ping_answers_true(provider: KeycloakIdentityProvider) -> None:
    assert await provider.ping() is True


def _closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


@integration
@pytest.mark.asyncio
async def test_unreachable_is_identity_provider_error() -> None:
    secret = secrets.token_urlsafe(16)
    idp = KeycloakIdentityProvider(
        f"http://127.0.0.1:{_closed_port()}",
        "openit",
        WEB_CLIENT_ID,
        secret,
        BACKEND_CLIENT_ID,
        secret,
        timeout=1.0,
    )
    sub = str(uuid4())
    calls: list[Callable[[], Any]] = [
        lambda: idp.introspect("a-token"),
        lambda: idp.user_status(sub),
        lambda: idp.create_key_client(sub, "label"),
        lambda: idp.delete_client(sub),
        idp.list_key_clients,
        lambda: idp.refresh("a-refresh-token"),
        lambda: idp.end_session("a-refresh-token"),
    ]
    try:
        for call in calls:
            with pytest.raises(IdentityProviderError) as raised:
                await call()
            message = str(raised.value)
            for private in (secret, sub, "a-token", "a-refresh-token"):
                assert private not in message
        assert await idp.ping() is False
    finally:
        await idp.close()


# --- HTTP handling, over a mock transport ---

_BASE = "http://kc.test"
_ADMIN = f"{_BASE}/admin/realms/openit"
_TOKEN = f"{_BASE}/realms/openit/protocol/openid-connect/token"
_BACKEND_SECRET = "backend-secret-value"


class _Keycloak:
    """Answers the adapter's requests from a handler per path; counts admin tokens."""

    def __init__(self, admin: Callable[[httpx.Request], httpx.Response]) -> None:
        self.admin = admin
        self.tokens_issued = 0
        self.expires_in = 300
        self.token_delay = 0.0

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/protocol/openid-connect/token"):
            await asyncio.sleep(self.token_delay)
            self.tokens_issued += 1
            return httpx.Response(
                200,
                json={
                    "access_token": f"admin-token-{self.tokens_issued}",
                    "expires_in": self.expires_in,
                },
            )
        return self.admin(request)


def _user(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/composite"):
        return httpx.Response(200, json=[{"name": PATIENT_ROLE}])
    return httpx.Response(200, json={"enabled": True})


def _mock_provider(server: _Keycloak) -> tuple[KeycloakIdentityProvider, httpx.AsyncClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(server))
    idp = KeycloakIdentityProvider(
        _BASE, "openit", WEB_CLIENT_ID, "web-secret-value", BACKEND_CLIENT_ID, _BACKEND_SECRET,
        http=http,
    )  # fmt: skip
    return idp, http


@pytest.mark.asyncio
async def test_admin_token_is_reused_until_near_expiry() -> None:
    server = _Keycloak(_user)
    idp, http = _mock_provider(server)
    async with http:
        await idp.user_status("u1")
        await idp.user_status("u2")
    assert server.tokens_issued == 1

    # A token with 30 s or less left is not reused: each of the four Admin REST calls
    # (two per user_status) fetches its own.
    short = _Keycloak(_user)
    short.expires_in = 30
    idp, http = _mock_provider(short)
    async with http:
        await idp.user_status("u1")
        await idp.user_status("u2")
    assert short.tokens_issued == 4


@pytest.mark.asyncio
async def test_concurrent_calls_fetch_one_admin_token() -> None:
    server = _Keycloak(_user)
    server.token_delay = 0.05
    idp, http = _mock_provider(server)
    async with http:
        await asyncio.gather(*(idp.user_status(f"u{n}") for n in range(5)))
    assert server.tokens_issued == 1


@pytest.mark.asyncio
async def test_admin_401_refetches_the_token_once() -> None:
    seen: list[str] = []

    def stale_first(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["authorization"])
        if request.headers["authorization"] == "Bearer admin-token-1":
            return httpx.Response(401)
        return _user(request)

    server = _Keycloak(stale_first)
    idp, http = _mock_provider(server)
    async with http:
        status = await idp.user_status("u1")
    assert status is not None
    assert status.roles == {PATIENT_ROLE}
    assert server.tokens_issued == 2
    assert seen[:2] == ["Bearer admin-token-1", "Bearer admin-token-2"]


@pytest.mark.asyncio
async def test_admin_401_twice_is_an_error() -> None:
    server = _Keycloak(lambda request: httpx.Response(401))
    idp, http = _mock_provider(server)
    async with http:
        with pytest.raises(IdentityProviderError):
            await idp.user_status("u1")
    assert server.tokens_issued == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answer",
    [
        lambda request: httpx.Response(503, text="admin-token-1 u1 backend-secret-value"),
        lambda request: httpx.Response(500, json={"error": "unknown_error"}),
        lambda request: httpx.Response(403),
        lambda request: httpx.Response(200, text="not json"),
    ],
)
async def test_server_errors_are_identity_provider_errors(
    answer: Callable[[httpx.Request], httpx.Response],
) -> None:
    idp, http = _mock_provider(_Keycloak(answer))
    async with http:
        with pytest.raises(IdentityProviderError) as raised:
            await idp.user_status("u1")
    message = str(raised.value)
    for private in ("admin-token", "u1", _BACKEND_SECRET):
        assert private not in message


def _no_roles_path(request: httpx.Request) -> httpx.Response:
    """The user is there; its role mappings are not."""
    if request.url.path.endswith("/composite"):
        return httpx.Response(404)
    if request.url.path.endswith("/clients"):
        return httpx.Response(200, json=[])
    return httpx.Response(200, json={"enabled": True})


@pytest.mark.asyncio
async def test_unknown_user_is_none() -> None:
    idp, http = _mock_provider(_Keycloak(lambda request: httpx.Response(404)))
    async with http:
        assert await idp.user_status("u1") is None


@pytest.mark.asyncio
async def test_role_mappings_404_for_a_known_user_raises() -> None:
    idp, http = _mock_provider(_Keycloak(_no_roles_path))
    async with http:
        with pytest.raises(IdentityProviderError):
            await idp.user_status("u1")


def _wrong_realm(request: httpx.Request) -> httpx.Response:
    return httpx.Response(404, json={"error": "Realm does not exist"})


@pytest.mark.asyncio
@pytest.mark.parametrize("rows", [1, 5])
@pytest.mark.parametrize(
    "keycloak_answers",
    [
        # The token endpoint works, everything under /admin is 404.
        _Keycloak(lambda request: httpx.Response(404)),
        _Keycloak(_no_roles_path),
        _wrong_realm,
    ],
    ids=["admin surface 404", "role mappings 404", "wrong realm"],
)
async def test_cleanup_keeps_every_key_row_on_a_404(
    keycloak_answers: Callable[[httpx.Request], Any], rows: int
) -> None:
    deleted: list[str] = []

    async def answer(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            deleted.append(request.url.path)
        response = keycloak_answers(request)
        if asyncio.iscoroutine(response):
            response = await response
        return cast(httpx.Response, response)

    factory = memory_uow_factory()
    async with factory() as uow:
        for number in range(rows):
            key = StoredApiKey(
                client_id=f"key-{number}",
                client_uuid=f"uuid-{number}",
                owner_sub=f"sub-{number}",
                label="kept",
                created_at=datetime.now(UTC),
            )
            assert await uow.api_keys.add_if_under_limit(key, 5)
        await uow.commit()
    http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    idp = KeycloakIdentityProvider(
        _BASE, "openit", WEB_CLIENT_ID, "w", BACKEND_CLIENT_ID, "b", http=http
    )
    async with http:
        assert await ApiKeyService(factory, idp, SystemClock()).cleanup() == 0

    async with factory() as uow:
        assert len(await uow.api_keys.all()) == rows
    assert deleted == []


@pytest.mark.asyncio
async def test_timeout_is_an_identity_provider_error_and_ping_false() -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(slow))
    idp = KeycloakIdentityProvider(
        _BASE, "openit", WEB_CLIENT_ID, "w", BACKEND_CLIENT_ID, "b", http=http
    )
    async with http:
        with pytest.raises(IdentityProviderError):
            await idp.introspect("t")
        assert await idp.ping() is False


@pytest.mark.asyncio
async def test_close_leaves_a_passed_client_open() -> None:
    server = _Keycloak(_user)
    idp, http = _mock_provider(server)
    await idp.close()
    assert not http.is_closed
    await http.aclose()


@pytest.mark.asyncio
async def test_create_key_client_body_and_compensation() -> None:
    sent: list[tuple[str, str, Any]] = []

    def admin(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        sent.append((request.method, request.url.path, body))
        if request.method == "POST" and request.url.path.endswith("/clients"):
            return httpx.Response(201, headers={"Location": f"{_ADMIN}/clients/the-uuid"})
        if request.url.path.endswith("/client-scopes"):
            return httpx.Response(200, json=[{"id": "other", "name": "roles"}])
        return httpx.Response(204)

    idp, http = _mock_provider(_Keycloak(admin))
    async with http:
        # The realm has no audience scope: the new client is deleted again.
        with pytest.raises(IdentityProviderError):
            await idp.create_key_client("owner-sub", "label")
    method, path, body = sent[0]
    assert (method, path) == ("POST", "/admin/realms/openit/clients")
    assert "protocolMappers" not in body
    assert body["fullScopeAllowed"] is False
    assert body["defaultClientScopes"] == []
    assert body["optionalClientScopes"] == []
    assert body["clientId"].startswith("key-")
    assert body["name"] == body["clientId"]
    assert "label" not in json.dumps(body)
    assert "owner-sub" not in json.dumps(body)
    assert ("DELETE", "/admin/realms/openit/clients/the-uuid", None) in sent


@pytest.mark.asyncio
@pytest.mark.parametrize("realm_has_service_account", [True, False])
async def test_create_key_client_leaves_only_the_audience_scope(
    realm_has_service_account: bool,
) -> None:
    """Keycloak adds `service_account` (client address claims) to a client with service
    accounts; the adapter takes it off again."""
    sent: list[tuple[str, str]] = []
    scopes = [{"id": "aud-id", "name": AUDIENCE_SCOPE}]
    if realm_has_service_account:
        scopes.append({"id": "sa-id", "name": "service_account"})

    def admin(request: httpx.Request) -> httpx.Response:
        sent.append((request.method, request.url.path.removeprefix("/admin/realms/openit")))
        if request.method == "POST":
            return httpx.Response(201, headers={"Location": f"{_ADMIN}/clients/the-uuid"})
        if request.url.path.endswith("/client-scopes"):
            return httpx.Response(200, json=scopes)
        if request.url.path.endswith("/client-secret"):
            return httpx.Response(200, json={"value": "the-secret"})
        return httpx.Response(204)

    idp, http = _mock_provider(_Keycloak(admin))
    async with http:
        created = await idp.create_key_client("owner-sub", "label")

    assert created.secret == "the-secret"
    removed = [path for method, path in sent if method == "DELETE"]
    expected = ["/clients/the-uuid/default-client-scopes/sa-id"]
    assert removed == (expected if realm_has_service_account else [])
    assert ("PUT", "/clients/the-uuid/default-client-scopes/aud-id") in sent


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body"),
    [
        (204, None),
        (400, {"error": "invalid_grant", "error_description": "Session not active"}),
    ],
)
async def test_end_session_done_on_204_or_ended_session(status: int, body: Any) -> None:
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(status, json=body))
    )
    idp = KeycloakIdentityProvider(
        _BASE, "openit", WEB_CLIENT_ID, "w", BACKEND_CLIENT_ID, "b", http=http
    )
    async with http:
        await idp.end_session("a-refresh-token")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body"),
    [
        (400, {"error": "invalid_request", "error_description": "a-refresh-token"}),
        (400, None),
        (401, {"error": "unauthorized_client"}),
    ],
)
async def test_end_session_raises_on_unexpected_answers(status: int, body: Any) -> None:
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(status, json=body))
    )
    idp = KeycloakIdentityProvider(
        _BASE, "openit", WEB_CLIENT_ID, "w", BACKEND_CLIENT_ID, "b", http=http
    )
    async with http:
        with pytest.raises(IdentityProviderError) as raised:
            await idp.end_session("a-refresh-token")
    assert str(raised.value) == "the identity provider gave an unusable answer: logout"
