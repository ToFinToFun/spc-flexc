"""Alarm and door commands go before the rest of a long configuration change."""

import asyncio

import pytest

from custom_components.spc_flexc.client_lock import ClientLock


@pytest.mark.asyncio
async def test_priority_holder_goes_between_the_steps_of_a_long_change() -> None:
    lock = ClientLock()
    order: list[str] = []
    step_done = asyncio.Event()

    async def long_change() -> None:
        async with lock:
            order.append("step 1")
            step_done.set()
            # The alarm command arrives while the step waits for its reply.
            while not lock._priority_waiting:
                await asyncio.sleep(0)
            await lock.yield_to_priority()
            order.append("step 2")

    async def poll() -> None:
        await step_done.wait()
        async with lock:
            order.append("poll")

    async def arm() -> None:
        await step_done.wait()
        async with lock.priority():
            order.append("arm")

    await asyncio.gather(long_change(), poll(), arm())
    # The alarm command between the steps; the poll waits for the change.
    assert order == ["step 1", "arm", "step 2", "poll"]


@pytest.mark.asyncio
async def test_yield_without_priority_waiters_keeps_the_lock() -> None:
    lock = ClientLock()
    async with lock:
        await lock.yield_to_priority()
        assert lock.locked()
    assert not lock.locked()


@pytest.mark.asyncio
async def test_cancelled_waiter_does_not_block_others() -> None:
    lock = ClientLock()
    await lock.acquire()
    waiter = asyncio.create_task(lock.acquire(priority=True))
    await asyncio.sleep(0)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    await lock.release()
    # A cancelled priority waiter no longer holds back normal holders.
    await asyncio.wait_for(lock.acquire(), 1)
    assert lock.locked()


@pytest.mark.asyncio
async def test_cancelled_yield_takes_the_lock_back_before_raising() -> None:
    lock = ClientLock()
    held_after_cancel: list[bool] = []
    arm_holds = asyncio.Event()
    arm_release = asyncio.Event()

    async def change() -> None:
        async with lock:
            while not lock._priority_waiting:
                await asyncio.sleep(0)
            try:
                await lock.yield_to_priority()
            except asyncio.CancelledError:
                held_after_cancel.append(lock._owner is asyncio.current_task())
                raise

    async def arm() -> None:
        async with lock.priority():
            arm_holds.set()
            await arm_release.wait()

    task = asyncio.create_task(change())
    await asyncio.sleep(0)
    arm_task = asyncio.create_task(arm())
    await arm_holds.wait()
    task.cancel()
    await asyncio.sleep(0)
    arm_release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    await arm_task
    assert held_after_cancel == [True]
    assert not lock.locked()
