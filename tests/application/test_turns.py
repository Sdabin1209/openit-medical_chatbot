"""TurnService: utterance rules, the turn lease, the queue, the first-token budget, and saving.

The engine runs for real over the national health-screening questionnaire; A and B are
scripted fakes, or small fakes here that wait, hang or raise.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Coroutine, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final, Self, cast
from uuid import UUID, uuid4

import anyio
import pytest

from openit.adapters.questionnaire import read_questionnaire_dir
from openit.adapters.questionnaire.reader import DataQuestionnaireReader
from openit.adapters.queue.local import LocalTurnSlots
from openit.application import turns
from openit.application.errors import (
    InvalidUtterance,
    SessionBusy,
    SessionNotActive,
    SessionNotFound,
    TurnOutOfDate,
)
from openit.application.events import Done, Failed, Token, TurnErrorKind, TurnEvent, Waiting
from openit.application.questionnaires import QuestionnaireService
from openit.application.turns import TurnService, TurnTicket
from openit.domain.ports import (
    Counselor,
    CounselorError,
    Interpreter,
    InterpreterError,
    PhraseBook,
    PhraseRenderError,
    Ports,
    ReadQuestionnaire,
    SessionRepository,
    UnitOfWork,
    UnitOfWorkFactory,
)
from openit.domain.revisit import ItemNotRevisitable
from openit.domain.types import (
    Action,
    AInput,
    AOutput,
    FailureKind,
    PatientId,
    QuestionnaireContent,
    SessionState,
    SessionStatus,
    StoredModelError,
    StoredSession,
    StoredTurn,
    TurnResult,
)
from tests.application.test_questionnaires import _content as questionnaire_content
from tests.domain.turn.fakes import (
    FakeCounselor,
    FakeInterpreter,
    a_output,
    a_value,
    make_session,
)
from tests.support.memory_uow import memory_uow_factory

pytestmark = pytest.mark.asyncio

DIRECTORY = Path(__file__).resolve().parents[2] / "questionnaires" / "national-health-screening"
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
PATIENT = PatientId("patient")
OTHER = PatientId("other")
UTTERANCE: Final = "아니요, 없습니다."
RAW: Final = '{"raw": "A output"}'
GREETING: Final = ("안녕", "하세요")
FIRST_ITEM: Final = "Q1.D01"
DIAGNOSED: Final = "Q1.D01.diagnosed"
ON_MEDICATION: Final = "Q1.D01.on_medication"
# Short enough to keep the suite fast; the tests only assert lower bounds on time.
BUDGET: Final = 0.2
STALE_SECONDS: Final = 300.0


class SteppingClock:
    def __init__(self) -> None:
        self.current = NOW

    def now(self) -> datetime:
        return self.current


class GatedCounselor:
    """Streams its first token, then waits for `gate` before streaming the rest."""

    def __init__(self, first: str = "안녕", rest: str = "하세요") -> None:
        self.gate = asyncio.Event()
        self.cancelled = False
        self._first, self._rest = first, rest

    def stream(self, b_input: Mapping[str, object]) -> AsyncIterator[str]:
        return self._play()

    async def _play(self) -> AsyncIterator[str]:
        yield self._first
        try:
            await self.gate.wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        yield self._rest


class HangingInterpreter:
    """A format violation first, then a retry that never answers."""

    def __init__(self) -> None:
        self.calls = 0
        self.cancelled = False

    async def interpret(self, a_input: AInput) -> tuple[AOutput, str]:
        self.calls += 1
        if self.calls == 1:
            raise InterpreterError(FailureKind.FORMAT_VIOLATION, raw="{bad")
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        raise AssertionError("unreachable")


SECRET: Final = "the patient said something private"


class BrokenInterpreter:
    async def interpret(self, a_input: AInput) -> tuple[AOutput, str]:
        raise RuntimeError(SECRET)


class Faults:
    """Storage operations that raise: each one passes `skip` calls, then fails once."""

    def __init__(self) -> None:
        self._skips: dict[str, int] = {}

    def fail(self, operation: str, *, skip: int = 0) -> None:
        self._skips[operation] = skip

    def check(self, operation: str) -> None:
        if operation not in self._skips:
            return
        if self._skips[operation] > 0:
            self._skips[operation] -= 1
            return
        del self._skips[operation]
        raise RuntimeError(f"{operation} failed")


class _FaultySessions:
    """The memory session repository, with the operations in `faults` raising."""

    def __init__(self, inner: SessionRepository, faults: Faults) -> None:
        self._inner, self._faults = inner, faults

    def __getattr__(self, operation: str) -> Callable[..., Coroutine[object, object, object]]:
        method = cast(
            Callable[..., Coroutine[object, object, object]], getattr(self._inner, operation)
        )

        async def checked(*args: object, **kwargs: object) -> object:
            self._faults.check(operation)
            return await method(*args, **kwargs)

        return checked


class FaultyUnitOfWork:
    """A memory unit of work whose session operations and commit raise as `faults` say."""

    def __init__(self, inner: UnitOfWork, faults: Faults) -> None:
        self._inner, self._faults = inner, faults
        self.sessions = cast(SessionRepository, _FaultySessions(inner.sessions, faults))
        self.turns = inner.turns
        self.model_errors = inner.model_errors
        self.questionnaires = inner.questionnaires
        self.web_sessions = inner.web_sessions
        self.api_keys = inner.api_keys

    async def commit(self) -> None:
        self._faults.check("commit")
        await self._inner.commit()

    async def __aenter__(self) -> Self:
        await self._inner.__aenter__()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._inner.__aexit__(*exc)


class Setup:
    def __init__(self) -> None:
        self.factory: UnitOfWorkFactory = memory_uow_factory()
        # The service's storage; the test's own reads go around the faults.
        self.faults = Faults()
        self.clock = SteppingClock()
        self.questionnaires = QuestionnaireService(
            self.factory, DataQuestionnaireReader(), self.clock
        )
        self.read: ReadQuestionnaire
        self.version_id: int

    async def open(self) -> "Setup":
        files = read_questionnaire_dir(DIRECTORY)
        active = await self.questionnaires.activate(
            QuestionnaireContent(
                questionnaire_json=files.questionnaire_json,
                phrases_yaml=files.phrases_yaml,
                phrase_tables_yaml=files.phrase_tables_yaml,
            )
        )
        self.read, self.version_id = active.read, active.version_id
        return self

    def service(
        self,
        interpreter: Interpreter | None = None,
        counselor: Counselor | None = None,
        slots: LocalTurnSlots | None = None,
        budget: float = 5.0,
        phrase_book: PhraseBook | None = None,
    ) -> TurnService:
        ports = Ports(
            interpreter=interpreter or FakeInterpreter(),
            counselor=counselor or FakeCounselor(),
            phrase_book=phrase_book or self.read.phrase_book,
            questionnaire=self.read.questionnaire,
        )
        return TurnService(
            lambda: FaultyUnitOfWork(self.factory(), self.faults),
            ports,
            slots or LocalTurnSlots(1),
            self.clock,
            first_token_budget=budget,
            stale_lock_seconds=STALE_SECONDS,
        )

    def first_state(self) -> SessionState:
        q = self.read.questionnaire
        return SessionState(questionnaire_url=q.url, questionnaire_version=q.version)

    def later_state(self, failure_streak: int = 0) -> SessionState:
        state = make_session(self.read.questionnaire, FIRST_ITEM)
        return state.model_copy(update={"failure_streak": failure_streak})

    async def put(
        self,
        state: SessionState | None = None,
        *,
        owner: PatientId = PATIENT,
        turn_count: int = 0,
        processing_since: datetime | None = None,
    ) -> StoredSession:
        session = StoredSession(
            id=uuid4(),
            owner_id=owner,
            questionnaire_version_id=self.version_id,
            state=state or self.first_state(),
            turn_count=turn_count,
            processing_token=uuid4() if processing_since else None,
            processing_since=processing_since,
            created_at=NOW,
            updated_at=NOW,
        )
        async with self.factory() as uow:
            await uow.sessions.add(session)
            await uow.commit()
        return session

    async def stored(self, session_id: UUID) -> StoredSession:
        async with self.factory() as uow:
            session = await uow.sessions.get(session_id)
        assert session is not None
        return session

    async def turns(self, session_id: UUID) -> list[StoredTurn]:
        async with self.factory() as uow:
            return await uow.turns.list_for(session_id)

    async def errors(self, session_id: UUID) -> list[StoredModelError]:
        async with self.factory() as uow:
            return await uow.model_errors.list(session_id)


async def collect(events: AsyncIterator[TurnEvent]) -> list[TurnEvent]:
    return [event async for event in events]


async def close(events: AsyncGenerator[TurnEvent, None]) -> None:
    """What the consumer does when the patient goes away: close the stream generator."""
    await events.aclose()


def logged_context(record: logging.LogRecord) -> tuple[object, object, object]:
    fields = vars(record)
    return fields["session_id"], fields["turn_seq"], fields["error_kind"]


def greeting_counselor() -> FakeCounselor:
    return FakeCounselor(GREETING)


def next_no() -> tuple[AOutput, str]:
    output = a_output(Action.NEXT, a_value(DIAGNOSED, False), a_value(ON_MEDICATION, False))
    return output, RAW


def violation() -> InterpreterError:
    return InterpreterError(FailureKind.FORMAT_VIOLATION, raw="{bad")


async def assert_unchanged(s: Setup, before: StoredSession) -> None:
    """The turn was discarded: same state and count, no turn row, lease released."""
    after = await s.stored(before.id)
    assert after.state == before.state
    assert after.turn_count == before.turn_count
    assert after.processing_token is None
    assert after.processing_since is None
    assert await s.turns(before.id) == []


def failed(kind: TurnErrorKind, state: SessionState, *, counted: bool = False) -> Failed:
    return Failed(
        kind=kind,
        counted=counted,
        retryable=True,
        failure_streak=state.failure_streak,
        status=state.status,
    )


# --- Events --------------------------------------------------------------------------------


async def test_turn_error_kinds_extend_failure_kinds() -> None:
    values = {kind.value for kind in TurnErrorKind}
    assert values == {kind.value for kind in FailureKind} | {"internal", "client_disconnected"}


# --- begin -----------------------------------------------------------------------------


async def test_begin_locks_and_second_begin_is_busy() -> None:
    s = await Setup().open()
    session = await s.put(s.later_state(), turn_count=3)
    service = s.service()

    ticket = await service.begin(PATIENT, session.id, UTTERANCE)

    assert ticket == TurnTicket(
        session_id=session.id,
        patient=PATIENT,
        token=ticket.token,
        utterance=UTTERANCE,
        state=session.state,
        turn_count=3,
    )
    stored = await s.stored(session.id)
    assert (stored.processing_token, stored.processing_since) == (ticket.token, NOW)
    with pytest.raises(SessionBusy):
        await service.begin(PATIENT, session.id, UTTERANCE)


async def test_second_begin_while_waiting_is_busy() -> None:
    s = await Setup().open()
    session = await s.put()
    slots = LocalTurnSlots(1)
    assert slots.try_acquire()  # another turn holds the only slot
    service = s.service(counselor=greeting_counselor(), slots=slots)
    stream = service.stream(await service.begin(PATIENT, session.id, None))

    assert await anext(stream) == Waiting()
    with pytest.raises(SessionBusy):
        await service.begin(PATIENT, session.id, None)

    slots.release()
    rest = await collect(stream)
    assert rest[-1] == Done(reply="".join(GREETING), status=SessionStatus.ACTIVE)


async def test_begin_unknown_or_foreign_is_not_found() -> None:
    s = await Setup().open()
    foreign = await s.put(owner=OTHER)
    service = s.service()

    with pytest.raises(SessionNotFound):
        await service.begin(PATIENT, uuid4(), None)
    with pytest.raises(SessionNotFound):
        await service.begin(PATIENT, foreign.id, None)
    assert (await s.stored(foreign.id)).processing_token is None


@pytest.mark.parametrize(
    "status", [SessionStatus.ENDED, SessionStatus.ABORTED, SessionStatus.CLOSED]
)
async def test_begin_on_ended_or_closed_is_not_active(status: SessionStatus) -> None:
    s = await Setup().open()
    session = await s.put(s.later_state().model_copy(update={"status": status}))

    with pytest.raises(SessionNotActive):
        await s.service().begin(PATIENT, session.id, UTTERANCE)
    assert (await s.stored(session.id)).processing_token is None


@pytest.mark.parametrize(
    ("first_turn", "utterance"),
    [(True, UTTERANCE), (False, None), (False, ""), (False, " \t\n　")],
    ids=["first-turn-with-words", "later-turn-without-words", "empty", "blank"],
)
async def test_utterance_rules(first_turn: bool, utterance: str | None) -> None:
    s = await Setup().open()
    session = await s.put(s.first_state() if first_turn else s.later_state())

    with pytest.raises(InvalidUtterance) as caught:
        await s.service().begin(PATIENT, session.id, utterance)

    assert caught.value.reason
    stored = await s.stored(session.id)  # the lock was rolled back
    assert (stored.processing_token, stored.processing_since) == (None, None)


async def test_utterance_length_counts_characters() -> None:
    s = await Setup().open()
    service = s.service()
    accepted = await s.put(s.later_state())
    rejected = await s.put(s.later_state())

    ticket = await service.begin(PATIENT, accepted.id, "가" * 1000)  # 3,000 bytes in UTF-8
    with pytest.raises(InvalidUtterance):
        await service.begin(PATIENT, rejected.id, "가" * 1001)

    assert ticket.utterance == "가" * 1000
    assert (await s.stored(rejected.id)).processing_token is None


@pytest.mark.parametrize("after_seq", [None, 3], ids=["not-told", "up-to-date"])
async def test_begin_takes_a_turn_that_is_up_to_date(after_seq: int | None) -> None:
    s = await Setup().open()
    session = await s.put(s.later_state(), turn_count=3)

    ticket = await s.service().begin(PATIENT, session.id, UTTERANCE, after_seq=after_seq)

    assert ticket.turn_count == 3


@pytest.mark.parametrize(
    ("turn_count", "after_seq", "utterance"),
    [
        (3, 2, UTTERANCE),
        (3, 4, UTTERANCE),
        # The greeting is already there: out of date, not a first turn's wrong words.
        (1, 0, None),
    ],
    ids=["behind", "ahead", "greeted-elsewhere"],
)
async def test_begin_refuses_an_out_of_date_turn_and_commits_nothing(
    turn_count: int, after_seq: int, utterance: str | None
) -> None:
    s = await Setup().open()
    session = await s.put(s.later_state(), turn_count=turn_count)

    with pytest.raises(TurnOutOfDate):
        await s.service().begin(PATIENT, session.id, utterance, after_seq=after_seq)

    stored = await s.stored(session.id)
    assert (stored.processing_token, stored.processing_since) == (None, None)
    assert stored.turn_count == turn_count


async def test_after_seq_is_the_seq_of_the_last_saved_turn() -> None:
    s = await Setup().open()
    session = await s.put()
    service = s.service(counselor=greeting_counselor())
    await collect(service.stream(await service.begin(PATIENT, session.id, None, after_seq=0)))
    last = (await s.turns(session.id))[-1].seq

    with pytest.raises(TurnOutOfDate):
        await service.begin(PATIENT, session.id, UTTERANCE, after_seq=last - 1)
    ticket = await service.begin(PATIENT, session.id, UTTERANCE, after_seq=last)

    assert ticket.turn_count == last == 1


async def test_stale_lock_is_taken_over() -> None:
    s = await Setup().open()
    service = s.service()
    stale = await s.put(s.later_state(), processing_since=NOW - timedelta(seconds=301))
    fresh = await s.put(s.later_state(), processing_since=NOW - timedelta(seconds=299))

    ticket = await service.begin(PATIENT, stale.id, UTTERANCE)
    with pytest.raises(SessionBusy):
        await service.begin(PATIENT, fresh.id, UTTERANCE)

    assert ticket.token != stale.processing_token
    stored = await s.stored(stale.id)
    assert (stored.processing_token, stored.processing_since) == (ticket.token, NOW)


# --- stream: success ---------------------------------------------------------------------


async def test_first_turn_streams_tokens_and_saves() -> None:
    s = await Setup().open()
    session = await s.put()
    slots = LocalTurnSlots(1)
    counselor = greeting_counselor()
    service = s.service(counselor=counselor, slots=slots)

    events = await collect(service.stream(await service.begin(PATIENT, session.id, None)))

    reply = "".join(GREETING)
    assert events == [
        Token("안녕"),
        Token("하세요"),
        Done(reply=reply, status=SessionStatus.ACTIVE),
    ]
    stored = await s.stored(session.id)
    assert stored.turn_count == 1
    assert stored.state.last_reply == reply
    assert stored.state.current_item == FIRST_ITEM
    assert (stored.processing_token, stored.processing_since) == (None, None)
    assert stored.updated_at == NOW
    assert await s.turns(session.id) == [
        StoredTurn(
            session_id=session.id,
            seq=1,
            utterance=None,
            reply=reply,
            a_input=None,
            a_output_raw=None,
            b_input=dict(counselor.calls[0]),
            created_at=NOW,
        )
    ]
    assert await s.errors(session.id) == []
    assert slots.try_acquire()  # the slot was given back


async def test_later_turn_saves_record_and_retried_violation() -> None:
    s = await Setup().open()
    start = s.later_state(failure_streak=2)
    session = await s.put(start, turn_count=4)
    interpreter = FakeInterpreter(violation(), next_no())
    counselor = FakeCounselor(["네, ", "다음입니다."])
    service = s.service(interpreter, counselor)

    events = await collect(service.stream(await service.begin(PATIENT, session.id, UTTERANCE)))

    assert events == [
        Token("네, "),
        Token("다음입니다."),
        Done(reply="네, 다음입니다.", status=SessionStatus.ACTIVE),
    ]
    stored = await s.stored(session.id)
    assert stored.turn_count == 5
    assert stored.state.failure_streak == 0
    assert stored.state.saved == {DIAGNOSED: False, ON_MEDICATION: False}
    (turn,) = await s.turns(session.id)
    assert turn.seq == 5
    assert turn.utterance == UTTERANCE
    assert turn.a_input == interpreter.calls[1].model_dump(mode="json")
    assert turn.a_output_raw == RAW
    assert turn.b_input == dict(counselor.calls[0])
    (error,) = await s.errors(session.id)  # stored once, not again from the events
    assert (error.turn_seq, error.kind, error.raw_output) == (
        5,
        FailureKind.FORMAT_VIOLATION,
        "{bad",
    )
    assert error.model_input == interpreter.calls[0].model_dump(mode="json")
    assert error.session_state == start.model_dump(mode="json")
    assert error.created_at == NOW


async def test_turn_without_counselor_sends_reply_as_one_token() -> None:
    s = await Setup().open()
    q = s.read.questionnaire
    # The third ask of the last open item: the limit skip leads to END and the closing.
    start = make_session(
        q,
        FIRST_ITEM,
        closed=frozenset(item.id for item in q.items if item.id != FIRST_ITEM),
        reask_item=FIRST_ITEM,
        reask_count=2,
    )
    session = await s.put(start, turn_count=7)
    reask = a_output(
        Action.REASK,
        a_value(DIAGNOSED, None, save=False, status="MISSING"),
        targets=(DIAGNOSED,),
        reason="MISSING",
    )
    service = s.service(FakeInterpreter((reask, RAW)))  # no B reply is scripted

    events = await collect(service.stream(await service.begin(PATIENT, session.id, UTTERANCE)))

    closing = s.read.phrase_book.closing()
    assert events == [Token(closing), Done(reply=closing, status=SessionStatus.ENDED)]
    (turn,) = await s.turns(session.id)
    assert (turn.seq, turn.reply, turn.b_input) == (8, closing, None)
    assert (await s.stored(session.id)).state.status is SessionStatus.ENDED


# --- stream: the queue and the budget ------------------------------------------------


async def test_waiting_event_when_slot_busy() -> None:
    s = await Setup().open()
    session = await s.put()
    slots = LocalTurnSlots(1)
    assert slots.try_acquire()
    service = s.service(counselor=greeting_counselor(), slots=slots)
    stream = service.stream(await service.begin(PATIENT, session.id, None))

    assert await anext(stream) == Waiting()
    s.clock.current = NOW + timedelta(seconds=30)
    slots.release()
    assert await anext(stream) == Token("안녕")
    # Taking the slot renewed the lease.
    assert (await s.stored(session.id)).processing_since == NOW + timedelta(seconds=30)
    assert await collect(stream) == [
        Token("하세요"),
        Done(reply="".join(GREETING), status=SessionStatus.ACTIVE),
    ]
    assert slots.try_acquire()


async def test_waiting_time_not_in_budget() -> None:
    s = await Setup().open()
    session = await s.put()
    slots = LocalTurnSlots(1)
    assert slots.try_acquire()
    # A roomier budget than BUDGET: here the engine has to finish inside it.
    budget = BUDGET * 2.5
    service = s.service(counselor=greeting_counselor(), slots=slots, budget=budget)
    consumer = asyncio.create_task(
        collect(service.stream(await service.begin(PATIENT, session.id, None)))
    )

    await asyncio.sleep(budget * 1.5)  # wait in the queue longer than the budget
    slots.release()
    events = await consumer

    assert events[0] == Waiting()
    assert events[-1] == Done(reply="".join(GREETING), status=SessionStatus.ACTIVE)


async def test_no_first_token_in_budget_is_uncounted_no_response() -> None:
    s = await Setup().open()
    start = s.later_state(failure_streak=1)
    session = await s.put(start, turn_count=2)
    interpreter = HangingInterpreter()
    service = s.service(interpreter, budget=BUDGET)
    ticket = await service.begin(PATIENT, session.id, UTTERANCE)
    loop = asyncio.get_running_loop()

    began = loop.time()
    events = await collect(service.stream(ticket))
    elapsed = loop.time() - began

    assert elapsed >= BUDGET
    assert events == [failed(TurnErrorKind.NO_RESPONSE, start)]
    assert interpreter.cancelled
    await assert_unchanged(s, session)
    (error,) = await s.errors(session.id)  # the retried violation, from the events
    assert (error.turn_seq, error.kind, error.raw_output) == (
        3,
        FailureKind.FORMAT_VIOLATION,
        "{bad",
    )
    assert error.session_state == start.model_dump(mode="json")


# --- stream: failures ----------------------------------------------------------------


async def test_counted_failure_saves_streak_and_record(caplog: pytest.LogCaptureFixture) -> None:
    s = await Setup().open()
    start = s.later_state()
    session = await s.put(start, turn_count=2)
    service = s.service(FakeInterpreter(InterpreterError(FailureKind.SERVER_ERROR)))
    ticket = await service.begin(PATIENT, session.id, UTTERANCE)

    with caplog.at_level(logging.WARNING, logger="openit.application"):
        events = await collect(service.stream(ticket))

    assert events == [
        Failed(
            kind=TurnErrorKind.SERVER_ERROR,
            counted=True,
            retryable=True,
            failure_streak=1,
            status=SessionStatus.ACTIVE,
        )
    ]
    stored = await s.stored(session.id)
    assert stored.state == start.model_copy(update={"failure_streak": 1})
    assert stored.turn_count == 2
    assert (stored.processing_token, stored.processing_since) == (None, None)
    assert await s.turns(session.id) == []
    (error,) = await s.errors(session.id)
    assert (error.turn_seq, error.kind, error.raw_output) == (3, FailureKind.SERVER_ERROR, None)
    assert error.session_state == start.model_dump(mode="json")
    assert error.created_at == NOW
    (record,) = caplog.records
    assert record.levelno == logging.WARNING
    assert logged_context(record) == (str(session.id), 3, "server_error")


async def test_third_counted_failure_aborts_and_not_retryable() -> None:
    s = await Setup().open()
    session = await s.put(s.later_state(failure_streak=2))
    service = s.service(FakeInterpreter(InterpreterError(FailureKind.SERVER_ERROR)))

    events = await collect(service.stream(await service.begin(PATIENT, session.id, UTTERANCE)))

    assert events == [
        Failed(
            kind=TurnErrorKind.SERVER_ERROR,
            counted=True,
            retryable=False,
            failure_streak=3,
            status=SessionStatus.ABORTED,
        )
    ]
    assert (await s.stored(session.id)).state.status is SessionStatus.ABORTED
    with pytest.raises(SessionNotActive):
        await service.begin(PATIENT, session.id, UTTERANCE)


async def test_internal_error_is_uncounted_and_logs_class_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    s = await Setup().open()
    start = s.later_state(failure_streak=1)
    session = await s.put(start, turn_count=2)
    service = s.service(BrokenInterpreter())
    ticket = await service.begin(PATIENT, session.id, UTTERANCE)

    with caplog.at_level(logging.DEBUG, logger="openit.application"):
        events = await collect(service.stream(ticket))

    assert events == [failed(TurnErrorKind.INTERNAL, start)]
    await assert_unchanged(s, session)
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    (record,) = errors
    assert logged_context(record) == (str(session.id), 3, "internal:RuntimeError")
    for logged in caplog.records:
        assert logged.exc_info is None
        assert SECRET not in logged.getMessage()
        assert SECRET not in str(vars(logged))
        assert UTTERANCE not in str(vars(logged))


async def test_lost_lock_discards_result() -> None:
    s = await Setup().open()
    session = await s.put()
    counselor = GatedCounselor()
    service = s.service(counselor=counselor)
    stream = service.stream(await service.begin(PATIENT, session.id, None))
    assert await anext(stream) == Token("안녕")

    # The lease goes stale and another request takes the session over.
    s.clock.current = NOW + timedelta(seconds=STALE_SECONDS + 1)
    other = await service.begin(PATIENT, session.id, None)
    counselor.gate.set()
    rest = await collect(stream)

    assert rest == [Token("하세요"), failed(TurnErrorKind.INTERNAL, session.state)]
    stored = await s.stored(session.id)
    assert stored.state == session.state
    assert stored.turn_count == 0
    assert stored.processing_token == other.token  # the new holder keeps its lease
    assert await s.turns(session.id) == []


async def test_lease_taken_over_while_waiting_is_internal() -> None:
    s = await Setup().open()
    session = await s.put()
    slots = LocalTurnSlots(1)
    assert slots.try_acquire()
    counselor = FakeCounselor()  # never called
    service = s.service(counselor=counselor, slots=slots)
    stream = service.stream(await service.begin(PATIENT, session.id, None))
    assert await anext(stream) == Waiting()

    s.clock.current = NOW + timedelta(seconds=STALE_SECONDS + 1)
    other = await service.begin(PATIENT, session.id, None)
    slots.release()
    rest = await collect(stream)

    assert rest == [failed(TurnErrorKind.INTERNAL, session.state)]
    assert counselor.calls == []
    assert (await s.stored(session.id)).processing_token == other.token
    assert slots.try_acquire()


# --- stream: the patient goes away ---------------------------------------------------


async def _later_turn_with_gate(
    s: Setup, slots: LocalTurnSlots
) -> tuple[StoredSession, GatedCounselor, AsyncGenerator[TurnEvent, None]]:
    session = await s.put(s.later_state(), turn_count=1)
    counselor = GatedCounselor()
    service = s.service(FakeInterpreter(violation(), next_no()), counselor, slots)
    return session, counselor, service.stream(await service.begin(PATIENT, session.id, UTTERANCE))


async def _assert_discarded_with_record(
    s: Setup, session: StoredSession, counselor: GatedCounselor, slots: LocalTurnSlots
) -> None:
    assert counselor.cancelled
    await assert_unchanged(s, session)
    (error,) = await s.errors(session.id)  # collected from the events
    assert (error.turn_seq, error.kind) == (2, FailureKind.FORMAT_VIOLATION)
    assert slots.try_acquire()


async def test_client_disconnect_discards_turn() -> None:
    s = await Setup().open()
    slots = LocalTurnSlots(1)
    session, counselor, stream = await _later_turn_with_gate(s, slots)
    assert await anext(stream) == Token("안녕")

    await close(stream)

    await _assert_discarded_with_record(s, session, counselor, slots)


async def test_consumer_task_cancel_discards_turn() -> None:
    s = await Setup().open()
    slots = LocalTurnSlots(1)
    session, counselor, stream = await _later_turn_with_gate(s, slots)
    seen: list[TurnEvent] = []
    first_token = asyncio.Event()

    async def consume() -> None:
        async for event in stream:
            seen.append(event)
            first_token.set()

    consumer = asyncio.create_task(consume())
    await first_token.wait()
    consumer.cancel()
    with pytest.raises(asyncio.CancelledError):
        await consumer

    assert seen == [Token("안녕")]
    await _assert_discarded_with_record(s, session, counselor, slots)


async def test_disconnect_while_waiting_releases_lease() -> None:
    s = await Setup().open()
    session = await s.put()
    slots = LocalTurnSlots(1)
    assert slots.try_acquire()
    service = s.service(slots=slots)
    stream = service.stream(await service.begin(PATIENT, session.id, None))
    assert await anext(stream) == Waiting()

    await close(stream)

    await assert_unchanged(s, session)
    slots.release()
    assert slots.try_acquire()  # the stream never took a slot, so it gave none back
    assert not slots.try_acquire()


async def test_close_after_done_keeps_the_saved_turn() -> None:
    s = await Setup().open()
    session = await s.put(s.later_state(), turn_count=1)
    service = s.service(FakeInterpreter(violation(), next_no()), FakeCounselor(["네"]))
    stream = service.stream(await service.begin(PATIENT, session.id, UTTERANCE))
    assert await anext(stream) == Token("네")
    assert await anext(stream) == Done(reply="네", status=SessionStatus.ACTIVE)

    await close(stream)  # the patient goes away after the turn was saved

    stored = await s.stored(session.id)
    assert (stored.turn_count, stored.processing_token) == (2, None)
    assert [turn.seq for turn in await s.turns(session.id)] == [2]
    assert len(await s.errors(session.id)) == 1  # not stored a second time


async def test_anyio_cancel_scope_disconnect_releases_lock_and_keeps_records() -> None:
    # Starlette cancels a streaming response through an anyio cancel scope, which
    # cancels the task again at every await until it leaves the scope.
    s = await Setup().open()
    slots = LocalTurnSlots(1)
    session, counselor, stream = await _later_turn_with_gate(s, slots)
    seen: list[TurnEvent] = []
    first_token = anyio.Event()

    async def consume() -> None:
        async for event in stream:
            seen.append(event)
            first_token.set()

    async with anyio.create_task_group() as group:
        group.start_soon(consume)
        await first_token.wait()
        group.cancel_scope.cancel()

    # The cleanup task goes on after the scope is left; the unlock and the records
    # commit together, so a released lease means both are in.
    await _until_released(s, session.id)
    assert seen == [Token("안녕")]
    await _assert_discarded_with_record(s, session, counselor, slots)


async def _until_released(s: Setup, session_id: UUID) -> None:
    with anyio.fail_after(5):
        while (await s.stored(session_id)).processing_token is not None:
            await asyncio.sleep(0.01)


# --- stream: errors outside the engine (the safety net covers the whole stream) ------


@pytest.mark.parametrize("operation", ["save_state", "commit"])
async def test_save_failure_unlocks_and_yields_internal(
    operation: str, caplog: pytest.LogCaptureFixture
) -> None:
    s = await Setup().open()
    start = s.later_state(failure_streak=1)
    session = await s.put(start, turn_count=1)
    service = s.service(FakeInterpreter(violation(), next_no()), FakeCounselor(["네"]))
    ticket = await service.begin(PATIENT, session.id, UTTERANCE)
    # The lease refresh commits first; the final save is the next unit of work.
    s.faults.fail(operation, skip=1 if operation == "commit" else 0)

    with caplog.at_level(logging.WARNING, logger="openit.application"):
        events = await collect(service.stream(ticket))

    assert events == [Token("네"), failed(TurnErrorKind.INTERNAL, start)]
    await assert_unchanged(s, session)
    (error,) = await s.errors(session.id)  # the result's record, kept with the unlock
    assert (error.turn_seq, error.kind) == (2, FailureKind.FORMAT_VIOLATION)
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert [logged_context(record) for record in errors] == [
        (str(session.id), 2, "internal:RuntimeError")
    ]


async def test_refresh_failure_unlocks_and_yields_internal() -> None:
    s = await Setup().open()
    session = await s.put()
    counselor = FakeCounselor()  # never called
    service = s.service(counselor=counselor)
    ticket = await service.begin(PATIENT, session.id, None)
    s.faults.fail("refresh_lock")

    events = await collect(service.stream(ticket))

    assert events == [failed(TurnErrorKind.INTERNAL, session.state)]
    assert counselor.calls == []
    await assert_unchanged(s, session)


async def test_malformed_event_cancels_run_and_yields_internal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = await Setup().open()
    session = await s.put()
    engine_cancelled = asyncio.Event()

    async def engine(
        state: SessionState,
        utterance: str | None,
        ports: Ports,
        emit: Callable[[Mapping[str, object]], None] | None = None,
    ) -> TurnResult:
        assert emit is not None
        emit({"type": "model_error", "kind": "not a failure kind"})
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            engine_cancelled.set()
            raise
        raise AssertionError("unreachable")

    monkeypatch.setattr(turns, "run_turn", engine)
    service = s.service()

    events = await collect(service.stream(await service.begin(PATIENT, session.id, None)))

    assert events == [failed(TurnErrorKind.INTERNAL, session.state)]
    assert engine_cancelled.is_set()
    await assert_unchanged(s, session)
    assert await s.errors(session.id) == []


async def test_failed_cleanup_leaves_the_lease_and_still_yields_internal(
    caplog: pytest.LogCaptureFixture,
) -> None:
    s = await Setup().open()
    session = await s.put()
    service = s.service(counselor=greeting_counselor())
    ticket = await service.begin(PATIENT, session.id, None)
    s.faults.fail("save_state")
    s.faults.fail("unlock")

    with caplog.at_level(logging.WARNING, logger="openit.application"):
        events = await collect(service.stream(ticket))

    assert events[-1] == failed(TurnErrorKind.INTERNAL, session.state)
    stored = await s.stored(session.id)
    assert stored.processing_token == ticket.token  # left for the stale-lease takeover
    assert stored.state == session.state
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert [logged_context(record)[2] for record in errors] == [
        "internal:RuntimeError",
        "internal:RuntimeError",
    ]


# --- revisit (Q97) ---------------------------------------------------------------------

SECOND_ITEM: Final = "Q1.D02"
SMOKING: Final = "Q4_1"


def finished_first(s: Setup, status: SessionStatus, failure_streak: int = 0) -> SessionState:
    """Q1.D01 answered and closed, Q1.D02 being asked (ACTIVE) or the last asked (ENDED)."""
    closed = {FIRST_ITEM} if status is SessionStatus.ACTIVE else {FIRST_ITEM, SECOND_ITEM}
    state = make_session(
        s.read.questionnaire,
        SECOND_ITEM,
        {DIAGNOSED: False, ON_MEDICATION: False, "Q4.answer": False},
        closed=frozenset(closed | {SMOKING}),  # Q4_1 closed but off: Q4 says no
    )
    return state.model_copy(update={"status": status, "failure_streak": failure_streak})


class SilentCounselor:
    """Never streams a token, so the first-token budget runs out."""

    def stream(self, b_input: Mapping[str, object]) -> AsyncIterator[str]:
        return self._play()

    async def _play(self) -> AsyncIterator[str]:
        await asyncio.Event().wait()
        yield ""


@pytest.mark.parametrize("status", [SessionStatus.ACTIVE, SessionStatus.ENDED])
async def test_revisit_streams_records_the_turn_and_asks_the_item_again(
    status: SessionStatus,
) -> None:
    s = await Setup().open()
    session = await s.put(finished_first(s, status, failure_streak=1), turn_count=6)
    interpreter = FakeInterpreter()  # nothing scripted: A must not be called
    counselor = FakeCounselor(["다시 ", "여쭐게요."])
    service = s.service(interpreter, counselor)

    ticket = await service.begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=6)
    events = await collect(service.stream(ticket))

    assert events == [
        Token("다시 "),
        Token("여쭐게요."),
        Done(reply="다시 여쭐게요.", status=SessionStatus.ACTIVE),
    ]
    assert interpreter.calls == []
    stored = await s.stored(session.id)
    assert stored.turn_count == 7
    assert stored.state.status is SessionStatus.ACTIVE
    assert stored.state.current_item == FIRST_ITEM
    assert FIRST_ITEM not in stored.state.closed
    assert stored.state.saved == session.state.saved
    assert stored.state.last_reply == "다시 여쭐게요."
    assert stored.state.failure_streak == 0
    assert (stored.processing_token, stored.processing_since) == (None, None)
    utterance = s.read.phrase_book.revisit_utterance(FIRST_ITEM)
    assert await s.turns(session.id) == [
        StoredTurn(
            session_id=session.id,
            seq=7,
            utterance=utterance,
            reply="다시 여쭐게요.",
            a_input=None,
            a_output_raw=None,
            b_input=dict(counselor.calls[0]),
            created_at=NOW,
        )
    ]
    assert counselor.calls[0]["action"] == "REASK"
    assert counselor.calls[0]["user_utterance"] == utterance


async def test_begin_revisit_ticket_carries_the_item_and_its_words() -> None:
    s = await Setup().open()
    session = await s.put(finished_first(s, SessionStatus.ACTIVE), turn_count=2)

    ticket = await s.service().begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=2)

    assert ticket == TurnTicket(
        session_id=session.id,
        patient=PATIENT,
        token=ticket.token,
        utterance=s.read.phrase_book.revisit_utterance(FIRST_ITEM),
        state=session.state,
        turn_count=2,
        revisit_item=FIRST_ITEM,
    )
    stored = await s.stored(session.id)
    assert (stored.processing_token, stored.processing_since) == (ticket.token, NOW)


@pytest.mark.parametrize(
    ("status", "item_id"),
    [
        (SessionStatus.ACTIVE, SECOND_ITEM),  # the item being asked
        (SessionStatus.ACTIVE, "Q3"),  # not reached yet
        (SessionStatus.ACTIVE, SMOKING),  # closed but turned off
        (SessionStatus.ENDED, "Q3"),
        (SessionStatus.ACTIVE, "Q99"),  # not in the questionnaire
    ],
    ids=["current", "unreached", "turned-off", "ended-unreached", "unknown"],
)
async def test_begin_revisit_refuses_an_item_by_name_and_commits_nothing(
    status: SessionStatus, item_id: str
) -> None:
    s = await Setup().open()
    session = await s.put(finished_first(s, status), turn_count=4)

    with pytest.raises(ItemNotRevisitable) as caught:
        await s.service().begin_revisit(PATIENT, session.id, item_id, after_seq=4)

    assert caught.value.item_id == item_id
    stored = await s.stored(session.id)
    assert (stored.processing_token, stored.processing_since) == (None, None)
    assert stored.state == session.state


@pytest.mark.parametrize(
    "newer",
    [{"version": "9.9.9"}, {"url": "https://example.test/fhir/Questionnaire/other"}],
    ids=["newer-version", "other-questionnaire"],
)
async def test_begin_revisit_refuses_a_session_of_a_questionnaire_no_longer_active(
    newer: dict[str, str],
) -> None:
    """The ended session stayed on its version; the service runs on the active one."""
    s = await Setup().open()
    session = await s.put(finished_first(s, SessionStatus.ENDED), turn_count=4)
    s.read = (await s.questionnaires.activate(questionnaire_content(**newer))).read

    with pytest.raises(ItemNotRevisitable) as caught:
        await s.service().begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=4)

    assert caught.value.item_id == FIRST_ITEM
    stored = await s.stored(session.id)
    assert (stored.state, stored.processing_token) == (session.state, None)


class _NoRevisitPhrase:
    """The questionnaire's phrase book, except that the revisit phrase cannot be made."""

    def __init__(self, inner: PhraseBook) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> object:
        return getattr(self._inner, name)

    def revisit_utterance(self, item_id: str) -> str:
        raise PhraseRenderError(f"no revisit phrase for {item_id}")


