from collections.abc import Callable, Mapping
from dataclasses import replace

import pytest
from langgraph.graph import END, START

from openit.adapters.questionnaire.phrase_book import DataPhraseBook
from openit.domain.ports import CounselorError, InterpreterError, PhraseRenderError
from openit.domain.turn.account_failure import account_failure
from openit.domain.turn.events import model_error_event, token_event
from openit.domain.turn_graph import (
    TurnState,
    _route_after_apply_values,
    _route_after_counsel,
    _route_after_counselor_input,
    _route_after_count_reasks,
    _route_after_interpret,
    build_turn_graph,
    run_turn,
)
from openit.domain.types import (
    REASK_LIMIT,
    Action,
    AOutput,
    EnableCondition,
    FailureKind,
    ModelErrorRecord,
    Operator,
    SessionState,
    SessionStatus,
    TurnFailure,
    TurnResult,
)
from tests.domain.turn.fakes import (
    CounselorReply,
    FakeCounselor,
    FakeInterpreter,
    InterpreterStep,
    a_output,
    a_value,
    load_mini,
    make_ports,
    make_session,
)

LOADED = load_mini()
MINI = LOADED.questionnaire
UTTERANCE = "patient said this"
RAW = '{"raw": "A output"}'
SMOKES = "Q4.answer"
YEARS = "Q4_1.years"
MAX_SOJU = "Q7_2[soju].amount"


def _first_session() -> SessionState:
    return SessionState(questionnaire_url=MINI.url, questionnaire_version=MINI.version)


def _q4_session(*, failure_streak: int = 0) -> SessionState:
    return make_session(MINI, "Q4").model_copy(update={"failure_streak": failure_streak})


def _next_no() -> tuple[AOutput, str]:
    return a_output(Action.NEXT, a_value(SMOKES, False)), RAW


async def _turn(
    session: SessionState,
    steps: tuple[InterpreterStep, ...] = (),
    replies: tuple[CounselorReply, ...] = (),
    *,
    utterance: str | None = UTTERANCE,
) -> tuple[TurnResult, FakeInterpreter, FakeCounselor, list[Mapping[str, object]]]:
    interpreter = FakeInterpreter(*steps)
    counselor = FakeCounselor(*replies)
    events: list[Mapping[str, object]] = []
    result = await run_turn(
        session, utterance, make_ports(LOADED, interpreter, counselor), events.append
    )
    return result, interpreter, counselor, events


def _failed(result: TurnResult, start: SessionState, kind: FailureKind) -> None:
    """A failed turn leaves only the failure accounting on the turn-start state (Q72)."""
    assert result.failure == TurnFailure(kind=kind)
    assert result.state == account_failure(start, TurnFailure(kind=kind))
    assert result.reply is None
    assert result.record is None


@pytest.mark.asyncio
async def test_first_turn_start_path() -> None:
    start = _first_session()
    result, interpreter, counselor, _ = await _turn(
        start, replies=(["안녕", "하세요"],), utterance=None
    )

    assert interpreter.calls == []
    assert len(counselor.calls) == 1
    b_input = counselor.calls[0]
    assert b_input["action"] == "START"
    assert result.failure is None
    assert result.reply == "안녕하세요"
    assert result.state.current_item == "Q4"
    assert result.state.last_reply == "안녕하세요"
    assert result.state.status is SessionStatus.ACTIVE
    assert result.record is not None
    assert result.record.a_input is None
    assert result.record.a_output_raw is None
    assert result.record.b_input == b_input
    assert result.record.reply == "안녕하세요"
    assert result.model_errors == ()


@pytest.mark.asyncio
async def test_first_turn_with_utterance_rejected() -> None:
    with pytest.raises(ValueError):
        await _turn(_first_session(), replies=(["안녕"],), utterance=UTTERANCE)


@pytest.mark.asyncio
async def test_normal_turn_without_utterance_rejected() -> None:
    with pytest.raises(ValueError):
        await _turn(_q4_session(), (_next_no(),), (["다음"],), utterance=None)


