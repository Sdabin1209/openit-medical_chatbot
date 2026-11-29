"""`/auth/login`, `/auth/callback`, `/auth/session` and `/auth/logout` (phase 5 design
§3.2, §5, §15.2, §15.6, §15.7, §15.17, §15.18; ADR 0002; rulings R13, R26).

Authlib runs the authorization-code flow with PKCE and checks the ID token. Its state,
nonce, code verifier, the `next` path and the time the login started stay in a cache in
this process; the `__Host-openit_login` cookie only marks the browser that started the
login. The ID token must show that the user authenticated for this login, not before
it. The
endpoints are registered one by one, without discovery: the browser is sent to
Keycloak's public address, and the server calls go to the internal one.

The tokens stay on the server: the browser gets an opaque session cookie.
"""

import logging
import secrets
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Final, NamedTuple, cast
from urllib.parse import quote

from authlib.integrations.starlette_client import OAuth
from cachetools import TTLCache
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import SecretStr

from openit.application.auth import AuthService
from openit.application.errors import NotAuthenticated
from openit.domain.token_expiry import access_expiry
from openit.domain.types import StoredWebSession, Tokens
from openit.interfaces.api.auth import (
    SESSION_COOKIE,
    SessionInfo,
    WebNotAuthenticated,
    csrf_token_from,
    delete_session_cookie,
    set_session_cookie,
    web_session_optional,
)
from openit.interfaces.api.rate_limit import client_address
from openit.interfaces.api.services import ServicesDep

_log = logging.getLogger(__name__)

LOGIN_COOKIE: Final = "__Host-openit_login"
# How long a login may take: the cookie and the server-side state both end then.
LOGIN_SECONDS: Final = 600
CALLBACK_PATH: Final = "/auth/callback"
_LOGINS_IN_PROGRESS: Final = 10_000
_PROVIDER: Final = "keycloak"
_HTTP_TIMEOUT_SECONDS: Final = 5.0
# A `next` is kept in memory for as long as its login, so its size is bounded.
_NEXT_MAX_LENGTH: Final = 2048
# How far the identity provider's clock may run behind ours: `auth_time` is a whole
# second, plus a little drift (Q87). Moving Keycloak to another host needs NTP on both.
_CLOCK_SKEW_SECONDS: Final = 5
_CLEAR_SITE_DATA: Final = '"cache", "storage"'


@dataclass(frozen=True)
class OidcSettings:
    """What the login needs. The secrets are SecretStr, so a repr does not show them."""

    # The browser's Keycloak address, which the issuer is based on, and the server's.
    public_url: str
    internal_url: str
    realm: str
    client_id: str
    client_secret: SecretStr
    # The app's own public address; the redirect URI is this plus /auth/callback.
    public_base_url: str
    # Signs the login cookie.
    session_secret: SecretStr


class LoginCallbackFailed(Exception):
    """The callback did not complete a login. A failure behind it is chained; only its
    class name is logged, and nothing of it is shown (ruling R18)."""


class StaleAuthentication(Exception):
    """The ID token's `auth_time` is missing or from before this login started."""


class LoginCache:
    """Authlib's cache of the logins in progress, in this process: there is one app
    process (ADR 0004), and a restart only means starting the login again.

    Authlib tests the cache for truth before it uses it, so this class must not define
    `__len__` or `__bool__`: an empty cache would put the state in the cookie."""

    def __init__(self, *, timer: Callable[[], float] = time.monotonic) -> None:
        self._entries: TTLCache[str, str] = TTLCache(
            maxsize=_LOGINS_IN_PROGRESS, ttl=LOGIN_SECONDS, timer=timer
        )

    async def get(self, key: str) -> str | None:
        return self._entries.get(key)

    async def set(self, key: str, value: str, expire: int) -> None:
        # Authlib asks for an hour; every entry lives as long as the login cookie.
        self._entries[key] = value

    async def delete(self, key: str) -> None:
        self._entries.pop(key, None)