async def test_begin_revisit_without_its_phrase_leaves_no_lease() -> None:
    s = await Setup().open()
    session = await s.put(finished_first(s, SessionStatus.ENDED), turn_count=4)
    book = cast(PhraseBook, _NoRevisitPhrase(s.read.phrase_book))

    with pytest.raises(PhraseRenderError):
        await s.service(phrase_book=book).begin_revisit(
            PATIENT, session.id, FIRST_ITEM, after_seq=4
        )

    stored = await s.stored(session.id)
    assert (stored.processing_token, stored.processing_since) == (None, None)


@pytest.mark.parametrize("after_seq", [3, 5], ids=["behind", "ahead"])
async def test_begin_revisit_refuses_a_stale_page_and_commits_nothing(after_seq: int) -> None:
    s = await Setup().open()
    session = await s.put(finished_first(s, SessionStatus.ENDED), turn_count=4)

    with pytest.raises(TurnOutOfDate):
        await s.service().begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=after_seq)

    stored = await s.stored(session.id)
    assert (stored.processing_token, stored.processing_since) == (None, None)
    assert (stored.state, stored.turn_count) == (session.state, 4)


async def test_begin_revisit_while_a_turn_runs_is_busy() -> None:
    s = await Setup().open()
    session = await s.put(finished_first(s, SessionStatus.ACTIVE), turn_count=4)
    service = s.service()
    ticket = await service.begin(PATIENT, session.id, UTTERANCE, after_seq=4)

    with pytest.raises(SessionBusy):
        await service.begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=4)

    stored = await s.stored(session.id)
    assert stored.processing_token == ticket.token
    assert stored.state == session.state