@pytest.mark.asyncio
async def test_ended_session_rejected() -> None:
    ended = _q4_session().model_copy(update={"status": SessionStatus.ENDED})
    with pytest.raises(ValueError, match="active"):
        await _turn(ended, (_next_no(),), (["다음"],))


@pytest.mark.asyncio
async def test_run_turn_refuses_closed_session() -> None:
    closed = _q4_session().model_copy(update={"status": SessionStatus.CLOSED})
    with pytest.raises(ValueError, match="active"):
        await _turn(closed, (_next_no(),), (["다음"],))


@pytest.mark.asyncio
async def test_aborted_session_rejected() -> None:
    aborted = _q4_session(failure_streak=3).model_copy(update={"status": SessionStatus.ABORTED})
    with pytest.raises(ValueError, match="active"):
        await _turn(aborted, (_next_no(),), (["다음"],))


@pytest.mark.asyncio
async def test_normal_turn_success_updates_state_and_record() -> None:
    start = _q4_session(failure_streak=2)
    result, interpreter, counselor, _ = await _turn(start, (_next_no(),), (["다음", " 질문"],))

    assert result.failure is None
    assert result.reply == "다음 질문"
    state = result.state
    assert state.saved == {SMOKES: False}
    assert "Q4" in state.closed
    assert state.current_item == "Q7_1"  # Q4_1 does not apply to a non-smoker
    assert state.last_reply == "다음 질문"
    assert state.failure_streak == 0  # Q69
    assert state.status is SessionStatus.ACTIVE
    assert len(interpreter.calls) == 1
    assert interpreter.calls[0].user_utterance == UTTERANCE
    assert result.record is not None
    assert result.record.a_input == interpreter.calls[0]
    assert result.record.a_output_raw == RAW
    assert result.record.b_input == counselor.calls[0]
    assert result.record.reply == "다음 질문"
    assert result.model_errors == ()


@pytest.mark.asyncio
async def test_format_violation_then_success_records_one_error() -> None:
    violation = InterpreterError(FailureKind.FORMAT_VIOLATION, raw="{bad")
    result, interpreter, _, _ = await _turn(_q4_session(), (violation, _next_no()), (["다음"],))

    assert result.failure is None
    assert len(interpreter.calls) == 2
    assert result.model_errors == (
        ModelErrorRecord(
            kind=FailureKind.FORMAT_VIOLATION,
            raw_output="{bad",
            model_input=interpreter.calls[0].model_dump(mode="json"),
        ),
    )


@pytest.mark.asyncio
async def test_two_format_violations_counted_and_state_discarded() -> None:
    start = _q4_session()
    first = InterpreterError(FailureKind.FORMAT_VIOLATION, raw="{bad")
    second = InterpreterError(FailureKind.FORMAT_VIOLATION, raw="{worse")
    result, interpreter, counselor, _ = await _turn(start, (first, second))

    _failed(result, start, FailureKind.FORMAT_VIOLATION)
    assert result.state.failure_streak == 1
    assert len(interpreter.calls) == 2
    assert counselor.calls == []
    assert [record.raw_output for record in result.model_errors] == ["{bad", "{worse"]


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["interpreter", "counselor"])
async def test_server_error_counted(model: str) -> None:
    start = _q4_session()
    if model == "interpreter":
        steps: tuple[InterpreterStep, ...] = (InterpreterError(FailureKind.SERVER_ERROR),)
        replies: tuple[CounselorReply, ...] = ()
    else:
        steps, replies = (_next_no(),), ([CounselorError(FailureKind.SERVER_ERROR)],)
    result, _, _, _ = await _turn(start, steps, replies)

    _failed(result, start, FailureKind.SERVER_ERROR)
    assert result.state.failure_streak == 1
    assert [record.kind for record in result.model_errors] == [FailureKind.SERVER_ERROR]


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["interpreter", "counselor"])
async def test_no_response_not_counted(model: str) -> None:
    start = _q4_session(failure_streak=1)
    if model == "interpreter":
        steps: tuple[InterpreterStep, ...] = (InterpreterError(FailureKind.NO_RESPONSE),)
        replies: tuple[CounselorReply, ...] = ()
    else:
        steps, replies = (_next_no(),), ([CounselorError(FailureKind.NO_RESPONSE)],)
    result, _, _, _ = await _turn(start, steps, replies)

    _failed(result, start, FailureKind.NO_RESPONSE)
    assert result.state == start  # neither counted nor reset (Q20)
    assert result.model_errors == ()


