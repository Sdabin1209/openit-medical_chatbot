"""Liveness and readiness. Neither goes through the patient-identity seam."""

from typing import TYPE_CHECKING, cast

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

if TYPE_CHECKING:
    from openit.interfaces.api.app import Services

router = APIRouter()


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(request: Request) -> JSONResponse:
    services = cast("Services", request.app.state.services)
    checks = await services.readiness()
    healthy = all(checks.values())
    return JSONResponse(
        content={"status": "ok" if healthy else "unavailable", "checks": checks},
        status_code=200 if healthy else 503,
    )
