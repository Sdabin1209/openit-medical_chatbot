"""The storage ports on PostgreSQL with SQLAlchemy 2 async Core (design §6.2, §15.1, §15.2).

One unit of work is one AsyncSession and one transaction. Every lease change is a
single conditional UPDATE or DELETE whose RETURNING rows say whether it applied, so
two units of work racing for one session cannot both win. Times come only from the
arguments and the stored values; the database clock is never read.
"""

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any, Final, Self
from uuid import UUID

from sqlalchemy import Executable, Row, delete, func, insert, null, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.sql.elements import ColumnElement

from openit.adapters.db.tables import (
    api_keys,
    model_errors,
    questionnaire_versions,
    sessions,
    turns,
    web_sessions,
)
from openit.domain.ports import (
    ApiKeyRepository,
    DuplicateTurn,
    ModelErrorRepository,
    QuestionnaireRepository,
    SessionRepository,
    TurnRepository,
    UnitOfWorkFactory,
    WebSessionRepository,
)
from openit.domain.types import (
    PatientId,
    QuestionnaireContent,
    QuestionnaireVersion,
    SessionState,
    SessionStatus,
    StoredApiKey,
    StoredModelError,
    StoredSession,
    StoredTurn,
    StoredWebSession,
    Tokens,
)

# The layout of `sessions.state`; the table default, written explicitly.
STATE_SCHEMA: Final = 1
_UNIQUE_VIOLATION: Final = "23505"

_SessionOf = Callable[[], AsyncSession]


def _json_or_null(value: Mapping[str, object] | None) -> object:
    # A plain None would be stored as the JSON value null, not as SQL NULL.
    return null() if value is None else dict(value)


def _state_values(state: SessionState) -> dict[str, object]:
    """The columns that hold a state; the status column always follows the state."""
    return {
        "state": state.model_dump(mode="json"),
        "state_schema": STATE_SCHEMA,
        "status": state.status.value,
    }


def _lease_free(stale_before: datetime) -> ColumnElement[bool]:
    return or_(
        sessions.c.processing_token.is_(None),
        sessions.c.processing_since < stale_before,
    )


