"""The storage contract every UnitOfWork implementation must honour.

A test module runs this suite by star-importing it and defining a `uow_factory`
fixture that returns a UnitOfWorkFactory over an empty store. Each test gets its
own empty store. The memory version runs it in tests/adapters/test_memory_uow.py;
the PostgreSQL version runs the same functions.

Sessions, turns and model errors are written under a stored questionnaire version
and session, as the database's foreign keys require.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from openit.domain.ports import DuplicateTurn, UnitOfWorkFactory
from openit.domain.types import (
    FailureKind,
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

__all__ = [
    "test_contract_api_key_get_list_delete_all",
    "test_contract_api_key_limit",
    "test_contract_clear_all_locks",
    "test_contract_delete_cascades",
    "test_contract_delete_refused_while_locked",
    "test_contract_list_active",
    "test_contract_list_for_owner_newest_first",
    "test_contract_model_error_filters_get_delete_purge",
    "test_contract_overlapping_units_keep_both_commits",
    "test_contract_refresh_and_unlock_need_token",
    "test_contract_replace_state_ignores_lock",
    "test_contract_save_state_with_wrong_token_is_false",
    "test_contract_single_active_questionnaire",
    "test_contract_status_follows_state_writes",
    "test_contract_try_lock_busy_then_stale_takeover",
    "test_contract_try_lock_refuses_other_owner_and_inactive",
    "test_contract_try_lock_takes_the_statuses_it_is_given",
    "test_contract_turns_ordered_and_seq_unique",
    "test_contract_uncommitted_changes_roll_back",
    "test_contract_web_session_purge_by_idle_and_age",
    "test_contract_web_session_roundtrip_touch_update_delete",
]

T0 = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)
STALE = timedelta(seconds=300)
OWNER = PatientId("patient-1")
OTHER = PatientId("patient-2")
URL = "https://example.test/fhir/Questionnaire/contract"
INACTIVE = [status for status in SessionStatus if status is not SessionStatus.ACTIVE]


def _content(tag: str = "") -> QuestionnaireContent:
    return QuestionnaireContent(
        questionnaire_json=f'{{"tag": "{tag}"}}',
        phrases_yaml=f"tag: {tag}\n",
        phrase_tables_yaml=f"tag: {tag}\n",
    )


def _version(version: str = "1.0.0", url: str = URL, given_id: int = 0) -> QuestionnaireVersion:
    return QuestionnaireVersion(
        id=given_id,
        url=url,
        version=version,
        title="Contract questionnaire",
        content_hash=f"hash-{url}-{version}",
        content=_content(version),
        active=False,
        registered_at=T0,
    )


def _state(status: SessionStatus = SessionStatus.ACTIVE, version: str = "1.0.0") -> SessionState:
    return SessionState(questionnaire_url=URL, questionnaire_version=version, status=status)


def _session(
    version_id: int,
    owner: PatientId = OWNER,
    status: SessionStatus = SessionStatus.ACTIVE,
    updated_at: datetime = T0,
) -> StoredSession:
    return StoredSession(
        id=uuid4(),
        owner_id=owner,
        questionnaire_version_id=version_id,
        state=_state(status),
        turn_count=0,
        processing_token=None,
        processing_since=None,
        created_at=T0,
        updated_at=updated_at,
    )


def _turn(session_id: UUID, seq: int) -> StoredTurn:
    first = seq == 1
    return StoredTurn(
        session_id=session_id,
        seq=seq,
        utterance=None if first else f"utterance {seq}",
        reply=f"reply {seq}",
        a_input=None if first else {"question_id": "Q1", "seq": seq},
        a_output_raw=None if first else '{"action": "NEXT"}',
        b_input={"seq": seq},
        created_at=T0 + timedelta(seconds=seq),
    )


def _error(session_id: UUID, created_at: datetime, detail: str) -> StoredModelError:
    return StoredModelError(
        session_id=session_id,
        turn_seq=1,
        kind=FailureKind.FORMAT_VIOLATION,
        raw_output='{"values": [',
        model_input={"user_utterance": "text"},
        detail=detail,
        session_state=_state().model_dump(mode="json"),
        created_at=created_at,
    )


async def _add_version(uow_factory: UnitOfWorkFactory, version: str = "1.0.0") -> int:
    async with uow_factory() as uow:
        version_id = await uow.questionnaires.add(_version(version))
        await uow.commit()
    return version_id


async def _add_sessions(uow_factory: UnitOfWorkFactory, *sessions: StoredSession) -> None:
    async with uow_factory() as uow:
        for session in sessions:
            await uow.sessions.add(session)
        await uow.commit()


async def _one_session(uow_factory: UnitOfWorkFactory) -> StoredSession:
    session = _session(await _add_version(uow_factory))
    await _add_sessions(uow_factory, session)
    return session


async def _get(uow_factory: UnitOfWorkFactory, session_id: UUID) -> StoredSession | None:
    async with uow_factory() as uow:
        return await uow.sessions.get(session_id)


async def _lock(
    uow_factory: UnitOfWorkFactory, session_id: UUID, token: UUID, now: datetime = T0
) -> bool:
    async with uow_factory() as uow:
        locked = await uow.sessions.try_lock(session_id, OWNER, token, now, now - STALE)
        await uow.commit()
    return locked


@pytest.mark.asyncio
async def test_contract_try_lock_busy_then_stale_takeover(uow_factory: UnitOfWorkFactory) -> None:
    session = await _one_session(uow_factory)
    first, second = uuid4(), uuid4()

    assert await _lock(uow_factory, session.id, first)
    locked = await _get(uow_factory, session.id)
    assert locked is not None
    assert (locked.processing_token, locked.processing_since) == (first, T0)

    # A lock taken exactly at stale_before is not stale yet: the test is strict.
    async with uow_factory() as uow:
        assert not await uow.sessions.try_lock(session.id, OWNER, second, T0 + STALE, T0)
        await uow.commit()
    busy = await _get(uow_factory, session.id)
    assert busy is not None
    assert (busy.processing_token, busy.processing_since) == (first, T0)

    later = T0 + STALE + timedelta(seconds=1)
    assert await _lock(uow_factory, session.id, second, later)
    taken = await _get(uow_factory, session.id)
    assert taken is not None
    assert (taken.processing_token, taken.processing_since) == (second, later)


@pytest.mark.asyncio
async def test_contract_try_lock_refuses_other_owner_and_inactive(
    uow_factory: UnitOfWorkFactory,
) -> None:
    version_id = await _add_version(uow_factory)
    active = _session(version_id)
    inactive = [_session(version_id, status=status) for status in INACTIVE]
    await _add_sessions(uow_factory, active, *inactive)

    async with uow_factory() as uow:
        stale_before = T0 - STALE
        assert not await uow.sessions.try_lock(active.id, OTHER, uuid4(), T0, stale_before)
        assert not await uow.sessions.try_lock(uuid4(), OWNER, uuid4(), T0, stale_before)
        for session in inactive:
            assert not await uow.sessions.try_lock(session.id, OWNER, uuid4(), T0, stale_before)
        await uow.commit()

    for session in (active, *inactive):
        assert await _get(uow_factory, session.id) == session


@pytest.mark.asyncio
async def test_contract_try_lock_takes_the_statuses_it_is_given(
    uow_factory: UnitOfWorkFactory,
) -> None:
    """A revisit locks an ended session too (Q97); an aborted one stays refused."""
    version_id = await _add_version(uow_factory)
    ended = _session(version_id, status=SessionStatus.ENDED)
    aborted = _session(version_id, status=SessionStatus.ABORTED)
    await _add_sessions(uow_factory, ended, aborted)
    statuses = frozenset({SessionStatus.ACTIVE, SessionStatus.ENDED})
    token = uuid4()

    async with uow_factory() as uow:
        stale_before = T0 - STALE
        assert not await uow.sessions.try_lock(ended.id, OWNER, uuid4(), T0, stale_before)
        assert await uow.sessions.try_lock(
            ended.id, OWNER, token, T0, stale_before, statuses=statuses
        )
        assert not await uow.sessions.try_lock(
            aborted.id, OWNER, uuid4(), T0, stale_before, statuses=statuses
        )
        await uow.commit()

    locked = await _get(uow_factory, ended.id)
    assert locked is not None
    assert (locked.processing_token, locked.processing_since) == (token, T0)
    assert await _get(uow_factory, aborted.id) == aborted


@pytest.mark.asyncio
async def test_contract_save_state_with_wrong_token_is_false(
    uow_factory: UnitOfWorkFactory,
) -> None:
    session = await _one_session(uow_factory)
    token = uuid4()
    assert await _lock(uow_factory, session.id, token)
    new_state = _state().model_copy(update={"saved": {"height": 170}, "current_item": "Q1"})
    saved_at = T0 + timedelta(seconds=5)

    async with uow_factory() as uow:
        assert not await uow.sessions.save_state(session.id, uuid4(), new_state, 1, saved_at)
        await uow.commit()
    unchanged = await _get(uow_factory, session.id)
    assert unchanged is not None
    assert unchanged.state == session.state
    assert unchanged.processing_token == token

    async with uow_factory() as uow:
        assert await uow.sessions.save_state(session.id, token, new_state, 1, saved_at)
        await uow.commit()
    stored = await _get(uow_factory, session.id)
    assert stored == session.model_copy(
        update={"state": new_state, "turn_count": 1, "updated_at": saved_at}
    )

    # The lock is gone, so the same token no longer matches.
    async with uow_factory() as uow:
        assert not await uow.sessions.save_state(session.id, token, _state(), 2, saved_at)


@pytest.mark.asyncio
async def test_contract_refresh_and_unlock_need_token(uow_factory: UnitOfWorkFactory) -> None:
    session = await _one_session(uow_factory)
    token = uuid4()
    assert await _lock(uow_factory, session.id, token)
    refreshed_at = T0 + timedelta(seconds=10)

    async with uow_factory() as uow:
        assert not await uow.sessions.refresh_lock(session.id, uuid4(), refreshed_at)
        assert not await uow.sessions.unlock(session.id, uuid4())
        await uow.commit()
    held = await _get(uow_factory, session.id)
    assert held is not None
    assert (held.processing_token, held.processing_since) == (token, T0)

    async with uow_factory() as uow:
        assert await uow.sessions.refresh_lock(session.id, token, refreshed_at)
        await uow.commit()
    refreshed = await _get(uow_factory, session.id)
    assert refreshed is not None
    assert (refreshed.processing_token, refreshed.processing_since) == (token, refreshed_at)

    async with uow_factory() as uow:
        assert await uow.sessions.unlock(session.id, token)
        await uow.commit()
    assert await _get(uow_factory, session.id) == session

    async with uow_factory() as uow:
        assert not await uow.sessions.unlock(session.id, token)
        assert not await uow.sessions.refresh_lock(session.id, token, refreshed_at)


@pytest.mark.asyncio
async def test_contract_clear_all_locks(uow_factory: UnitOfWorkFactory) -> None:
    version_id = await _add_version(uow_factory)
    sessions = [_session(version_id) for _ in range(3)]
    await _add_sessions(uow_factory, *sessions)
    assert await _lock(uow_factory, sessions[0].id, uuid4())
    assert await _lock(uow_factory, sessions[1].id, uuid4())

    async with uow_factory() as uow:
        assert await uow.sessions.clear_all_locks() == 2
        await uow.commit()
    for session in sessions:
        assert await _get(uow_factory, session.id) == session

    async with uow_factory() as uow:
        assert await uow.sessions.clear_all_locks() == 0


@pytest.mark.asyncio
async def test_contract_delete_refused_while_locked(uow_factory: UnitOfWorkFactory) -> None:
    version_id = await _add_version(uow_factory)
    locked, free = _session(version_id), _session(version_id)
    await _add_sessions(uow_factory, locked, free)
    assert await _lock(uow_factory, locked.id, uuid4())

    async with uow_factory() as uow:
        # Locked at T0: not stale while stale_before is T0 or earlier.
        assert not await uow.sessions.delete(locked.id, T0)
        await uow.commit()
    assert await _get(uow_factory, locked.id) is not None

    async with uow_factory() as uow:
        assert await uow.sessions.delete(locked.id, T0 + timedelta(seconds=1))
        assert await uow.sessions.delete(free.id, T0)
        assert not await uow.sessions.delete(uuid4(), T0)
        await uow.commit()
    assert await _get(uow_factory, locked.id) is None
    assert await _get(uow_factory, free.id) is None


@pytest.mark.asyncio
async def test_contract_delete_cascades(uow_factory: UnitOfWorkFactory) -> None:
    version_id = await _add_version(uow_factory)
    gone, kept = _session(version_id), _session(version_id)
    await _add_sessions(uow_factory, gone, kept)
    async with uow_factory() as uow:
        for session in (gone, kept):
            await uow.turns.add(_turn(session.id, 1))
            await uow.turns.add(_turn(session.id, 2))
            await uow.model_errors.add(_error(session.id, T0, f"error of {session.id}"))
        await uow.commit()

    async with uow_factory() as uow:
        assert await uow.sessions.delete(gone.id, T0)
        await uow.commit()

    async with uow_factory() as uow:
        assert await uow.turns.list_for(gone.id) == []
        assert await uow.model_errors.list(session_id=gone.id) == []
        assert [turn.seq for turn in await uow.turns.list_for(kept.id)] == [1, 2]
        remaining = await uow.model_errors.list()
        assert [record.session_id for record in remaining] == [kept.id]


@pytest.mark.asyncio
async def test_contract_list_for_owner_newest_first(uow_factory: UnitOfWorkFactory) -> None:
    version_id = await _add_version(uow_factory)
    oldest = _session(version_id, updated_at=T0)
    newest = _session(version_id, updated_at=T0 + timedelta(minutes=2))
    middle = _session(version_id, updated_at=T0 + timedelta(minutes=1))
    others = _session(version_id, owner=OTHER, updated_at=T0 + timedelta(minutes=3))
    await _add_sessions(uow_factory, oldest, newest, middle, others)

    async with uow_factory() as uow:
        assert await uow.sessions.list_for(OWNER) == [newest, middle, oldest]
        assert await uow.sessions.list_for(OTHER) == [others]
        assert await uow.sessions.list_for(PatientId("nobody")) == []


@pytest.mark.asyncio
async def test_contract_list_active(uow_factory: UnitOfWorkFactory) -> None:
    version_id = await _add_version(uow_factory)
    active = [_session(version_id), _session(version_id, owner=OTHER)]
    inactive = [_session(version_id, status=status) for status in INACTIVE]
    await _add_sessions(uow_factory, *active, *inactive)

    async with uow_factory() as uow:
        listed = await uow.sessions.list_active()
    assert sorted(session.id for session in listed) == sorted(session.id for session in active)


@pytest.mark.asyncio
async def test_contract_replace_state_ignores_lock(uow_factory: UnitOfWorkFactory) -> None:
    session = await _one_session(uow_factory)
    new_version_id = await _add_version(uow_factory, "2.0.0")
    token = uuid4()
    assert await _lock(uow_factory, session.id, token)
    new_state = _state(version="2.0.0")
    replaced_at = T0 + timedelta(minutes=1)

    async with uow_factory() as uow:
        await uow.sessions.replace_state(session.id, new_state, new_version_id, replaced_at)
        await uow.commit()

    assert await _get(uow_factory, session.id) == session.model_copy(
        update={
            "state": new_state,
            "questionnaire_version_id": new_version_id,
            "updated_at": replaced_at,
            "processing_token": token,
            "processing_since": T0,
        }
    )


@pytest.mark.asyncio
async def test_contract_turns_ordered_and_seq_unique(uow_factory: UnitOfWorkFactory) -> None:
    version_id = await _add_version(uow_factory)
    session, other = _session(version_id), _session(version_id)
    await _add_sessions(uow_factory, session, other)
    turns = {seq: _turn(session.id, seq) for seq in (3, 1, 2)}
    async with uow_factory() as uow:
        for turn in turns.values():
            await uow.turns.add(turn)
        await uow.turns.add(_turn(other.id, 1))
        await uow.commit()

    async with uow_factory() as uow:
        with pytest.raises(DuplicateTurn):
            await uow.turns.add(_turn(session.id, 2))

    async with uow_factory() as uow:
        assert await uow.turns.list_for(session.id) == [turns[1], turns[2], turns[3]]
        assert [turn.seq for turn in await uow.turns.list_for(other.id)] == [1]
        assert await uow.turns.list_for(uuid4()) == []


@pytest.mark.asyncio
async def test_contract_model_error_filters_get_delete_purge(
    uow_factory: UnitOfWorkFactory,
) -> None:
    version_id = await _add_version(uow_factory)
    first, second = _session(version_id), _session(version_id)
    await _add_sessions(uow_factory, first, second)
    hour = timedelta(hours=1)
    async with uow_factory() as uow:
        await uow.model_errors.add(_error(first.id, T0 + 2 * hour, "first-late"))
        await uow.model_errors.add(_error(first.id, T0, "first-early"))
        await uow.model_errors.add(_error(second.id, T0 + hour, "second"))
        await uow.commit()

    async with uow_factory() as uow:
        records = await uow.model_errors.list()
        assert [record.detail for record in records] == ["first-early", "second", "first-late"]
        ids = [record.id for record in records]
        assert None not in ids
        assert len(set(ids)) == 3
        by_detail = {record.detail: record for record in records}

        assert [r.detail for r in await uow.model_errors.list(session_id=first.id)] == [
            "first-early",
            "first-late",
        ]
        assert [r.detail for r in await uow.model_errors.list(since=T0 + hour)] == [
            "second",
            "first-late",
        ]
        assert [
            r.detail for r in await uow.model_errors.list(session_id=first.id, since=T0 + hour)
        ] == ["first-late"]

        early = by_detail["first-early"]
        assert early.id is not None
        assert await uow.model_errors.get(early.id) == early
        assert early == _error(first.id, T0, "first-early").model_copy(update={"id": early.id})
        missing = max(i for i in ids if i is not None) + 1000
        assert await uow.model_errors.get(missing) is None

        late = by_detail["first-late"]
        assert late.id is not None
        assert await uow.model_errors.delete(late.id)
        assert not await uow.model_errors.delete(late.id)
        assert await uow.model_errors.get(late.id) is None
        await uow.commit()

    async with uow_factory() as uow:
        await uow.model_errors.add(_error(second.id, T0 + 3 * hour, "second-late"))
        assert await uow.model_errors.delete_for_session(second.id) == 2
        assert await uow.model_errors.delete_for_session(second.id) == 0
        await uow.commit()

    async with uow_factory() as uow:
        await uow.model_errors.add(_error(first.id, T0 + hour, "first-boundary"))
        # Strictly before the cutoff: the record at the cutoff stays.
        assert await uow.model_errors.purge_before(T0 + hour) == 1
        assert await uow.model_errors.purge_before(T0 + hour) == 0
        await uow.commit()

    async with uow_factory() as uow:
        assert [record.detail for record in await uow.model_errors.list()] == ["first-boundary"]


@pytest.mark.asyncio
async def test_contract_single_active_questionnaire(uow_factory: UnitOfWorkFactory) -> None:
    async with uow_factory() as uow:
        assert await uow.questionnaires.active() is None
        first_id = await uow.questionnaires.add(_version("1.0.0", given_id=777))
        second_id = await uow.questionnaires.add(_version("2.0.0", given_id=777))
        other_id = await uow.questionnaires.add(
            _version("1.0.0", url="https://example.test/other", given_id=777)
        )
        await uow.commit()
    assert len({first_id, second_id, other_id}) == 3

    async with uow_factory() as uow:
        first = await uow.questionnaires.get(first_id)
        assert first == _version("1.0.0").model_copy(update={"id": first_id})
        assert await uow.questionnaires.get_by(URL, "2.0.0") == _version("2.0.0").model_copy(
            update={"id": second_id}
        )
        assert await uow.questionnaires.get_by(URL, "9.9.9") is None
        assert await uow.questionnaires.get(max(first_id, second_id, other_id) + 1000) is None

        await uow.questionnaires.set_active(first_id)
        await uow.commit()

    for active_id in (first_id, second_id, other_id):
        async with uow_factory() as uow:
            await uow.questionnaires.set_active(active_id)
            await uow.commit()
        async with uow_factory() as uow:
            active = await uow.questionnaires.active()
            assert active is not None
            assert active.id == active_id
            for version_id in (first_id, second_id, other_id):
                version = await uow.questionnaires.get(version_id)
                assert version is not None
                assert version.active is (version_id == active_id)


@pytest.mark.asyncio
async def test_contract_uncommitted_changes_roll_back(uow_factory: UnitOfWorkFactory) -> None:
    version_id = await _add_version(uow_factory)

    async with uow_factory() as uow:
        await uow.questionnaires.add(_version("2.0.0"))
        await uow.sessions.add(_session(version_id))
    async with uow_factory() as uow:
        assert await uow.questionnaires.get_by(URL, "2.0.0") is None
        assert await uow.sessions.list_for(OWNER) == []

    session = _session(version_id)
    async with uow_factory() as writer:
        await writer.sessions.add(session)
        assert await writer.sessions.get(session.id) == session
        async with uow_factory() as reader:
            assert await reader.sessions.get(session.id) is None
        await writer.commit()
    assert await _get(uow_factory, session.id) == session

    async with uow_factory() as uow:
        assert await uow.sessions.try_lock(session.id, OWNER, uuid4(), T0, T0 - STALE)
    assert await _get(uow_factory, session.id) == session


@pytest.mark.asyncio
async def test_contract_status_follows_state_writes(uow_factory: UnitOfWorkFactory) -> None:
    version_id = await _add_version(uow_factory)
    aborted, ended, closed, active = (_session(version_id) for _ in range(4))
    await _add_sessions(uow_factory, aborted, ended, closed, active)
    tokens = {aborted.id: uuid4(), ended.id: uuid4()}
    for session_id, token in tokens.items():
        assert await _lock(uow_factory, session_id, token)
    now = T0 + timedelta(minutes=1)

    async with uow_factory() as uow:
        for session, status in ((aborted, SessionStatus.ABORTED), (ended, SessionStatus.ENDED)):
            assert await uow.sessions.save_state(
                session.id, tokens[session.id], _state(status), 1, now
            )
        await uow.sessions.replace_state(closed.id, _state(SessionStatus.CLOSED), version_id, now)
        await uow.commit()

    async with uow_factory() as uow:
        assert [session.id for session in await uow.sessions.list_active()] == [active.id]
        expected = {
            aborted.id: SessionStatus.ABORTED,
            ended.id: SessionStatus.ENDED,
            closed.id: SessionStatus.CLOSED,
        }
        for session_id, status in expected.items():
            stored = await uow.sessions.get(session_id)
            assert stored is not None
            assert stored.state.status is status
            # Stale before now: only the status can refuse the lock.
            assert not await uow.sessions.try_lock(session_id, OWNER, uuid4(), now, now)


@pytest.mark.asyncio
async def test_contract_overlapping_units_keep_both_commits(
    uow_factory: UnitOfWorkFactory,
) -> None:
    version_id = await _add_version(uow_factory)
    first, second = _session(version_id), _session(version_id)
    await _add_sessions(uow_factory, first, second)
    token = uuid4()

    async with uow_factory() as one, uow_factory() as two:
        assert await one.sessions.try_lock(first.id, OWNER, token, T0, T0 - STALE)
        await one.model_errors.add(_error(first.id, T0, "from one"))
        await one.turns.add(_turn(first.id, 1))
        await two.model_errors.add(_error(second.id, T0 + timedelta(seconds=1), "from two"))
        await two.turns.add(_turn(second.id, 1))
        new_version_id = await two.questionnaires.add(_version("2.0.0"))
        await two.commit()
        await one.commit()

    async with uow_factory() as uow:
        locked = await uow.sessions.get(first.id)
        assert locked is not None
        assert locked.processing_token == token
        records = await uow.model_errors.list()
        assert [record.detail for record in records] == ["from one", "from two"]
        assert len({record.id for record in records}) == 2
        assert [turn.seq for turn in await uow.turns.list_for(first.id)] == [1]
        assert [turn.seq for turn in await uow.turns.list_for(second.id)] == [1]
        assert await uow.questionnaires.get(version_id) is not None
        assert await uow.questionnaires.get(new_version_id) is not None


# --- Web sessions and API keys (phase 5 design §5, §7, §15.10) ---

SUB = "sub-1"
OTHER_SUB = "sub-2"


def _tokens(tag: str, expires_at: datetime = T0 + timedelta(minutes=5)) -> Tokens:
    return Tokens(
        access_token=f"access-{tag}",
        refresh_token=f"refresh-{tag}",
        id_token=f"id-{tag}",
        access_expires_at=expires_at,
    )


def _web_session(
    id_hash: str, created_at: datetime = T0, last_seen_at: datetime = T0
) -> StoredWebSession:
    return StoredWebSession(
        id_hash=id_hash,
        sub=SUB,
        tokens=_tokens(id_hash),
        csrf_token=f"csrf-{id_hash}",
        created_at=created_at,
        last_seen_at=last_seen_at,
    )


def _api_key(
    number: int,
    owner_sub: str = SUB,
    created_at: datetime | None = None,
    label: str = "label",
) -> StoredApiKey:
    # Distinct creation times by default: the port orders by them, so list tests need no ties.
    if created_at is None:
        created_at = T0 + timedelta(seconds=number)
    return StoredApiKey(
        client_id=f"key-{number}",
        client_uuid=f"uuid-{number}",
        owner_sub=owner_sub,
        label=label,
        created_at=created_at,
    )


async def _get_web_session(uow_factory: UnitOfWorkFactory, id_hash: str) -> StoredWebSession | None:
    async with uow_factory() as uow:
        return await uow.web_sessions.get(id_hash)


@pytest.mark.asyncio
async def test_contract_web_session_roundtrip_touch_update_delete(
    uow_factory: UnitOfWorkFactory,
) -> None:
    stored = _web_session("a" * 64)
    async with uow_factory() as uow:
        await uow.web_sessions.add(stored)
        await uow.commit()
    assert await _get_web_session(uow_factory, stored.id_hash) == stored
    assert await _get_web_session(uow_factory, "b" * 64) is None

    touched_at = T0 + timedelta(minutes=1)
    async with uow_factory() as uow:
        await uow.web_sessions.touch(stored.id_hash, touched_at)
        await uow.commit()
    touched = await _get_web_session(uow_factory, stored.id_hash)
    assert touched == stored.model_copy(update={"last_seen_at": touched_at})

    # A new token set comes with activity, so it moves `last_seen_at` too.
    refreshed_at = T0 + timedelta(minutes=6)
    new_tokens = Tokens(
        access_token="access-new",
        refresh_token="refresh-new",
        id_token=None,
        access_expires_at=T0 + timedelta(minutes=11),
    )
    async with uow_factory() as uow:
        await uow.web_sessions.update_tokens(stored.id_hash, new_tokens, refreshed_at)
        await uow.commit()
    updated = await _get_web_session(uow_factory, stored.id_hash)
    assert updated == stored.model_copy(update={"tokens": new_tokens, "last_seen_at": refreshed_at})

    # Writes to an unknown session do nothing; uncommitted writes roll back.
    async with uow_factory() as uow:
        await uow.web_sessions.touch("b" * 64, refreshed_at)
        await uow.web_sessions.update_tokens("b" * 64, new_tokens, refreshed_at)
        await uow.commit()
    assert await _get_web_session(uow_factory, "b" * 64) is None
    async with uow_factory() as uow:
        await uow.web_sessions.touch(stored.id_hash, T0 + timedelta(hours=1))
        assert await uow.web_sessions.delete(stored.id_hash)
    assert await _get_web_session(uow_factory, stored.id_hash) == updated

    async with uow_factory() as uow:
        assert await uow.web_sessions.delete(stored.id_hash)
        assert not await uow.web_sessions.delete(stored.id_hash)
        await uow.commit()
    assert await _get_web_session(uow_factory, stored.id_hash) is None


@pytest.mark.asyncio
async def test_contract_web_session_purge_by_idle_and_age(
    uow_factory: UnitOfWorkFactory,
) -> None:
    idle_before = T0 + timedelta(hours=2)
    created_before = T0 + timedelta(hours=1)
    fresh = _web_session(
        "fresh",
        created_at=T0 + timedelta(hours=1, minutes=30),
        last_seen_at=T0 + timedelta(hours=3),
    )
    # Both limits are strict: a row exactly at them stays.
    at_limits = _web_session("at-limits", created_at=created_before, last_seen_at=idle_before)
    idle = _web_session(
        "idle",
        created_at=T0 + timedelta(hours=1, minutes=30),
        last_seen_at=idle_before - timedelta(seconds=1),
    )
    old = _web_session(
        "old",
        created_at=created_before - timedelta(seconds=1),
        last_seen_at=T0 + timedelta(hours=3),
    )
    async with uow_factory() as uow:
        for stored in (fresh, at_limits, idle, old):
            await uow.web_sessions.add(stored)
        await uow.commit()

    async with uow_factory() as uow:
        assert await uow.web_sessions.purge(idle_before, created_before) == 2
        await uow.commit()

    for kept in (fresh, at_limits):
        assert await _get_web_session(uow_factory, kept.id_hash) == kept
    for gone in (idle, old):
        assert await _get_web_session(uow_factory, gone.id_hash) is None
    async with uow_factory() as uow:
        assert await uow.web_sessions.purge(idle_before, created_before) == 0


@pytest.mark.asyncio
async def test_contract_api_key_limit(uow_factory: UnitOfWorkFactory) -> None:
    async with uow_factory() as uow:
        assert await uow.api_keys.add_if_under_limit(_api_key(1), 2)
        await uow.commit()

    async with uow_factory() as uow:
        # This unit's own pending add counts toward the limit.
        assert await uow.api_keys.add_if_under_limit(_api_key(2), 2)
        assert not await uow.api_keys.add_if_under_limit(_api_key(3), 2)
        # Another owner is counted apart.
        assert await uow.api_keys.add_if_under_limit(_api_key(4, OTHER_SUB), 2)
        await uow.commit()

    async with uow_factory() as uow:
        assert not await uow.api_keys.add_if_under_limit(_api_key(5), 2)
        assert await uow.api_keys.get("key-3") is None
        assert await uow.api_keys.get("key-5") is None
        assert [key.client_id for key in await uow.api_keys.list_for(SUB)] == ["key-1", "key-2"]
        # A deleted key frees its place.
        assert await uow.api_keys.delete("key-1")
        assert await uow.api_keys.add_if_under_limit(_api_key(6), 2)
        await uow.commit()

    async with uow_factory() as uow:
        assert [key.client_id for key in await uow.api_keys.list_for(SUB)] == ["key-2", "key-6"]


@pytest.mark.asyncio
async def test_contract_api_key_get_list_delete_all(uow_factory: UnitOfWorkFactory) -> None:
    later = _api_key(1, created_at=T0 + timedelta(minutes=2), label="later")
    earlier = _api_key(2, created_at=T0 + timedelta(minutes=1), label="earlier")
    other = _api_key(3, OTHER_SUB, created_at=T0)
    async with uow_factory() as uow:
        for key in (later, earlier, other):
            assert await uow.api_keys.add_if_under_limit(key, 5)
        await uow.commit()

    async with uow_factory() as uow:
        assert await uow.api_keys.get(later.client_id) == later
        assert await uow.api_keys.get("key-unknown") is None
        assert await uow.api_keys.list_for(SUB) == [earlier, later]
        assert await uow.api_keys.list_for(OTHER_SUB) == [other]
        assert await uow.api_keys.list_for("sub-unknown") == []
        everything = await uow.api_keys.all()
        assert sorted(everything, key=lambda key: key.client_id) == [later, earlier, other]

    async with uow_factory() as uow:
        assert await uow.api_keys.delete(earlier.client_id)
        assert not await uow.api_keys.delete(earlier.client_id)
        assert not await uow.api_keys.delete("key-unknown")
        # Not committed yet: other units still see the key.
        async with uow_factory() as reader:
            assert await reader.api_keys.get(earlier.client_id) == earlier
        await uow.commit()

    async with uow_factory() as uow:
        assert await uow.api_keys.get(earlier.client_id) is None
        assert await uow.api_keys.list_for(SUB) == [later]
        assert sorted(await uow.api_keys.all(), key=lambda key: key.client_id) == [later, other]
