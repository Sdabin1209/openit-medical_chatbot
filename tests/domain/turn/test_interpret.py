import operator
from typing import Annotated, TypedDict

import pytest

from openit.domain.ports import InterpreterError
from openit.domain.turn.events import model_error_event
from openit.domain.turn.interpret import InterpretIn, interpret_node, interpret_with_retry
from openit.domain.types import (
    Action,
    AInput,
    AOutput,
    AValue,
    FailureKind,
    ModelErrorRecord,
    StateEntry,
    TurnFailure,
)
from tests.domain.turn.fakes import FakeInterpreter, load_mini, make_ports, run_node

A_INPUT = AInput(
    question_id="Q4",
    current_question="counselor said this",
    user_utterance="patient said this",
    state={"Q4.answer": StateEntry(status="ANSWERED", value=True)},
)
OUTPUT = AOutput(
    values=(AValue(key="Q4.answer", value=True, precision="exact", status="ANSWERED", save=True),),
    action=Action.NEXT,
    next_item="Q4_1",
)
RAW = '{"action": "NEXT"}'


def _error(kind: FailureKind, raw: str | None = None) -> InterpreterError:
    return InterpreterError(kind, raw=raw)


def _record(kind: FailureKind, raw: str | None) -> ModelErrorRecord:
    return ModelErrorRecord(kind=kind, raw_output=raw, model_input=A_INPUT.model_dump(mode="json"))


@pytest.mark.asyncio
async def test_retry_once_on_format_violation() -> None:
    fake = FakeInterpreter(_error(FailureKind.FORMAT_VIOLATION, "{bad"), (OUTPUT, RAW))
    calls_when_recorded: list[int] = []
    output, raw, records = await interpret_with_retry(
        fake, A_INPUT, on_record=lambda _: calls_when_recorded.append(len(fake.calls))
    )
    assert (output, raw) == (OUTPUT, RAW)
    assert fake.calls == [A_INPUT, A_INPUT]
    assert records == [_record(FailureKind.FORMAT_VIOLATION, "{bad")]
    # The record is handed out before the retry, so a cancelled turn still has it.
    assert calls_when_recorded == [1]


@pytest.mark.asyncio
async def test_success_first_time_has_no_records() -> None:
    fake = FakeInterpreter((OUTPUT, RAW))
    assert await interpret_with_retry(fake, A_INPUT) == (OUTPUT, RAW, [])
    assert len(fake.calls) == 1


@pytest.mark.asyncio
async def test_two_format_violations_raise_with_two_records() -> None:
    fake = FakeInterpreter(
        _error(FailureKind.FORMAT_VIOLATION, "{bad1"),
        _error(FailureKind.FORMAT_VIOLATION, "{bad2"),
        (OUTPUT, RAW),
    )
    recorded: list[ModelErrorRecord] = []
    with pytest.raises(InterpreterError) as caught:
        await interpret_with_retry(fake, A_INPUT, on_record=recorded.append)
    assert caught.value.kind is FailureKind.FORMAT_VIOLATION
    assert caught.value.raw == "{bad2"
    expected = (
        _record(FailureKind.FORMAT_VIOLATION, "{bad1"),
        _record(FailureKind.FORMAT_VIOLATION, "{bad2"),
    )
    assert caught.value.records == expected
    assert tuple(recorded) == expected
    assert len(fake.calls) == 2


@pytest.mark.asyncio
async def test_server_error_recorded_and_raised() -> None:
    fake = FakeInterpreter(_error(FailureKind.SERVER_ERROR, "502"), (OUTPUT, RAW))
    recorded: list[ModelErrorRecord] = []
    with pytest.raises(InterpreterError) as caught:
        await interpret_with_retry(fake, A_INPUT, on_record=recorded.append)
    assert caught.value.kind is FailureKind.SERVER_ERROR
    assert caught.value.records == (_record(FailureKind.SERVER_ERROR, "502"),)
    assert recorded == [_record(FailureKind.SERVER_ERROR, "502")]
    assert len(fake.calls) == 1


