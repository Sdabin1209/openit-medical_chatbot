"""Calling the counselor (B): tokens stream out as they come, the whole reply is returned."""

from collections.abc import Callable, Mapping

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
    """On success `reply` and the session with `last_reply` set; on failure `failure`."""

    model_config = ConfigDict(frozen=True)

    updated_session: SessionState
    reply: str | None = None
    failure: TurnFailure | None = None
    model_errors: list[ModelErrorRecord] = []


async def collect_reply(
    counselor: Counselor, b_input: Mapping[str, object], emit: Callable[[str], None]
) -> str:
    """B's whole reply; `emit` gets each token as it arrives. A CounselorError propagates."""
    tokens: list[str] = []
    async for token in counselor.stream(b_input):
        emit(token)
        tokens.append(token)
    return "".join(tokens)


async def counsel_node(state: CounselIn, runtime: Runtime[Ports]) -> CounselOut:
    write = get_stream_writer()
    try:
        reply = await collect_reply(
            runtime.context.counselor, state.b_input, lambda text: write(token_event(text))
        )
    except CounselorError as error:
        records: list[ModelErrorRecord] = []
        if error.kind in RECORDED_FAILURES:
            record = ModelErrorRecord(kind=error.kind, raw_output=None, model_input=state.b_input)
            write(model_error_event(record))
            records.append(record)
        return CounselOut(
            updated_session=state.updated_session,
            failure=TurnFailure(kind=error.kind),
            model_errors=records,
        )
    return CounselOut(
        updated_session=state.updated_session.model_copy(update={"last_reply": reply}),
        reply=reply,
    )
