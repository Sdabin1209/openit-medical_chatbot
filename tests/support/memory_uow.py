"""An in-memory unit of work for application and API tests.

Every unit of work from one factory shares one store. A unit of work reads and
writes a private copy of the store taken when it opens, and records the keys it
changes. On commit it applies only those keys to the shared store, so overlapping
units of work keep each other's commits; when two of them change the same key,
the last commit wins for that key. Uncommitted writes stay invisible and are
dropped on exit. Ids come from the shared counters when `add` is called, so an
id is never reused. One event loop and one process are assumed.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Self
from uuid import UUID

from openit.domain.ports import (
    DuplicateTurn,
    ModelErrorRepository,
    QuestionnaireRepository,
    SessionRepository,
    TurnRepository,
    UnitOfWorkFactory,
)
from openit.domain.types import (
    PatientId,
    QuestionnaireVersion,
    SessionState,
    SessionStatus,
    StoredModelError,
    StoredSession,
    StoredTurn,
)


@dataclass
class _Store:
    sessions: dict[UUID, StoredSession] = field(default_factory=dict)
    turns: dict[tuple[UUID, int], StoredTurn] = field(default_factory=dict)
    model_errors: dict[int, StoredModelError] = field(default_factory=dict)
    questionnaires: dict[int, QuestionnaireVersion] = field(default_factory=dict)

    def copy(self) -> "_Store":
        # The values are frozen models, so copying the dicts is enough.
        return replace(
            self,
            sessions=dict(self.sessions),
            turns=dict(self.turns),
            model_errors=dict(self.model_errors),
            questionnaires=dict(self.questionnaires),
        )


@dataclass
class _Shared:
    store: _Store = field(default_factory=_Store)
    next_model_error_id: int = 1
    next_questionnaire_id: int = 1


@dataclass
class _Changes:
    """The keys one unit of work wrote or deleted, and what applies across keys."""

    sessions: set[UUID] = field(default_factory=set)
    turns: set[tuple[UUID, int]] = field(default_factory=set)
    model_errors: set[int] = field(default_factory=set)
    questionnaires: set[int] = field(default_factory=set)
    # Deleted sessions take their turns and model errors with them on commit.
    deleted_sessions: set[UUID] = field(default_factory=set)
    # set_active touches every version's active flag, so it is applied as a whole.
    activated: int | None = None


def _apply[K, V](source: dict[K, V], target: dict[K, V], keys: set[K]) -> None:
    for key in keys:
        if key in source:
            target[key] = source[key]
        else:
            target.pop(key, None)


class _Unit:
    """One open unit of work: its private copy and the changes it made."""

    def __init__(self, shared: _Shared) -> None:
        self.shared = shared
        self.work = shared.store.copy()
        self.changes = _Changes()

    def commit(self) -> None:
        target, changes = self.shared.store, self.changes
        _apply(self.work.sessions, target.sessions, changes.sessions)
        _apply(self.work.turns, target.turns, changes.turns)
        _apply(self.work.model_errors, target.model_errors, changes.model_errors)
        _apply(self.work.questionnaires, target.questionnaires, changes.questionnaires)
        deleted = changes.deleted_sessions
        target.turns = {key: turn for key, turn in target.turns.items() if key[0] not in deleted}
        target.model_errors = {
            key: record
            for key, record in target.model_errors.items()
            if record.session_id not in deleted
        }
        if changes.activated is not None:
            target.questionnaires = _activated(target.questionnaires, changes.activated)
        self.work = target.copy()
        self.changes = _Changes()


def _activated(
    versions: dict[int, QuestionnaireVersion], version_id: int
) -> dict[int, QuestionnaireVersion]:
    return {
        key: version.model_copy(update={"active": key == version_id})
        for key, version in versions.items()
    }


_UnitOf = Callable[[], _Unit]


def _lease_free(session: StoredSession, stale_before: datetime) -> bool:
    if session.processing_token is None:
        return True
    return session.processing_since is not None and session.processing_since < stale_before


class _Sessions:
    def __init__(self, unit: _UnitOf) -> None:
        self._unit = unit

    async def add(self, session: StoredSession) -> None:
        self._write(session)

    async def get(self, session_id: UUID) -> StoredSession | None:
        return self._unit().work.sessions.get(session_id)

    async def list_for(self, owner: PatientId) -> list[StoredSession]:
        owned = [s for s in self._unit().work.sessions.values() if s.owner_id == owner]
        return sorted(owned, key=lambda session: session.updated_at, reverse=True)

    async def list_active(self) -> list[StoredSession]:
        return [
            session
            for session in self._unit().work.sessions.values()
            if session.state.status is SessionStatus.ACTIVE
        ]

    async def try_lock(
        self, session_id: UUID, owner: PatientId, token: UUID, now: datetime, stale_before: datetime
    ) -> bool:
        session = self._unit().work.sessions.get(session_id)
        if (
            session is None
            or session.owner_id != owner
            or session.state.status is not SessionStatus.ACTIVE
            or not _lease_free(session, stale_before)
        ):
            return False
        self._update(session, processing_token=token, processing_since=now)
        return True

    async def refresh_lock(self, session_id: UUID, token: UUID, now: datetime) -> bool:
        session = self._holding(session_id, token)
        if session is None:
            return False
        self._update(session, processing_since=now)
        return True

    async def save_state(
        self, session_id: UUID, token: UUID, state: SessionState, turn_count: int, now: datetime
    ) -> bool:
        session = self._holding(session_id, token)
        if session is None:
            return False
        self._update(
            session,
            state=state,
            turn_count=turn_count,
            updated_at=now,
            processing_token=None,
            processing_since=None,
        )
        return True

    async def unlock(self, session_id: UUID, token: UUID) -> bool:
        session = self._holding(session_id, token)
        if session is None:
            return False
        self._update(session, processing_token=None, processing_since=None)
        return True

    async def replace_state(
        self, session_id: UUID, state: SessionState, questionnaire_version_id: int, now: datetime
    ) -> None:
        session = self._unit().work.sessions.get(session_id)
        if session is not None:
            self._update(
                session,
                state=state,
                questionnaire_version_id=questionnaire_version_id,
                updated_at=now,
            )

    async def clear_all_locks(self) -> int:
        sessions = self._unit().work.sessions.values()
        locked = [session for session in sessions if session.processing_token is not None]
        for session in locked:
            self._update(session, processing_token=None, processing_since=None)
        return len(locked)

    async def delete(self, session_id: UUID, stale_before: datetime) -> bool:
        unit = self._unit()
        work = unit.work
        session = work.sessions.get(session_id)
        if session is None or not _lease_free(session, stale_before):
            return False
        del work.sessions[session_id]
        unit.changes.sessions.add(session_id)
        unit.changes.deleted_sessions.add(session_id)
        # Cascade in this unit's copy too, so its own reads see it.
        work.turns = {key: turn for key, turn in work.turns.items() if key[0] != session_id}
        work.model_errors = {
            key: record
            for key, record in work.model_errors.items()
            if record.session_id != session_id
        }
        return True

    def _holding(self, session_id: UUID, token: UUID) -> StoredSession | None:
        session = self._unit().work.sessions.get(session_id)
        if session is None or session.processing_token != token:
            return None
        return session

    def _update(self, session: StoredSession, **changes: object) -> None:
        self._write(session.model_copy(update=changes))

    def _write(self, session: StoredSession) -> None:
        unit = self._unit()
        unit.work.sessions[session.id] = session
        unit.changes.sessions.add(session.id)


class _Turns:
    def __init__(self, unit: _UnitOf) -> None:
        self._unit = unit

    async def add(self, turn: StoredTurn) -> None:
        unit = self._unit()
        key = (turn.session_id, turn.seq)
        if key in unit.work.turns:
            raise DuplicateTurn(f"turn {turn.seq} of session {turn.session_id} already exists")
        unit.work.turns[key] = turn
        unit.changes.turns.add(key)

    async def list_for(self, session_id: UUID) -> list[StoredTurn]:
        turns = self._unit().work.turns.values()
        return sorted((turn for turn in turns if turn.session_id == session_id), key=_seq)


def _seq(turn: StoredTurn) -> int:
    return turn.seq


class _ModelErrors:
    def __init__(self, unit: _UnitOf) -> None:
        self._unit = unit

    async def add(self, record: StoredModelError) -> None:
        unit = self._unit()
        record_id = unit.shared.next_model_error_id
        unit.shared.next_model_error_id += 1
        unit.work.model_errors[record_id] = record.model_copy(update={"id": record_id})
        unit.changes.model_errors.add(record_id)

    async def list(
        self, session_id: UUID | None = None, since: datetime | None = None
    ) -> list[StoredModelError]:
        records = [
            record
            for record in self._unit().work.model_errors.values()
            if (session_id is None or record.session_id == session_id)
            and (since is None or record.created_at >= since)
        ]
        return sorted(records, key=lambda record: (record.created_at, record.id or 0))

    async def get(self, record_id: int) -> StoredModelError | None:
        return self._unit().work.model_errors.get(record_id)

    async def delete(self, record_id: int) -> bool:
        return self._delete_where(lambda key, _: key == record_id) == 1

    async def delete_for_session(self, session_id: UUID) -> int:
        return self._delete_where(lambda _, record: record.session_id == session_id)

    async def purge_before(self, cutoff: datetime) -> int:
        return self._delete_where(lambda _, record: record.created_at < cutoff)

    def _delete_where(self, doomed: Callable[[int, StoredModelError], bool]) -> int:
        unit = self._unit()
        records = unit.work.model_errors
        gone = [key for key, record in records.items() if doomed(key, record)]
        for key in gone:
            del records[key]
        unit.changes.model_errors.update(gone)
        return len(gone)


class _Questionnaires:
    def __init__(self, unit: _UnitOf) -> None:
        self._unit = unit

    async def add(self, version: QuestionnaireVersion) -> int:
        unit = self._unit()
        version_id = unit.shared.next_questionnaire_id
        unit.shared.next_questionnaire_id += 1
        unit.work.questionnaires[version_id] = version.model_copy(update={"id": version_id})
        unit.changes.questionnaires.add(version_id)
        return version_id

    async def get(self, version_id: int) -> QuestionnaireVersion | None:
        return self._unit().work.questionnaires.get(version_id)

    async def get_by(self, url: str, version: str) -> QuestionnaireVersion | None:
        for stored in self._unit().work.questionnaires.values():
            if (stored.url, stored.version) == (url, version):
                return stored
        return None

    async def active(self) -> QuestionnaireVersion | None:
        for stored in self._unit().work.questionnaires.values():
            if stored.active:
                return stored
        return None

    async def set_active(self, version_id: int) -> None:
        unit = self._unit()
        unit.work.questionnaires = _activated(unit.work.questionnaires, version_id)
        unit.changes.activated = version_id


class MemoryUnitOfWork:
    def __init__(self, shared: _Shared) -> None:
        self._shared = shared
        self._open: _Unit | None = None
        self.sessions: SessionRepository = _Sessions(self._unit)
        self.turns: TurnRepository = _Turns(self._unit)
        self.model_errors: ModelErrorRepository = _ModelErrors(self._unit)
        self.questionnaires: QuestionnaireRepository = _Questionnaires(self._unit)

    async def __aenter__(self) -> Self:
        self._open = _Unit(self._shared)
        return self

    async def __aexit__(self, *exc: object) -> None:
        self._open = None

    async def commit(self) -> None:
        self._unit().commit()

    def _unit(self) -> _Unit:
        if self._open is None:
            raise RuntimeError("the unit of work is used outside `async with`")
        return self._open


def memory_uow_factory() -> UnitOfWorkFactory:
    """A factory whose units of work all share one new, empty store."""
    shared = _Shared()
    return lambda: MemoryUnitOfWork(shared)
