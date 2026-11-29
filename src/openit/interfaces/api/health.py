"""Liveness and readiness. Neither takes credentials."""

import asyncio
from typing import Final

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from openit.interfaces.api.services import Services, ServicesDep

router = APIRouter()

# The bound of every readiness check (ruling R12); the provider's own timeout is longer.
_IDP_TIMEOUT_SECONDS: Final = 2.0


async def _keycloak_answers(services: Services) -> bool:
    try:
        async with asyncio.timeout(_IDP_TIMEOUT_SECONDS):
            return await services.auth.idp_ping()
    except TimeoutError:
        return False


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(services: ServicesDep) -> JSONResponse:
    checks, keycloak = await asyncio.gather(services.readiness(), _keycloak_answers(services))
    checks = {**checks, "keycloak": keycloak}
    healthy = all(checks.values())
    return JSONResponse(
        content={"status": "ok" if healthy else "unavailable", "checks": checks},
        status_code=200 if healthy else 503,
    )
