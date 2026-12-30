"""What a service answered while it was read, kept until all of it is (issue #1340).

A direct import reads for minutes, and an access key or a sign-in may run out
on the way. The answers palaia already has are kept in the job's folder: the
next reading asks the same questions in the same order, gets the kept answers
without asking the service, and goes on with it where the last one stopped.

A question may come again on purpose: a listing is read a second time to see
whether it moved meanwhile. So an answer is kept per question *and* per time it
was asked. A time that was not reached goes to the service, and what changed
there since is found the way it always is.

An answer that no longer fits (the place in a listing a service has forgotten)
ends the next reading before it gets any further. It leaves nothing behind
then, and the one after it reads from the start (:meth:`KeptAnswers.ended`).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from ..state import fs as state_fs
from .live import LiveInterruptedError, LiveServiceError

#: Answers older than this are not used: too much may have changed since.
MAX_AGE_SECONDS = 24 * 3600


class KeptAnswers:
    """The answers of one job's service, in ``folder``."""

    def __init__(self, folder: Path, check_disk: Callable[[int], None]) -> None:
        self._folder = folder
        #: Told the size of an answer before it is written; raises when the
        #: disk has no room for it.
        self._check_disk = check_disk
        self._asked: Counter[str] = Counter()
        #: How many answers this reading got from the service.
        self.added = 0

    async def open(self) -> None:
        await asyncio.to_thread(self._open)

    def _open(self) -> None:
        if self._folder.is_dir():
            oldest = min((p.stat().st_mtime for p in self._folder.iterdir()), default=time.time())
            if time.time() - oldest > MAX_AGE_SECONDS:
                state_fs.remove_tree(self._folder)
        state_fs.ensure_dir(self._folder)

    async def ask(self, question: Any, fetch: Callable[[], Awaitable[bytes]]) -> bytes:
        """The answer to ``question`` (plain data that says all of it): the
        kept one, or what ``fetch`` gets, which is kept then."""
        name = hashlib.sha256(
            json.dumps(question, sort_keys=True, default=str).encode()
        ).hexdigest()
        self._asked[name] += 1
        path = self._folder / f"{name}-{self._asked[name]}"
        kept = await asyncio.to_thread(_read, path)
        if kept is not None:
            return kept
        try:
            answer = await fetch()
        except BaseException:
            self._asked[name] -= 1  # not answered: asked again, it is the same time
            raise
        self._check_disk(len(answer))
        await asyncio.to_thread(_write, path, answer)
        self.added += 1
        return answer

    async def ended(self, error: Exception) -> None:
        """The reading ended with ``error``. What it got is of use to the
        next one after an interruption, and after an error of the service
        when it got further than the one before; else it is removed."""
        if isinstance(error, LiveInterruptedError):
            return
        if isinstance(error, LiveServiceError) and self.added:
            return
        await self.remove()

    async def remove(self) -> None:
        await asyncio.to_thread(state_fs.remove_tree, self._folder)


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _write(path: Path, data: bytes) -> None:
    # Whole or not there: a hub that stops while writing leaves no half one.
    staged = path.with_name(f"{path.name}.part")
    staged.write_bytes(data)
    staged.replace(path)


__all__ = ["KeptAnswers"]
