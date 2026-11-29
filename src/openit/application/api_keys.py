"""Patient API keys (phase 5 design §3.3, §7, §15.10).

A key is a client at the identity provider plus a row in our table that names its
owner. The two can disagree after a crash or a failed call, so each step undoes the
provider side when the table side fails. `cleanup` removes rows whose owner is gone; a
client left without a row stays until the operator runs `keys sweep` (Q93). The secret
is returned once by `issue`; it is never stored or logged. No sub, client id or secret
goes into an exception message or a log line.
"""

import asyncio
import builtins
import logging
from collections.abc import Callable
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from openit.application.errors import ApiKeyLimitReached, ApiKeyNotFound, IdentityUnavailable
from openit.domain.ports import Clock, IdentityProvider, IdentityProviderError, UnitOfWorkFactory
from openit.domain.types import PatientId, StoredApiKey

_log = logging.getLogger(__name__)

LABEL_MAX_LENGTH = 64


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class IssuedKey(_Frozen):
    client_id: str
    secret: str
    label: str
    created_at: datetime


class ApiKeyView(_Frozen):
    client_id: str
    label: str
    created_at: datetime


class RevokedKeys(_Frozen):
    """What `revoke_all` removed, and how many keys are left because the provider failed."""

    client_ids: tuple[str, ...]
    remaining: int = 0

    @property
    def failed(self) -> bool:
        return self.remaining > 0


class SweepResult(_Frozen):
    """What `sweep` found: the provider's key clients, how many of them a row names, the
    ones none does, and what was deleted. `refused`: deletion was asked for but the
    database knows none of the clients. `failed`: the provider failed part-way."""

    listed: int
    known: int
    rowless: tuple[str, ...]
    deleted: tuple[str, ...] = ()
    refused: bool = False
    failed: bool = False


