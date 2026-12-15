"""Fault points: where a test may make a state change fail (SPEC-707).

Every step of a state change that touches the disk — creating the file
aside, writing it, syncing it, linking the old version, writing the
journal, renaming into place, syncing the directory, removing the journal —
first calls :func:`point` with the step's name and the path it acts on. In
production nothing is installed and :func:`point` returns at once.

A test installs an :class:`Injector` (:func:`installed`). It sees every
step in order, so a first run counts them, and later runs fail at step
``n``: with an :class:`OSError` (a full disk, a read error) the change must
roll back in-process; with :class:`Crash` the process is modelled as gone —
every later step raises :class:`Crash` too, so nothing more reaches the
disk, and only the restart's recovery may restore consistency.

:class:`Crash` derives from :class:`BaseException`, like a cancellation:
code that catches ``Exception`` to carry on does not swallow it.
"""

from __future__ import annotations

import contextlib
import errno
import os
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path


class Crash(BaseException):  # noqa: N818 - it models an event, not an error
    """The process ended at this step (a kill, a power cut); test-only."""


@dataclass(frozen=True)
class Step:
    """One disk step of a state change."""

    #: ``stage``, ``write``, ``fsync``, ``verify``, ``keep-old``,
    #: ``journal``, ``publish``, ``fsync-dir``, ``remove``, ``commit``,
    #: ``cleanup``; areas may add their own (``mount``, ``oauth``, …).
    name: str
    path: Path | None


@dataclass
class Injector:
    """Fail the ``fail_at``-th step (0-based), or none; record every step."""

    fail_at: int | None = None
    #: ``"error"`` raises an OSError (ENOSPC) once; ``"crash"`` raises
    #: :class:`Crash` there and at every later step.
    mode: str = "error"
    steps: list[Step] = field(default_factory=list)
    crashed: bool = False

    def observe(self, kind: str, path: Path, dst: Path | None) -> None:
        """A step reached the disk (``created``, ``synced``, ``renamed``,
        ``dir-synced``, ``removed``); a power-cut model overrides this."""

    def __call__(self, step: Step) -> None:
        if self.crashed:
            raise Crash(f"process already gone before {step.name} {step.path}")
        index = len(self.steps)
        self.steps.append(step)
        if index != self.fail_at:
            return
        if self.mode == "crash":
            self.crashed = True
            raise Crash(f"crash at step {index}: {step.name} {step.path}")
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(step.path or step.name))


_lock = threading.Lock()
_injector: Injector | None = None


def point(name: str, path: Path | None = None) -> None:
    """Announce a disk step; an installed injector may fail it."""
    injector = _injector
    if injector is not None:
        injector(Step(name, path))


def note(kind: str, path: Path, dst: Path | None = None) -> None:
    """Report a step that reached the disk to an installed injector."""
    injector = _injector
    if injector is not None:
        injector.observe(kind, path, dst)


def quietly(action: Callable[..., object], *args: object) -> None:
    """Run a clean-up step; an error or a modelled crash in it is ignored.

    Clean-up after a failure must never hide the failure itself, and after a
    modelled crash nothing more reaches the disk anyway.
    """
    try:
        action(*args)
    except (OSError, Crash):
        pass


@contextlib.contextmanager
def installed(injector: Injector) -> Iterator[Injector]:
    """Install ``injector`` for the duration of the block (tests only)."""
    global _injector
    with _lock:
        previous, _injector = _injector, injector
    try:
        yield injector
    finally:
        with _lock:
            _injector = previous


__all__ = ["Crash", "Injector", "Step", "installed", "note", "point", "quietly"]
