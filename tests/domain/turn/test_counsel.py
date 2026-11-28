import operator
from collections.abc import AsyncIterator, Mapping
from typing import Annotated, TypedDict
from unittest.mock import patch

import pytest
from langgraph.runtime import Runtime

from openit.domain.ports import CounselorError
from openit.domain.turn.counsel import CounselIn, CounselOut, collect_reply, counsel_node
from openit.domain.turn.events import model_error_event
from openit.domain.types import (
    RECORDED_FAILURES,
    FailureKind,
    ModelErrorRecord,
    SessionState,
    TurnFailure,
)
from tests.domain.turn.fakes import FakeCounselor, load_mini, make_ports, make_session, run_node

B_INPUT: dict[str, object] = {"action": "NEXT", "next": {"question_id": "Q4"}}


@pytest.mark.asyncio
async def test_tokens_emitted_in_order_and_joined() -> None:
    emitted: list[str] = []
    reply = await collect_reply(FakeCounselor(["안", "녕", "하세요"]), B_INPUT, emitted.append)
    assert emitted == ["안", "녕", "하세요"]
    assert reply == "안녕하세요"


@pytest.mark.asyncio
async def test_collect_reply_closes_stream_on_failure() -> None:
    closed: list[bool] = []

    class Counselor:
        def stream(self, b_input: Mapping[str, object]) -> AsyncIterator[str]:
            return self._gen()

        async def _gen(self) -> AsyncIterator[str]:
            try:
                yield "안"
                yield "녕"
            finally:
                closed.append(True)

    def emit(_: str) -> None:
        raise RuntimeError("the consumer fails mid-stream")

    with pytest.raises(RuntimeError):
        await collect_reply(Counselor(), B_INPUT, emit)
    assert closed == [True]  # closed by collect_reply, not left to garbage collection


@pytest.mark.asyncio
async def test_counselor_error_propagates() -> None:
    emitted: list[str] = []
    counselor = FakeCounselor(["안", CounselorError(FailureKind.TRUNCATED)])
    with pytest.raises(CounselorError) as caught:
        await collect_reply(counselor, B_INPUT, emitted.append)
    assert caught.value.kind is FailureKind.TRUNCATED
    assert emitted == ["안"]


def test_recorded_failures_are_every_kind_but_no_response() -> None:
    assert set(RECORDED_FAILURES) == {
        FailureKind.FORMAT_VIOLATION,
        FailureKind.SERVER_ERROR,
        FailureKind.TIMEOUT_AFTER_FIRST_TOKEN,
        FailureKind.TRUNCATED,
        FailureKind.UNBUILDABLE,
    }


class _State(TypedDict, total=False):
    updated_session: SessionState
    b_input: dict[str, object]
    reply: str
    failure: TurnFailure
    model_errors: Annotated[list[ModelErrorRecord], operator.add]
    unrelated: str


async def _call(counselor: FakeCounselor) -> CounselOut:
    runtime = Runtime(context=make_ports(load_mini(), counselor=counselor))
    session = make_session(load_mini().questionnaire, "Q4")
    state = CounselIn(updated_session=session, b_input=B_INPUT)
    with patch("openit.domain.turn.counsel.get_stream_writer", return_value=lambda _: None):
        return await counsel_node(state, runtime)


async def _run(counselor: FakeCounselor) -> tuple[dict[str, object], list[object]]:
    loaded = load_mini()
    session = make_session(loaded.questionnaire, "Q4")
    final, events = await run_node(
        _State,
        counsel_node,
        CounselIn,
        {"updated_session": session, "b_input": B_INPUT, "unrelated": "kept"},
        make_ports(loaded, counselor=counselor),
    )
    return final, list(events)


@pytest.mark.asyncio
async def test_node_success_streams_tokens_and_sets_last_reply() -> None:
    final, events = await _run(FakeCounselor(["a", "b"]))
    assert events == [{"type": "token", "text": "a"}, {"type": "token", "text": "b"}]
    assert final["reply"] == "ab"
    updated = final["updated_session"]
    assert isinstance(updated, SessionState)
    assert updated.last_reply == "ab"
    assert "failure" not in final
    assert final["unrelated"] == "kept"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", [FailureKind.SERVER_ERROR, FailureKind.TRUNCATED])
async def test_node_recorded_failure_writes_failure_record_and_event(kind: FailureKind) -> None:
    final, events = await _run(FakeCounselor(["a", CounselorError(kind)]))
    record = ModelErrorRecord(kind=kind, raw_output="a", model_input=B_INPUT)
    assert final["failure"] == TurnFailure(kind=kind)
    assert final["model_errors"] == [record]
    assert events == [{"type": "token", "text": "a"}, model_error_event(record)]
    assert "reply" not in final
    # A failed turn is thrown away (Q72): the node adds no turn state; the input's is untouched.
    updated = final["updated_session"]
    assert isinstance(updated, SessionState)
    assert updated.last_reply == "counselor said this"


@pytest.mark.asyncio
async def test_node_failure_output_has_no_session() -> None:
    out = await _call(FakeCounselor(["a", CounselorError(FailureKind.TRUNCATED)]))
    assert out.updated_session is None


@pytest.mark.asyncio
async def test_node_error_before_any_token_records_no_raw_output() -> None:
    final, _ = await _run(FakeCounselor([CounselorError(FailureKind.SERVER_ERROR)]))
    assert final["model_errors"] == [
        ModelErrorRecord(kind=FailureKind.SERVER_ERROR, raw_output=None, model_input=B_INPUT)
    ]


@pytest.mark.asyncio
async def test_node_no_response_writes_failure_without_record() -> None:
    final, events = await _run(FakeCounselor([CounselorError(FailureKind.NO_RESPONSE)]))
    assert final["failure"] == TurnFailure(kind=FailureKind.NO_RESPONSE)
    assert final.get("model_errors", []) == []
    assert events == []