@pytest.mark.asyncio
async def test_no_response_not_recorded() -> None:
    fake = FakeInterpreter(_error(FailureKind.NO_RESPONSE), (OUTPUT, RAW))
    recorded: list[ModelErrorRecord] = []
    with pytest.raises(InterpreterError) as caught:
        await interpret_with_retry(fake, A_INPUT, on_record=recorded.append)
    assert caught.value.kind is FailureKind.NO_RESPONSE
    assert caught.value.records == ()
    assert recorded == []
    assert len(fake.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("second", "expected_records"),
    [
        (FailureKind.SERVER_ERROR, 2),
        (FailureKind.NO_RESPONSE, 1),
    ],
)
async def test_retry_failure_keeps_the_format_violation_record(
    second: FailureKind, expected_records: int
) -> None:
    fake = FakeInterpreter(_error(FailureKind.FORMAT_VIOLATION, "{bad"), _error(second))
    with pytest.raises(InterpreterError) as caught:
        await interpret_with_retry(fake, A_INPUT)
    assert caught.value.kind is second
    assert caught.value.records[0] == _record(FailureKind.FORMAT_VIOLATION, "{bad")
    assert len(caught.value.records) == expected_records


def test_model_error_event_carries_the_whole_record() -> None:
    record = _record(FailureKind.FORMAT_VIOLATION, "{bad")
    event = model_error_event(record)
    assert event["type"] == "model_error"
    assert ModelErrorRecord.model_validate(event) == record


class _State(TypedDict, total=False):
    a_input: AInput
    a_output: AOutput
    a_output_raw: str
    failure: TurnFailure
    model_errors: Annotated[list[ModelErrorRecord], operator.add]
    unrelated: str


async def _run(fake: FakeInterpreter) -> tuple[dict[str, object], list[object]]:
    final, events = await run_node(
        _State,
        interpret_node,
        InterpretIn,
        {"a_input": A_INPUT, "unrelated": "kept"},
        make_ports(load_mini(), interpreter=fake),
    )
    return final, list(events)


@pytest.mark.asyncio
async def test_node_success_writes_output_raw_and_records() -> None:
    final, events = await _run(
        FakeInterpreter(_error(FailureKind.FORMAT_VIOLATION, "{bad"), (OUTPUT, RAW))
    )
    record = _record(FailureKind.FORMAT_VIOLATION, "{bad")
    assert final == {
        "a_input": A_INPUT,
        "unrelated": "kept",
        "a_output": OUTPUT,
        "a_output_raw": RAW,
        "model_errors": [record],
    }
    assert events == [model_error_event(record)]


@pytest.mark.asyncio
async def test_node_failure_writes_failure_and_records() -> None:
    final, events = await _run(
        FakeInterpreter(
            _error(FailureKind.FORMAT_VIOLATION, "{bad1"),
            _error(FailureKind.FORMAT_VIOLATION, "{bad2"),
        )
    )
    records = [
        _record(FailureKind.FORMAT_VIOLATION, "{bad1"),
        _record(FailureKind.FORMAT_VIOLATION, "{bad2"),
    ]
    assert final == {
        "a_input": A_INPUT,
        "unrelated": "kept",
        "failure": TurnFailure(kind=FailureKind.FORMAT_VIOLATION),
        "model_errors": records,
    }
    assert events == [model_error_event(r) for r in records]


@pytest.mark.asyncio
async def test_node_no_response_writes_failure_without_records() -> None:
    final, events = await _run(FakeInterpreter(_error(FailureKind.NO_RESPONSE)))
    assert final["failure"] == TurnFailure(kind=FailureKind.NO_RESPONSE)
    assert final.get("model_errors", []) == []
    assert "a_output" not in final
    assert events == []
