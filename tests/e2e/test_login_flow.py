"""Login to turn, and who may reach what, on real containers (phase 5 design §13).

The real app from `create_app` runs over ASGI, through its lifespan, against a real
Keycloak with the deploy realm, a PostgreSQL container and two fake OpenAI-compatible
servers standing in for vLLM A and B. Nothing of the app is swapped.

The app is served as the realm's own public address, so the realm is used as deployed:
Keycloak redirects the browser to `<that address>/auth/callback`, and the test hands
that URL to the app. Being https, httpx keeps the app's `Secure` `__Host-` cookies.
Keycloak itself is plain http here, so its pages go through `FormBrowser`, which
carries Keycloak's `Secure` cookies by hand.
"""

import asyncio
import hashlib
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import create_async_engine

from openit.adapters.db.migrate import upgrade_to_head
from openit.adapters.db.unit_of_work import sql_uow_factory
from openit.domain.ports import UnitOfWorkFactory
from openit.interfaces.api.app import create_app
from openit.interfaces.api.auth import CSRF_HEADER, SESSION_COOKIE
from openit.interfaces.settings import AppSettings
from tests.domain.turn.fakes import NATIONAL_DIR
from tests.domain.turn.scripts import REPLY_TOKENS
from tests.e2e.test_model_free_flow import PROMPTS_DIR, _events
from tests.support.fake_openai import FakeOpenAIServer, FakeReply
from tests.support.keycloak import (
    PATIENT_ROLE,
    PUBLIC_BASE_URL,
    REDIRECT_URI,
    FormBrowser,
    KeycloakRealm,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

PASSWORD = "correct horse battery staple"
# The 403 for "not approved"; a CSRF refusal is also 403 but says something else.
NOT_APPROVED = "이 기능을 쓸 권한이 없습니다."


@dataclass(frozen=True)
class Service:
    """The running app and what stands around it."""

    app: FastAPI
    keycloak: KeycloakRealm
    database: UnitOfWorkFactory
    counselor: FakeOpenAIServer

    def client(self) -> httpx.AsyncClient:
        """One user agent on the app, with its own cookies; redirects are not followed."""
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url=PUBLIC_BASE_URL,
            follow_redirects=False,
        )

    def user(self, *, approved: bool) -> tuple[str, str]:
        """A new Keycloak user; `(username, sub)`."""
        username = f"flow-{uuid4().hex[:12]}"
        roles = [PATIENT_ROLE] if approved else []
        return username, self.keycloak.make_user(username, PASSWORD, roles)

    def revoke_approval(self, sub: str) -> None:
        self.keycloak.admin.delete_realm_roles_of_user(
            sub, [self.keycloak.admin.get_realm_role(PATIENT_ROLE)]
        )


@asynccontextmanager
async def _service(database_url: str, keycloak: KeycloakRealm) -> AsyncIterator[Service]:
    await upgrade_to_head(database_url)
    engine = create_async_engine(database_url)
    try:
        async with FakeOpenAIServer() as a, FakeOpenAIServer() as b:
            settings = AppSettings(
                _env_file=None,  # type: ignore[call-arg]
                database_url=database_url,
                questionnaire_dir=NATIONAL_DIR,
                prompts_dir=PROMPTS_DIR,
                vllm_a_url=a.base_url,
                vllm_b_url=b.base_url,
                keycloak_public_url=keycloak.url,
                keycloak_internal_url=keycloak.url,
                web_client_secret=SecretStr(keycloak.web_client_secret),
                backend_client_secret=SecretStr(keycloak.backend_client_secret),
                public_base_url=PUBLIC_BASE_URL,
                session_secret=SecretStr(secrets.token_urlsafe(32)),
            )
            app = create_app(settings)
            async with app.router.lifespan_context(app):
                yield Service(app, keycloak, sql_uow_factory(engine), b)
    finally:
        await engine.dispose()


def _submit_login_form(keycloak: KeycloakRealm, authorize_url: str, username: str) -> str:
    """Keycloak's part of the browser flow: open its page, fill in the form, and return
    where it sends the browser."""
    with FormBrowser(keycloak.url) as pages:
        page = pages.get(authorize_url)
        assert page.status_code == 200, page.text
        sent = pages.settle(
            pages.submit(page, "kc-form-login", {"username": username, "password": PASSWORD})
        )
    assert sent.is_redirect, sent.text
    return str(sent.headers["location"])


async def _log_in(service: Service, browser: httpx.AsyncClient, username: str) -> None:
    """`/auth/login`, Keycloak's login form, `/auth/callback`, then the session cookie."""
    start = await browser.get("/auth/login")
    assert start.status_code == 302, start.text
    authorize_url = start.headers["location"]
    assert authorize_url.startswith(service.keycloak.auth_endpoint)
    callback = await asyncio.to_thread(
        _submit_login_form, service.keycloak, authorize_url, username
    )
    assert callback.startswith(REDIRECT_URI + "?")

    done = await browser.get(callback)

    assert done.status_code == 303, done.text
    assert done.headers["location"] == "/"
    [cookie] = [
        header
        for header in done.headers.get_list("set-cookie")
        if header.startswith(SESSION_COOKIE + "=")
    ]
    assert {"httponly", "secure", "samesite=lax", "path=/"} <= {
        part.strip().lower() for part in cookie.split(";")[1:]
    }
    assert browser.cookies[SESSION_COOKIE]


