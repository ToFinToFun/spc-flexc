"""The lock around FlexC commands, with a lane for alarm and door commands.

FlexC answers one command at a time, so every exchange with the panel holds
this lock. A long configuration change (several commands) lets a waiting
alarm or door command go first between its steps (``yield_to_priority``),
so arming or opening a door waits for at most one reply of it.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any


class ClientLock:
    """An asyncio lock where ``priority()`` holders go before others."""

    def __init__(self) -> None:
        self._owner: asyncio.Task[Any] | None = None
        self._priority_waiting = 0
        self._resuming = 0
        self._condition = asyncio.Condition()

    def locked(self) -> bool:
        return self._owner is not None

    async def acquire(self, *, priority: bool = False) -> None:
        async with self._condition:
            if priority:
                self._priority_waiting += 1
            try:
                await self._condition.wait_for(
                    lambda: (
                        self._owner is None
                        and (
                            priority
                            or (self._priority_waiting == 0 and self._resuming == 0)
                        )
                    )
                )
            finally:
                if priority:
                    self._priority_waiting -= 1
                    # A cancelled priority waiter must not hold others back.
                    self._condition.notify_all()
            self._owner = asyncio.current_task()

    async def release(self) -> None:
        # Only by its holder. Cleared before any wait, so a cancelled
        # release never leaves the lock held; the waiters are woken in a
        # shielded task.
        if self._owner is not asyncio.current_task():
            return
        self._owner = None
        await asyncio.shield(self._notify())

    async def _notify(self) -> None:
        async with self._condition:
            self._condition.notify_all()

    async def __aenter__(self) -> None:
        await self.acquire()

    async def __aexit__(self, *_exc: object) -> None:
        await self.release()

    @asynccontextmanager
    async def priority(self) -> AsyncIterator[None]:
        """Hold the lock, before any holder that is not a priority one."""
        await self.acquire(priority=True)
        try:
            yield
        finally:
            await self.release()

    async def yield_to_priority(self) -> None:
        """Called while holding the lock: let the waiting priority holders
        run, then take it back before any other holder."""
        if not self._priority_waiting:
            return
        async with self._condition:
            if self._owner is not asyncio.current_task():
                return
            self._owner = None
            self._resuming += 1
            self._condition.notify_all()
            cancelled = False
            try:
                while not (self._owner is None and self._priority_waiting == 0):
                    try:
                        await self._condition.wait()
                    except asyncio.CancelledError:
                        # Take the lock back first: the caller still runs
                        # its commands and releases it as the holder.
                        cancelled = True
            finally:
                self._resuming -= 1
                self._condition.notify_all()
            self._owner = asyncio.current_task()
        if cancelled:
            raise asyncio.CancelledError


def priority_lock(lock: Any) -> Any:
    """``lock.priority()`` for a ClientLock, the lock itself otherwise."""
    return lock.priority() if isinstance(lock, ClientLock) else lock


async def yield_to_priority(lock: Any) -> None:
    """``lock.yield_to_priority()`` for a ClientLock; nothing otherwise."""
    if isinstance(lock, ClientLock):
        await lock.yield_to_priority()
