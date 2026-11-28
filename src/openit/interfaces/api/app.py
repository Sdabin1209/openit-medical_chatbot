"""The FastAPI app factory."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from typing import cast

from fastapi import FastAPI, Request

from openit.application.sessions import SessionService
from openit.application.turns import TurnService
from openit.domain.types import PatientId
from openit.interfaces.api.auth import current_patient
from openit.interfaces.api.health import router as health_router
from openit.interfaces.api.problems import register_problem_handlers
from openit.interfaces.api.request_id import RequestIdMiddleware
from openit.interfaces.logging import configure_logging

Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]


@dataclass(frozen=True)
class Services:
    sessions: SessionService
    turns: TurnService
    readiness: Callable[[], Awaitable[dict[str, bool]]]


def logging_lifespan(inner: Lifespan | None = None) -> Lifespan:
    """Re-apply the log setup at startup, after uvicorn has configured its own loggers."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        if inner is None:
            yield
        else:
            async with inner(app):
                yield

    return lifespan


def get_services(request: Request) -> Services:
    return cast(Services, request.app.state.services)


def create_api(
    services: Services | None = None,
    *,
    patient_dependency: Callable[..., Awaitable[PatientId]] | None = None,
    lifespan: Lifespan | None = None,
) -> FastAPI:
    """Build the app. Without `services`, the lifespan must set `app.state.services`."""
    from openit.interfaces.api.sessions import router as sessions_router
    from openit.interfaces.api.turns import router as turns_router

    app = FastAPI(lifespan=logging_lifespan(lifespan))
    if services is not None:
        app.state.services = services
    if patient_dependency is not None:
        app.dependency_overrides[current_patient] = patient_dependency
    app.add_middleware(RequestIdMiddleware)
    register_problem_handlers(app)
    app.include_router(health_router)
    app.include_router(sessions_router)
    app.include_router(turns_router)
    return app