async def _csrf(browser: httpx.AsyncClient) -> dict[str, str]:
    response = await browser.get("/account/session")
    assert response.status_code == 200, response.text
    return {CSRF_HEADER: response.json()["csrf_token"]}


async def _issue_key(browser: httpx.AsyncClient, csrf: dict[str, str]) -> dict[str, Any]:
    response = await browser.post("/account/api-keys", json={"label": "flow"}, headers=csrf)
    assert response.status_code == 201, response.text
    key: dict[str, Any] = response.json()
    return key


async def _bearer(keycloak: KeycloakRealm, key: dict[str, Any]) -> dict[str, str]:
    """What an API user does: a Keycloak token for the key, by client credentials."""
    token = await asyncio.to_thread(keycloak.client_token, key["client_id"], key["secret"])
    return {"Authorization": f"Bearer {token['access_token']}"}


async def _new_session(api: httpx.AsyncClient, bearer: dict[str, str]) -> str:
    response = await api.post("/api/v1/sessions", headers=bearer)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def test_web_login_to_api_key_to_turn(postgres_url: str, keycloak: KeycloakRealm) -> None:
    async with (
        _service(postgres_url, keycloak) as service,
        service.client() as browser,
        service.client() as api,
    ):
        # 1 and 2: a new user, whom the admin approves.
        username, sub = service.user(approved=False)
        keycloak.admin.assign_realm_roles(sub, [keycloak.admin.get_realm_role(PATIENT_ROLE)])

        # 3: the web login.
        await _log_in(service, browser, username)
        session_cookie = browser.cookies[SESSION_COOKIE]

        # 4: the CSRF token, then an API key.
        csrf = await _csrf(browser)
        key = await _issue_key(browser, csrf)

        # 5: the key's token starts a questionnaire and takes the first turn.
        bearer = await _bearer(keycloak, key)
        session_id = await _new_session(api, bearer)
        service.counselor.queue(FakeReply(chunks=list(REPLY_TOKENS)))
        turn = await api.post(f"/api/v1/sessions/{session_id}/turns", json={}, headers=bearer)
        assert turn.status_code == 200, turn.text
        final = _events(turn.text)[-1]
        assert final.name == "done", turn.text
        assert final.data["reply"] == "".join(REPLY_TOKENS)
        async with service.database() as uow:
            stored = await uow.sessions.get(UUID(session_id))
        # The questionnaire belongs to the web user, not to the key's own subject.
        assert stored is not None
        assert stored.owner_id == sub

        # 6: the role is revoked; the live session and token are both refused at once.
        service.revoke_approval(sub)
        web = await browser.get("/account/api-keys")
        read = await api.get("/api/v1/sessions", headers=bearer)
        another_turn = await api.post(
            f"/api/v1/sessions/{session_id}/turns", json={"utterance": "네"}, headers=bearer
        )
        for refused in (web, read, another_turn):
            assert refused.status_code == 403, refused.text
            assert refused.json()["detail"] == NOT_APPROVED

        # 7: the revoked user can still log out, which ends our session and Keycloak's.
        assert keycloak.admin.get_sessions(sub) != []
        out = await browser.post("/auth/logout", headers=csrf)
        assert out.status_code == 204, out.text
        assert SESSION_COOKIE not in browser.cookies
        assert keycloak.admin.get_sessions(sub) == []
        # The old cookie, kept and sent again, opens nothing.
        replayed = await api.get(
            "/account/session", headers={"Cookie": f"{SESSION_COOKIE}={session_cookie}"}
        )
        assert replayed.status_code == 401, replayed.text


# The status of every protected route for: no credential; another approved patient; a
# patient whose approval was revoked; and a user who was never approved.
#
# - "another" and "never" aim at the owner's questionnaire and key; "revoked" at their
#   own, made while still approved.
# - A never-approved user cannot have an API key, so what they can present to `/api/v1`
#   is their own Keycloak token, which is no API credential: 401.
ACTORS = ("none", "another", "revoked", "never")
EXPECTED: dict[tuple[str, str], tuple[int, int, int, int]] = {
    ("POST", "/api/v1/sessions"): (401, 201, 403, 401),
    ("GET", "/api/v1/sessions"): (401, 200, 403, 401),
    ("GET", "/api/v1/sessions/{session_id}"): (401, 404, 403, 401),
    ("DELETE", "/api/v1/sessions/{session_id}"): (401, 404, 403, 401),
    ("GET", "/api/v1/sessions/{session_id}/questionnaire"): (401, 404, 403, 401),
    ("GET", "/api/v1/sessions/{session_id}/messages"): (401, 404, 403, 401),
    ("POST", "/api/v1/sessions/{session_id}/turns"): (401, 404, 403, 401),
    ("GET", "/account/session"): (401, 200, 403, 403),
    ("POST", "/account/api-keys"): (401, 201, 403, 403),
    ("GET", "/account/api-keys"): (401, 200, 403, 403),
    ("DELETE", "/account/api-keys/{client_id}"): (401, 404, 403, 403),
}
_BODIES: dict[tuple[str, str], dict[str, str]] = {
    ("POST", "/api/v1/sessions/{session_id}/turns"): {},
    ("POST", "/account/api-keys"): {"label": "matrix"},
}


