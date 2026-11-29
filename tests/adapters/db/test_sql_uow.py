"""The storage contract suite, and what only a real database shows, over PostgreSQL."""

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine

from openit.adapters.db.migrate import upgrade_to_head
from openit.adapters.db.unit_of_work import sql_uow_factory
from openit.domain.ports import UnitOfWork, UnitOfWorkFactory
from openit.domain.types import PendingReask, SessionState, SessionStatus
from tests.support.uow_contract import *  # noqa: F403
from tests.support.uow_contract import OWNER, STALE, SUB, T0, URL, _api_key, _get, _one_session

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def uow_factory(postgres_url: str) -> AsyncIterator[UnitOfWorkFactory]:
    await upgrade_to_head(postgres_url)
    engine = create_async_engine(postgres_url)
    try:
        yield sql_uow_factory(engine)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_state_round_trips_through_jsonb(uow_factory: UnitOfWorkFactory) -> None:
    session = await _one_session(uow_factory)
    token = uuid4()
    async with uow_factory() as uow:
        assert await uow.sessions.try_lock(session.id, OWNER, token, T0, T0 - STALE)
        await uow.commit()
    full = SessionState(
        questionnaire_url=URL,
        questionnaire_version="1.0.0",
        saved={"smoke_now": True, "height": 170, "weight": 62.5, "drink_kind": "beer"},
        blank_reasons={"exercise_days": "REASK_LIMIT"},
        closed=frozenset({"Q1", "Q2", "Q3"}),
        current_item="Q4",
        last_reply="reply text",
        reask_item="Q4",
        reask_count=2,
        pending=PendingReask(
            item_id="Q4",
            fields={"drink_amount": "unclear", "drink_days": "missing"},
            ask="ask text",
            previous="previous text",
            current="current text",
        ),
        failure_streak=1,
        status=SessionStatus.ACTIVE,
    )

    async with uow_factory() as uow:
        assert await uow.sessions.save_state(session.id, token, full, 3, T0)
        await uow.commit()

    stored = await _get(uow_factory, session.id)
    assert stored is not None
    assert stored.state == full
    # A bool must not come back as an int, nor an int as a float. JSONB keeps no key order.
    assert {key: type(value) for key, value in stored.state.saved.items()} == {
        "smoke_now": bool,
        "height": int,
        "weight": float,
        "drink_kind": str,
    }


async def _lock_and_commit(uow: UnitOfWork, session_id: UUID, token: UUID) -> bool:
    locked = await uow.sessions.try_lock(session_id, OWNER, token, T0, T0 - STALE)
    await uow.commit()
    return locked


@pytest.mark.asyncio
async def test_concurrent_try_lock_has_one_winner(uow_factory: UnitOfWorkFactory) -> None:
    session = await _one_session(uow_factory)
    tokens = (uuid4(), uuid4())

    async with uow_factory() as one, uow_factory() as two:
        # Both transactions are open and have read the unlocked session before either locks.
        for uow in (one, two):
            seen = await uow.sessions.get(session.id)
            assert seen is not None
            assert seen.processing_token is None
        results = await asyncio.gather(
            _lock_and_commit(one, session.id, tokens[0]),
            _lock_and_commit(two, session.id, tokens[1]),
        )

    assert sorted(results) == [False, True]
    stored = await _get(uow_factory, session.id)
    assert stored is not None
    assert stored.processing_token == tokens[results.index(True)]


async def _issue_key(uow_factory: UnitOfWorkFactory, number: int, limit: int) -> bool:
    async with uow_factory() as uow:
        added = await uow.api_keys.add_if_under_limit(_api_key(number), limit)
        await uow.commit()
        return added


@pytest.mark.asyncio
async def test_concurrent_api_key_issue_respects_limit(uow_factory: UnitOfWorkFactory) -> None:
    limit = 5
    results = await asyncio.gather(*(_issue_key(uow_factory, n, limit) for n in range(limit + 1)))

    assert sorted(results) == [False] + [True] * limit
    async with uow_factory() as uow:
        assert len(await uow.api_keys.list_for(SUB)) == limit