async def test_a_turn_while_a_revisit_runs_is_busy() -> None:
    s = await Setup().open()
    session = await s.put(finished_first(s, SessionStatus.ACTIVE), turn_count=4)
    service = s.service()
    ticket = await service.begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=4)

    with pytest.raises(SessionBusy):
        await service.begin(PATIENT, session.id, UTTERANCE, after_seq=4)
    with pytest.raises(SessionBusy):
        await service.begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=4)
    assert (await s.stored(session.id)).processing_token == ticket.token


async def test_begin_revisit_unknown_or_foreign_is_not_found() -> None:
    s = await Setup().open()
    foreign = await s.put(finished_first(s, SessionStatus.ENDED), owner=OTHER)
    service = s.service()

    with pytest.raises(SessionNotFound):
        await service.begin_revisit(PATIENT, uuid4(), FIRST_ITEM, after_seq=0)
    with pytest.raises(SessionNotFound):
        await service.begin_revisit(PATIENT, foreign.id, FIRST_ITEM, after_seq=0)
    assert (await s.stored(foreign.id)).processing_token is None


@pytest.mark.parametrize("status", [SessionStatus.ABORTED, SessionStatus.CLOSED])
async def test_begin_revisit_on_aborted_or_closed_is_not_active(status: SessionStatus) -> None:
    s = await Setup().open()
    session = await s.put(
        finished_first(s, SessionStatus.ENDED).model_copy(update={"status": status})
    )

    with pytest.raises(SessionNotActive):
        await s.service().begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=0)
    assert (await s.stored(session.id)).processing_token is None


