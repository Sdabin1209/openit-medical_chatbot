"""The turn use case: check and lock in `begin`, then queue, run, stream and save in `stream`.

A revisit (Q97) is a turn too: `begin_revisit` checks and locks it instead of `begin`,
and `stream` runs it with the same queue, budget, lease and records.

`begin` runs before the response starts, so its failures can still become 404, 409 or
422 (phase 4 design §15.1). It takes the session's lease, a fencing token that every
later write must present. `stream` waits for a turn slot, runs the engine as a task,
passes the counselor's tokens on, and ends the turn in one unit of work: the result
with the lease released, or, when the turn is discarded, only the release and the
model-error records (design §7, §15.2).

The first-token budget (requirements §6) runs from the moment the slot is taken and
stops at the first token; time spent waiting in the queue is not in it. The 30 s after
the first token belong to the counselor wrapper the composition root installs.

Logs carry only the session id, the turn number and the error kind (requirements §9,
design §15.16): never an utterance, a reply or an exception message.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, Callable, Coroutine, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Final, cast
from uuid import UUID, uuid4

from openit.application.errors import (
    InvalidUtterance,
    SessionBusy,
    SessionNotActive,
    SessionNotFound,
    TurnOutOfDate,
)
from openit.application.events import Done, Failed, Token, TurnErrorKind, TurnEvent, Waiting
from openit.domain.ports import (
    Clock,
    ModelErrorRepository,
    Ports,
    TurnSlots,
    UnitOfWorkFactory,
)
from openit.domain.revisit import REVISITABLE_STATUSES, ItemNotRevisitable, revisitable_items
from openit.domain.turn_graph import run_revisit, run_turn
from openit.domain.types import (
    ModelErrorRecord,
    PatientId,
    SessionState,
    SessionStatus,
    StoredModelError,
    StoredSession,
    StoredTurn,
    TurnResult,
)

# The longest utterance one turn takes, in characters (Q26).
MAX_UTTERANCE_LENGTH: Final = 1000

# The sessions a turn runs on; a revisit runs on REVISITABLE_STATUSES (Q97).
_TURN_STATUSES: Final = frozenset({SessionStatus.ACTIVE})

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class TurnTicket:
    """A locked turn: the lease token and the session as it was read under the lock.

    A revisit's ticket names the item in `revisit_item`; its `utterance` is the data's
    revisit phrase for the item, the words the turn record keeps as the patient's."""

    session_id: UUID
    patient: PatientId
    token: UUID
    utterance: str | None
    state: SessionState
    turn_count: int
    revisit_item: str | None = None


def _check_utterance(state: SessionState, utterance: str | None) -> None:
    # The first turn is the one without a counselor reply yet, as in the engine (§15.14).
    if state.last_reply is None:
        if utterance is not None:
            raise InvalidUtterance("the first turn takes no utterance")
        return
    if utterance is None:
        raise InvalidUtterance("an utterance is required after the first turn")
    if len(utterance) > MAX_UTTERANCE_LENGTH:
        raise InvalidUtterance(f"the utterance is longer than {MAX_UTTERANCE_LENGTH} characters")
    if utterance.strip() == "":
        raise InvalidUtterance("the utterance is empty")


@dataclass
class _Progress:
    """How far one stream got: what its cleanup has to stop, release and keep."""

    events: asyncio.Queue[Mapping[str, object]] = field(default_factory=asyncio.Queue)
    run: asyncio.Task[TurnResult] | None = None
    # Model-error records from the events; stored only when the run gives no result.
    collected: list[ModelErrorRecord] = field(default_factory=list)
    result: TurnResult | None = None
    # The turn's last write (save or discard); once it has finished, it decides the turn.
    final_write: asyncio.Task[bool] | None = None
    # The lease was another request's before the run: nothing to release.
    lease_lost: bool = False


