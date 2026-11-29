"""Liveness and readiness. Neither takes credentials."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from openit.interfaces.api.services import Services, get_services

router = APIRouter()


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(services: Annotated[Services, Depends(get_services)]) -> JSONResponse:
    checks, keycloak = await asyncio.gather(services.readiness(), services.auth.idp_ping())
    checks = {**checks, "keycloak": keycloak}
    healthy = all(checks.values())
    return JSONResponse(
        content={"status": "ok" if healthy else "unavailable", "checks": checks},
        status_code=200 if healthy else 503,
    )
