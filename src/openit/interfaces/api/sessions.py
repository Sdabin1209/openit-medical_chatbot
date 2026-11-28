"""Session routes under /api/v1. Errors raised by the services become problems."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from openit.application.sessions import Message, QuestionnairePage, SessionSummary
from openit.domain.types import PatientId
from openit.interfaces.api.auth import current_patient
from openit.interfaces.api.services import Services, get_services

router = APIRouter(prefix="/api/v1/sessions")

Patient = Annotated[PatientId, Depends(current_patient)]
ServicesDep = Annotated[Services, Depends(get_services)]


@router.post("", status_code=201)
async def create_session(patient: Patient, services: ServicesDep) -> SessionSummary:
    return await services.sessions.start(patient)


@router.get("")
async def list_sessions(patient: Patient, services: ServicesDep) -> list[SessionSummary]:
    return await services.sessions.list(patient)


@router.get("/{session_id}")
async def get_session(session_id: UUID, patient: Patient, services: ServicesDep) -> SessionSummary:
    return await services.sessions.summary(patient, session_id)


@router.get("/{session_id}/questionnaire")
async def get_questionnaire(
    session_id: UUID, patient: Patient, services: ServicesDep
) -> QuestionnairePage:
    return await services.sessions.page(patient, session_id)


@router.get("/{session_id}/messages")
async def get_messages(session_id: UUID, patient: Patient, services: ServicesDep) -> list[Message]:
    return await services.sessions.messages(patient, session_id)


@router.delete("/{session_id}", status_code=204)
async def delete_session(session_id: UUID, patient: Patient, services: ServicesDep) -> Response:
    await services.sessions.delete(patient, session_id)
    return Response(status_code=204)
