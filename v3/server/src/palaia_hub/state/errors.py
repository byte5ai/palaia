"""What the crash-safe state layer reports (SPEC-707).

Three ways a state object can be unusable, each with its own meaning for
the caller:

* :class:`StateUnreadable` — the file is there but reading it failed (an
  I/O error, a permission problem). It may work on the next try; nothing
  may be concluded from it, least of all "the list is empty" (issue #995).
* :class:`StateDamaged` — the file was read but is not what palaia wrote:
  invalid UTF-8, invalid JSON, a field of the wrong type, entries that
  contradict each other, a link or a special file where a file belongs.
  palaia locks the object: it changes nothing in it until a person fixed
  or removed it, because guessing would lose data or keep a right that was
  not granted.
* :class:`StateBusy` — another change of the same object is still running
  and the caller asked not to wait.

Each message is a plain sentence for the person running palaia: what is
wrong, what palaia does about it, and how to fix it.
"""

from __future__ import annotations

from pathlib import Path


class StateError(RuntimeError):
    """Base of every error the state layer raises on purpose."""


class StateUnreadable(StateError):
    """A state file exists but could not be read; nothing was concluded."""

    def __init__(self, path: Path, what: str, cause: OSError) -> None:
        self.path = path
        self.what = what
        self.cause = cause
        super().__init__(
            f"palaia could not read {what} ({path}): {cause.strerror or cause}. "
            "Nothing was changed. Fix: check the disk and the file's permissions, "
            "then try again."
        )


class StateDamaged(StateError):
    """A state file is not what palaia wrote; the object is locked."""

    def __init__(self, path: Path, what: str, reason: str, fix: str | None = None) -> None:
        self.path = path
        self.what = what
        self.reason = reason
        super().__init__(
            f"{what} ({path}) is damaged: {reason}. palaia changes nothing in it "
            "until this is fixed. "
            + (fix or "Fix: restore the file from a backup, or remove it and set it up again.")
        )


class StateBusy(StateError):
    """Another change of the same state object is still running."""

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(
            f"another change of {key} is still running. Fix: wait a moment and try again."
        )


class RecoveryFailed(StateError):
    """An interrupted change could not be rolled back at start."""

    def __init__(self, journal: Path, cause: BaseException) -> None:
        self.journal = journal
        self.cause = cause
        super().__init__(
            f"palaia could not finish undoing an interrupted change ({journal}): {cause}. "
            "The files it names are left as they are. Fix: free disk space or fix the "
            "permissions, then restart palaia; the undo runs again."
        )


__all__ = [
    "RecoveryFailed",
    "StateBusy",
    "StateDamaged",
    "StateError",
    "StateUnreadable",
]