class ApiKeyService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        idp: IdentityProvider,
        clock: Clock,
        *,
        limit: int = 5,
    ) -> None:
        self._uow_factory = uow_factory
        self._idp = idp
        self._clock = clock
        self._limit = limit
        # `issue` and `cleanup` never overlap, so cleanup never judges a key that is half
        # issued. `revoke_all` takes it; `revoke` does not.
        self._lock = asyncio.Lock()
        self._compensations: set[asyncio.Task[None]] = set()

    async def issue(self, patient: PatientId, label: str) -> IssuedKey:
        label = label.strip()
        if not 1 <= len(label) <= LABEL_MAX_LENGTH:
            raise ValueError(f"the label must be 1 to {LABEL_MAX_LENGTH} characters")
        async with self._lock:
            try:
                created = await self._idp.create_key_client(patient, label)
            except IdentityProviderError as error:
                raise IdentityUnavailable() from error
            key = StoredApiKey(
                client_id=created.client_id,
                client_uuid=created.client_uuid,
                owner_sub=patient,
                label=label,
                created_at=self._clock.now(),
            )
            try:
                async with self._uow_factory() as uow:
                    stored = await uow.api_keys.add_if_under_limit(key, self._limit)
                    if stored:
                        await uow.commit()
                if not stored:
                    raise ApiKeyLimitReached()
            except BaseException:
                # Anything after the client exists, a cancellation included, undoes it.
                await self._compensate(created.client_uuid)
                raise
        return IssuedKey(
            client_id=key.client_id,
            secret=created.secret,
            label=label,
            created_at=key.created_at,
        )

    async def list(self, patient: PatientId) -> builtins.list[ApiKeyView]:
        async with self._uow_factory() as uow:
            keys = await uow.api_keys.list_for(patient)
        return [
            ApiKeyView(client_id=key.client_id, label=key.label, created_at=key.created_at)
            for key in keys
        ]

    async def revoke(self, patient: PatientId, client_id: str) -> None:
        async with self._uow_factory() as uow:
            key = await uow.api_keys.get(client_id)
        if key is None or key.owner_sub != patient:
            raise ApiKeyNotFound()
        try:
            await self._idp.delete_client(key.client_uuid)
        except IdentityProviderError as error:
            raise IdentityUnavailable() from error
        async with self._uow_factory() as uow:
            await uow.api_keys.delete(client_id)
            await uow.commit()

    async def revoke_all(self, owner: PatientId) -> RevokedKeys:
        """Remove every key of one owner: the client first, then the row, each in its own
        unit of work. A provider error stops the run and keeps the remaining rows; a row
        whose client deletion failed is never deleted."""
        async with self._lock:
            async with self._uow_factory() as uow:
                keys = await uow.api_keys.list_for(owner)
            done: builtins.list[str] = []
            for key in keys:
                try:
                    await self._idp.delete_client(key.client_uuid)
                except IdentityProviderError as error:
                    _log.warning("api key revoke_all stopped: %s", type(error).__name__)
                    return RevokedKeys(client_ids=tuple(done), remaining=len(keys) - len(done))
                async with self._uow_factory() as uow:
                    await uow.api_keys.delete(key.client_id)
                    await uow.commit()
                done.append(key.client_id)
        return RevokedKeys(client_ids=tuple(done))

    async def cleanup(self) -> int:
        """Remove rows whose owner is gone, and their clients. Returns how many were
        removed. A failed owner check keeps every row; a failed delete skips that row.

        A deleted key cannot be brought back, so nothing happens unless the provider
        first gives its client list: an admin API that answers 404 to everything would
        make every owner look gone. And when the owners cannot be trusted, the run ends
        there (ruling R28).

        Key clients that have no row are never deleted here: a database that is empty,
        new, foreign or restored from an older backup cannot be told from a provider
        with strays, and a deleted key cannot return. The run only warns
        (`cleanup:rowless_clients`); the operator decides with `sweep` (user decision Q93)."""
        async with self._lock:
            listed = await self._key_clients()
            if listed is None:
                return 0
            removed = await self._remove_ownerless_rows({client_id for client_id, _ in listed})
            if removed is None:
                return 0
            rowless = await self._rowless_clients(listed_now=await self._key_clients())
            if rowless:
                _log.warning(
                    "api key cleanup found key clients without a row and kept them",
                    extra={"error_kind": "cleanup:rowless_clients"},
                )
            return removed

    async def sweep(
        self,
        *,
        delete: bool,
        settle_seconds: float = 0,
        on_deleted: Callable[[str], None] | None = None,
    ) -> SweepResult:
        """List the key clients that no row names, or with `delete` remove them.

        `IdentityProviderError` and database errors propagate: a failure is not "nothing
        to do". The provider's clients are listed before the rows are read, but a key being
        issued in the app creates its client first and commits its row after: a client
        created before the listing, whose row is not yet committed, is listed without a
        row. That is why deleting settles and re-checks. Deleting is refused when the database
        knows none of the provider's key clients. It then waits `settle_seconds`, and reads
        the rows again right before each delete, so a client whose row arrives meanwhile is
        kept. `on_deleted` is called with each client ID as soon as it is deleted. The
        command is a separate process, so it does not hold the app's lock."""
        listed = await self._idp.list_key_clients()
        async with self._uow_factory() as uow:
            rows = await uow.api_keys.all()
        known = {row.client_id for row in rows}
        rowless = [client for client in listed if client[0] not in known]
        result = SweepResult(
            listed=len(listed),
            known=len(listed) - len(rowless),
            rowless=tuple(client_id for client_id, _ in rowless),
        )
        if not delete or not rowless:
            return result
        if result.known == 0:
            return result.model_copy(update={"refused": True})
        await asyncio.sleep(settle_seconds)
        deleted: builtins.list[str] = []
        for client_id, client_uuid in rowless:
            async with self._uow_factory() as uow:
                if await uow.api_keys.get(client_id) is not None:
                    continue
            try:
                await self._idp.delete_client(client_uuid)
            except IdentityProviderError:
                return result.model_copy(update={"deleted": tuple(deleted), "failed": True})
            deleted.append(client_id)
            if on_deleted is not None:
                on_deleted(client_id)
        return result.model_copy(update={"deleted": tuple(deleted)})

    async def _rowless_clients(
        self, *, listed_now: builtins.list[tuple[str, str]] | None
    ) -> builtins.list[tuple[str, str]]:
        if not listed_now:
            return []
        async with self._uow_factory() as uow:
            known = {key.client_id for key in await uow.api_keys.all()}
        return [client for client in listed_now if client[0] not in known]

    async def _key_clients(self) -> builtins.list[tuple[str, str]] | None:
        """The provider's key clients, or None when it does not give them."""
        try:
            return await self._idp.list_key_clients()
        except IdentityProviderError as error:
            _log.warning("api key cleanup could not list clients: %s", type(error).__name__)
            return None

    async def _remove_ownerless_rows(self, listed: set[str]) -> int | None:
        """Delete the rows, and their clients, whose owner the provider no longer has.
        Only a row whose client ID is in `listed`, the provider's own key clients, may
        go (ruling R28). Returns the number removed, or None when the owners cannot be
        trusted, so nothing is to be removed.

        That is so when any owner cannot be checked, since a provider that fails for
        one may answer wrongly for others, and when every one of several owners is
        missing: all patients being deleted at once is less likely than that
        (ruling R20)."""
        async with self._uow_factory() as uow:
            rows = await uow.api_keys.all()
        owners = dict.fromkeys(row.owner_sub for row in rows)
        missing: set[str] = set()
        try:
            for owner in owners:
                if await self._idp.user_status(owner) is None:
                    missing.add(owner)
        except IdentityProviderError:
            _log.warning(
                "api key cleanup removed nothing", extra={"error_kind": "cleanup:idp_unavailable"}
            )
            return None
        if len(owners) > 1 and len(missing) == len(owners):
            _log.warning(
                "api key cleanup removed nothing",
                extra={"error_kind": "cleanup:all_owners_missing"},
            )
            return None
        ownerless = [row for row in rows if row.owner_sub in missing and row.client_id in listed]
        removed = 0
        for row in ownerless:
            try:
                await self._idp.delete_client(row.client_uuid)
                async with self._uow_factory() as uow:
                    await uow.api_keys.delete(row.client_id)
                    await uow.commit()
                removed += 1
            except IdentityProviderError as error:
                _log.warning("api key cleanup skipped a row: %s", type(error).__name__)
        return removed

    async def _compensate(self, client_uuid: str) -> None:
        """Delete the client, shielded so a repeated cancel does not stop it. A failure
        is logged by class name and swallowed; the caller re-raises the original error,
        and a stray client is left for `keys sweep`."""
        task = asyncio.ensure_future(self._idp.delete_client(client_uuid))
        self._compensations.add(task)
        task.add_done_callback(self._compensations.discard)
        try:
            await asyncio.shield(task)
        except (IdentityProviderError, asyncio.CancelledError) as error:
            _log.warning(
                "api key issue: the stray client was not awaited: %s", type(error).__name__
            )
