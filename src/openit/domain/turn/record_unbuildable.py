"""Recording an unbuildable turn: A's output that the questionnaire data cannot carry (Q64)."""

from langgraph.config import get_stream_writer
from pydantic import BaseModel, ConfigDict

from openit.domain.turn.events import model_error_event
from openit.domain.types import AInput, FailureKind, ModelErrorRecord


class RecordUnbuildableIn(BaseModel):
    """A's input and output of the turn (the first turn has neither), and what the
    questionnaire data lacks."""

    model_config = ConfigDict(frozen=True)

    a_input: AInput | None = None
    a_output_raw: str | None = None
    unbuildable_detail: str | None = None


class RecordUnbuildableOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    model_errors: list[ModelErrorRecord]


def record_unbuildable_node(state: RecordUnbuildableIn) -> RecordUnbuildableOut:
    """The model-error record of an unbuildable turn: A's output that could not be used and
    the input it answered (design 10.8), written to the state and the stream (10.1)."""
    record = ModelErrorRecord(
        kind=FailureKind.UNBUILDABLE,
        raw_output=state.a_output_raw,
        model_input=state.a_input.model_dump(mode="json") if state.a_input is not None else {},
        detail=state.unbuildable_detail,
    )
    get_stream_writer()(model_error_event(record))
    return RecordUnbuildableOut(model_errors=[record])
