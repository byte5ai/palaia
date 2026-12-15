"""One state object: a file, its lock, and how it is read (SPEC-707).

A :class:`StateFile` ties together what every store needs:

* reading that tells *missing* (the default applies) from *unreadable*
  (:class:`~.errors.StateUnreadable`: try again, conclude nothing) from
  *damaged* (:class:`~.errors.StateDamaged`: the object is locked);
* a lock, held from the read that decides a change until its publish;
* writing, alone (:meth:`StateFile.save`) or as one part of a
  :class:`~.txn.Transaction` with other files (:meth:`StateFile.stage`).

``parse`` turns bytes into the value and raises :class:`ValueError` (or
:class:`UnicodeDecodeError`) for anything palaia did not write, including
fields that contradict each other; ``dump`` is its inverse. Every new
version is parsed back from disk before it is published.

Once damage was seen, the object stays locked in this process: every
:meth:`StateFile.load` and every write raises the same
:class:`~.errors.StateDamaged` until :meth:`StateFile.reset` (after a
person fixed the file) — so no later change can write over the damaged
file and lose what is left in it.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from . import fs
from .errors import StateDamaged
from .locks import StateLock, lock_for
from .txn import Transaction


class StateFile[T]:
    """A state object kept in one file."""

    def __init__(
        self,
        path: Path,
        *,
        what: str,
        parse: Callable[[bytes], T],
        dump: Callable[[T], bytes],
        default: Callable[[], T] | None = None,
        mode: int = 0o600,
        fix: str | None = None,
    ) -> None:
        """``default`` is the value of a missing file; ``None`` makes a
        missing file damage as well (for a file that must exist)."""
        self.path = path
        self.what = what
        self._parse = parse
        self._dump = dump
        self._default = default
        self._mode = mode
        self._fix = fix
        self.lock: StateLock = lock_for(f"file:{path}")
        #: The damage seen; set, the object is locked in this process.
        self.problem: StateDamaged | None = None

    def _damaged(self, reason: str) -> StateDamaged:
        self.problem = StateDamaged(self.path, self.what, reason, self._fix)
        return self.problem

    def load(self) -> T:
        """The value on disk, the default if the file is missing.

        Raises :class:`StateUnreadable` and :class:`StateDamaged`.
        """
        if self.problem is not None:
            raise self.problem
        try:
            data = fs.read_bytes(self.path, self.what)
        except StateDamaged as exc:
            raise self._damaged(exc.reason) from exc
        if data is None:
            if self._default is None:
                raise self._damaged("it is missing")
            return self._default()
        try:
            return self._parse(data)
        except UnicodeDecodeError as exc:
            raise self._damaged(f"it is not valid UTF-8 text ({exc.reason})") from exc
        except ValueError as exc:
            raise self._damaged(str(exc) or type(exc).__name__) from exc

    def exists(self) -> bool:
        """Whether the file is there (a link or special file is damage)."""
        try:
            return fs.require_file_or_missing(self.path, self.what)
        except StateDamaged as exc:
            raise self._damaged(exc.reason) from exc

    def encode(self, value: T) -> bytes:
        """The bytes ``value`` is stored as; checked to parse back."""
        data = self._dump(value)
        self._parse(data)
        return data

    def stage(self, tx: Transaction, value: T) -> None:
        """Make writing ``value`` one part of ``tx``."""
        if self.problem is not None:
            raise self.problem
        tx.write(self.path, self.encode(value), what=self.what, mode=self._mode, check=self._parse)

    def stage_delete(self, tx: Transaction) -> None:
        """Make removing the file one part of ``tx``."""
        if self.problem is not None:
            raise self.problem
        tx.delete(self.path, what=self.what)

    def save(self, value: T) -> None:
        """Publish ``value`` on its own, atomically and durably."""
        if self.problem is not None:
            raise self.problem
        fs.write_file(self.path, self.encode(value), mode=self._mode, what=self.what)

    def sweep(self) -> None:
        """Remove new versions an interrupted :meth:`save` left aside."""
        fs.sweep_staged(self.path)

    def reset(self) -> None:
        """Forget the damage seen (the file was fixed or removed)."""
        self.problem = None


__all__ = ["StateFile"]