class CompletedLogin(NamedTuple):
    tokens: Tokens
    sub: str
    next_path: str | None


class LoginFlow:
    """The two halves of the login, on Authlib's Starlette client."""

    def __init__(self, oidc: OidcSettings) -> None:
        realm = f"/realms/{quote(oidc.realm, safe='')}"
        issuer = f"{oidc.public_url.rstrip('/')}{realm}"
        internal = f"{oidc.internal_url.rstrip('/')}{realm}/protocol/openid-connect"
        self._issuer = issuer
        self._client_id = oidc.client_id
        self._redirect_uri = f"{oidc.public_base_url.rstrip('/')}{CALLBACK_PATH}"
        self._client = OAuth(cache=LoginCache()).register(
            _PROVIDER,
            client_id=oidc.client_id,
            client_secret=oidc.client_secret.get_secret_value(),
            authorize_url=f"{issuer}/protocol/openid-connect/auth",
            access_token_url=f"{internal}/token",
            client_kwargs={
                "scope": "openid",
                "code_challenge_method": "S256",
                "timeout": _HTTP_TIMEOUT_SECONDS,
            },
            # Server metadata, given here instead of through discovery.
            issuer=issuer,
            jwks_uri=f"{internal}/certs",
            id_token_signing_alg_values_supported=["RS256"],
        )

    async def start(self, request: Request, next_path: str | None) -> Response:
        """Send the browser to Keycloak, keeping the state and `next_path` here."""
        # Authlib's own nonce has about 119 bits (ASVS 11.5.1); `finish` checks this one
        # the same way. `prompt=login` makes Keycloak ask for the credentials even with a
        # live SSO session, so following a link alone makes no session (ASVS 7.6.2).
        authorization = await self._client.create_authorization_url(
            self._redirect_uri, nonce=secrets.token_urlsafe(32), prompt="login"
        )
        await self._client.save_authorize_data(
            request,
            redirect_uri=self._redirect_uri,
            next=next_path,
            started_at=time.time(),
            **authorization,
        )
        return RedirectResponse(authorization["url"], status_code=302)

    async def finish(self, request: Request) -> CompletedLogin:
        """Exchange the callback's code and check the ID token; the state is used up."""
        # None unless this browser started the login with this state. Refuse here:
        # Authlib would delete the state from the cache before refusing, so another
        # browser's callback could cancel the login. It also clears the state while
        # exchanging, so `next` is read now.
        state = request.query_params.get("state")
        started = await self._client.framework.get_state_data(request.session, state)
        # The provider's own `error` answer is no failure of ours to name either.
        if started is None or request.query_params.get("error"):
            raise LoginCallbackFailed()
        now = datetime.now(UTC)
        try:
            # The signature, nonce, times and `azp` are Authlib's own checks; it checks
            # the audience only when asked to.
            token = await self._client.authorize_access_token(
                request,
                claims_options={
                    "iss": {"essential": True, "value": self._issuer},
                    "aud": {"essential": True, "value": self._client_id},
                },
            )
            # `userinfo` holds the claims of a checked ID token, and only of one.
            claims = token["userinfo"]
            # The browser carries `prompt=login` and can drop it, and a live SSO
            # session would then answer at once (ASVS 7.6.2).
            _check_authenticated_since(claims.get("auth_time"), started["started_at"])
            sub = claims["sub"]
            if not isinstance(sub, str) or not sub:
                raise ValueError("the ID token has no subject")
            tokens = Tokens(
                access_token=token["access_token"],
                refresh_token=token["refresh_token"],
                id_token=token["id_token"],
                access_expires_at=access_expiry(now, int(token["expires_in"])),
            )
        except Exception as error:
            # Authlib, joserfc and its HTTP client raise many types. Whatever the
            # parameters or the provider's answer did, the result is the same: no login.
            raise LoginCallbackFailed() from error
        return CompletedLogin(tokens=tokens, sub=sub, next_path=started.get("next"))


