"""Liveness and readiness. Neither takes credentials."""

import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from openit.interfaces.api.services import ServicesDep

router = APIRouter()


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(services: ServicesDep) -> JSONResponse:
    checks, keycloak = await asyncio.gather(services.readiness(), services.auth.idp_ping())
    checks = {**checks, "keycloak": keycloak}
    healthy = all(checks.values())
    return JSONResponse(
        content={"status": "ok" if healthy else "unavailable", "checks": checks},
        status_code=200 if healthy else 503,
    )
