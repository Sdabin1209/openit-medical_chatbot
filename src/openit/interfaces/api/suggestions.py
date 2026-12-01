"""`/account/sessions/{id}/suggestions`: ready-made answers for the asked item (Q102).

A help of the web screen, so it is mounted for the browser's cookie session only and
not under /api/v1. The screen asks for it on its own, after each read of the form, so
a slow suggester holds up nothing else.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from openit.application.suggestions import Suggestions
from openit.domain.types import PatientId
from openit.interfaces.api.auth import web_patient_id
from openit.interfaces.api.services import ServicesDep

router = APIRouter(prefix="/account/sessions")

Patient = Annotated[PatientId, Depends(web_patient_id)]


@router.get("/{session_id}/suggestions")
async def get_suggestions(session_id: UUID, patient: Patient, services: ServicesDep) -> Suggestions:
    return await services.suggestions.for_session(patient, session_id)
