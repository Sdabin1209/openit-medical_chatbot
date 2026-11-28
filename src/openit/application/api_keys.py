"""Patient API keys (phase 5 design §3.3, §7, §15.10).

A key is a client at the identity provider plus a row in our table that names its
owner. The two can disagree after a crash or a failed call, so each step undoes the
provider side when the table side fails, and `cleanup` removes what is left on either
side. The secret is returned once by `issue`; it is never stored or logged. No sub,
client id or secret goes into an exception message or a log line.
"""

import builtins
import logging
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

    async def issue(self, patient: PatientId, label: str) -> IssuedKey:
        label = label.strip()
        if not 1 <= len(label) <= LABEL_MAX_LENGTH:
            raise ValueError(f"the label must be 1 to {LABEL_MAX_LENGTH} characters")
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
        except Exception:
            await self._delete_client_best_effort(created.client_uuid)
            raise
        if not stored:
            try:
                await self._idp.delete_client(created.client_uuid)
            except IdentityProviderError:
                # The stray client is left for `cleanup`.
                _log.warning("api key limit: the stray client was not deleted")
            raise ApiKeyLimitReached()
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

    async def cleanup(self) -> int:
        """Remove rows whose owner is gone and key clients that have no row. Returns how
        many items were removed; an item the provider fails on is skipped."""
        removed = 0
        async with self._uow_factory() as uow:
            rows = await uow.api_keys.all()
        for row in rows:
            try:
                if await self._idp.user_status(row.owner_sub) is not None:
                    continue
                await self._idp.delete_client(row.client_uuid)
                async with self._uow_factory() as uow:
                    await uow.api_keys.delete(row.client_id)
                    await uow.commit()
                removed += 1
            except IdentityProviderError as error:
                _log.warning("api key cleanup skipped a row: %s", type(error).__name__)
        try:
            clients = await self._idp.list_key_clients()
        except IdentityProviderError as error:
            _log.warning("api key cleanup could not list clients: %s", type(error).__name__)
            return removed
        async with self._uow_factory() as uow:
            known = {key.client_id for key in await uow.api_keys.all()}
        for client_id, client_uuid in clients:
            if client_id in known:
                continue
            try:
                await self._idp.delete_client(client_uuid)
                removed += 1
            except IdentityProviderError as error:
                _log.warning("api key cleanup skipped a client: %s", type(error).__name__)
        return removed

    async def _delete_client_best_effort(self, client_uuid: str) -> None:
        try:
            await self._idp.delete_client(client_uuid)
        except IdentityProviderError as error:
            _log.warning(
                "api key issue: the stray client was not deleted: %s", type(error).__name__
            )
