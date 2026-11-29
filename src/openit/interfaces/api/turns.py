"""The turn route: errors become problems before the stream starts, then events stream as SSE.

FastAPI streams SSE only from a generator route function, so `begin` runs in a dependency,
which resolves before the response starts.

The same dependency owns the turn stream and closes it when the request ends, so a
patient who goes away never leaves the lease to the garbage collector (design §7.8).
When the patient stops reading and uvicorn pauses writes, FastAPI's SSE producer is
cancelled while the route generator is parked at its `yield`, and nothing closes the
route generator; the request's exit stack, which FastAPI unwinds after the response,
still closes the stream.
"""

import contextlib
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel

from openit.application.events import Done, Failed, Token, TurnEvent, Waiting
from openit.domain.types import PatientId
from openit.interfaces.api.services import ServicesDep


class TurnRequest(BaseModel):
    utterance: str | None = None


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


def turn_router(prefix: str, patient_dependency: Callable[..., Awaitable[PatientId]]) -> APIRouter:
    """The turn route under `prefix`, for the credential `patient_dependency` checks."""
    router = APIRouter(prefix=prefix)

    async def turn_events(
        session_id: UUID,
        body: TurnRequest,
        patient: Annotated[PatientId, Depends(patient_dependency)],
        services: ServicesDep,
    ) -> AsyncIterator[AsyncGenerator[TurnEvent, None]]:
        """Begin the turn (its errors become problems), then hold its stream for the request.

        The rate limit comes first: a refused turn must not take the session's lease."""
        services.rate_limits.check("turn", patient)
        ticket = await services.turns.begin(patient, session_id, body.utterance)
        async with contextlib.aclosing(services.turns.stream(ticket)) as events:
            yield events

    @router.post("/{session_id}/turns", response_class=EventSourceResponse)
    async def post_turn(
        events: Annotated[AsyncGenerator[TurnEvent, None], Depends(turn_events)],
    ) -> AsyncIterator[ServerSentEvent]:
        # Closing the route closes the stream too, without waiting for the request's end.
        async with contextlib.aclosing(events):
            async for event in events:
                yield _sse(event)

    return router