class TurnService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        ports: Ports,
        slots: TurnSlots,
        clock: Clock,
        *,
        first_token_budget: float = 20.0,
        stale_lock_seconds: float = 300.0,
    ) -> None:
        self._uow_factory = uow_factory
        self._ports = ports
        self._slots = slots
        self._clock = clock
        self._first_token_budget = first_token_budget
        self._stale_lock = timedelta(seconds=stale_lock_seconds)
        # Final writes run as tasks so a cancelled stream cannot cut them off; asyncio
        # keeps only weak references to tasks, so they are held here until done.
        self._final_writes: set[asyncio.Task[bool]] = set()

    async def begin(
        self,
        patient: PatientId,
        session_id: UUID,
        utterance: str | None,
        *,
        after_seq: int | None = None,
    ) -> TurnTicket:
        """Check the utterance and take the session's lease, committed.

        `after_seq`, when given, is the seq of the last message the sender has seen (0:
        none). Saved turns are numbered 1, 2, ... and `turn_count` is the last one's
        seq, so any other number means the words answer a question that is no longer
        the latest: a turn was saved after the sender last read (optimistic concurrency).

        Raises SessionNotFound (missing or another patient's), SessionNotActive,
        SessionBusy (another turn holds a lease that is not stale), TurnOutOfDate or
        InvalidUtterance; on any of them nothing is committed.
        """

        def check(locked: StoredSession) -> None:
            if after_seq is not None and after_seq != locked.turn_count:
                raise TurnOutOfDate
            _check_utterance(locked.state, utterance)

        token, locked, _ = await self._lock(patient, session_id, _TURN_STATUSES, check)
        return TurnTicket(
            session_id=session_id,
            patient=patient,
            token=token,
            utterance=utterance,
            state=locked.state,
            turn_count=locked.turn_count,
        )

    async def begin_revisit(
        self, patient: PatientId, session_id: UUID, item_id: str, *, after_seq: int
    ) -> TurnTicket:
        """Check a revisit of the finished item `item_id` and take the session's lease.

        As `begin`, but the session may also have ended, `after_seq` is required (the
        patient chose the item on a page that showed every saved turn), and the item
        must be one `revisitable_items` offers, the same check the page view makes.

        Raises SessionNotFound, SessionNotActive (aborted or closed), SessionBusy,
        TurnOutOfDate or ItemNotRevisitable, or PhraseRenderError when the data has no
        revisit phrase; on any of them nothing is committed.
        """

        def check(locked: StoredSession) -> str:
            if after_seq != locked.turn_count:
                raise TurnOutOfDate
            if item_id not in revisitable_items(locked.state, self._ports.questionnaire):
                raise ItemNotRevisitable(item_id)
            # Before the commit, so a phrase that cannot be made leaves no lease behind.
            return self._ports.phrase_book.revisit_utterance(item_id)

        token, locked, utterance = await self._lock(
            patient, session_id, REVISITABLE_STATUSES, check
        )
        return TurnTicket(
            session_id=session_id,
            patient=patient,
            token=token,
            utterance=utterance,
            state=locked.state,
            turn_count=locked.turn_count,
            revisit_item=item_id,
        )

    async def _lock[Checked](
        self,
        patient: PatientId,
        session_id: UUID,
        statuses: frozenset[SessionStatus],
        check: Callable[[StoredSession], Checked],
    ) -> tuple[UUID, StoredSession, Checked]:
        """Take the lease of the patient's session in one of `statuses`, run `check` on
        the session read under it, and commit; the lease token, that session and what
        `check` returned.

        Raises SessionNotFound (missing or another patient's), SessionNotActive,
        SessionBusy, or whatever `check` raises; then nothing is committed."""
        now = self._clock.now()
        token = uuid4()
        async with self._uow_factory() as uow:
            session = await uow.sessions.get(session_id)
            if session is None or session.owner_id != patient:
                raise SessionNotFound
            if session.state.status not in statuses:
                raise SessionNotActive
            if not await uow.sessions.try_lock(
                session_id, patient, token, now, now - self._stale_lock, statuses=statuses
            ):
                raise SessionBusy
            locked = await uow.sessions.get(session_id)
            if locked is None:
                raise SessionNotFound
            # Under the lease, so no turn can be saved between this check and ours.
            checked = check(locked)
            await uow.commit()
        return token, locked, checked

    async def stream(self, ticket: TurnTicket) -> AsyncGenerator[TurnEvent, None]:
        """The turn's events: maybe Waiting, then Tokens, then one Done or Failed.

        Any error, the engine's or the storage's, ends the turn as Failed(INTERNAL)
        after the lease is released (the safety net, design §7.8, §7.9). The stream
        raises only when the consumer goes away (`aclose()`, or its task cancelled,
        once or again and again): the turn is then discarded, the lease released and
        the collected model-error records saved, and nothing more is yielded.
        """
        context = {"session_id": str(ticket.session_id), "turn_seq": ticket.turn_count + 1}
        turn = _Progress()
        holds_slot = False
        try:
            if not self._slots.try_acquire():
                yield Waiting()
                await self._slots.acquire()
            holds_slot = True
            if not await self._refresh_lease(ticket):
                # The lease is another request's now: nothing here to release or save.
                turn.lease_lost = True
                yield self._failed(context, ticket, TurnErrorKind.INTERNAL, ticket.state)
                return

            loop = asyncio.get_running_loop()
            deadline: float | None = loop.time() + self._first_token_budget
            run = turn.run = asyncio.create_task(self._run(ticket, turn.events.put_nowait))
            streamed = False
            while True:
                try:
                    event = await _next_event(turn.events, run, deadline, loop)
                except TimeoutError:
                    # No first token within the budget (engine design 10.1).
                    await _stop(run)
                    _collect_queued(turn.events, turn.collected)
                    turn.final_write = self._start(self._discard(ticket, turn.collected))
                    await asyncio.shield(turn.final_write)
                    yield self._failed(context, ticket, TurnErrorKind.NO_RESPONSE, ticket.state)
                    return
                if event is None:
                    break
                if event["type"] == "token":
                    streamed, deadline = True, None
                    yield Token(cast(str, event["text"]))
                elif event["type"] == "model_error":
                    turn.collected.append(_record_of(event))

            result = turn.result = run.result()
            turn.final_write = self._start(self._save(ticket, result))
            if not await asyncio.shield(turn.final_write):
                # Another request took the lease over; this turn's result is dropped.
                yield self._failed(context, ticket, TurnErrorKind.INTERNAL, ticket.state)
                return
            if result.failure is not None:
                yield self._failed(
                    context,
                    ticket,
                    TurnErrorKind(result.failure.kind.value),
                    result.state,
                    # Counted when the engine counted it: a failed revisit on an ended
                    # session is not (revisit spec item 3), whatever its kind.
                    counted=result.state.failure_streak > ticket.state.failure_streak,
                )
                return
            reply = cast(str, result.reply)
            if not streamed:
                # No counselor call (the closing path): the whole reply as one token.
                yield Token(reply)
            yield Done(reply=reply, status=result.state.status)
        except (GeneratorExit, asyncio.CancelledError):
            # The patient went away. The cleanup task starts before any await, so a
            # cancellation delivered again at every await (anyio's cancel scopes, which
            # Starlette uses) cannot stop it; nothing is yielded from here on.
            if turn.final_write is None and not turn.lease_lost:
                _log.warning(
                    "turn discarded",
                    extra={**context, "error_kind": TurnErrorKind.CLIENT_DISCONNECTED.value},
                )
            await asyncio.shield(self._start_cleanup(ticket, turn, context))
            raise
        except Exception as error:
            # The safety net: a program or storage defect, not a model one (design §15.16).
            await asyncio.shield(self._start_cleanup(ticket, turn, context))
            _log.error(
                "turn failed",
                extra={**context, "error_kind": f"internal:{type(error).__name__}"},
            )
            yield _failed_event(ticket, TurnErrorKind.INTERNAL, ticket.state)
        finally:
            if holds_slot:
                self._slots.release()

    def _run(
        self, ticket: TurnTicket, emit: Callable[[Mapping[str, object]], None]
    ) -> Coroutine[object, object, TurnResult]:
        """The engine run the ticket asks for: a turn, or a revisit of its item."""
        if ticket.revisit_item is not None:
            return run_revisit(ticket.state, ticket.revisit_item, self._ports, emit)
        return run_turn(ticket.state, ticket.utterance, self._ports, emit)

    def _start_cleanup(
        self, ticket: TurnTicket, turn: _Progress, context: Mapping[str, object]
    ) -> asyncio.Task[bool]:
        """Start the cleanup of a turn that ended early, as its own task, without awaiting."""
        return self._start(self._clean_up(ticket, turn, context))

    async def _clean_up(
        self, ticket: TurnTicket, turn: _Progress, context: Mapping[str, object]
    ) -> bool:
        """Release the lease of a turn that ended early, keeping its model-error records.

        A final write that finished decides the turn (ruling R10). Otherwise the run is
        stopped and the lease is released with the records: the result's when the run
        returned, else the collected events. A cleanup that fails itself is logged and
        leaves the lease to go stale. Never raises.
        """
        try:
            if turn.final_write is not None:
                await asyncio.wait({turn.final_write})
                if not turn.final_write.cancelled() and turn.final_write.exception() is None:
                    return True
            if turn.lease_lost:
                return False
            if turn.run is not None:
                await _stop(turn.run)
                _collect_queued(turn.events, turn.collected)
            records = turn.collected if turn.result is None else turn.result.model_errors
            return await self._discard(ticket, records)
        except Exception as error:
            _log.error(
                "turn cleanup failed",
                extra={**context, "error_kind": f"internal:{type(error).__name__}"},
            )
            return False

    async def _refresh_lease(self, ticket: TurnTicket) -> bool:
        """Renew the lease now that the slot is taken, so waiting never makes it stale."""
        async with self._uow_factory() as uow:
            renewed = await uow.sessions.refresh_lock(
                ticket.session_id, ticket.token, self._clock.now()
            )
            if renewed:
                await uow.commit()
        return renewed

    def _start(self, write: Coroutine[object, object, bool]) -> asyncio.Task[bool]:
        """Run a final write as its own task, so a cancelled stream cannot cut it off."""
        task = asyncio.create_task(write)
        self._final_writes.add(task)
        task.add_done_callback(self._final_writes.discard)
        return task

    async def _save(self, ticket: TurnTicket, result: TurnResult) -> bool:
        """Save the result and release the lease in one unit of work; False, with nothing
        written, when the lease is no longer this turn's."""
        now = self._clock.now()
        succeeded = result.failure is None
        turn_count = ticket.turn_count + 1 if succeeded else ticket.turn_count
        async with self._uow_factory() as uow:
            if not await uow.sessions.save_state(
                ticket.session_id, ticket.token, result.state, turn_count, now
            ):
                return False
            if succeeded and result.record is not None:
                record = result.record
                await uow.turns.add(
                    StoredTurn(
                        session_id=ticket.session_id,
                        seq=ticket.turn_count + 1,
                        utterance=ticket.utterance,
                        reply=record.reply,
                        a_input=(
                            None
                            if record.a_input is None
                            else record.a_input.model_dump(mode="json")
                        ),
                        a_output_raw=record.a_output_raw,
                        b_input=record.b_input,
                        created_at=now,
                    )
                )
            await self._add_records(uow.model_errors, ticket, result.model_errors)
            await uow.commit()
        return True

    async def _discard(self, ticket: TurnTicket, records: Sequence[ModelErrorRecord]) -> bool:
        """Release the lease and keep the collected model-error records; the state stays."""
        async with self._uow_factory() as uow:
            released = await uow.sessions.unlock(ticket.session_id, ticket.token)
            await self._add_records(uow.model_errors, ticket, records)
            await uow.commit()
        return released

    async def _add_records(
        self,
        repository: ModelErrorRepository,
        ticket: TurnTicket,
        records: Sequence[ModelErrorRecord],
    ) -> None:
        session_state = ticket.state.model_dump(mode="json")
        for record in records:
            await repository.add(
                StoredModelError(
                    session_id=ticket.session_id,
                    turn_seq=ticket.turn_count + 1,
                    kind=record.kind,
                    raw_output=record.raw_output,
                    model_input=record.model_input,
                    detail=record.detail,
                    session_state=session_state,
                    created_at=self._clock.now(),
                )
            )

    def _failed(
        self,
        context: Mapping[str, object],
        ticket: TurnTicket,
        kind: TurnErrorKind,
        state: SessionState,
        *,
        counted: bool = False,
    ) -> Failed:
        _log.warning("turn failed", extra={**context, "error_kind": kind.value})
        return _failed_event(ticket, kind, state, counted=counted)


