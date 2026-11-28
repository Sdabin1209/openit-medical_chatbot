"""ApiKeyService issues, lists and revokes patient API keys, and compensates when the
identity provider and our table disagree (phase 5 design §3.3, §7, §15.10)."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import cast

import pytest

from openit.application.api_keys import ApiKeyService
from openit.application.errors import ApiKeyLimitReached, ApiKeyNotFound, IdentityUnavailable
from openit.domain.ports import ApiKeyRepository, UnitOfWork, UnitOfWorkFactory
from openit.domain.types import PatientId, StoredApiKey
from tests.support.fake_identity import FakeIdentityProvider
from tests.support.memory_uow import memory_uow_factory

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
ALICE = PatientId("alice-sub")
BOB = PatientId("bob-sub")


class FixedClock:
    def now(self) -> datetime:
        return NOW


class Setup:
    def __init__(self, *, limit: int = 5) -> None:
        self.factory: UnitOfWorkFactory = memory_uow_factory()
        self.idp = FakeIdentityProvider()
        self.service = ApiKeyService(self.factory, self.idp, FixedClock(), limit=limit)
        for sub in (ALICE, BOB):
            self.idp.add_user(sub, roles=("patient",))

    async def rows(self) -> list[StoredApiKey]:
        async with self.factory() as uow:
            return await uow.api_keys.all()

    async def clients(self) -> list[tuple[str, str]]:
        return await self.idp.list_key_clients()


async def test_issue_returns_secret_once_and_lists_without_it() -> None:
    setup = Setup()
    issued = await setup.service.issue(ALICE, "  laptop  ")
    assert issued.label == "laptop"
    assert issued.created_at == NOW
    assert issued.secret
    views = await setup.service.list(ALICE)
    assert [(view.client_id, view.label, view.created_at) for view in views] == [
        (issued.client_id, "laptop", NOW)
    ]
    assert not hasattr(views[0], "secret")
    assert issued.secret not in repr(await setup.rows())
    assert await setup.service.list(BOB) == []


@pytest.mark.parametrize("label", ["", "   ", "x" * 65])
async def test_bad_label_is_rejected_before_the_provider_is_called(label: str) -> None:
    setup = Setup()
    with pytest.raises(ValueError):
        await setup.service.issue(ALICE, label)
    assert await setup.clients() == []


async def test_limit_five_and_compensates() -> None:
    setup = Setup()
    for number in range(5):
        await setup.service.issue(ALICE, f"key {number}")
    with pytest.raises(ApiKeyLimitReached):
        await setup.service.issue(ALICE, "one too many")
    assert len(await setup.rows()) == 5
    assert len(await setup.clients()) == 5
    await setup.service.issue(BOB, "bob's own")


class _GatedUow:
    """A unit of work whose insert first runs `before` and then the real insert."""

    def __init__(self, inner: UnitOfWork, before: Callable[[], Awaitable[None]]) -> None:
        self._inner = inner
        self._before = before

    @property
    def api_keys(self) -> ApiKeyRepository:
        real = self._inner.api_keys
        before = self._before

        class Repo:
            def __getattr__(self, name: str) -> object:
                return getattr(real, name)

            async def add_if_under_limit(self, key: StoredApiKey, limit: int) -> bool:
                await before()
                return await real.add_if_under_limit(key, limit)

        return cast(ApiKeyRepository, Repo())

    async def commit(self) -> None:
        await self._inner.commit()

    async def __aenter__(self) -> "_GatedUow":
        await self._inner.__aenter__()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._inner.__aexit__(*exc)


def _gated(setup: Setup, before: Callable[[], Awaitable[None]]) -> ApiKeyService:
    real = setup.factory
    factory = lambda: cast(UnitOfWork, _GatedUow(real(), before))  # noqa: E731
    return ApiKeyService(factory, setup.idp, FixedClock())


async def test_insert_failure_deletes_client() -> None:
    setup = Setup()

    class Boom(Exception):
        pass

    async def fail() -> None:
        raise Boom()

    with pytest.raises(Boom):
        await _gated(setup, fail).issue(ALICE, "laptop")
    assert await setup.clients() == []
    assert await setup.rows() == []


async def test_cleanup_waits_for_in_flight_issue() -> None:
    setup = Setup()
    entered, release = asyncio.Event(), asyncio.Event()

    async def hold() -> None:
        entered.set()
        await release.wait()

    service = _gated(setup, hold)
    issuing = asyncio.create_task(service.issue(ALICE, "laptop"))
    await entered.wait()
    cleaning = asyncio.create_task(service.cleanup())
    await asyncio.sleep(0.01)
    assert not cleaning.done()
    release.set()
    issued = await issuing
    assert await cleaning == 0
    assert [row.client_id for row in await setup.rows()] == [issued.client_id]
    assert [client_id for client_id, _ in await setup.clients()] == [issued.client_id]


async def test_cancel_during_issue_deletes_client() -> None:
    setup = Setup()
    entered = asyncio.Event()

    async def hang() -> None:
        entered.set()
        await asyncio.Event().wait()

    issuing = asyncio.create_task(_gated(setup, hang).issue(ALICE, "laptop"))
    await entered.wait()
    assert len(await setup.clients()) == 1
    issuing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await issuing
    assert await setup.clients() == []
    assert await setup.rows() == []


async def test_provider_failure_on_issue_is_identity_unavailable() -> None:
    setup = Setup()
    setup.idp.unreachable = True
    with pytest.raises(IdentityUnavailable):
        await setup.service.issue(ALICE, "laptop")
    assert await setup.rows() == []


async def test_revoke_foreign_is_not_found() -> None:
    setup = Setup()
    issued = await setup.service.issue(ALICE, "laptop")
    with pytest.raises(ApiKeyNotFound):
        await setup.service.revoke(BOB, issued.client_id)
    with pytest.raises(ApiKeyNotFound):
        await setup.service.revoke(ALICE, "key-missing")
    assert len(await setup.rows()) == 1
    assert len(await setup.clients()) == 1


async def test_revoke_deletes_client_then_row() -> None:
    setup = Setup()
    issued = await setup.service.issue(ALICE, "laptop")
    await setup.service.revoke(ALICE, issued.client_id)
    assert await setup.rows() == []
    assert await setup.clients() == []


async def test_revoke_keeps_the_row_when_the_provider_fails() -> None:
    setup = Setup()
    issued = await setup.service.issue(ALICE, "laptop")
    setup.idp.unreachable = True
    with pytest.raises(IdentityUnavailable):
        await setup.service.revoke(ALICE, issued.client_id)
    assert len(await setup.rows()) == 1


async def test_cleanup_removes_orphans_both_ways() -> None:
    setup = Setup()
    kept = await setup.service.issue(ALICE, "kept")
    ownerless = await setup.service.issue(BOB, "ownerless")
    setup.idp.delete_user(BOB)
    stray = await setup.idp.create_key_client(ALICE, "no row")
    assert await setup.service.cleanup() == 2
    assert [row.client_id for row in await setup.rows()] == [kept.client_id]
    assert [client_id for client_id, _ in await setup.clients()] == [kept.client_id]
    assert ownerless.client_id not in [row.client_id for row in await setup.rows()]
    assert stray.client_id not in [client_id for client_id, _ in await setup.clients()]
    assert await setup.service.cleanup() == 0


async def test_cleanup_skips_an_item_the_provider_fails_on() -> None:
    setup = Setup()
    await setup.service.issue(BOB, "ownerless")
    setup.idp.delete_user(BOB)
    setup.idp.unreachable = True
    assert await setup.service.cleanup() == 0
    assert len(await setup.rows()) == 1
