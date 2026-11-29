"""Session routes, once under /api/v1 for API keys and once under /account/sessions for
the browser's cookie session. Errors raised by the services become problems.

Both mounts come from the same functions, so the rate-limit key (the patient) and every
answer are the same; only the credential differs (ADR 0011)."""

from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from openit.application.sessions import Message, QuestionnairePage, SessionSummary
from openit.domain.types import PatientId
from openit.interfaces.api.services import ServicesDep


def session_router(
    prefix: str, patient_dependency: Callable[..., Awaitable[PatientId]]
) -> APIRouter:
    router = APIRouter(prefix=prefix)
    Patient = Annotated[PatientId, Depends(patient_dependency)]

    @router.post("", status_code=201)
    async def create_session(patient: Patient, services: ServicesDep) -> SessionSummary:
        services.rate_limits.check("session_start", patient)
        return await services.sessions.start(patient)

    @router.get("")
    async def list_sessions(patient: Patient, services: ServicesDep) -> list[SessionSummary]:
        return await services.sessions.list(patient)

    @router.get("/{session_id}")
    async def get_session(
        session_id: UUID, patient: Patient, services: ServicesDep
    ) -> SessionSummary:
        return await services.sessions.summary(patient, session_id)

    @router.get("/{session_id}/questionnaire")
    async def get_questionnaire(
        session_id: UUID, patient: Patient, services: ServicesDep
    ) -> QuestionnairePage:
        return await services.sessions.page(patient, session_id)

    @router.get("/{session_id}/messages")
    async def get_messages(
        session_id: UUID, patient: Patient, services: ServicesDep
    ) -> list[Message]:
        return await services.sessions.messages(patient, session_id)

    @router.delete("/{session_id}", status_code=204)
    async def delete_session(session_id: UUID, patient: Patient, services: ServicesDep) -> Response:
        await services.sessions.delete(patient, session_id)
        return Response(status_code=204)

    return router