def _protected_routes(app: FastAPI) -> set[tuple[str, str]]:
    """Every `(method, path)` under `/api/v1` and `/account`, as the app routes them."""
    return {
        (method, route.path)
        for route in iter_route_contexts(app.routes)
        if route.path and route.path.startswith(("/api/v1", "/account"))
        for method in route.methods or {"(any)"}
    }


@dataclass(frozen=True)
class Actor:
    """One caller: their browser and the headers for each kind of route, and the
    questionnaire and key they aim at."""

    browser: httpx.AsyncClient
    api: httpx.AsyncClient
    bearer: dict[str, str]
    csrf: dict[str, str]
    session_id: str
    client_id: str

    async def call(self, method: str, template: str) -> httpx.Response:
        path = template.format(session_id=self.session_id, client_id=self.client_id)
        body = _BODIES.get((method, template))
        if template.startswith("/api/v1"):
            return await self.api.request(method, path, json=body, headers=self.bearer)
        return await self.browser.request(method, path, json=body, headers=self.csrf)


async def test_authorization_matrix(postgres_url: str, keycloak: KeycloakRealm) -> None:
    async with (
        _service(postgres_url, keycloak) as service,
        service.client() as api,
        service.client() as anonymous,
        service.client() as owner_browser,
        service.client() as another_browser,
        service.client() as revoked_browser,
        service.client() as never_browser,
    ):
        assert _protected_routes(service.app) == set(EXPECTED), "a route has no expected row"

        async def approved(
            browser: httpx.AsyncClient,
        ) -> tuple[str, dict[str, str], dict[str, Any], dict[str, str]]:
            username, sub = service.user(approved=True)
            await _log_in(service, browser, username)
            csrf = await _csrf(browser)
            key = await _issue_key(browser, csrf)
            return sub, csrf, key, await _bearer(keycloak, key)

        _, _, owner_key, owner_bearer = await approved(owner_browser)
        owner_session = await _new_session(api, owner_bearer)
        _, another_csrf, _, another_bearer = await approved(another_browser)
        revoked_sub, revoked_csrf, revoked_key, revoked_bearer = await approved(revoked_browser)
        revoked_session = await _new_session(api, revoked_bearer)
        service.revoke_approval(revoked_sub)

        never_name, _ = service.user(approved=False)
        await _log_in(service, never_browser, never_name)
        never_token = await asyncio.to_thread(keycloak.user_token, never_name, PASSWORD)
        # No route gives an unapproved user the CSRF token, so it is read from the
        # stored session: their 403 must be about approval, not about CSRF.
        cookie = never_browser.cookies[SESSION_COOKIE]
        async with service.database() as uow:
            stored = await uow.web_sessions.get(hashlib.sha256(cookie.encode()).hexdigest())
        assert stored is not None

        owner_client = owner_key["client_id"]
        never_bearer = {"Authorization": f"Bearer {never_token['access_token']}"}
        never_csrf = {CSRF_HEADER: stored.csrf_token}
        actors = {
            "none": Actor(anonymous, api, {}, {}, owner_session, owner_client),
            "another": Actor(
                another_browser, api, another_bearer, another_csrf, owner_session, owner_client
            ),
            "revoked": Actor(
                revoked_browser,
                api,
                revoked_bearer,
                revoked_csrf,
                revoked_session,
                revoked_key["client_id"],
            ),
            "never": Actor(
                never_browser, api, never_bearer, never_csrf, owner_session, owner_client
            ),
        }
        got: dict[tuple[str, str], list[int]] = {}
        for method, template in EXPECTED:
            for name in ACTORS:
                response = await actors[name].call(method, template)
                got.setdefault((method, template), []).append(response.status_code)
                if response.status_code == 403:
                    assert response.json()["detail"] == NOT_APPROVED, (name, method, template)
                # Nothing of the owner's ever shows to anyone else.
                assert owner_session not in response.text, (name, method, template)
                assert owner_key["client_id"] not in response.text, (name, method, template)

        assert {route: tuple(statuses) for route, statuses in got.items()} == EXPECTED

        # The refused deletes removed nothing of the owner's.
        kept = await api.get(f"/api/v1/sessions/{owner_session}", headers=owner_bearer)
        assert kept.status_code == 200, kept.text
        keys = await owner_browser.get("/account/api-keys")
        assert [key["client_id"] for key in keys.json()] == [owner_key["client_id"]]
