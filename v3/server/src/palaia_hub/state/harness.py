"""Fault-injection harness: every write step of an operation fails once (SPEC-707).

For tests only; production code never imports it.

:func:`run_matrix` takes one operation and proves it all-or-nothing:

1. It builds the starting state and reads it the way a fresh process would
   (``before``), then runs the operation undisturbed and reads the result
   (``after``), counting the disk steps on the way.
2. For every step ``i`` and every mode it builds the starting state anew,
   runs the operation with step ``i`` failing, then *restarts*: runs
   :func:`~palaia_hub.state.txn.recover` and reads the state again. That
   state must be ``before`` or ``after`` — never anything in between — and
   no temp file, kept version or journal may be left.

The modes:

* ``error`` — the step raises ``ENOSPC``; the operation must roll back in
  its own process. A failure it reports before the commit point must leave
  ``before``; one it does not report (a folder sync after a rename, which
  is only logged) must leave ``after``.
* ``crash`` — the process ends at the step: nothing more is done, but what
  was written stays (a kill).
* ``power-cut`` — the process ends at the step, and the disk keeps only
  what was synced: a file's content as of its last ``fsync``, a folder's
  entries as of its last folder ``fsync``. Removals reached the disk at once.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import faults, fs
from .errors import StateError
from .txn import JOURNAL_DIR, UndoHandler, recover

MODES = ("error", "crash", "power-cut")


class PowerCut(faults.Injector):
    """An injector that also models what reached stable storage."""

    def __init__(self, root: Path, fail_at: int | None) -> None:
        super().__init__(fail_at=fail_at, mode="crash")
        self.root = root
        #: name -> inode, as the folders' entries are now.
        self._live: dict[Path, int] = {}
        #: name -> inode, as the folders' entries were last synced.
        self._durable: dict[Path, int] = {}
        #: inode -> content as of its last fsync.
        self._content: dict[int, bytes] = {}
        self._touched: set[Path] = set()
        for path in _files(root):
            ino = os.lstat(path).st_ino
            self._live[path] = self._durable[path] = ino
            self._content[ino] = path.read_bytes()

    def observe(self, kind: str, path: Path, dst: Path | None) -> None:
        if kind == "created":
            if path.is_dir():
                return
            ino = os.lstat(path).st_ino
            self._live[path] = ino
            self._content.setdefault(ino, b"")
            self._touched.add(path)
        elif kind == "synced":
            self._content[os.lstat(path).st_ino] = path.read_bytes()
        elif kind == "renamed" and dst is not None:
            moved = self._live.pop(path, None)
            if moved is not None:
                ino = moved
            else:
                ino = os.lstat(dst).st_ino
                self._content.setdefault(ino, b"")
            self._live[dst] = ino
            self._touched.update((path, dst))
        elif kind == "removed":
            self._live.pop(path, None)
            self._durable.pop(path, None)
            self._touched.add(path)
        elif kind == "dir-synced":
            for name in [n for n in self._durable if n.parent == path]:
                if name not in self._live:
                    del self._durable[name]
            for name, ino in self._live.items():
                if name.parent == path:
                    self._durable[name] = ino

    def cut(self) -> None:
        """Leave on disk only what had reached stable storage."""
        for name in self._touched:
            ino = self._durable.get(name)
            if ino is None:
                if fs.kind_of(name) == "file":
                    name.unlink()
                continue
            name.parent.mkdir(parents=True, exist_ok=True)
            if fs.kind_of(name) == "file":
                name.unlink()
            name.write_bytes(self._content.get(ino, b""))


@dataclass
class Scenario[S]:
    """One operation under test."""

    #: Fills a fresh, empty root with the starting state.
    setup: Callable[[Path], None]
    #: The change; may raise when a step fails.
    operation: Callable[[Path], object]
    #: Reads the state as a freshly started process would.
    observe: Callable[[Path], S]
    #: Undo handlers for non-file parts, as the start passes them to recover.
    handlers: Mapping[str, UndoHandler] = field(default_factory=dict)
    #: Called after an ``error`` run, before the restart: the live state of
    #: the process must already match the disk (in-memory rollback).
    check_live: Callable[[Path], None] | None = None


@dataclass
class Outcome[S]:
    step: int
    name: str
    mode: str
    state: S


@dataclass
class Matrix[S]:
    before: S
    after: S
    steps: list[faults.Step]
    outcomes: list[Outcome[S]]


def leftovers(root: Path) -> list[Path]:
    """Temp files, kept versions and journals a change left under ``root``."""
    found = [
        p
        for p in _files(root)
        if p.name.endswith((fs.NEW_SUFFIX, fs.OLD_SUFFIX)) or p.parent == root / JOURNAL_DIR
    ]
    return sorted(found)


def run_matrix[S](
    workdir: Path, scenario: Scenario[S], *, modes: tuple[str, ...] = MODES
) -> Matrix[S]:
    """Fail every disk step of ``scenario`` in every mode; assert consistency.

    The real ``fsync`` calls are skipped while it runs (the file descriptor
    is still checked): what reached the disk is modelled from the steps, not
    measured, and hundreds of runs would otherwise wait on the test disk.
    """
    real_fsync = os.fsync

    def checked_fsync(fd: Any) -> None:
        os.fstat(fd if isinstance(fd, int) else fd.fileno())

    os.fsync = checked_fsync
    try:
        return _run_matrix(workdir, scenario, modes)
    finally:
        os.fsync = real_fsync


def _run_matrix[S](workdir: Path, scenario: Scenario[S], modes: tuple[str, ...]) -> Matrix[S]:

    def fresh(name: str) -> Path:
        root = workdir / name
        if root.exists():
            shutil.rmtree(root)
        root.mkdir(parents=True)
        scenario.setup(root)
        return root

    def restart(root: Path) -> S:
        recover(root, scenario.handlers)
        state = scenario.observe(root)
        left = leftovers(root)
        if left:
            raise AssertionError(f"left behind after the restart: {left}")
        return state

    before = restart(fresh("before"))
    counter = faults.Injector()
    root = fresh("after")
    with faults.installed(counter):
        scenario.operation(root)
    steps = list(counter.steps)
    after = restart(root)
    commit_at = max((i for i, s in enumerate(steps) if s.name == "commit"), default=len(steps))

    outcomes: list[Outcome[S]] = []
    for index, step in enumerate(steps):
        for mode in modes:
            root = fresh(f"{index}-{mode}")
            injector: faults.Injector = (
                PowerCut(root, index)
                if mode == "power-cut"
                else faults.Injector(fail_at=index, mode=mode)
            )
            raised: BaseException | None = None
            with faults.installed(injector):
                try:
                    scenario.operation(root)
                except (OSError, StateError, faults.Crash) as exc:
                    raised = exc
            label = f"step {index} ({step.name} {step.path}) in mode {mode}"
            if mode == "error":
                if scenario.check_live is not None:
                    scenario.check_live(root)
            if isinstance(injector, PowerCut):
                injector.cut()
            state = restart(root)
            if state not in (before, after):
                raise AssertionError(f"{label}: inconsistent state {state!r}")
            if mode == "error":
                # Reported before the commit point: nothing changed. Not
                # reported (a step after a rename that only logs): done.
                if raised is not None and index <= commit_at and state != before:
                    raise AssertionError(f"{label}: a failed change left {state!r}")
                if raised is None and state != after:
                    raise AssertionError(f"{label}: an unreported failure left {state!r}")
            outcomes.append(Outcome(index, step.name, mode, state))
    return Matrix(before, after, steps, outcomes)


def _files(root: Path) -> list[Path]:
    found: list[Path] = []
    for folder, _dirs, names in os.walk(root):
        for name in names:
            path = Path(folder) / name
            if fs.kind_of(path) == "file":
                found.append(path)
    return found


__all__ = ["MODES", "Matrix", "Outcome", "PowerCut", "Scenario", "leftovers", "run_matrix"]
