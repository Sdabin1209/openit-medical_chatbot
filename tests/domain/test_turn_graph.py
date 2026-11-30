from collections.abc import Callable, Mapping
from dataclasses import replace

import pytest
from langgraph.graph import END, START

from openit.adapters.questionnaire.phrase_book import DataPhraseBook
from openit.domain.enablement import enablement
from openit.domain.ports import CounselorError, InterpreterError, PhraseRenderError
from openit.domain.revisit import ItemNotRevisitable, reopen, revisitable_items
from openit.domain.turn.account_failure import account_failure
from openit.domain.turn.counselor_input import build_revisit_input
from openit.domain.turn.events import model_error_event, token_event
from openit.domain.turn_graph import (
    TurnState,
    _route_after_apply_values,
    _route_after_counsel,
    _route_after_counselor_input,
    _route_after_count_reasks,
    _route_after_interpret,
    build_turn_graph,
    run_revisit,
    run_turn,
)
from openit.domain.types import (
    REASK_LIMIT,
    Action,
    AOutput,
    EnableCondition,
    Enablement,
    FailureKind,
    ModelErrorRecord,
    Operator,
    SessionState,
    SessionStatus,
    TurnFailure,
    TurnRecord,
    TurnResult,
    ValueOut,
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


# --- a revisit (Q97) -------------------------------------------------------------------

BOOK = DataPhraseBook(LOADED)
PERIOD = "Q4_1.period"


def _asking_q7_2(**update: object) -> SessionState:
    """Asking Q7_2 after Q4 and Q4_1 were answered and Q7_1 was held."""
    return make_session(
        MINI,
        "Q7_2",
        {SMOKES: True, YEARS: 10, PERIOD: "long"},
        closed=frozenset({"Q4", "Q4_1", "Q7_1"}),
        blank_reasons={"Q7_1[soju].amount": "UNCERTAIN"},
    ).model_copy(update=update)


def _ended(**update: object) -> SessionState:
    ended = {"closed": frozenset({"Q4", "Q4_1", "Q7_1", "Q7_2"}), "status": SessionStatus.ENDED}
    return _asking_q7_2(**{**ended, **update})


async def _revisit(
    session: SessionState,
    item_id: str,
    replies: tuple[CounselorReply, ...] = (["다시", " 여쭐게요"],),
    ports_book: DataPhraseBook | None = None,
) -> tuple[TurnResult, FakeInterpreter, FakeCounselor, list[Mapping[str, object]]]:
    interpreter = FakeInterpreter()
    counselor = FakeCounselor(*replies)
    ports = make_ports(LOADED, interpreter, counselor)
    if ports_book is not None:
        ports = replace(ports, phrase_book=ports_book)
    events: list[Mapping[str, object]] = []
    result = await run_revisit(session, item_id, ports, events.append)
    return result, interpreter, counselor, events


@pytest.mark.asyncio
async def test_revisit_asks_the_item_again_through_b_without_a() -> None:
    start = _asking_q7_2(failure_streak=1)
    result, interpreter, counselor, events = await _revisit(start, "Q4_1")

    assert interpreter.calls == []
    (b_input,) = counselor.calls
    assert b_input == build_revisit_input("Q4_1", start.saved, BOOK, MINI)
    assert set(b_input) == {"action", "ask", "known", "next", "reason", "topic", "user_utterance"}
    assert (b_input["action"], b_input["reason"]) == ("REASK", "MISSING")
    assert b_input["next"] == {
        "question_id": "Q4_1",
        "text": BOOK.question("Q4_1"),
        "type": "SAME",
    }
    assert b_input["ask"] == b_input["topic"] == BOOK.topic("Q4_1")
    assert b_input["known"] == BOOK.known(
        [
            ValueOut(key=YEARS, value=10, approximate=False),
            ValueOut(key=PERIOD, value="long", approximate=False),
        ]
    )
    assert b_input["user_utterance"] == BOOK.revisit_utterance("Q4_1")

    assert result.failure is None
    assert result.reply == "다시 여쭐게요"
    assert result.state == reopen(start, MINI, "Q4_1").model_copy(
        update={"last_reply": "다시 여쭐게요", "failure_streak": 0}
    )
    assert result.record == TurnRecord(
        a_input=None, a_output_raw=None, b_input=dict(b_input), reply="다시 여쭐게요"
    )
    assert result.model_errors == ()
    assert events == [token_event("다시"), token_event(" 여쭐게요")]


@pytest.mark.asyncio
async def test_revisit_of_an_ended_session_makes_it_active() -> None:
    result, _, _, _ = await _revisit(_ended(), "Q4")

    assert result.failure is None
    assert result.state.status is SessionStatus.ACTIVE
    assert result.state.current_item == "Q4"
    assert "Q4" not in result.state.closed


@pytest.mark.asyncio
async def test_revisit_refuses_an_item_that_is_not_revisitable() -> None:
    with pytest.raises(ItemNotRevisitable) as caught:
        await _revisit(_asking_q7_2(), "Q7_2", replies=())
    assert caught.value.item_id == "Q7_2"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [SessionStatus.ABORTED, SessionStatus.CLOSED])
