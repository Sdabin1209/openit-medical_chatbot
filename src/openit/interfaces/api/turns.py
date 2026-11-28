"""The turn route: errors become problems before the stream starts, then events stream as SSE.

FastAPI streams SSE only from a generator route function, so `begin` runs in a dependency,
which resolves before the response starts.
"""

from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel

from openit.application.events import Done, Failed, Token, TurnEvent, Waiting
from openit.application.turns import TurnTicket
from openit.domain.types import PatientId
from openit.interfaces.api.auth import current_patient
from openit.interfaces.api.services import Services, get_services

router = APIRouter(prefix="/api/v1/sessions")


class TurnRequest(BaseModel):
    utterance: str | None = None


async def begun_turn(
    session_id: UUID,
    body: TurnRequest,
    patient: Annotated[PatientId, Depends(current_patient)],
    services: Annotated[Services, Depends(get_services)],
) -> TurnTicket:
    return await services.turns.begin(patient, session_id, body.utterance)


def _sse(event: TurnEvent) -> ServerSentEvent:
    match event:
        case Waiting():
            return ServerSentEvent(event="waiting", data={})
        case Token(text=text):
            return ServerSentEvent(event="token", data={"text": text})
        case Done(reply=reply, status=status):
            return ServerSentEvent(event="done", data={"reply": reply, "status": status.value})
        case Failed():
            return ServerSentEvent(
                event="error",
                data={
                    "kind": event.kind.value,
                    "counted": event.counted,
                    "retryable": event.retryable,
                    "failure_streak": event.failure_streak,
                    "status": event.status.value,
                },
            )


@router.post("/{session_id}/turns", response_class=EventSourceResponse)
async def post_turn(
    ticket: Annotated[TurnTicket, Depends(begun_turn)],
    services: Annotated[Services, Depends(get_services)],
) -> AsyncIterator[ServerSentEvent]:
    async for event in services.turns.stream(ticket):
        yield _sse(event)
