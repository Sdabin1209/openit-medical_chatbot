"""Turn slots inside one process, over asyncio.Semaphore (design §15.12)."""

import asyncio


class LocalTurnSlots:
    def __init__(self, limit: int) -> None:
        self._semaphore = asyncio.Semaphore(limit)

    def try_acquire(self) -> bool:
        if self._semaphore.locked():
            return False
        # Not locked, so acquire() takes the slot on its first step without suspending;
        # it runs to completion here, with no await point after the check.
        acquiring = self._semaphore.acquire()
        try:
            acquiring.send(None)
        except StopIteration:
            return True
        acquiring.close()
        raise RuntimeError("the semaphore suspended although it was not locked")

    async def acquire(self) -> None:
        await self._semaphore.acquire()

    def release(self) -> None:
        self._semaphore.release()
