"""`/account/*`: the web session's CSRF token and the patient's API keys (phase 5 design
§3.3, §7, §15.1, §15.2).

Web sessions only, so a leaked key cannot make more keys. Bodies are JSON models: no
route here declares a form or file parameter, which FastAPI would read before the
session is authenticated (ruling R14).
"""

from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Response
from pydantic import BaseModel, StringConstraints

from openit.application.api_keys import LABEL_MAX_LENGTH, ApiKeyView, IssuedKey
from openit.application.auth import WebIdentity
from openit.interfaces.api.auth import web_patient
from openit.interfaces.api.services import ServicesDep

# No control characters: PostgreSQL cannot store a NUL, and the label is shown as a line.
_LABEL_PATTERN: Final = r"^[^\x00-\x1f\x7f-\x9f]+$"
# The shape of a key's client ID, `key-<uuid>`; anything else is never looked up.
_CLIENT_ID_PATTERN: Final = r"^[A-Za-z0-9-]{1,64}$"

router = APIRouter(prefix="/account")

Identity = Annotated[WebIdentity, Depends(web_patient)]


class SessionInfo(BaseModel):
    csrf_token: str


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


@router.get("/session")
async def get_session(identity: Identity) -> SessionInfo:
    return SessionInfo(csrf_token=identity.csrf_token)


@router.post("/api-keys", status_code=201)
async def issue_api_key(body: NewApiKey, identity: Identity, services: ServicesDep) -> IssuedKey:
    """The only answer that holds the key's secret."""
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
