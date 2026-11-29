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
import html
import re
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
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
from tests.support.authorization_matrix import (
    EXPECTED,
    NOT_APPROVED,
    Actor,
    protected_routes,
    run_matrix,
)
from tests.support.fake_openai import FakeOpenAIServer, FakeReply
from tests.support.keycloak import (
    PATIENT_ROLE,
    PUBLIC_BASE_URL,
    REDIRECT_URI,
    FormBrowser,
    KeycloakRealm,
    jwt_claims,
    page_forms,
)

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

PASSWORD = "correct horse battery staple"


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
                database_url=SecretStr(database_url),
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
                address_limits="on",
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


async def _csrf(browser: httpx.AsyncClient, path: str = "/account/session") -> dict[str, str]:
    response = await browser.get(path)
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

        # 7: the revoked user can still log out, also from a reloaded page that has to
        # ask for the CSRF token again; logout ends our session and Keycloak's.
        assert keycloak.admin.get_sessions(sub) != []
        assert (await browser.get("/account/session")).status_code == 403
        out = await browser.post("/auth/logout", headers=await _csrf(browser, "/auth/session"))
        assert out.status_code == 204, out.text
        assert SESSION_COOKIE not in browser.cookies
        assert keycloak.admin.get_sessions(sub) == []
        # The old cookie, kept and sent again, opens nothing.
        replayed = await api.get(
            "/account/session", headers={"Cookie": f"{SESSION_COOKIE}={session_cookie}"}
        )
        assert replayed.status_code == 401, replayed.text


def _enter_password(
    keycloak: KeycloakRealm, pages: FormBrowser, authorize_url: str, username: str
) -> str:
    """Like `_submit_login_form`, in a browser at Keycloak that is kept: the login page
    must come up, and with an SSO session it asks for the password alone."""
    page = pages.get(authorize_url)
    assert page.status_code == 200, page.headers.get("location", page.text)
    asked = page_forms(page.text).inputs["kc-form-login"]
    fields = {"username": username, "password": PASSWORD}
    sent = pages.settle(
        pages.submit(page, "kc-form-login", {k: v for k, v in fields.items() if k in asked})
    )
    assert sent.is_redirect, sent.text
    return str(sent.headers["location"])


async def _authenticated_at(service: Service, cookie: str) -> int:
    """`auth_time` of the ID token Keycloak gave the session with this cookie."""
    async with service.database() as uow:
        stored = await uow.web_sessions.get(hashlib.sha256(cookie.encode()).hexdigest())
    assert stored is not None and stored.tokens.id_token is not None
    authenticated: int = jwt_claims(stored.tokens.id_token)["auth_time"]
    return authenticated


async def test_login_asks_for_the_password_though_the_sso_session_lives(
    postgres_url: str, keycloak: KeycloakRealm
) -> None:
    """ASVS 7.6.2: opening `/auth/login` with a live SSO session makes no app session
    until the user enters the password, and Keycloak's ID token says when that was."""
    async with _service(postgres_url, keycloak) as service, service.client() as browser:
        username, sub = service.user(approved=True)
        cookies: list[str] = []
        authenticated: list[int] = []
        with FormBrowser(keycloak.url) as pages:
            for _ in range(2):
                start = await browser.get("/auth/login")
                # The second time round, Keycloak still has the first login's session.
                assert bool(keycloak.admin.get_sessions(sub)) is bool(cookies)
                callback = await asyncio.to_thread(
                    _enter_password, keycloak, pages, start.headers["location"], username
                )
                done = await browser.get(callback)
                assert done.status_code == 303, done.text
                cookies.append(browser.cookies[SESSION_COOKIE])
                authenticated.append(await _authenticated_at(service, cookies[-1]))
                await asyncio.sleep(2)

        assert cookies[0] != cookies[1]
        # Entering the password again gives a new authentication time.
        assert authenticated[1] > authenticated[0]
        assert (await browser.get("/account/session")).status_code == 200


async def test_login_with_prompt_taken_out_is_refused(
    postgres_url: str, keycloak: KeycloakRealm, capsys: pytest.CaptureFixture[str]
) -> None:
    """Whoever holds a browser with a live SSO session can drop `prompt=login` from the
    address, and Keycloak then answers at once. The app refuses that answer."""
    async with (
        _service(postgres_url, keycloak) as service,
        service.client() as owner,
        service.client() as intruder,
    ):
        username, _ = service.user(approved=True)
        with FormBrowser(keycloak.url) as pages:
            start = await owner.get("/auth/login")
            callback = await asyncio.to_thread(
                _enter_password, keycloak, pages, start.headers["location"], username
            )
            assert (await owner.get(callback)).status_code == 303
            # Past the 5 s the app allows between Keycloak's clock and its own.
            await asyncio.sleep(7)

            start = await intruder.get("/auth/login")
            asked = urlsplit(start.headers["location"])
            query = [(name, value) for name, value in parse_qsl(asked.query) if name != "prompt"]
            silent = await asyncio.to_thread(
                pages.get, asked._replace(query=urlencode(query)).geturl()
            )
            # No password page: Keycloak sends the code straight back.
            assert silent.is_redirect, silent.text
            assert silent.headers["location"].startswith(REDIRECT_URI + "?")
            capsys.readouterr()

            refused = await intruder.get(silent.headers["location"])

        assert refused.status_code == 303, refused.text
        assert refused.headers["location"] == "/login-error"
        assert SESSION_COOKIE not in intruder.cookies
        assert '"error_kind": "auth:callback:StaleAuthentication"' in capsys.readouterr().err