def _check_authenticated_since(auth_time: object, started_at: float) -> None:
    """Raise unless `auth_time` is a time no earlier than the login's start."""
    if (
        not isinstance(auth_time, int | float)
        or isinstance(auth_time, bool)
        or auth_time < started_at - _CLOCK_SKEW_SECONDS
    ):
        raise StaleAuthentication()


def _internal_path(target: str | None) -> str | None:
    """`target` if it is a path of this app, else None (design §15.6, ASVS 1.2.2, 3.7.2).

    Browsers read a backslash as a slash and drop some control characters, so neither
    may appear anywhere."""
    if target is None or len(target) > _NEXT_MAX_LENGTH:
        return None
    if not target.startswith("/") or target.startswith("//"):
        return None
    if "\\" in target or any(unicodedata.category(char) == "Cc" for char in target):
        return None
    return target


def _login_flow(request: Request) -> LoginFlow:
    return cast(LoginFlow, request.app.state.login_flow)


LoginFlowDep = Annotated[LoginFlow, Depends(_login_flow)]

# Mounted only when the login is configured; logout and its token need no provider
# settings.
login_router = APIRouter(prefix="/auth")
logout_router = APIRouter(prefix="/auth")


@login_router.get("/login", status_code=302)
async def login(
    request: Request,
    services: ServicesDep,
    flow: LoginFlowDep,
    target: Annotated[str | None, Query(alias="next")] = None,
) -> Response:
    services.rate_limits.check("auth", client_address(request))
    return await flow.start(request, _internal_path(target))


@login_router.get("/callback", status_code=303)
async def callback(request: Request, services: ServicesDep, flow: LoginFlowDep) -> Response:
    services.rate_limits.check("auth", client_address(request))
    done = await flow.finish(request)
    # The session the browser had goes first (ASVS 7.2.4).
    session = await services.auth.start_session(
        done.tokens, done.sub, replace_session_id=request.cookies.get(SESSION_COOKIE) or None
    )
    response = RedirectResponse(done.next_path or "/", status_code=303)
    set_session_cookie(response, session.session_id)
    return response


@logout_router.get("/session")
async def session_token(
    request: Request,
    stored: Annotated[StoredWebSession | None, Depends(web_session_optional)],
) -> SessionInfo:
    """The CSRF token of the request's session, whatever the patient's approval, so that
    one who is not or no longer approved can log out (ruling R26).

    Like logout it has no limit by address (ruling R17), and it is no activity."""
    if stored is None:
        # Only a cookie that came and matched nothing is deleted (ruling R13).
        if request.cookies.get(SESSION_COOKIE):
            raise WebNotAuthenticated("unknown_session")
        raise NotAuthenticated("no_credentials")
    return SessionInfo(csrf_token=stored.csrf_token)


@logout_router.post("/logout", status_code=204)
async def logout(
    request: Request,
    services: ServicesDep,
    stored: Annotated[StoredWebSession | None, Depends(web_session_optional)],
) -> Response:
    """End the session of the request's cookie, whatever the patient's approval."""
    response = Response(status_code=204)
    session_id = request.cookies.get(SESSION_COOKIE)
    if session_id is None:
        # A cross-site POST arrives without the cookie; deleting it here would let any
        # site log the patient out (ruling R13).
        return response
    if stored is not None:
        AuthService.verify_csrf(stored.csrf_token, await csrf_token_from(request))
        if not await services.auth.end_session(session_id):
            # Our session is gone, but Keycloak's may live on (ruling R9).
            _log.warning(
                "logout did not end the identity provider session",
                extra={"error_kind": "auth:idp_unavailable"},
            )
    delete_session_cookie(response)
    # The browser drops what it kept of this site's pages (ASVS 14.3.1). Only with the
    # cookie, so a cross-site POST cannot empty the patient's caches (ruling R13).
    response.headers["Clear-Site-Data"] = _CLEAR_SITE_DATA
    return response
