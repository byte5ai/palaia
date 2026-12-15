"""Crash-safe state changes (SPEC-707).

Every change of hub state goes through this package: the new state is
written aside, verified, and published atomically (file and folder synced);
the last published state is kept until the commit; any failure or
cancellation rolls back every part together; a process end is rolled back
at the next start by :func:`recover`. One lock per state object keeps
parallel changes apart, and damaged state is detected on read and locks the
object with a plain message.

* :class:`StateFile` — one state object in one file.
* :class:`Transaction` — several parts changed together.
* :func:`lock_for` — the lock of a state object.
* :func:`recover` — finish or undo interrupted changes at the start.
* :mod:`.faults` / :mod:`.harness` — fault points and the test harness.
"""

from __future__ import annotations

from .errors import RecoveryFailed, StateBusy, StateDamaged, StateError, StateUnreadable
from .fs import read_bytes, write_file
from .locks import StateLock, lock_for
from .objects import StateFile
from .txn import Transaction, UndoHandler, recover

__all__ = [
    "RecoveryFailed",
    "StateBusy",
    "StateDamaged",
    "StateError",
    "StateFile",
    "StateLock",
    "StateUnreadable",
    "Transaction",
    "UndoHandler",
    "lock_for",
    "read_bytes",
    "recover",
    "write_file",
]
