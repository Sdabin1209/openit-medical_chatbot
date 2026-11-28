"""The in-process turn slots."""

import asyncio

import pytest

from openit.adapters.queue.local import LocalTurnSlots


@pytest.mark.asyncio
async def test_local_slots_try_acquire_and_wait() -> None:
    slots = LocalTurnSlots(2)
    assert slots.try_acquire()
    assert slots.try_acquire()
    assert not slots.try_acquire()

    waiter = asyncio.create_task(slots.acquire())
    await asyncio.sleep(0)
    assert not waiter.done()

    slots.release()
    # The freed slot goes to the waiter, not to a caller that does not wait.
    assert not slots.try_acquire()
    await asyncio.wait_for(waiter, timeout=1)
    assert not slots.try_acquire()

    slots.release()
    assert slots.try_acquire()