async def test_failed_revisit_on_an_ended_session_leaves_it_ended_and_uncounted() -> None:
    """Review focus 4: the session stays ended, the streak stays, and the event says so."""
    s = await Setup().open()
    start = finished_first(s, SessionStatus.ENDED, failure_streak=2)
    session = await s.put(start, turn_count=9)
    counselor = FakeCounselor([CounselorError(FailureKind.SERVER_ERROR)])
    service = s.service(counselor=counselor)

    ticket = await service.begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=9)
    events = await collect(service.stream(ticket))

    assert events == [
        Failed(
            kind=TurnErrorKind.SERVER_ERROR,
            counted=False,
            # The same revisit may be sent again: an ended session takes revisits.
            retryable=True,
            failure_streak=2,
            status=SessionStatus.ENDED,
        )
    ]
    await assert_unchanged(s, session)
    (error,) = await s.errors(session.id)
    assert (error.turn_seq, error.kind) == (10, FailureKind.SERVER_ERROR)
    # And the patient can press again.
    retry = await service.begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=9)
    assert retry.revisit_item == FIRST_ITEM


async def test_failed_revisit_on_an_active_session_is_counted() -> None:
    s = await Setup().open()
    start = finished_first(s, SessionStatus.ACTIVE, failure_streak=1)
    session = await s.put(start, turn_count=3)
    service = s.service(counselor=FakeCounselor([CounselorError(FailureKind.SERVER_ERROR)]))

    ticket = await service.begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=3)
    events = await collect(service.stream(ticket))

    assert events == [
        Failed(
            kind=TurnErrorKind.SERVER_ERROR,
            counted=True,
            retryable=True,
            failure_streak=2,
            status=SessionStatus.ACTIVE,
        )
    ]
    stored = await s.stored(session.id)
    assert stored.state == start.model_copy(update={"failure_streak": 2})
    assert FIRST_ITEM in stored.state.closed  # not reopened
    assert stored.turn_count == 3
    assert await s.turns(session.id) == []