@pytest.mark.asyncio
async def test_truncated_counted() -> None:
    start = _q4_session()
    result, _, counselor, _ = await _turn(
        start, (_next_no(),), (["앞", CounselorError(FailureKind.TRUNCATED)],)
    )

    _failed(result, start, FailureKind.TRUNCATED)
    assert result.state.saved == {}  # A's value of the failed turn is thrown away (Q72)
    assert result.state.current_item == "Q4"
    assert result.model_errors == (
        ModelErrorRecord(
            kind=FailureKind.TRUNCATED, raw_output="앞", model_input=dict(counselor.calls[0])
        ),
    )


@pytest.mark.asyncio
async def test_timeout_after_first_token_counted() -> None:
    """The application's Counselor wrapper raises this kind once the 30 s budget after the
    first token runs out (design 10.1); counsel records the partial reply and B's input."""
    start = _q4_session()
    timeout = CounselorError(FailureKind.TIMEOUT_AFTER_FIRST_TOKEN)
    result, _, counselor, events = await _turn(start, (_next_no(),), (["앞", "부분", timeout],))

    _failed(result, start, FailureKind.TIMEOUT_AFTER_FIRST_TOKEN)
    assert result.state.failure_streak == 1
    assert result.state.saved == {}  # the turn is thrown away (Q72)
    assert result.state.current_item == "Q4"
    record = ModelErrorRecord(
        kind=FailureKind.TIMEOUT_AFTER_FIRST_TOKEN,
        raw_output="앞부분",
        model_input=dict(counselor.calls[0]),
    )
    assert result.model_errors == (record,)
    assert events == [token_event("앞"), token_event("부분"), model_error_event(record)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "output",
    [
        # apply_values looks up every key of A's output; none of these is in the data.
        a_output(Action.NEXT, a_value("Q9.unknown", 1)),
        a_output(Action.CORRECT, a_value("Q9.unknown", 1)),
        a_output(
            Action.REASK,
            a_value("Q9.unknown", None, save=False, status="MISSING"),
            targets=("Q9.unknown",),
            reason="MISSING",
        ),
    ],
    ids=["next_saved_key", "correct_saved_key", "reask_target"],
)
async def test_unbuildable_counted_no_retry(output: AOutput) -> None:
    start = _q4_session()
    result, interpreter, counselor, events = await _turn(start, ((output, RAW),))

    _failed(result, start, FailureKind.UNBUILDABLE)
    assert result.state.failure_streak == 1
    assert len(interpreter.calls) == 1  # no retry (Q64)
    assert counselor.calls == []
    record = ModelErrorRecord(
        kind=FailureKind.UNBUILDABLE,
        raw_output=RAW,
        model_input=interpreter.calls[0].model_dump(mode="json"),
        detail="Q9.unknown",  # the key the questionnaire data lacks
    )
    assert result.model_errors == (record,)
    assert events == [model_error_event(record)]


@pytest.mark.asyncio
async def test_unknown_second_hold_target_is_unbuildable() -> None:
    """Only the first target picks the topic, so an unknown second target would otherwise
    pass through and be stored as a blank reason (Q64)."""
    start = make_session(MINI, "Q4_1", {SMOKES: True}, closed=frozenset({"Q4"}))
    output = a_output(Action.HOLD, targets=(YEARS, "Q9.unknown"), reason="UNCERTAIN")
    result, _, counselor, _ = await _turn(start, ((output, RAW),), (["모름"],))

    _failed(result, start, FailureKind.UNBUILDABLE)
    assert counselor.calls == []
    assert [(record.kind, record.detail) for record in result.model_errors] == [
        (FailureKind.UNBUILDABLE, "Q9.unknown")
    ]