def _session_from(row: Row[Any]) -> StoredSession:
    return StoredSession(
        id=row.id,
        owner_id=PatientId(row.owner_id),
        questionnaire_version_id=row.questionnaire_version_id,
        state=SessionState.model_validate(row.state),
        turn_count=row.turn_count,
        processing_token=row.processing_token,
        processing_since=row.processing_since,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class _Sessions:
    def __init__(self, session: _SessionOf) -> None:
        self._session = session

    async def add(self, session: StoredSession) -> None:
        await self._session().execute(
            insert(sessions).values(
                id=session.id,
                owner_id=session.owner_id,
                questionnaire_version_id=session.questionnaire_version_id,
                turn_count=session.turn_count,
                processing_token=session.processing_token,
                processing_since=session.processing_since,
                created_at=session.created_at,
                updated_at=session.updated_at,
                **_state_values(session.state),
            )
        )

    async def get(self, session_id: UUID) -> StoredSession | None:
        result = await self._session().execute(select(sessions).where(sessions.c.id == session_id))
        row = result.one_or_none()
        return None if row is None else _session_from(row)

    async def list_for(self, owner: PatientId) -> list[StoredSession]:
        result = await self._session().execute(
            select(sessions)
            .where(sessions.c.owner_id == owner)
            .order_by(sessions.c.updated_at.desc())
        )
        return [_session_from(row) for row in result]

    async def list_active(self) -> list[StoredSession]:
        result = await self._session().execute(
            select(sessions).where(sessions.c.status == SessionStatus.ACTIVE.value)
        )
        return [_session_from(row) for row in result]

    async def try_lock(
        self,
        session_id: UUID,
        owner: PatientId,
        token: UUID,
        now: datetime,
        stale_before: datetime,
        *,
        statuses: frozenset[SessionStatus] = frozenset({SessionStatus.ACTIVE}),
    ) -> bool:
        return await self._applied(
            update(sessions)
            .where(
                sessions.c.id == session_id,
                sessions.c.owner_id == owner,
                sessions.c.status.in_(sorted(status.value for status in statuses)),
                _lease_free(stale_before),
            )
            .values(processing_token=token, processing_since=now)
            .returning(sessions.c.id)
        )

    async def refresh_lock(self, session_id: UUID, token: UUID, now: datetime) -> bool:
        return await self._applied(
            update(sessions)
            .where(sessions.c.id == session_id, sessions.c.processing_token == token)
            .values(processing_since=now)
            .returning(sessions.c.id)
        )

    async def save_state(
        self, session_id: UUID, token: UUID, state: SessionState, turn_count: int, now: datetime
    ) -> bool:
        return await self._applied(
            update(sessions)
            .where(sessions.c.id == session_id, sessions.c.processing_token == token)
            .values(
                turn_count=turn_count,
                updated_at=now,
                processing_token=None,
                processing_since=None,
                **_state_values(state),
            )
            .returning(sessions.c.id)
        )

    async def unlock(self, session_id: UUID, token: UUID) -> bool:
        return await self._applied(
            update(sessions)
            .where(sessions.c.id == session_id, sessions.c.processing_token == token)
            .values(processing_token=None, processing_since=None)
            .returning(sessions.c.id)
        )

    async def replace_state(
        self, session_id: UUID, state: SessionState, questionnaire_version_id: int, now: datetime
    ) -> None:
        await self._session().execute(
            update(sessions)
            .where(sessions.c.id == session_id)
            .values(
                questionnaire_version_id=questionnaire_version_id,
                updated_at=now,
                **_state_values(state),
            )
        )

    async def clear_all_locks(self) -> int:
        result = await self._session().execute(
            update(sessions)
            .where(sessions.c.processing_token.is_not(None))
            .values(processing_token=None, processing_since=None)
            .returning(sessions.c.id)
        )
        return len(result.all())

    async def delete(self, session_id: UUID, stale_before: datetime) -> bool:
        # Turns and model errors go with it through the foreign keys' ON DELETE CASCADE.
        return await self._applied(
            delete(sessions)
            .where(sessions.c.id == session_id, _lease_free(stale_before))
            .returning(sessions.c.id)
        )

    async def _applied(self, statement: Executable) -> bool:
        result = await self._session().execute(statement)
        return result.first() is not None


_TURN_COLUMNS: Final = (
    turns.c.session_id,
    turns.c.seq,
    turns.c.utterance,
    turns.c.reply,
    turns.c.a_input,
    turns.c.a_output_raw,
    turns.c.b_input,
    turns.c.created_at,
)


class _Turns:
    def __init__(self, session: _SessionOf) -> None:
        self._session = session

    async def add(self, turn: StoredTurn) -> None:
        session = self._session()
        try:
            # The savepoint keeps the outer transaction usable after a duplicate.
            async with session.begin_nested():
                await session.execute(
                    insert(turns).values(
                        session_id=turn.session_id,
                        seq=turn.seq,
                        utterance=turn.utterance,
                        reply=turn.reply,
                        a_input=_json_or_null(turn.a_input),
                        a_output_raw=turn.a_output_raw,
                        b_input=_json_or_null(turn.b_input),
                        created_at=turn.created_at,
                    )
                )
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", None) != _UNIQUE_VIOLATION:
                raise
            raise DuplicateTurn(
                f"turn {turn.seq} of session {turn.session_id} already exists"
            ) from error

    async def list_for(self, session_id: UUID) -> list[StoredTurn]:
        result = await self._session().execute(
            select(*_TURN_COLUMNS).where(turns.c.session_id == session_id).order_by(turns.c.seq)
        )
        return [StoredTurn.model_validate(row._asdict()) for row in result]


class _ModelErrors:
    def __init__(self, session: _SessionOf) -> None:
        self._session = session

    async def add(self, record: StoredModelError) -> None:
        await self._session().execute(
            insert(model_errors).values(
                session_id=record.session_id,
                turn_seq=record.turn_seq,
                kind=record.kind.value,
                raw_output=record.raw_output,
                model_input=dict(record.model_input),
                detail=record.detail,
                session_state=dict(record.session_state),
                created_at=record.created_at,
            )
        )

    async def list(
        self, session_id: UUID | None = None, since: datetime | None = None
    ) -> list[StoredModelError]:
        statement = select(model_errors).order_by(model_errors.c.created_at, model_errors.c.id)
        if session_id is not None:
            statement = statement.where(model_errors.c.session_id == session_id)
        if since is not None:
            statement = statement.where(model_errors.c.created_at >= since)
        result = await self._session().execute(statement)
        return [StoredModelError.model_validate(row._asdict()) for row in result]

    async def get(self, record_id: int) -> StoredModelError | None:
        result = await self._session().execute(
            select(model_errors).where(model_errors.c.id == record_id)
        )
        row = result.one_or_none()
        return None if row is None else StoredModelError.model_validate(row._asdict())

    async def delete(self, record_id: int) -> bool:
        return await self._delete_where(model_errors.c.id == record_id) == 1

    async def delete_for_session(self, session_id: UUID) -> int:
        return await self._delete_where(model_errors.c.session_id == session_id)

    async def purge_before(self, cutoff: datetime) -> int:
        return await self._delete_where(model_errors.c.created_at < cutoff)

    async def _delete_where(self, condition: ColumnElement[bool]) -> int:
        result = await self._session().execute(
            delete(model_errors).where(condition).returning(model_errors.c.id)
        )
        return len(result.all())


def _version_from(row: Row[Any]) -> QuestionnaireVersion:
    return QuestionnaireVersion(
        id=row.id,
        url=row.url,
        version=row.version,
        title=row.title,
        content_hash=row.content_hash,
        content=QuestionnaireContent(
            questionnaire_json=row.questionnaire_json,
            phrases_yaml=row.phrases_yaml,
            phrase_tables_yaml=row.phrase_tables_yaml,
        ),
        active=row.active,
        registered_at=row.registered_at,
    )


class _Questionnaires:
    def __init__(self, session: _SessionOf) -> None:
        self._session = session

    async def add(self, version: QuestionnaireVersion) -> int:
        result = await self._session().execute(
            insert(questionnaire_versions)
            .values(
                url=version.url,
                version=version.version,
                title=version.title,
                content_hash=version.content_hash,
                questionnaire_json=version.content.questionnaire_json,
                phrases_yaml=version.content.phrases_yaml,
                phrase_tables_yaml=version.content.phrase_tables_yaml,
                active=version.active,
                registered_at=version.registered_at,
            )
            .returning(questionnaire_versions.c.id)
        )
        return int(result.scalar_one())

    async def get(self, version_id: int) -> QuestionnaireVersion | None:
        return await self._one_where(questionnaire_versions.c.id == version_id)

    async def get_by(self, url: str, version: str) -> QuestionnaireVersion | None:
        return await self._one_where(
            questionnaire_versions.c.url == url, questionnaire_versions.c.version == version
        )

    async def active(self) -> QuestionnaireVersion | None:
        return await self._one_where(questionnaire_versions.c.active.is_(True))

    async def set_active(self, version_id: int) -> None:
        # One statement over every row, so exactly this version is left active.
        await self._session().execute(
            update(questionnaire_versions).values(active=questionnaire_versions.c.id == version_id)
        )

    async def _one_where(self, *conditions: ColumnElement[bool]) -> QuestionnaireVersion | None:
        result = await self._session().execute(select(questionnaire_versions).where(*conditions))
        row = result.one_or_none()
        return None if row is None else _version_from(row)


def _web_session_from(row: Row[Any]) -> StoredWebSession:
    return StoredWebSession(
        id_hash=row.id_hash,
        sub=row.sub,
        tokens=Tokens(
            access_token=row.access_token,
            refresh_token=row.refresh_token,
            id_token=row.id_token,
            access_expires_at=row.access_expires_at,
        ),
        csrf_token=row.csrf_token,
        created_at=row.created_at,
        last_seen_at=row.last_seen_at,
    )


class _WebSessions:
    def __init__(self, session: _SessionOf) -> None:
        self._session = session

    async def add(self, session: StoredWebSession) -> None:
        await self._session().execute(
            insert(web_sessions).values(
                id_hash=session.id_hash,
                sub=session.sub,
                csrf_token=session.csrf_token,
                created_at=session.created_at,
                last_seen_at=session.last_seen_at,
                **_token_values(session.tokens),
            )
        )

    async def get(self, id_hash: str) -> StoredWebSession | None:
        result = await self._session().execute(
            select(web_sessions).where(web_sessions.c.id_hash == id_hash)
        )
        row = result.one_or_none()
        return None if row is None else _web_session_from(row)

    async def update_tokens(self, id_hash: str, tokens: Tokens, now: datetime) -> None:
        await self._session().execute(
            update(web_sessions)
            .where(web_sessions.c.id_hash == id_hash)
            .values(last_seen_at=now, **_token_values(tokens))
        )

    async def touch(self, id_hash: str, now: datetime) -> None:
        await self._session().execute(
            update(web_sessions).where(web_sessions.c.id_hash == id_hash).values(last_seen_at=now)
        )

    async def delete(self, id_hash: str) -> bool:
        return await self._delete_where(web_sessions.c.id_hash == id_hash) == 1

    async def purge(self, idle_before: datetime, created_before: datetime) -> int:
        return await self._delete_where(
            or_(
                web_sessions.c.last_seen_at < idle_before,
                web_sessions.c.created_at < created_before,
            )
        )

    async def _delete_where(self, condition: ColumnElement[bool]) -> int:
        result = await self._session().execute(
            delete(web_sessions).where(condition).returning(web_sessions.c.id_hash)
        )
        return len(result.all())


def _token_values(tokens: Tokens) -> dict[str, object]:
    return {
        "access_token": tokens.access_token,
        "refresh_token": tokens.refresh_token,
        "id_token": tokens.id_token,
        "access_expires_at": tokens.access_expires_at,
    }


def _api_key_from(row: Row[Any]) -> StoredApiKey:
    return StoredApiKey(
        client_id=row.client_id,
        client_uuid=row.client_uuid,
        owner_sub=row.owner_sub,
        label=row.label,
        created_at=row.created_at,
    )


class _ApiKeys:
    def __init__(self, session: _SessionOf) -> None:
        self._session = session

    async def add_if_under_limit(self, key: StoredApiKey, limit: int) -> bool:
        session = self._session()
        # The owner's lock serializes concurrent issuers until commit or rollback, so the
        # count below cannot go stale before the insert.
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(key.owner_sub))))
        count = await session.scalar(
            select(func.count()).select_from(api_keys).where(api_keys.c.owner_sub == key.owner_sub)
        )
        if (count or 0) >= limit:
            return False
        await session.execute(
            insert(api_keys).values(
                client_id=key.client_id,
                client_uuid=key.client_uuid,
                owner_sub=key.owner_sub,
                label=key.label,
                created_at=key.created_at,
            )
        )
        return True

    async def get(self, client_id: str) -> StoredApiKey | None:
        result = await self._session().execute(
            select(api_keys).where(api_keys.c.client_id == client_id)
        )
        row = result.one_or_none()
        return None if row is None else _api_key_from(row)

    async def list_for(self, owner_sub: str) -> list[StoredApiKey]:
        result = await self._session().execute(
            select(api_keys)
            .where(api_keys.c.owner_sub == owner_sub)
            .order_by(api_keys.c.created_at, api_keys.c.client_id)
        )
        return [_api_key_from(row) for row in result]

    async def delete(self, client_id: str) -> bool:
        result = await self._session().execute(
            delete(api_keys)
            .where(api_keys.c.client_id == client_id)
            .returning(api_keys.c.client_id)
        )
        return result.first() is not None

    async def all(self) -> list[StoredApiKey]:
        result = await self._session().execute(select(api_keys))
        return [_api_key_from(row) for row in result]


