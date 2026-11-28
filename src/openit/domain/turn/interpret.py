"""Calling the interpreter (A): one retry on a format violation, and the model-error records."""

from collections.abc import Callable

from langgraph.config import get_stream_writer
from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict

from openit.domain.ports import Interpreter, InterpreterError, Ports
from openit.domain.types import AInput, AOutput, FailureKind, ModelErrorRecord, TurnFailure

# A failure kind gets a record when it is a model defect; no response is not (design 10.8).
_RECORDED = frozenset({FailureKind.FORMAT_VIOLATION, FailureKind.SERVER_ERROR})


class InterpretIn(BaseModel):
    model_config = ConfigDict(frozen=True)

    a_input: AInput


class InterpretOut(BaseModel):
    """On success `a_output` and `a_output_raw`, on failure `failure`; records either way."""

    model_config = ConfigDict(frozen=True)

    a_output: AOutput | None = None
    a_output_raw: str | None = None
    failure: TurnFailure | None = None
    model_errors: list[ModelErrorRecord] = []


async def interpret_with_retry(
    interpreter: Interpreter,
    a_input: AInput,
    *,
    on_record: Callable[[ModelErrorRecord], None] | None = None,
) -> tuple[AOutput, str, list[ModelErrorRecord]]:
    """A's output and original string, with the records of a retried format violation.

    A format violation is retried once (requirements §5); a second one is raised as
    FORMAT_VIOLATION. Server errors and no response are raised at once. Every record
    goes to `on_record` as soon as it exists, and a raised error carries all of them
    in `records`.
    """
    records: list[ModelErrorRecord] = []
    for attempt in range(2):
        try:
            output, raw = await interpreter.interpret(a_input)
        except InterpreterError as error:
            if error.kind in _RECORDED:
                record = ModelErrorRecord(
                    kind=error.kind,
                    raw_output=error.raw,
                    model_input=a_input.model_dump(mode="json"),
                )
                records.append(record)
                if on_record is not None:
                    on_record(record)
            if error.kind is FailureKind.FORMAT_VIOLATION and attempt == 0:
                continue
            raise InterpreterError(error.kind, error.raw, tuple(records)) from error
        return output, raw, records
    raise AssertionError("unreachable: the second attempt returns or raises")


def model_error_event(record: ModelErrorRecord) -> dict[str, object]:
    """The custom stream event for a record; `ModelErrorRecord.model_validate` reads it back."""
    return {"type": "model_error", **record.model_dump(mode="json")}


async def interpret_node(state: InterpretIn, runtime: Runtime[Ports]) -> InterpretOut:
    write = get_stream_writer()
    try:
        output, raw, records = await interpret_with_retry(
            runtime.context.interpreter,
            state.a_input,
            on_record=lambda record: write(model_error_event(record)),
        )
    except InterpreterError as error:
        return InterpretOut(failure=TurnFailure(kind=error.kind), model_errors=list(error.records))
    return InterpretOut(a_output=output, a_output_raw=raw, model_errors=records)
