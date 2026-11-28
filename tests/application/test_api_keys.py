"""ApiKeyService issues, lists and revokes patient API keys, and compensates when the
identity provider and our table disagree (phase 5 design §3.3, §7, §15.10)."""

from datetime import UTC, datetime

import pytest

from openit.application.api_keys import ApiKeyService
from openit.application.errors import ApiKeyLimitReached, ApiKeyNotFound, IdentityUnavailable
from openit.domain.ports import UnitOfWorkFactory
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


async def test_insert_failure_deletes_client() -> None:
    setup = Setup()

    class Boom(Exception):
        pass

    class FailingUow:
        def __init__(self, inner: object) -> None:
            self._inner = inner

        def __getattr__(self, name: str) -> object:
            return getattr(self._inner, name)

        @property
        def api_keys(self) -> object:
            class Repo:
                async def add_if_under_limit(self, key: StoredApiKey, limit: int) -> bool:
                    raise Boom()

            return Repo()

        async def __aenter__(self) -> "FailingUow":
            await self._inner.__aenter__()  # type: ignore[attr-defined]
            return self

        async def __aexit__(self, *exc: object) -> None:
            await self._inner.__aexit__(*exc)  # type: ignore[attr-defined]

    real = setup.factory
    service = ApiKeyService(
        lambda: FailingUow(real()),  # type: ignore[arg-type,return-value]
        setup.idp,
        FixedClock(),
    )
    with pytest.raises(Boom):
        await service.issue(ALICE, "laptop")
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
