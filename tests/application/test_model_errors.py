"""ModelErrorService lists, shows, deletes and purges model-error records."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from openit.application.model_errors import ModelErrorService
from openit.domain.ports import UnitOfWorkFactory
from openit.domain.types import FailureKind, StoredModelError
from tests.support.memory_uow import memory_uow_factory

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
CUTOFF = NOW - timedelta(days=180)


class FixedClock:
    def now(self) -> datetime:
        return NOW


def record(session_id: UUID, created_at: datetime) -> StoredModelError:
    return StoredModelError(
        session_id=session_id,
        turn_seq=1,
        kind=FailureKind.FORMAT_VIOLATION,
        raw_output="x",
        model_input={},
        detail=None,
        session_state={},
        created_at=created_at,
    )


async def seed(factory: UnitOfWorkFactory, *records: StoredModelError) -> None:
    async with factory() as uow:
        for item in records:
            await uow.model_errors.add(item)
        await uow.commit()


async def remaining(factory: UnitOfWorkFactory) -> list[datetime]:
    async with factory() as uow:
        return [r.created_at for r in await uow.model_errors.list()]


async def test_purge_removes_only_older_than_retention() -> None:
    factory = memory_uow_factory()
    session = uuid4()
    before = CUTOFF - timedelta(microseconds=1)
    await seed(factory, record(session, before), record(session, CUTOFF), record(session, NOW))
    service = ModelErrorService(factory, FixedClock())

    assert await service.purge() == 1
    assert await remaining(factory) == [CUTOFF, NOW]


async def test_purge_uses_the_configured_retention() -> None:
    factory = memory_uow_factory()
    session = uuid4()
    await seed(factory, record(session, NOW - timedelta(days=11)), record(session, NOW))
    service = ModelErrorService(factory, FixedClock(), retention_days=10)

    assert await service.purge() == 1
    assert await remaining(factory) == [NOW]


async def test_list_filters() -> None:
    factory = memory_uow_factory()
    first, second = uuid4(), uuid4()
    early, late = NOW - timedelta(days=2), NOW - timedelta(days=1)
    await seed(factory, record(first, early), record(second, late), record(first, late))
    service = ModelErrorService(factory, FixedClock())

    assert len(await service.list()) == 3
    assert [r.session_id for r in await service.list(session_id=second)] == [second]
    assert [r.created_at for r in await service.list(since=late)] == [late, late]
    assert [r.created_at for r in await service.list(session_id=first, since=late)] == [late]


async def test_get_returns_the_record_or_none() -> None:
    factory = memory_uow_factory()
    await seed(factory, record(uuid4(), NOW))
    service = ModelErrorService(factory, FixedClock())
    [stored] = await service.list()

    assert stored.id is not None
    assert await service.get(stored.id) == stored
    assert await service.get(999) is None


async def test_delete_and_delete_for_session() -> None:
    factory = memory_uow_factory()
    first, second = uuid4(), uuid4()
    await seed(factory, record(first, NOW), record(first, NOW), record(second, NOW))
    service = ModelErrorService(factory, FixedClock())
    ids = [r.id for r in await service.list(session_id=second)]
    assert ids[0] is not None

    assert await service.delete(ids[0]) is True
    assert await service.delete(ids[0]) is False
    assert await service.delete_for_session(first) == 2
    assert await service.delete_for_session(first) == 0
    assert await service.list() == []
