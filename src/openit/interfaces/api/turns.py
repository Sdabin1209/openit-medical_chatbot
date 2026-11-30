"""The turn and revisit routes: errors become problems before the stream starts, then events
stream as SSE. A revisit (Q97) streams the same events as a turn.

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
from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field

from openit.application.events import Done, Failed, Token, TurnErrorKind, TurnEvent, Waiting
from openit.domain.types import PatientId, SessionStatus
from openit.interfaces.api.services import ServicesDep


class TurnRequest(BaseModel):
    utterance: str | None = None
    # The seq of the last message the client has shown, 0 when there is none. Optional: when
    # given, a turn from a conversation that has moved on is refused (409).
    after_seq: int | None = None


# Longer than any item id; it bounds what a refusal repeats back.
MAX_ITEM_ID_LENGTH: Final = 100


class RevisitRequest(BaseModel):
    """Answer the finished item `item_id` again (Q97)."""

    item_id: str = Field(min_length=1, max_length=MAX_ITEM_ID_LENGTH)
    # The seq of the last message the page showed when the patient chose the item, 0 when
    # there is none. Required: a revisit chosen on a page that has moved on is refused (409).
    after_seq: int = Field(ge=0)


class WaitingData(BaseModel):
    """The `waiting` event's data: nothing."""


class TokenData(BaseModel):
    """The `token` event's data: a piece of the reply."""

    text: str


class DoneData(BaseModel):
    """The `done` event's data."""

    reply: str
    status: SessionStatus


class ErrorData(BaseModel):
    """The `error` event's data. `retryable`: the same request may be sent again (a turn
    while the session is active, a revisit while it is active or ended). `counted`: the
    failure raised `failure_streak` (a failed revisit on an ended session does not)."""

    kind: TurnErrorKind
    counted: bool
    retryable: bool
    failure_streak: int
    status: SessionStatus


EVENT_DATA_MODELS: tuple[type[BaseModel], ...] = (WaitingData, TokenData, DoneData, ErrorData)


def _sse(event: TurnEvent) -> ServerSentEvent:
    data: BaseModel
    match event:
        case Waiting():
            return ServerSentEvent(event="waiting", data=WaitingData().model_dump(mode="json"))
        case Token(text=text):
            data = TokenData(text=text)
            name = "token"
        case Done(reply=reply, status=status):
            data = DoneData(reply=reply, status=status)
            name = "done"
        case Failed():
            data = ErrorData(
                kind=event.kind,
                counted=event.counted,
                retryable=event.retryable,
                failure_streak=event.failure_streak,
                status=event.status,
            )
            name = "error"
    return ServerSentEvent(event=name, data=data.model_dump(mode="json"))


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
        ticket = await services.turns.begin(
            patient, session_id, body.utterance, after_seq=body.after_seq
        )
        async with contextlib.aclosing(services.turns.stream(ticket)) as events:
            yield events

    async def revisit_events(
        session_id: UUID,
        body: RevisitRequest,
        patient: Annotated[PatientId, Depends(patient_dependency)],
        services: ServicesDep,
    ) -> AsyncIterator[AsyncGenerator[TurnEvent, None]]:
        """As `turn_events`, for a revisit; it counts against the same turn limit."""
        services.rate_limits.check("turn", patient)
        ticket = await services.turns.begin_revisit(
            patient, session_id, body.item_id, after_seq=body.after_seq
        )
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

    @router.post("/{session_id}/revisit", response_class=EventSourceResponse)
    async def post_revisit(
        events: Annotated[AsyncGenerator[TurnEvent, None], Depends(revisit_events)],
    ) -> AsyncIterator[ServerSentEvent]:
        """Answer a finished item again (Q97): the counselor asks the item `item_id` again.

        Body: `item_id`, an item the questionnaire page marks `revisitable`, and `after_seq`
        (required), the seq of the last message the page showed, 0 when there is none.
        The reply streams as the same `token` and `done` or `error` events as a turn, and
        counts against the same turn limit.

        A revisit on an `ended` session turns it back to `active`; the session ends again
        when the remaining items are done. A failed revisit on an `ended` session leaves it
        `ended` and is not counted (`counted` false).

        Refusals (problem details): 409 `/problems/item-not-revisitable` with the `item_id`
        when the item cannot be answered again now (current, turned off, not reached yet,
        or the session's questionnaire version is no longer active); 409
        `/problems/turn-out-of-date` when the conversation has moved past `after_seq`; 409
        `/problems/session-busy` while a turn runs; 409 `/problems/session-not-active` when
        the session is neither active nor ended; 404 `/problems/session-not-found` when the
        session is not the caller's; 422 `/problems/invalid-request` for a body without
        `item_id` (1 to 100 characters) or `after_seq` (0 or more); 429 over the turn limit.
        """
        async with contextlib.aclosing(events):
            async for event in events:
                yield _sse(event)

    return router