async def test_third_failed_revisit_on_an_active_session_aborts_it() -> None:
    s = await Setup().open()
    start = finished_first(s, SessionStatus.ACTIVE, failure_streak=2)
    session = await s.put(start, turn_count=3)
    service = s.service(counselor=FakeCounselor([CounselorError(FailureKind.SERVER_ERROR)]))

    ticket = await service.begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=3)
    events = await collect(service.stream(ticket))

    assert events == [
        Failed(
            kind=TurnErrorKind.SERVER_ERROR,
            counted=True,
            retryable=False,
            failure_streak=3,
            status=SessionStatus.ABORTED,
        )
    ]


async def test_revisit_without_a_first_token_in_budget_is_no_response() -> None:
    s = await Setup().open()
    start = finished_first(s, SessionStatus.ENDED)
    session = await s.put(start, turn_count=5)
    service = s.service(counselor=SilentCounselor(), budget=BUDGET)
    ticket = await service.begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=5)
    loop = asyncio.get_running_loop()

    began = loop.time()
    events = await collect(service.stream(ticket))

    assert loop.time() - began >= BUDGET
    assert events == [
        Failed(
            kind=TurnErrorKind.NO_RESPONSE,
            counted=False,
            retryable=True,
            failure_streak=0,
            status=SessionStatus.ENDED,
        )
    ]
    await assert_unchanged(s, session)


async def test_revisit_waits_for_a_turn_slot() -> None:
    s = await Setup().open()
    session = await s.put(finished_first(s, SessionStatus.ENDED), turn_count=5)
    slots = LocalTurnSlots(1)
    assert slots.try_acquire()
    service = s.service(counselor=greeting_counselor(), slots=slots)
    stream = service.stream(
        await service.begin_revisit(PATIENT, session.id, FIRST_ITEM, after_seq=5)
    )

    assert await anext(stream) == Waiting()
    slots.release()
    rest = await collect(stream)
    assert rest[-1] == Done(reply="".join(GREETING), status=SessionStatus.ACTIVE)