def _failed_event(
    ticket: TurnTicket, kind: TurnErrorKind, state: SessionState, *, counted: bool = False
) -> Failed:
    """A failed turn's event. The same request may be sent again while the session can
    still take it: a turn while it stays active (design §15.7), a revisit while it is
    active or ended (Q97)."""
    statuses = _TURN_STATUSES if ticket.revisit_item is None else REVISITABLE_STATUSES
    return Failed(
        kind=kind,
        counted=counted,
        retryable=state.status in statuses,
        failure_streak=state.failure_streak,
        status=state.status,
    )


def _record_of(event: Mapping[str, object]) -> ModelErrorRecord:
    return ModelErrorRecord.model_validate({k: v for k, v in event.items() if k != "type"})


async def _next_event(
    events: asyncio.Queue[Mapping[str, object]],
    run: asyncio.Task[TurnResult],
    deadline: float | None,
    loop: asyncio.AbstractEventLoop,
) -> Mapping[str, object] | None:
    """The next queued event, or None once the run has ended and every event is read.

    Waits on the queue and the run together, whichever comes first. Raises
    TimeoutError when `deadline` (loop time) passes with neither.
    """
    if not events.empty():
        return events.get_nowait()
    if run.done():
        return None
    getting = asyncio.ensure_future(events.get())
    try:
        timeout = None if deadline is None else max(deadline - loop.time(), 0.0)
        done, _ = await asyncio.wait(
            {getting, run}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED
        )
    finally:
        # A cancelled get leaves its event in the queue.
        getting.cancel()
    if getting in done:
        return getting.result()
    if run in done:
        return None if events.empty() else events.get_nowait()
    raise TimeoutError


async def _stop(run: asyncio.Task[TurnResult]) -> None:
    """Cancel the engine run and wait until it has stopped; its outcome is dropped."""
    run.cancel()
    await asyncio.wait({run})
    if not run.cancelled():
        run.exception()  # retrieved, so asyncio does not report it as never retrieved


def _collect_queued(
    events: asyncio.Queue[Mapping[str, object]], collected: list[ModelErrorRecord]
) -> None:
    """Add the model-error records still queued after the run stopped; tokens are dropped."""
    while not events.empty():
        event = events.get_nowait()
        if event["type"] == "model_error":
            collected.append(_record_of(event))
