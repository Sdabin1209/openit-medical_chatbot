"""`/account/*`: the web session's CSRF token and the patient's API keys (phase 5 design
§3.3, §7, §15.1, §15.2).

Web sessions only, so a leaked key cannot make more keys. Bodies are JSON models: no
route here declares a form or file parameter, which FastAPI would read before the
session is authenticated (ruling R14).
"""

from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Request, Response
from pydantic import BaseModel, StringConstraints

from openit.application.api_keys import LABEL_MAX_LENGTH, ApiKeyView, IssuedKey
from openit.application.auth import WebIdentity
from openit.interfaces.api.auth import SessionInfo, web_patient
from openit.interfaces.api.services import ServicesDep

# No control characters: PostgreSQL cannot store a NUL, and the label is shown as a line.
_LABEL_PATTERN: Final = r"^[^\x00-\x1f\x7f-\x9f]+$"
# The shape of a key's client ID, `key-<uuid>`; anything else is never looked up.
_CLIENT_ID_PATTERN: Final = r"^[A-Za-z0-9-]{1,64}$"

router = APIRouter(prefix="/account")

Identity = Annotated[WebIdentity, Depends(web_patient)]


class NewApiKey(BaseModel):
    label: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=LABEL_MAX_LENGTH,
            pattern=_LABEL_PATTERN,
        ),
    ]


class AccountSessionInfo(SessionInfo):
    """The CSRF token, where the patient manages the login account (OTP, password), and
    how long the session lasts: the page clears itself when the server would stop
    accepting it (ASVS 14.3.1)."""

    account_console_url: str | None
    # Seconds without a request; and seconds left of the session's maximum age.
    idle_timeout_seconds: int
    expires_in_seconds: int


@router.get("/session")
async def get_session(
    identity: Identity, request: Request, services: ServicesDep
) -> AccountSessionInfo:
    limits = services.auth.session_limits(identity)
    return AccountSessionInfo(
        csrf_token=identity.csrf_token,
        account_console_url=getattr(request.app.state, "account_console_url", None),
        idle_timeout_seconds=limits.idle_seconds,
        expires_in_seconds=limits.remaining_seconds,
    )


@router.post("/api-keys", status_code=201)
async def issue_api_key(body: NewApiKey, identity: Identity, services: ServicesDep) -> IssuedKey:
    """The only answer that holds the key's secret."""
    # Before the limit, so a refusal for an old login counts for nothing.
    services.auth.require_recent_login(identity, services.api_key_issue_max_session)
    services.rate_limits.check("api_key_issue", identity.patient)
    return await services.api_keys.issue(identity.patient, body.label)


@router.get("/api-keys")
async def list_api_keys(identity: Identity, services: ServicesDep) -> list[ApiKeyView]:
    return await services.api_keys.list(identity.patient)


@router.delete("/api-keys/{client_id}", status_code=204)
async def revoke_api_key(
    client_id: Annotated[str, Path(pattern=_CLIENT_ID_PATTERN)],
    identity: Identity,
    services: ServicesDep,
) -> Response:
    await services.api_keys.revoke(identity.patient, client_id)
    return Response(status_code=204)
