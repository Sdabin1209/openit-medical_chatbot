"""An in-memory unit of work for application and API tests.

Every unit of work from one factory shares one store. A unit of work works on a
private copy of the store and swaps it in on commit, so uncommitted writes stay
invisible and are dropped on exit. One event loop and one process are assumed:
when two units of work overlap, the last commit wins.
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
    next_model_error_id: int = 1
    next_questionnaire_id: int = 1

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
    store: _Store


_StoreOf = Callable[[], _Store]


def _lease_free(session: StoredSession, stale_before: datetime) -> bool:
    if session.processing_token is None:
        return True
    return session.processing_since is not None and session.processing_since < stale_before


class _Sessions:
    def __init__(self, store: _StoreOf) -> None:
        self._store = store

    async def add(self, session: StoredSession) -> None:
        self._store().sessions[session.id] = session

    async def get(self, session_id: UUID) -> StoredSession | None:
        return self._store().sessions.get(session_id)

    async def list_for(self, owner: PatientId) -> list[StoredSession]:
        owned = [s for s in self._store().sessions.values() if s.owner_id == owner]
        return sorted(owned, key=lambda session: session.updated_at, reverse=True)

    async def list_active(self) -> list[StoredSession]:
        return [
            session
            for session in self._store().sessions.values()
            if session.state.status is SessionStatus.ACTIVE
        ]

    async def try_lock(
        self, session_id: UUID, owner: PatientId, token: UUID, now: datetime, stale_before: datetime
    ) -> bool:
        session = self._store().sessions.get(session_id)
        if (
            session is None
            or session.owner_id != owner
            or session.state.status is not SessionStatus.ACTIVE
            or not _lease_free(session, stale_before)
        ):
            return False
        self._put(session, processing_token=token, processing_since=now)
        return True

    async def refresh_lock(self, session_id: UUID, token: UUID, now: datetime) -> bool:
        session = self._holding(session_id, token)
        if session is None:
            return False
        self._put(session, processing_since=now)
        return True

    async def save_state(
        self, session_id: UUID, token: UUID, state: SessionState, turn_count: int, now: datetime
    ) -> bool:
        session = self._holding(session_id, token)
        if session is None:
            return False
        self._put(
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
        self._put(session, processing_token=None, processing_since=None)
        return True

    async def replace_state(
        self, session_id: UUID, state: SessionState, questionnaire_version_id: int, now: datetime
    ) -> None:
        session = self._store().sessions.get(session_id)
        if session is not None:
            self._put(
                session,
                state=state,
                questionnaire_version_id=questionnaire_version_id,
                updated_at=now,
            )

    async def clear_all_locks(self) -> int:
        locked = [s for s in self._store().sessions.values() if s.processing_token is not None]
        for session in locked:
            self._put(session, processing_token=None, processing_since=None)
        return len(locked)

    async def delete(self, session_id: UUID, stale_before: datetime) -> bool:
        store = self._store()
        session = store.sessions.get(session_id)
        if session is None or not _lease_free(session, stale_before):
            return False
        del store.sessions[session_id]
        store.turns = {key: turn for key, turn in store.turns.items() if key[0] != session_id}
        store.model_errors = {
            record_id: record
            for record_id, record in store.model_errors.items()
            if record.session_id != session_id
        }
        return True

    def _holding(self, session_id: UUID, token: UUID) -> StoredSession | None:
        session = self._store().sessions.get(session_id)
        if session is None or session.processing_token != token:
            return None
        return session

    def _put(self, session: StoredSession, **changes: object) -> None:
        self._store().sessions[session.id] = session.model_copy(update=changes)


class _Turns:
    def __init__(self, store: _StoreOf) -> None:
        self._store = store

    async def add(self, turn: StoredTurn) -> None:
        turns = self._store().turns
        key = (turn.session_id, turn.seq)
        if key in turns:
            raise DuplicateTurn(f"turn {turn.seq} of session {turn.session_id} already exists")
        turns[key] = turn

    async def list_for(self, session_id: UUID) -> list[StoredTurn]:
        turns = [turn for turn in self._store().turns.values() if turn.session_id == session_id]
        return sorted(turns, key=lambda turn: turn.seq)


class _ModelErrors:
    def __init__(self, store: _StoreOf) -> None:
        self._store = store

    async def add(self, record: StoredModelError) -> None:
        store = self._store()
        record_id = store.next_model_error_id
        store.next_model_error_id += 1
        store.model_errors[record_id] = record.model_copy(update={"id": record_id})

    async def list(
        self, session_id: UUID | None = None, since: datetime | None = None
    ) -> list[StoredModelError]:
        records = [
            record
            for record in self._store().model_errors.values()
            if (session_id is None or record.session_id == session_id)
            and (since is None or record.created_at >= since)
        ]
        return sorted(records, key=lambda record: (record.created_at, record.id or 0))

    async def get(self, record_id: int) -> StoredModelError | None:
        return self._store().model_errors.get(record_id)

    async def delete(self, record_id: int) -> bool:
        return self._store().model_errors.pop(record_id, None) is not None

    async def delete_for_session(self, session_id: UUID) -> int:
        return self._delete_where(lambda record: record.session_id == session_id)

    async def purge_before(self, cutoff: datetime) -> int:
        return self._delete_where(lambda record: record.created_at < cutoff)

    def _delete_where(self, doomed: Callable[[StoredModelError], bool]) -> int:
        store = self._store()
        kept = {key: record for key, record in store.model_errors.items() if not doomed(record)}
        deleted = len(store.model_errors) - len(kept)
        store.model_errors = kept
        return deleted


class _Questionnaires:
    def __init__(self, store: _StoreOf) -> None:
        self._store = store

    async def add(self, version: QuestionnaireVersion) -> int:
        store = self._store()
        version_id = store.next_questionnaire_id
        store.next_questionnaire_id += 1
        store.questionnaires[version_id] = version.model_copy(update={"id": version_id})
        return version_id

    async def get(self, version_id: int) -> QuestionnaireVersion | None:
        return self._store().questionnaires.get(version_id)

    async def get_by(self, url: str, version: str) -> QuestionnaireVersion | None:
        for stored in self._store().questionnaires.values():
            if (stored.url, stored.version) == (url, version):
                return stored
        return None

    async def active(self) -> QuestionnaireVersion | None:
        for stored in self._store().questionnaires.values():
            if stored.active:
                return stored
        return None

    async def set_active(self, version_id: int) -> None:
        store = self._store()
        store.questionnaires = {
            key: stored.model_copy(update={"active": key == version_id})
            for key, stored in store.questionnaires.items()
        }


class MemoryUnitOfWork:
    def __init__(self, shared: _Shared) -> None:
        self._shared = shared
        self._work: _Store | None = None
        self.sessions: SessionRepository = _Sessions(self._store)
        self.turns: TurnRepository = _Turns(self._store)
        self.model_errors: ModelErrorRepository = _ModelErrors(self._store)
        self.questionnaires: QuestionnaireRepository = _Questionnaires(self._store)

    async def __aenter__(self) -> Self:
        self._work = self._shared.store.copy()
        return self

    async def __aexit__(self, *exc: object) -> None:
        self._work = None

    async def commit(self) -> None:
        self._shared.store = self._store()
        self._work = self._shared.store.copy()

    def _store(self) -> _Store:
        if self._work is None:
            raise RuntimeError("the unit of work is used outside `async with`")
        return self._work


def memory_uow_factory() -> UnitOfWorkFactory:
    """A factory whose units of work all share one new, empty store."""
    shared = _Shared(_Store())
    return lambda: MemoryUnitOfWork(shared)
