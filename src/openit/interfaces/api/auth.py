"""Credentials per route (phase 5 design §6, §15.1, §15.2; ruling R10).

- `api_patient` (`/api/v1`): an `Authorization: Bearer` token only. Cookies are never
  read, so the API is not open to CSRF. Tokens tried are rate-limited per client address
  before the identity provider is asked, unless `OPENIT_ADDRESS_LIMITS` is `off` (ADR 0014).
- `web_patient` (`/account` and the web routes): the session cookie only. On an unsafe
  method the CSRF token is checked against the stored session before the session is
  authenticated, so a forged request never counts as activity. Its 401 for a cookie
  that came with the request is a `WebNotAuthenticated`, the only one that deletes the
  cookie (ruling R13).
- `web_session_optional` (`/auth/session`, `/auth/logout`): the stored session, if any,
  with no approval or expiry check, so a patient who is not or no longer approved can
  still log out. `/auth/session` gives its CSRF token (ruling R26); logout checks that
  token with `csrf_token_from` and `AuthService.verify_csrf`.

The session cookie is set and deleted only here, so its attributes are in one place.

The errors the application raises become problem details in `problems.py`.
"""

from typing import Annotated, Final

from fastapi import Depends, Request, Response
from fastapi.security.utils import get_authorization_scheme_param
from pydantic import BaseModel

from openit.application.auth import AuthService, WebIdentity
from openit.application.errors import NotAuthenticated
from openit.domain.types import PatientId, StoredWebSession
from openit.interfaces.api.rate_limit import client_address
from openit.interfaces.api.services import ServicesDep

SESSION_COOKIE: Final = "__Host-openit_session"
CSRF_HEADER: Final = "X-CSRF-Token"
CSRF_FIELD: Final = "csrf_token"
# Every other method needs the CSRF token, so a new one is checked unless listed here.
_SAFE_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})
_FORM_TYPES: Final = frozenset({"application/x-www-form-urlencoded", "multipart/form-data"})
# The bounds of a form read for its CSRF field: no files, few and small fields.
_FORM_MAX_FIELDS: Final = 20
_FORM_MAX_PART_BYTES: Final = 4096


class WebNotAuthenticated(NotAuthenticated):
    """The session cookie the request carried did not authenticate."""


class SessionInfo(BaseModel):
    """What a session's own page may ask for: the token its changes must carry."""

    csrf_token: str


def set_session_cookie(response: Response, session_id: str) -> None:
    """No Max-Age: the server enforces the session's lifetime."""
    response.set_cookie(
        SESSION_COOKIE, session_id, path="/", secure=True, httponly=True, samesite="lax"
    )


def delete_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")


async def api_patient(request: Request, services: ServicesDep) -> PatientId:
    """The owner of the API key whose bearer token came with the request."""
    scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
    if scheme.lower() != "bearer" or not token:
        raise NotAuthenticated("no_credentials")
    services.rate_limits.check("bearer", client_address(request))
    return await services.auth.authenticate_bearer(token)


async def web_patient(request: Request, services: ServicesDep) -> WebIdentity:
    """The patient of the request's live, approved web session."""
    session_id = request.cookies.get(SESSION_COOKIE)
    if not session_id:
        raise NotAuthenticated("no_credentials")
    try:
        if request.method not in _SAFE_METHODS:
            stored = await services.auth.session_for_logout(session_id)
            if stored is None:
                raise NotAuthenticated("unknown_session")
            AuthService.verify_csrf(stored.csrf_token, await csrf_token_from(request))
        return await services.auth.authenticate_session(session_id)
    except NotAuthenticated as error:
        raise WebNotAuthenticated(error.reason) from error


async def web_patient_id(identity: Annotated[WebIdentity, Depends(web_patient)]) -> PatientId:
    """The patient of the web session, for the routes that need nothing else of it."""
    return identity.patient


async def web_session_optional(request: Request, services: ServicesDep) -> StoredWebSession | None:
    """The stored session of the request's cookie, or None; approval and age unchecked."""
    session_id = request.cookies.get(SESSION_COOKIE)
    if not session_id:
        return None
    return await services.auth.session_for_logout(session_id)


async def csrf_token_from(request: Request) -> str | None:
    """The `X-CSRF-Token` header, or else a form's `csrf_token` field (design §15.2).

    A form that cannot be read, holds a file, or is over the bounds gives no token, so
    the request fails the CSRF check."""
    header = request.headers.get(CSRF_HEADER)
    if header is not None:
        return header
    media_type = request.headers.get("Content-Type", "").partition(";")[0].strip().lower()
    if media_type not in _FORM_TYPES:
        return None
    try:
        async with request.form(
            max_files=0, max_fields=_FORM_MAX_FIELDS, max_part_size=_FORM_MAX_PART_BYTES
        ) as form:
            value = form.get(CSRF_FIELD)
    except Exception:
        # Whatever the body did to the parser, the answer is the same: no token.
        return None
    return value if isinstance(value, str) else None