async def test_concurrent_requests_on_an_expired_session_both_succeed(
    postgres_url: str, keycloak: KeycloakRealm
) -> None:
    """The realm rotates refresh tokens (ASVS 10.4.5), so the app must use each once:
    a second use would revoke the login (`application/auth.py`)."""
    async with _service(postgres_url, keycloak) as service, service.client() as browser:
        username, _ = service.user(approved=True)
        await _log_in(service, browser, username)
        id_hash = hashlib.sha256(browser.cookies[SESSION_COOKIE].encode()).hexdigest()

        async def expire() -> str:
            """Mark the stored access token expired; the refresh token in the row."""
            now = datetime.now(UTC)
            async with service.database() as uow:
                stored = await uow.web_sessions.get(id_hash)
                assert stored is not None
                tokens = stored.tokens.model_copy(
                    update={"access_expires_at": now - timedelta(seconds=1)}
                )
                await uow.web_sessions.update_tokens(id_hash, tokens, now)
                await uow.commit()
            return tokens.refresh_token

        used = [await expire()]
        both = await asyncio.gather(
            browser.get("/account/session"), browser.get("/account/session")
        )
        assert [r.status_code for r in both] == [200, 200], [r.text for r in both]
        # The login lives on: the rotated token refreshes the next time.
        used.append(await expire())
        assert used[1] != used[0]
        assert (await browser.get("/account/session")).status_code == 200


async def test_signup_from_the_login_page_logs_in(
    postgres_url: str, keycloak: KeycloakRealm
) -> None:
    """A new user's registration counts as an authentication made for this login."""
    async with _service(postgres_url, keycloak) as service, service.client() as browser:
        username = f"signup-{uuid4().hex[:12]}"
        start = await browser.get("/auth/login")

        def register() -> str:
            with FormBrowser(keycloak.url) as pages:
                page = pages.get(start.headers["location"])
                [link] = re.findall(r'href="([^"]*/login-actions/registration[^"]*)"', page.text)
                form = pages.get(urljoin(keycloak.url, html.unescape(link)))
                fields = {"username": username, "password": PASSWORD, "password-confirm": PASSWORD}
                sent = pages.settle(pages.submit(form, "kc-register-form", fields))
            assert sent.is_redirect, sent.text
            return str(sent.headers["location"])

        done = await browser.get(await asyncio.to_thread(register))

        assert done.status_code == 303, done.text
        assert browser.cookies[SESSION_COOKIE]


async def test_never_approved_user_can_log_out(postgres_url: str, keycloak: KeycloakRealm) -> None:
    """A new sign-up waiting for approval, on a shared PC say, ends both sessions."""
    async with _service(postgres_url, keycloak) as service, service.client() as browser:
        username, sub = service.user(approved=False)
        await _log_in(service, browser, username)
        assert (await browser.get("/account/session")).status_code == 403
        assert keycloak.admin.get_sessions(sub) != []

        out = await browser.post("/auth/logout", headers=await _csrf(browser, "/auth/session"))

        assert out.status_code == 204, out.text
        assert SESSION_COOKIE not in browser.cookies
        assert keycloak.admin.get_sessions(sub) == []
        assert (await browser.get("/auth/session")).status_code == 401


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
        assert protected_routes(service.app) == set(EXPECTED), "a route has no expected row"

        async def approved(
            browser: httpx.AsyncClient,
        ) -> tuple[str, dict[str, str], dict[str, Any], dict[str, str]]:
            username, sub = service.user(approved=True)
            await _log_in(service, browser, username)
            csrf = await _csrf(browser)
            key = await _issue_key(browser, csrf)
            return sub, csrf, key, await _bearer(keycloak, key)

        _, owner_csrf, owner_key, owner_bearer = await approved(owner_browser)
        owner_session = await _new_session(api, owner_bearer)
        _, another_csrf, _, another_bearer = await approved(another_browser)
        revoked_sub, revoked_csrf, revoked_key, revoked_bearer = await approved(revoked_browser)
        revoked_session = await _new_session(api, revoked_bearer)
        service.revoke_approval(revoked_sub)

        never_name, _ = service.user(approved=False)
        await _log_in(service, never_browser, never_name)
        never_token = await asyncio.to_thread(keycloak.user_token, never_name, PASSWORD)
        # With their own CSRF token, so their 403 is about approval, not about CSRF.
        never_csrf = await _csrf(never_browser, "/auth/session")

        owner_client = owner_key["client_id"]
        owner = Actor(owner_browser, api, owner_bearer, owner_csrf, owner_session, owner_client)
        never_bearer = {"Authorization": f"Bearer {never_token['access_token']}"}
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

        assert await run_matrix(actors, owner) == EXPECTED
