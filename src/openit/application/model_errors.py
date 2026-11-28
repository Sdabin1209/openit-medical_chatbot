"""Model-error record use cases for operators: list, show, delete, purge.

Records are kept for 180 days by default (requirements §5, Q22, Q60). Each
method opens one unit of work; reads never commit and writes commit once.
"""

import builtins
from datetime import datetime, timedelta
from uuid import UUID

from openit.domain.ports import Clock, UnitOfWorkFactory
from openit.domain.types import StoredModelError


class ModelErrorService:
    def __init__(
        self, uow_factory: UnitOfWorkFactory, clock: Clock, retention_days: int = 180
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._retention = timedelta(days=retention_days)

    async def list(
        self, session_id: UUID | None = None, since: datetime | None = None
    ) -> builtins.list[StoredModelError]:
        async with self._uow_factory() as uow:
            return await uow.model_errors.list(session_id=session_id, since=since)

    async def get(self, record_id: int) -> StoredModelError | None:
        async with self._uow_factory() as uow:
            return await uow.model_errors.get(record_id)

    async def delete(self, record_id: int) -> bool:
        async with self._uow_factory() as uow:
            deleted = await uow.model_errors.delete(record_id)
            await uow.commit()
            return deleted

    async def delete_for_session(self, session_id: UUID) -> int:
        async with self._uow_factory() as uow:
            count = await uow.model_errors.delete_for_session(session_id)
            await uow.commit()
            return count

    async def purge(self) -> int:
        """Delete records created strictly before now minus the retention."""
        cutoff = self._clock.now() - self._retention
        async with self._uow_factory() as uow:
            count = await uow.model_errors.purge_before(cutoff)
            await uow.commit()
            return count
