import operator
from typing import Annotated, Any, TypedDict

import pytest

from openit.domain.turn.events import model_error_event
from openit.domain.turn.record_unbuildable import RecordUnbuildableIn, record_unbuildable_node
from openit.domain.types import AInput, FailureKind, ModelErrorRecord, TurnFailure
from tests.domain.turn.fakes import load_mini, make_ports, run_node

RAW = '{"raw": "A output"}'


class _State(TypedDict, total=False):
    a_input: AInput
    a_output_raw: str
    failure: TurnFailure
    unbuildable_detail: str
    model_errors: Annotated[list[ModelErrorRecord], operator.add]


async def _run(values: _State) -> tuple[dict[str, Any], list[dict[str, object]]]:
    final, events = await run_node(
        _State,
        record_unbuildable_node,
        RecordUnbuildableIn,
        values,
        make_ports(load_mini()),
    )
    return final, [dict(event) for event in events]


@pytest.mark.asyncio
async def test_records_a_input_and_raw_output_in_state_and_stream() -> None:
    a_input = AInput(question_id="Q4", current_question="q", user_utterance="u", state={})
    final, events = await _run(
        {
            "a_input": a_input,
            "a_output_raw": RAW,
            "failure": TurnFailure(kind=FailureKind.UNBUILDABLE),
        }
    )

    record = ModelErrorRecord(
        kind=FailureKind.UNBUILDABLE,
        raw_output=RAW,
        model_input=a_input.model_dump(mode="json"),
    )
    assert final["model_errors"] == [record]
    assert events == [model_error_event(record)]


@pytest.mark.asyncio
async def test_first_turn_records_no_model_input() -> None:
    final, events = await _run({"failure": TurnFailure(kind=FailureKind.UNBUILDABLE)})

    record = ModelErrorRecord(kind=FailureKind.UNBUILDABLE, raw_output=None, model_input={})
    assert final["model_errors"] == [record]
    assert events == [model_error_event(record)]


@pytest.mark.asyncio
async def test_detail_says_what_the_data_lacks() -> None:
    final, _ = await _run(
        {
            "a_output_raw": RAW,
            "failure": TurnFailure(kind=FailureKind.UNBUILDABLE),
            "unbuildable_detail": "Q9.unknown",
        }
    )

    (record,) = final["model_errors"]
    assert isinstance(record, ModelErrorRecord)
    assert record.detail == "Q9.unknown"