class SqlUnitOfWork:
    """One AsyncSession per `async with`. Leaving it discards whatever was not committed."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._open: AsyncSession | None = None
        self.sessions: SessionRepository = _Sessions(self._session)
        self.turns: TurnRepository = _Turns(self._session)
        self.model_errors: ModelErrorRepository = _ModelErrors(self._session)
        self.questionnaires: QuestionnaireRepository = _Questionnaires(self._session)
        self.web_sessions: WebSessionRepository = _WebSessions(self._session)
        self.api_keys: ApiKeyRepository = _ApiKeys(self._session)

    async def __aenter__(self) -> Self:
        self._open = self._session_factory()
        return self

    async def __aexit__(self, *exc: object) -> None:
        session, self._open = self._session(), None
        try:
            # After a commit this ends only what was written since; otherwise everything.
            await session.rollback()
        finally:
            await session.close()

    async def commit(self) -> None:
        await self._session().commit()

    def _session(self) -> AsyncSession:
        if self._open is None:
            raise RuntimeError("the unit of work is used outside `async with`")
        return self._open


def sql_uow_factory(engine: AsyncEngine) -> UnitOfWorkFactory:
    """Units of work over the engine; each opens its own AsyncSession."""
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    return lambda: SqlUnitOfWork(session_factory)
