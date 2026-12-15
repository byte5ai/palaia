"""One lock per state object (SPEC-707).

A change reads the current state, decides, and publishes the new one. Two
changes of the same object at once would both decide from the same old
state, and the later publish would silently drop the earlier change (issue
#991: two profile creations answering 200 and 507). So every change holds
the object's lock from the read that decides until the publish or the
rollback is done.

A lock is named by a key (``"gateway-profiles"``, ``"market-installed"``, a
file path). :func:`lock_for` returns the same :class:`StateLock` for the
same key in a process. It works from threads (``with lock:``) and from the
event loop (``async with lock:``) alike: the loop never blocks on it, and a
cancelled waiter never ends up holding it.

The lock is process-wide. palaia's state has one writer process, the hub;
the command line tools that change state either talk to the hub or run
while it is stopped.
"""

from __future__ import annotations

import asyncio
import threading
from types import TracebackType

from .errors import StateBusy

#: How long an async waiter sleeps between tries, at most.
_MAX_POLL = 0.05


class StateLock:
    """A non-reentrant lock usable from threads and from coroutines."""

    def __init__(self, key: str) -> None:
        self.key = key
        self._lock = threading.Lock()

    def locked(self) -> bool:
        """Whether a change holds the lock now."""
        return self._lock.locked()

    def acquire(self, *, wait: bool = True, timeout: float = -1) -> None:
        """Take the lock; :class:`StateBusy` if ``wait`` is off and it is held."""
        if not self._lock.acquire(blocking=wait, timeout=timeout if wait else -1):
            raise StateBusy(self.key)

    def release(self) -> None:
        """Give the lock back."""
        self._lock.release()

    async def acquire_async(self) -> None:
        """Take the lock without blocking the event loop."""
        delay = 0.001
        while not self._lock.acquire(blocking=False):
            await asyncio.sleep(delay)
            delay = min(delay * 2, _MAX_POLL)

    def __enter__(self) -> StateLock:
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()

    async def __aenter__(self) -> StateLock:
        await self.acquire_async()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()


_registry: dict[str, StateLock] = {}
_registry_lock = threading.Lock()


def lock_for(key: str) -> StateLock:
    """The process-wide lock of the state object ``key``."""
    with _registry_lock:
        lock = _registry.get(key)
        if lock is None:
            lock = _registry[key] = StateLock(key)
        return lock


__all__ = ["StateLock", "lock_for"]