class _NoTopicBook(DataPhraseBook):
    """A phrase book whose data lacks every item's topic."""

    def topic(self, item_id: str) -> str:
        raise PhraseRenderError(item_id)


@pytest.mark.asyncio
async def test_unbuildable_phrase_data_counted() -> None:
    """counselor_input: the phrase data lacks a phrase B's input needs (PhraseRenderError)."""
    start = _q4_session()
    interpreter = FakeInterpreter(_next_no())
    counselor = FakeCounselor()
    ports = replace(make_ports(LOADED, interpreter, counselor), phrase_book=_NoTopicBook(LOADED))
    result = await run_turn(start, UTTERANCE, ports)

    _failed(result, start, FailureKind.UNBUILDABLE)
    assert counselor.calls == []
    assert result.model_errors == (
        ModelErrorRecord(
            kind=FailureKind.UNBUILDABLE,
            raw_output=RAW,
            model_input=interpreter.calls[0].model_dump(mode="json"),
            detail="Q4",  # the PhraseRenderError message: the topic item
        ),
    )


@pytest.mark.asyncio
async def test_unbuildable_first_turn_counted() -> None:
    start = _first_session()
    counselor = FakeCounselor()
    ports = replace(make_ports(LOADED, counselor=counselor), phrase_book=_NoTopicBook(LOADED))
    result = await run_turn(start, None, ports)

    _failed(result, start, FailureKind.UNBUILDABLE)
    assert counselor.calls == []
    assert result.model_errors == (
        ModelErrorRecord(
            kind=FailureKind.UNBUILDABLE, raw_output=None, model_input={}, detail="Q4"
        ),
    )


@pytest.mark.asyncio
async def test_data_key_error_is_not_unbuildable() -> None:
    """Only a KeyError on one of A's keys is UNBUILDABLE (Q64). A KeyError on a key that
    only the questionnaire data names is a data bug and propagates."""
    broken_item = MINI.item("Q7_2").model_copy(
        update={
            "conditions": (
                EnableCondition(field_key="Q0.missing", operator=Operator.EQ, value=True),
            )
        }
    )
    broken = MINI.model_copy(
        update={"items": tuple(broken_item if i.id == "Q7_2" else i for i in MINI.items)}
    )
    ports = replace(
        make_ports(LOADED, FakeInterpreter(_next_no()), FakeCounselor(["다음"])),
        questionnaire=broken,
    )

    with pytest.raises(KeyError) as caught:
        await run_turn(_q4_session(), UTTERANCE, ports)  # apply_values evaluates Q7_2
    assert caught.value.args == ("Q0.missing",)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "streak"), [(FailureKind.SERVER_ERROR, 1), (FailureKind.NO_RESPONSE, 0)]
)
async def test_first_turn_counselor_failure(kind: FailureKind, streak: int) -> None:
    start = _first_session()
    result, interpreter, _, _ = await _turn(
        start, replies=([CounselorError(kind)],), utterance=None
    )

    _failed(result, start, kind)
    assert result.state.failure_streak == streak
    assert result.state.current_item is None  # START's first item is thrown away too (Q72)
    assert interpreter.calls == []


def _reask(target: str) -> tuple[AOutput, str]:
    output = a_output(
        Action.REASK,
        a_value(target, None, save=False, status="MISSING"),
        targets=(target,),
        reason="MISSING",
    )
    return output, RAW


@pytest.mark.asyncio
async def test_limit_skip_with_next_item() -> None:
    start = make_session(
        MINI,
        "Q4_1",
        {SMOKES: True},
        closed=frozenset({"Q4"}),
        reask_item="Q4_1",
        reask_count=2,
    )
    result, _, counselor, _ = await _turn(start, (_reask(YEARS),), (["넘어갑니다"],))

    assert result.failure is None
    b_input = counselor.calls[0]
    assert b_input["action"] == "SKIP"
    assert b_input["reason"] == "LIMIT_REACHED"
    assert b_input["next"] == {
        "question_id": "Q7_1",
        "text": make_ports(LOADED).phrase_book.question("Q7_1"),
        "type": "NEXT",
    }
    state = result.state
    assert "Q4_1" in state.closed
    assert state.blank_reasons == {YEARS: REASK_LIMIT}
    assert state.current_item == "Q7_1"
    assert state.reask_count == 0
    assert state.last_reply == "넘어갑니다"
    assert state.status is SessionStatus.ACTIVE


