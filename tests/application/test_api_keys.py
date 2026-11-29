"""ApiKeyService issues, lists and revokes patient API keys, and compensates when the
identity provider and our table disagree (phase 5 design §3.3, §7, §15.10)."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import cast

import pytest

from openit.application.api_keys import ApiKeyService
from openit.application.errors import ApiKeyLimitReached, ApiKeyNotFound, IdentityUnavailable
from openit.domain.ports import (
    ApiKeyRepository,
    IdentityProviderError,
    UnitOfWork,
    UnitOfWorkFactory,
)
from openit.domain.types import PatientId, StoredApiKey, UserStatus
from tests.support.fake_identity import FakeIdentityProvider
from tests.support.memory_uow import memory_uow_factory

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
ALICE = PatientId("alice-sub")
BOB = PatientId("bob-sub")
CAROL = PatientId("carol-sub")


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


async def test_cleanup_removes_ownerless_rows_and_keeps_rowless_clients() -> None:
    setup = Setup()
    kept = await setup.service.issue(ALICE, "kept")
    ownerless = await setup.service.issue(BOB, "ownerless")
    setup.idp.delete_user(BOB)
    stray = await setup.idp.create_key_client(ALICE, "no row")
    assert await setup.service.cleanup() == 1
    assert [row.client_id for row in await setup.rows()] == [kept.client_id]
    assert ownerless.client_id not in [row.client_id for row in await setup.rows()]
    # A client without a row is kept: only `sweep` removes it (Q93).
    clients = [client_id for client_id, _ in await setup.clients()]
    assert sorted(clients) == sorted([kept.client_id, stray.client_id])
    assert await setup.service.cleanup() == 0


async def test_cleanup_does_nothing_when_the_provider_is_unreachable() -> None:
    setup = Setup()
    await setup.service.issue(BOB, "ownerless")
    setup.idp.delete_user(BOB)
    setup.idp.unreachable = True
    assert await setup.service.cleanup() == 0
    assert len(await setup.rows()) == 1


class _Scripted(FakeIdentityProvider):
    """Records the owner checks, and fails the checks and deletes it is told to."""

    def __init__(self) -> None:
        super().__init__()
        self.checked: list[str] = []
        self.failing_owners: set[str] = set()
        self.failing_clients: set[str] = set()

    async def user_status(self, sub: str) -> UserStatus | None:
        self.checked.append(sub)
        if sub in self.failing_owners:
            raise IdentityProviderError("the identity provider failed")
        return await super().user_status(sub)

    async def delete_client(self, client_uuid: str) -> None:
        if client_uuid in self.failing_clients:
            raise IdentityProviderError("the identity provider failed")
        await super().delete_client(client_uuid)


def _scripted() -> tuple[Setup, _Scripted]:
    setup, idp = Setup(), _Scripted()
    setup.idp = idp
    setup.service = ApiKeyService(setup.factory, idp, FixedClock())
    for sub in (ALICE, BOB, CAROL):
        idp.add_user(sub, roles=("patient",))
    return setup, idp


@pytest.mark.parametrize("failing", [ALICE, CAROL])
async def test_cleanup_ends_the_run_on_any_provider_error(
    failing: PatientId, caplog: pytest.LogCaptureFixture
) -> None:
    # Rulings R20 and R28: whichever owner is checked first, nothing goes, neither
    # anyone's rows nor the clients without one.
    setup, idp = _scripted()
    for owner in (ALICE, BOB, CAROL):
        await setup.service.issue(owner, "kept")
    idp.delete_user(BOB)
    idp.failing_owners = {failing}
    stray = await idp.create_key_client("someone", "no row")

    with caplog.at_level(logging.WARNING, logger="openit.application.api_keys"):
        removed = await setup.service.cleanup()

    assert removed == 0
    assert len(await setup.rows()) == 3
    clients = [client_id for client_id, _ in await setup.clients()]
    assert sorted(clients) == sorted(
        [stray.client_id, *(row.client_id for row in await setup.rows())]
    )
    [record] = caplog.records
    assert getattr(record, "error_kind", None) == "cleanup:idp_unavailable"
    for private in (ALICE, BOB, CAROL, *clients):
        assert private not in record.getMessage()


async def test_cleanup_removes_all_keys_of_one_deleted_patient() -> None:
    setup, idp = _scripted()
    await setup.service.issue(BOB, "first")
    await setup.service.issue(BOB, "second")
    idp.delete_user(BOB)

    assert await setup.service.cleanup() == 2

    assert await setup.rows() == []
    assert await setup.clients() == []
    assert idp.checked == [BOB]


async def test_cleanup_checks_each_owner_once() -> None:
    setup, idp = _scripted()
    for owner in (ALICE, ALICE, BOB, BOB, BOB):
        await setup.service.issue(owner, "kept")

    assert await setup.service.cleanup() == 0

    assert sorted(idp.checked) == [ALICE, BOB]


async def test_cleanup_skips_a_key_the_provider_cannot_delete() -> None:
    setup, idp = _scripted()
    await setup.service.issue(ALICE, "present")
    stuck = await setup.service.issue(BOB, "stuck")
    await setup.service.issue(BOB, "goes")
    idp.delete_user(BOB)
    idp.failing_clients = {row.client_uuid for row in await setup.rows() if row.label == "stuck"}

    assert await setup.service.cleanup() == 1

    left = [row.label for row in await setup.rows()]
    assert sorted(left) == ["present", "stuck"]
    assert stuck.client_id in [client_id for client_id, _ in await setup.clients()]


async def test_cleanup_looks_at_no_owner_unless_the_client_list_answers() -> None:
    # An admin API that answers 404 to everything shows every owner as gone, but cannot
    # give the client list.
    class NoClientList(FakeIdentityProvider):
        async def list_key_clients(self) -> list[tuple[str, str]]:
            raise IdentityProviderError("the identity provider gave an unusable answer")

    setup = Setup()
    setup.idp = NoClientList()
    setup.service = ApiKeyService(setup.factory, setup.idp, FixedClock())
    setup.idp.add_user(BOB)
    await setup.service.issue(BOB, "ownerless")
    setup.idp.delete_user(BOB)

    assert await setup.service.cleanup() == 0
    assert len(await setup.rows()) == 1


async def test_cleanup_keeps_everything_when_all_distinct_owners_missing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    setup = Setup()
    await setup.service.issue(ALICE, "first")
    await setup.service.issue(ALICE, "second")
    await setup.service.issue(BOB, "third")
    setup.idp.delete_user(ALICE)
    setup.idp.delete_user(BOB)
    # A client without a row stays as well: with an app on the wrong database, that is
    # every key there is (ruling R28).
    await setup.idp.create_key_client("someone", "no row")
    rows, clients = await setup.rows(), await setup.clients()

    with caplog.at_level(logging.WARNING, logger="openit.application.api_keys"):
        removed = await setup.service.cleanup()

    assert removed == 0
    assert await setup.rows() == rows
    assert await setup.clients() == clients
    [record] = caplog.records
    assert getattr(record, "error_kind", None) == "cleanup:all_owners_missing"
    for private in (ALICE, BOB, *(client_id for client_id, _ in clients)):
        assert private not in record.getMessage()


async def test_cleanup_removes_a_missing_owner_among_several() -> None:
    setup = Setup()
    setup.idp.add_user(CAROL, roles=("patient",))
    first = await setup.service.issue(ALICE, "first")
    await setup.service.issue(BOB, "ownerless")
    third = await setup.service.issue(CAROL, "third")
    setup.idp.delete_user(BOB)

    assert await setup.service.cleanup() == 1

    kept = sorted([first.client_id, third.client_id])
    assert sorted(row.client_id for row in await setup.rows()) == kept
    assert sorted(client_id for client_id, _ in await setup.clients()) == kept


async def test_cleanup_removes_a_lone_ownerless_row() -> None:
    setup = Setup()
    await setup.service.issue(BOB, "the only one")
    setup.idp.delete_user(BOB)

    assert await setup.service.cleanup() == 1
    assert await setup.rows() == []
    assert await setup.clients() == []


async def test_cleanup_keeps_an_ownerless_row_whose_client_is_not_listed() -> None:
    # Ruling R28: a provider that does not list the row's client, such as another realm
    # with the same credentials, says nothing about that row's owner either.
    class OtherRealm(_Scripted):
        def __init__(self) -> None:
            super().__init__()
            self.unlisted: set[str] = set()
            self.deleted: list[str] = []

        async def list_key_clients(self) -> list[tuple[str, str]]:
            listed = await super().list_key_clients()
            return [client for client in listed if client[0] not in self.unlisted]

        async def delete_client(self, client_uuid: str) -> None:
            self.deleted.append(client_uuid)
            await super().delete_client(client_uuid)

    setup, idp = Setup(), OtherRealm()
    setup.idp = idp
    setup.service = ApiKeyService(setup.factory, idp, FixedClock())
    idp.add_user(BOB, roles=("patient",))
    unlisted = await setup.service.issue(BOB, "unlisted")
    await setup.service.issue(BOB, "listed")
    idp.delete_user(BOB)
    idp.unlisted = {unlisted.client_id}
    rows = {row.label: row for row in await setup.rows()}

    assert await setup.service.cleanup() == 1

    assert [row.label for row in await setup.rows()] == ["unlisted"]
    assert idp.deleted == [rows["listed"].client_uuid]


async def _assert_sweep_deletes_nothing(setup: Setup, caplog: pytest.LogCaptureFixture) -> None:
    rows, clients = await setup.rows(), await setup.clients()
    with caplog.at_level(logging.WARNING, logger="openit.application.api_keys"):
        removed = await setup.service.cleanup()
    assert removed == 0
    assert await setup.rows() == rows
    assert await setup.clients() == clients
    [record] = caplog.records
    assert getattr(record, "error_kind", None) == "cleanup:rowless_clients"
    for private in (ALICE, BOB, *(client_id for client_id, _ in clients)):
        assert private not in record.getMessage()


async def test_cleanup_deletes_no_client_with_an_empty_key_table(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # An empty, new or half-restored database knows none of the clients (a key cannot
    # be brought back once deleted).
    setup = Setup()
    await setup.idp.create_key_client(ALICE, "one")
    await setup.idp.create_key_client(BOB, "two")
    await _assert_sweep_deletes_nothing(setup, caplog)


async def test_cleanup_deletes_no_client_when_no_row_is_listed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    setup = Setup()
    await setup.idp.create_key_client(ALICE, "one")
    async with setup.factory() as uow:
        added = await uow.api_keys.add_if_under_limit(
            StoredApiKey(
                client_id="key-foreign",
                client_uuid="foreign-uuid",
                owner_sub=BOB,
                label="foreign",
                created_at=NOW,
            ),
            5,
        )
        assert added
        await uow.commit()
    await _assert_sweep_deletes_nothing(setup, caplog)


async def test_cleanup_keeps_a_stray_beside_a_known_key_and_warns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    setup = Setup()
    await setup.service.issue(ALICE, "kept")
    await setup.idp.create_key_client(ALICE, "no row")
    await _assert_sweep_deletes_nothing(setup, caplog)


async def test_revoke_all_removes_only_that_owners_keys() -> None:
    setup = Setup()
    await setup.service.issue(ALICE, "one")
    await setup.service.issue(ALICE, "two")
    kept = await setup.service.issue(BOB, "bobs")
    result = await setup.service.revoke_all(ALICE)
    assert len(result.client_ids) == 2
    assert not result.failed
    assert [row.client_id for row in await setup.rows()] == [kept.client_id]
    assert [client_id for client_id, _ in await setup.clients()] == [kept.client_id]


async def test_revoke_all_stops_and_keeps_rows_on_a_provider_error() -> None:
    setup = Setup()
    for label in ("one", "two", "three"):
        await setup.service.issue(ALICE, label)
    before = {row.client_uuid: row.client_id for row in await setup.rows()}
    deleted: list[str] = []
    real_delete = setup.idp.delete_client

    async def flaky(client_uuid: str) -> None:
        if deleted:  # the second call fails
            raise IdentityProviderError("down")
        deleted.append(client_uuid)
        await real_delete(client_uuid)

    setup.idp.delete_client = flaky  # type: ignore[method-assign]
    result = await setup.service.revoke_all(ALICE)
    assert result.client_ids == (before[deleted[0]],)
    assert result.failed
    assert result.remaining == 2
    assert {row.client_id for row in await setup.rows()} == set(before.values()) - set(
        result.client_ids
    )


async def test_revoke_all_for_an_unknown_owner_returns_nothing() -> None:
    setup = Setup()
    await setup.service.issue(ALICE, "one")
    result = await setup.service.revoke_all(CAROL)
    assert result.client_ids == ()
    assert not result.failed
    assert len(await setup.rows()) == 1


async def test_cleanup_is_silent_when_the_provider_lists_no_key_clients(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # A fresh install has nothing to protect and would otherwise warn every day.
    setup = Setup()
    with caplog.at_level(logging.WARNING, logger="openit.application.api_keys"):
        assert await setup.service.cleanup() == 0
    assert caplog.records == []


async def test_cleanup_keeps_rows_the_provider_does_not_list_and_stays_silent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # A database with keys against a provider that has none: no client is without a row,
    # and no row's client is listed, so nothing is removed and there is nothing to warn of.
    setup = Setup()
    async with setup.factory() as uow:
        added = await uow.api_keys.add_if_under_limit(
            StoredApiKey(
                client_id="key-gone",
                client_uuid="gone-uuid",
                owner_sub=BOB,
                label="gone",
                created_at=NOW,
            ),
            5,
        )
        assert added
        await uow.commit()
    with caplog.at_level(logging.WARNING, logger="openit.application.api_keys"):
        assert await setup.service.cleanup() == 0
    assert len(await setup.rows()) == 1
    assert caplog.records == []


async def _rowless_setup() -> tuple[Setup, str, str]:
    setup = Setup()
    kept = await setup.service.issue(ALICE, "kept")
    stray = await setup.idp.create_key_client(ALICE, "no row")
    return setup, kept.client_id, stray.client_id


async def test_sweep_lists_without_deleting() -> None:
    setup, kept, stray = await _rowless_setup()
    result = await setup.service.sweep(delete=False)
    assert (result.listed, result.known) == (2, 1)
    assert result.rowless == (stray,)
    assert result.deleted == ()
    assert len(await setup.clients()) == 2
    assert kept not in result.rowless


async def test_sweep_delete_removes_only_clients_without_a_row() -> None:
    setup, kept, stray = await _rowless_setup()
    result = await setup.service.sweep(delete=True)
    assert result.deleted == (stray,)
    assert [client_id for client_id, _ in await setup.clients()] == [kept]


async def test_sweep_delete_refuses_when_the_database_knows_no_client() -> None:
    setup = Setup()
    await setup.idp.create_key_client(ALICE, "one")
    result = await setup.service.sweep(delete=True)
    assert result.refused
    assert result.deleted == ()
    assert len(await setup.clients()) == 1


async def test_sweep_delete_spares_a_client_whose_row_arrives_during_the_settle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup, _, stray = await _rowless_setup()
    uuid = next(u for c, u in await setup.clients() if c == stray)

    async def late_row() -> None:
        async with setup.factory() as uow:
            await uow.api_keys.add_if_under_limit(
                StoredApiKey(
                    client_id=stray,
                    client_uuid=uuid,
                    owner_sub=ALICE,
                    label="late",
                    created_at=NOW,
                ),
                5,
            )
            await uow.commit()

    async def settle(seconds: float) -> None:
        await late_row()

    monkeypatch.setattr(asyncio, "sleep", settle)
    result = await setup.service.sweep(delete=True, settle_seconds=10)
    assert result.deleted == ()
    assert len(await setup.clients()) == 2


async def test_sweep_does_not_hide_a_provider_failure() -> None:
    setup, _, _ = await _rowless_setup()
    setup.idp.unreachable = True
    with pytest.raises(IdentityProviderError):
        await setup.service.sweep(delete=False)


async def test_sweep_delete_reports_a_provider_failure_part_way() -> None:
    setup, _, stray = await _rowless_setup()

    async def down(client_uuid: str) -> None:
        raise IdentityProviderError("down")

    setup.idp.delete_client = down  # type: ignore[method-assign]
    result = await setup.service.sweep(delete=True)
    assert result.failed
    assert result.deleted == ()
    assert stray in result.rowless


async def test_sweep_lists_the_provider_before_it_reads_the_rows() -> None:
    # A key issued while the sweep runs (client first, row after) has a row by the time
    # the rows are read, if the list came first; the other order shows it as a stray.
    setup = Setup()
    await setup.service.issue(ALICE, "kept")
    real_list = setup.idp.list_key_clients

    async def list_then_issue() -> list[tuple[str, str]]:
        await setup.service.issue(ALICE, "new")
        return await real_list()

    setup.idp.list_key_clients = list_then_issue  # type: ignore[method-assign]
    result = await setup.service.sweep(delete=True)
    assert result.rowless == ()
    assert result.deleted == ()
    assert len(await real_list()) == 2


async def test_sweep_reads_the_rows_again_before_each_delete() -> None:
    setup, _, first = await _rowless_setup()
    second = (await setup.idp.create_key_client(ALICE, "also no row")).client_id
    uuids = dict(await setup.clients())
    real_delete = setup.idp.delete_client
    victim = second

    async def delete_and_add_row(client_uuid: str) -> None:
        await real_delete(client_uuid)
        async with setup.factory() as uow:
            await uow.api_keys.add_if_under_limit(
                StoredApiKey(
                    client_id=victim,
                    client_uuid=uuids[victim],
                    owner_sub=ALICE,
                    label="late",
                    created_at=NOW,
                ),
                5,
            )
            await uow.commit()

    setup.idp.delete_client = delete_and_add_row  # type: ignore[method-assign]
    result = await setup.service.sweep(delete=True)
    assert result.deleted == (first,)
    assert second in [client_id for client_id, _ in await setup.clients()]


async def test_sweep_reports_each_deletion_as_it_happens() -> None:
    setup, _, stray = await _rowless_setup()
    deleted_ids: list[str] = []

    def on_deleted(client_id: str) -> None:
        deleted_ids.append(client_id)

    result = await setup.service.sweep(delete=True, on_deleted=on_deleted)
    assert deleted_ids == [stray]
    assert result.deleted == (stray,)