async def test_revisit_needs_an_active_or_ended_session(status: SessionStatus) -> None:
    with pytest.raises(ValueError, match="active or ended"):
        await _revisit(_ended(status=status), "Q4", replies=())


@pytest.mark.asyncio
async def test_after_answering_the_revisited_item_the_first_open_item_comes_next() -> None:
    revisited, _, _, _ = await _revisit(_asking_q7_2(), "Q4_1")
    answer = a_output(Action.CORRECT, a_value(YEARS, 12))
    result, interpreter, counselor, _ = await _turn(revisited.state, ((answer, RAW),), (["네"],))

    assert interpreter.calls[0].question_id == "Q4_1"
    assert interpreter.calls[0].current_question == revisited.reply
    assert result.failure is None
    assert result.state.saved[YEARS] == 12
    assert result.state.current_item == "Q7_2"
    assert counselor.calls[0]["next"] == {
        "question_id": "Q7_2",
        "text": BOOK.question("Q7_2"),
        "type": "NEXT",
    }


@pytest.mark.asyncio
async def test_after_answering_the_revisited_item_an_ended_session_ends_again() -> None:
    revisited, _, _, _ = await _revisit(_ended(), "Q4_1")
    answer = a_output(Action.NEXT, a_value(YEARS, 12), a_value(PERIOD, "short"))
    result, _, counselor, _ = await _turn(revisited.state, ((answer, RAW),), (["감사합니다"],))

    assert result.failure is None
    assert counselor.calls[0]["next"] == {"type": "END"}
    assert result.state.status is SessionStatus.ENDED
    assert result.state.closed == {"Q4", "Q4_1", "Q7_1", "Q7_2"}


@pytest.mark.asyncio
async def test_a_child_item_turned_off_by_the_new_answer_keeps_its_values_hidden() -> None:
    """R12, Q79: Q4_1 no longer applies; its values stay stored and it is not asked."""
    revisited, _, _, _ = await _revisit(_asking_q7_2(), "Q4")
    answer = a_output(Action.NEXT, a_value(SMOKES, False))
    result, _, _, _ = await _turn(revisited.state, ((answer, RAW),), (["네"],))

    state = result.state
    assert state.saved == {SMOKES: False, YEARS: 10, PERIOD: "long"}
    assert enablement(MINI.item("Q4_1"), MINI, state.saved) is Enablement.NOT_APPLICABLE
    assert state.current_item == "Q7_2"
    assert revisitable_items(state, MINI) == {"Q4", "Q7_1"}


@pytest.mark.asyncio
async def test_a_child_item_turned_on_by_the_new_answer_is_asked_next() -> None:
    """Q4 was "아니요", so Q4_1 was off and never asked; answering Q4 again with "예" turns
    Q4_1 on, and the data's order asks it before going back to Q7_2."""
    start = make_session(
        MINI,
        "Q7_2",
        {SMOKES: False},
        closed=frozenset({"Q4", "Q7_1"}),
        blank_reasons={"Q7_1[soju].amount": "UNCERTAIN"},
    )
    assert enablement(MINI.item("Q4_1"), MINI, start.saved) is Enablement.NOT_APPLICABLE
    revisited, _, _, _ = await _revisit(start, "Q4")
    answer = a_output(Action.NEXT, a_value(SMOKES, True))
    result, _, counselor, _ = await _turn(revisited.state, ((answer, RAW),), (["네"],))

    assert result.failure is None
    assert result.state.saved[SMOKES] is True
    assert result.state.current_item == "Q4_1"
    assert "Q4_1" not in result.state.closed
    assert counselor.calls[0]["next"] == {
        "question_id": "Q4_1",
        "text": BOOK.question("Q4_1"),
        "type": "NEXT",
    }