@pytest.mark.asyncio
async def test_limit_skip_then_end_uses_closing() -> None:
    start = make_session(
        MINI,
        "Q7_2",
        {SMOKES: False},
        closed=frozenset({"Q4", "Q7_1"}),
        reask_item="Q7_2",
        reask_count=2,
    ).model_copy(update={"failure_streak": 1})
    result, _, counselor, events = await _turn(start, (_reask(MAX_SOJU),))  # no B reply scripted

    closing = make_ports(LOADED).phrase_book.closing()
    assert counselor.calls == []  # requirements §4: B is not called
    assert result.failure is None
    assert result.reply == closing
    assert result.state.last_reply == closing
    assert result.state.status is SessionStatus.ENDED
    assert result.state.failure_streak == 0
    assert result.state.blank_reasons == {MAX_SOJU: REASK_LIMIT}
    assert result.record is not None
    assert result.record.b_input is None
    assert result.record.a_output_raw == RAW
    assert result.record.reply == closing
    assert events == []


@pytest.mark.asyncio
async def test_end_sets_ended() -> None:
    start = make_session(MINI, "Q7_2", {SMOKES: False}, closed=frozenset({"Q4", "Q7_1"}))
    output = a_output(Action.NEXT, a_value(MAX_SOJU, 2), a_value("Q7_2[soju].unit", "bottle"))
    result, _, counselor, _ = await _turn(start, ((output, RAW),), (["감사합니다"],))

    assert result.failure is None
    assert counselor.calls[0]["next"] == {"type": "END"}
    assert result.state.status is SessionStatus.ENDED
    assert result.state.last_reply == "감사합니다"
    assert result.reply == "감사합니다"


@pytest.mark.asyncio
async def test_three_counted_failures_abort() -> None:
    state = _q4_session()
    statuses = []
    for _ in range(3):
        result, _, _, _ = await _turn(state, (InterpreterError(FailureKind.SERVER_ERROR),))
        state = result.state
        statuses.append((state.failure_streak, state.status))

    assert statuses == [
        (1, SessionStatus.ACTIVE),
        (2, SessionStatus.ACTIVE),
        (3, SessionStatus.ABORTED),
    ]


@pytest.mark.asyncio
async def test_tokens_and_model_errors_are_emitted() -> None:
    violation = InterpreterError(FailureKind.FORMAT_VIOLATION, raw="{bad")
    result, _, _, events = await _turn(_q4_session(), (violation, _next_no()), (["가", "나"],))

    (record,) = result.model_errors  # in state once, not again from the stream
    assert events == [model_error_event(record), token_event("가"), token_event("나")]


def test_router_returns_only_known_names() -> None:
    builder = build_turn_graph().builder
    known = set(builder.nodes) | {END}
    assert set(builder.branches) == {
        START,
        "interpret",
        "apply_values",
        "count_reasks",
        "counselor_input",
        "counsel",
    }
    for source, branches in builder.branches.items():
        for branch in branches.values():
            assert branch.ends is not None, f"{source}: router return type is not a Literal"
            assert set(branch.ends.values()) <= known, source


@pytest.mark.parametrize(
    ("router", "state", "target"),
    [
        (_route_after_interpret, {"failure": None}, "apply_values"),
        (_route_after_apply_values, {"failure": None}, "count_reasks"),
        (_route_after_count_reasks, {"failure": None}, "next_item"),
        (_route_after_counselor_input, {"failure": None, "b_input": {"action": "NEXT"}}, "counsel"),
        (_route_after_counsel, {"failure": None}, END),
    ],
)
def test_routers_ignore_an_explicit_none_failure(
    router: Callable[[TurnState], str], state: TurnState, target: str
) -> None:
    assert router(state) == target
