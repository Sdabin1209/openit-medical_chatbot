"""Credentials per route (phase 5 design §6, §15.1, §15.2; ruling R10).

- `api_patient` (`/api/v1`): an `Authorization: Bearer` token only. Cookies are never
  read, so the API is not open to CSRF.
- `web_patient` (`/account` and the web routes): the session cookie only. On an unsafe
  method the CSRF token is checked against the stored session before the session is
  authenticated, so a forged request never counts as activity.
- `web_session_optional` (`/auth/logout`): the stored session, if any, with no approval
  or expiry check, so a revoked patient can still log out.

The errors the application raises become problem details in `problems.py`.
"""

from typing import Annotated, Final

from fastapi import Depends, Request
from fastapi.security.utils import get_authorization_scheme_param

from openit.application.auth import AuthService, WebIdentity
from openit.application.errors import NotAuthenticated
from openit.domain.types import PatientId, StoredWebSession
from openit.interfaces.api.services import Services, get_services

SESSION_COOKIE: Final = "__Host-openit_session"
CSRF_HEADER: Final = "X-CSRF-Token"
CSRF_FIELD: Final = "csrf_token"
_UNSAFE_METHODS: Final = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_FORM_TYPES: Final = frozenset({"application/x-www-form-urlencoded", "multipart/form-data"})

ServicesDep = Annotated[Services, Depends(get_services)]


async def api_patient(request: Request, services: ServicesDep) -> PatientId:
    """The owner of the API key whose bearer token came with the request."""
    scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
    if scheme.lower() != "bearer" or not token:
        raise NotAuthenticated("no_credentials")
    return await services.auth.authenticate_bearer(token)


async def web_patient(request: Request, services: ServicesDep) -> WebIdentity:
    """The patient of the request's live, approved web session."""
    session_id = request.cookies.get(SESSION_COOKIE)
    if not session_id:
        raise NotAuthenticated("no_credentials")
    if request.method in _UNSAFE_METHODS:
        stored = await services.auth.session_for_logout(session_id)
        if stored is None:
            raise NotAuthenticated("unknown_session")
        AuthService.verify_csrf(stored.csrf_token, await _given_csrf(request))
    return await services.auth.authenticate_session(session_id)


async def web_session_optional(request: Request, services: ServicesDep) -> StoredWebSession | None:
    """The stored session of the request's cookie, or None; approval and age unchecked."""
    session_id = request.cookies.get(SESSION_COOKIE)
    if not session_id:
        return None
    return await services.auth.session_for_logout(session_id)


async def _given_csrf(request: Request) -> str | None:
    """The `X-CSRF-Token` header, or else a form's `csrf_token` field (design §15.2)."""
    header = request.headers.get(CSRF_HEADER)
    if header is not None:
        return header
    media_type = request.headers.get("Content-Type", "").partition(";")[0].strip().lower()
    if media_type not in _FORM_TYPES:
        return None
    value = (await request.form()).get(CSRF_FIELD)
    return value if isinstance(value, str) else None
