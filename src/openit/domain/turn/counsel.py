"""Calling the counselor (B): tokens stream out as they come, the whole reply is returned."""

import contextlib
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import AbstractAsyncContextManager
from typing import cast

from langgraph.config import get_stream_writer
from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict

from openit.domain.ports import Counselor, CounselorError, Ports
from openit.domain.turn.events import model_error_event, token_event
from openit.domain.types import (
    RECORDED_FAILURES,
    ModelErrorRecord,
    SessionState,
    TurnFailure,
)


class CounselIn(BaseModel):
    model_config = ConfigDict(frozen=True)

    updated_session: SessionState
    b_input: dict[str, object]


class CounselOut(BaseModel):
    """On success `reply` and the session with `last_reply` set; on failure `failure`
    alone, with no session, because a failed turn is thrown away (Q72)."""

    model_config = ConfigDict(frozen=True)

    updated_session: SessionState | None = None
    reply: str | None = None
    failure: TurnFailure | None = None
    model_errors: list[ModelErrorRecord] = []


async def collect_reply(
    counselor: Counselor, b_input: Mapping[str, object], emit: Callable[[str], None]
) -> str:
    """B's whole reply; `emit` gets each token as it arrives. A CounselorError propagates."""
    tokens: list[str] = []
    stream = counselor.stream(b_input)
    # A stream that stops early (a failing consumer, a cancel) must run its cleanup now.
    closing: AbstractAsyncContextManager[object] = (
        contextlib.aclosing(cast(AsyncGenerator[str], stream))
        if hasattr(stream, "aclose")
        else contextlib.nullcontext()
    )
    async with closing:
        async for token in stream:
            emit(token)
            tokens.append(token)
    return "".join(tokens)


async def counsel_node(state: CounselIn, runtime: Runtime[Ports]) -> CounselOut:
    write = get_stream_writer()
    partial: list[str] = []

    def emit(text: str) -> None:
        partial.append(text)
        write(token_event(text))

    try:
        reply = await collect_reply(runtime.context.counselor, state.b_input, emit)
    except CounselorError as error:
        records: list[ModelErrorRecord] = []
        if error.kind in RECORDED_FAILURES:
            record = ModelErrorRecord(
                kind=error.kind,
                raw_output="".join(partial) or None,  # what B produced before the failure
                model_input=state.b_input,
            )
            write(model_error_event(record))
            records.append(record)
        return CounselOut(failure=TurnFailure(kind=error.kind), model_errors=records)
    return CounselOut(
        updated_session=state.updated_session.model_copy(update={"last_reply": reply}),
        reply=reply,
    )