@pytest.mark.asyncio
async def test_re_asks_after_a_revisit_count_from_the_start() -> None:
    """The other item's re-ask count is dropped (spec item 2): the revisited item's first
    REASK counts 1, and only its third skips it (Q21)."""
    revisited, _, _, _ = await _revisit(_asking_q7_2(reask_item="Q7_2", reask_count=2), "Q4_1")
    state = revisited.state
    counts = []
    for _ in range(2):
        result, _, _, _ = await _turn(state, (_reask(YEARS),), (["다시"],))
        state = result.state
        counts.append((state.reask_item, state.reask_count, state.current_item))

    assert counts == [("Q4_1", 1, "Q4_1"), ("Q4_1", 2, "Q4_1")]


@pytest.mark.asyncio
async def test_a_failed_revisit_of_an_ended_session_keeps_it_ended_and_uncounted() -> None:
    start = _ended(failure_streak=2)
    error = CounselorError(FailureKind.SERVER_ERROR)
    result, _, counselor, _ = await _revisit(start, "Q4", replies=([error],))

    assert result.failure == TurnFailure(kind=FailureKind.SERVER_ERROR)
    assert result.state == start  # not reopened, still ended, streak unchanged
    assert result.reply is None
    assert result.record is None
    assert result.model_errors == (
        ModelErrorRecord(
            kind=FailureKind.SERVER_ERROR, raw_output=None, model_input=dict(counselor.calls[0])
        ),
    )


@pytest.mark.asyncio
async def test_a_failed_revisit_of_an_active_session_is_counted() -> None:
    start = _asking_q7_2(failure_streak=1)
    error = CounselorError(FailureKind.TRUNCATED)
    result, _, _, _ = await _revisit(start, "Q4_1", replies=(["앞", error],))

    _failed(result, start, FailureKind.TRUNCATED)
    assert result.state.failure_streak == 2
    assert "Q4_1" in result.state.closed


class _NoRevisitBook(DataPhraseBook):
    def revisit_utterance(self, item_id: str) -> str:
        raise PhraseRenderError(item_id)


@pytest.mark.asyncio
async def test_a_revisit_without_its_phrase_is_unbuildable() -> None:
    start = _asking_q7_2()
    result, _, counselor, _ = await _revisit(
        start, "Q4_1", replies=(), ports_book=_NoRevisitBook(LOADED)
    )

    _failed(result, start, FailureKind.UNBUILDABLE)
    assert counselor.calls == []
    assert result.model_errors == (
        ModelErrorRecord(
            kind=FailureKind.UNBUILDABLE, raw_output=None, model_input={}, detail="Q4_1"
        ),
    )


@pytest.mark.asyncio
async def test_a_correct_of_another_item_right_after_a_revisit_closes_the_reopened_item() -> None:
    """Q82 characterization (ADR 0017): saved state alone decides. Q4_1 is reopened with all
    its fields saved, so a CORRECT of another item (Q4) closes it; the conversation moves on
    to the first open item and the patient has to revisit Q4_1 again."""
    revisited, _, _, _ = await _revisit(_asking_q7_2(), "Q4_1")
    answer = a_output(Action.CORRECT, a_value(SMOKES, True))
    result, _, counselor, _ = await _turn(revisited.state, ((answer, RAW),), (["네"],))

    assert result.failure is None
    assert "Q4_1" in result.state.closed
    assert result.state.saved[YEARS] == 10
    assert result.state.current_item == "Q7_2"
    assert counselor.calls[0]["next"] == {
        "question_id": "Q7_2",
        "text": BOOK.question("Q7_2"),
        "type": "NEXT",
    }
