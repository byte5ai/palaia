"""All-or-nothing changes across several files (SPEC-707).

A :class:`Transaction` collects the new versions of the files one change
touches, then publishes them together:

1. The journal is written: which files change, under the change's id.
2. Every new version is written aside (``.<name>.<id>.palaia-tmp``),
   synced, and read back.
3. The last published version of every file that exists is kept as a hard
   link (``.<name>.<id>.palaia-old``); the folders are synced.
4. Every new version is renamed into place; the folders are synced.
5. The journal is marked committed — the commit point — and then removed
   with the kept versions.

Any failure before the commit point, an exception or a cancellation, puts
every kept version back, removes every file the change created, and runs
the in-memory undo steps (:meth:`Transaction.on_rollback`) — all parts
together. A process end or power cut before the commit point leaves the
journal behind, and :func:`recover` does the same undo at the next start,
before anything reads the state. After the commit point the change stands.

A part that is not a file — a row in a database, a running container —
is recorded with :meth:`Transaction.intent` *before* it is made: the
journal then names it, and the restart's recovery calls the undo handler
registered for its kind.

The journal lives in ``<root>/.palaia-state/journal``, and every file a
transaction changes is under ``root`` (the hub home), named relative to it,
so a home moved to another mount point still recovers.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from types import TracebackType
from typing import Any

from . import faults, fs
from .errors import RecoveryFailed, StateDamaged
from .locks import StateLock

logger = logging.getLogger(__name__)

STATE_DIR = ".palaia-state"
JOURNAL_DIR = f"{STATE_DIR}/journal"
_JOURNAL_VERSION = 1

#: Undo handler for a recorded intent, by kind: receives the intent's data.
UndoHandler = Callable[[Mapping[str, Any]], None]


@dataclass
class _Part:
    target: Path
    rel: str
    #: The new content; ``None`` removes the file.
    data: bytes | None
    mode: int
    what: str
    check: Callable[[bytes], object] | None
    existed: bool = False
    #: Makes ``data`` from the file as it is at the commit (:meth:`Transaction.update`).
    transform: Callable[[bytes | None], bytes] | None = None
    #: Held from that read until the change is published or rolled back.
    lock: StateLock | None = None


class Transaction:
    """One all-or-nothing change of files under ``root``.

    Use it as a context manager: leaving the block normally commits, an
    exception or a cancellation rolls back. The caller holds the lock of
    every state object it changes for the whole block.
    """

    def __init__(self, root: Path | None, label: str) -> None:
        """``root`` ``None`` is a change of in-memory parts only (a hub
        without a home, in tests): its files and intents are refused."""
        self.root = root
        self.label = label
        self.id = secrets.token_hex(8)
        self._parts: dict[Path, _Part] = {}
        self._intents: list[dict[str, Any]] = []
        #: Some intent has no in-process undo: its caller takes it back and
        #: says with :meth:`rollback` whether it could (issue #1170).
        self._caller_undoes = False
        self._on_commit: list[Callable[[], object]] = []
        self._on_rollback: list[Callable[[], object]] = []
        self._journaled = False
        #: The files the journal on disk names, with whether each existed.
        self._journaled_parts: list[tuple[Path, bool]] = []
        self._state = "open"

    # ----------------------------------------------------------- building

    def _rel(self, target: Path) -> str:
        if self.root is None:
            raise ValueError(f"{target}: this change has no hub home to write in")
        try:
            rel = target.relative_to(self.root)
        except ValueError:
            raise ValueError(f"{target} is not under {self.root}") from None
        if not rel.parts or ".." in rel.parts:
            raise ValueError(f"{target} is not a file under {self.root}")
        return PurePosixPath(*rel.parts).as_posix()

    def write(
        self,
        target: Path,
        data: bytes,
        *,
        what: str,
        mode: int = 0o600,
        check: Callable[[bytes], object] | None = None,
    ) -> None:
        """Give ``target`` the content ``data`` at commit.

        ``check`` parses the bytes as the reader will; the commit reads the
        new version back from disk and runs it, and aborts if it raises.
        """
        self._require_open()
        self._parts[target] = _Part(target, self._rel(target), data, mode, what, check)

    def update(
        self,
        target: Path,
        transform: Callable[[bytes | None], bytes],
        *,
        what: str,
        lock: StateLock,
        mode: int = 0o600,
        check: Callable[[bytes], object] | None = None,
    ) -> None:
        """Give ``target`` the content ``transform(current)`` at commit.

        For a file other writers change too, in parts of their own (issue
        #1048: ``config.yaml``, whose sections several screens save): the
        new version is made from the file as it is at the commit, not as it
        was when the change began, so a part another writer saved in the
        meantime stays. ``current`` is ``None`` if the file is missing. The
        commit holds ``lock``, the lock every writer of the file holds while
        it reads and writes, from that read until the change is published
        or rolled back. ``transform`` may raise to abort the change.
        """
        self._require_open()
        self._parts[target] = _Part(
            target,
            self._rel(target),
            None,
            mode,
            what,
            check,
            transform=transform,
            lock=lock,
        )

    def delete(self, target: Path, *, what: str) -> None:
        """Remove ``target`` at commit."""
        self._require_open()
        self._parts[target] = _Part(target, self._rel(target), None, 0o600, what, None)

    def on_commit(self, action: Callable[[], object]) -> None:
        """Run ``action`` once the change is committed (in-memory steps)."""
        self._require_open()
        self._on_commit.append(action)

    def on_rollback(self, action: Callable[[], object]) -> None:
        """Run ``action`` if the change is rolled back; last added runs first."""
        self._require_open()
        self._on_rollback.append(action)

    def intent(
        self, kind: str, data: Mapping[str, Any], undo: Callable[[], object] | None = None
    ) -> None:
        """Record a part that is not a file, before the caller makes it.

        The journal is written now, so a process end right after the part
        was made still finds it: :func:`recover` calls the handler for
        ``kind`` with ``data``. ``undo`` reverses it in this process.
        """
        self._require_open()
        if self.root is None:
            if undo is not None:
                self._on_rollback.append(undo)
            return
        self._intents.append({"kind": kind, "data": dict(data)})
        if undo is None:
            self._caller_undoes = True
        self._write_journal("prepared", [])
        if undo is not None:
            self._on_rollback.append(undo)

    def _require_open(self) -> None:
        if self._state != "open":
            raise RuntimeError(f"the change {self.label!r} is already {self._state}")

    # ----------------------------------------------------------- journal

    @property
    def journal_path(self) -> Path:
        if self.root is None:
            raise ValueError("this change has no hub home")
        return self.root / JOURNAL_DIR / f"{self.id}.json"

    def _write_journal(self, state: str, parts: list[_Part]) -> None:
        body = {
            "version": _JOURNAL_VERSION,
            "id": self.id,
            "label": self.label,
            "state": state,
            "created": time.time(),
            "parts": [
                {"path": p.rel, "existed": p.existed, "remove": p.data is None} for p in parts
            ],
            "intents": self._intents,
        }
        fs.write_file(
            self.journal_path,
            json.dumps(body, sort_keys=True).encode("utf-8"),
            what="the change journal",
            strict=True,
        )
        self._journaled = True
        self._journaled_parts = [(p.target, p.existed) for p in parts]

    # ------------------------------------------------------------ commit

    def commit(self) -> None:
        """Publish every part together, or none of them."""
        self._require_open()
        if self.root is None or not (self._parts or self._journaled):
            # Nothing on disk to change: only the in-memory steps.
            self._state = "committed"
            for action in self._on_commit:
                action()
            return
        parts = list(self._parts.values())
        folders = _folders(p.target for p in parts)
        self._publish(parts, folders)
        self._state = "committed"
        self._clean_up(parts, folders)
        for action in self._on_commit:
            action()

    def _publish(self, parts: list[_Part], folders: list[Path]) -> None:
        """Steps 1-5 of the module docstring; any failure rolls back.

        The locks of :meth:`update`'s parts are held throughout, the
        rollback included. The commit blocks on them as it blocks on its
        own disk writes: their other holders only read and write one file.
        """
        locks = sorted({p.lock for p in parts if p.lock is not None}, key=lambda lock: lock.key)
        held: list[StateLock] = []
        try:
            for lock in locks:
                lock.acquire()
                held.append(lock)
            for part in parts:
                fs.ensure_dir(part.target.parent)
                part.existed = fs.require_file_or_missing(part.target, part.what)
                if part.transform is not None:
                    part.data = part.transform(fs.read_bytes(part.target, part.what))
            self._write_journal("prepared", parts)
            for part in parts:
                if part.data is None:
                    continue
                staged = fs.staged_name(part.target, self.id)
                fs.write_new(staged, part.data, mode=part.mode)
                fs.verify(staged, part.data, part.what)
                if part.check is not None:
                    try:
                        part.check(part.data)
                    except ValueError as exc:
                        raise StateDamaged(
                            part.target, part.what, f"the new version does not read back ({exc})"
                        ) from exc
            for part in parts:
                if part.existed:
                    fs.link_old(part.target, fs.old_name(part.target, self.id))
            for folder in folders:
                fs.fsync_dir(folder)
            for part in parts:
                if part.data is None:
                    fs.remove(part.target)
                else:
                    fs.publish(fs.staged_name(part.target, self.id), part.target)
            for folder in folders:
                fs.fsync_dir(folder)
            faults.point("commit", self.journal_path)
            self._write_journal("committed", parts)
        except BaseException:
            # Issue #1170: a part the caller recorded without an undo is not
            # taken back yet. The journal stays until the caller says with
            # :meth:`rollback` that it is; otherwise the next start does it.
            self._roll_back(keep_journal=self._caller_undoes)
            if self._caller_undoes:
                self._state = "commit failed"
            raise
        finally:
            for lock in reversed(held):
                lock.release()

    def _clean_up(self, parts: list[_Part], folders: list[Path]) -> None:
        """Drop the kept versions, then the journal; a committed journal
        that stays (a step here failed) is finished at the next start."""
        try:
            for part in parts:
                fs.remove(fs.old_name(part.target, self.id))
            for folder in folders:
                fs.fsync_dir(folder)
            fs.remove(self.journal_path)
            fs.fsync_dir(self.journal_path.parent)
        except (OSError, faults.Crash) as exc:
            logger.warning(
                "the change %r is done; tidying up waits for the next start (%s)", self.label, exc
            )

    # ---------------------------------------------------------- rollback

    def rollback(self, *, finished: bool = True) -> None:
        """Undo every part of this change (nothing was committed).

        ``finished`` ``False``: the caller could not undo a part it recorded
        with :meth:`intent` (issue #1091). The journal then stays, so the
        next start's :func:`recover` undoes that part — undo handlers are
        safe to repeat.

        After a :meth:`commit` that failed, the files and the in-process
        undo steps are already taken back (issue #1170): only the journal
        is left, which kept the caller's own parts, and goes now if
        ``finished``. Any other second rollback raises.
        """
        if self._state == "commit failed":
            self._state = "rolled back"
            if finished:
                self._drop_journal()
            return
        self._require_open()
        self._roll_back(keep_journal=not finished)

    def _drop_journal(self) -> None:
        try:
            journal = self.journal_path
            fs.remove(journal)
            fs.fsync_dir(journal.parent)
        except faults.Crash:
            pass
        except OSError as exc:
            logger.error(
                "could not remove the journal of the change %r (%s); the next start does",
                self.label,
                exc,
            )

    def _roll_back(self, *, keep_journal: bool = False) -> None:
        self._state = "rolled back"
        if self._journaled and self.root is not None:
            try:
                _undo_files(self.root, self.id, self._journaled_parts)
                if not keep_journal:
                    journal = self.journal_path
                    fs.remove(journal)
                    fs.fsync_dir(journal.parent)
            except faults.Crash:
                pass
            except OSError as exc:
                logger.error(
                    "could not undo the change %r (%s); the next start finishes it", self.label, exc
                )
        for action in reversed(self._on_rollback):
            try:
                action()
            except Exception:
                logger.exception("an undo step of the change %r failed", self.label)

    # --------------------------------------------------- context manager

    def __enter__(self) -> Transaction:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._state != "open":
            return
        if exc is None:
            self.commit()
        else:
            self._roll_back()


def _folders(targets: Iterable[Path]) -> list[Path]:
    return sorted({t.parent for t in targets})


def _undo_files(root: Path, txid: str, parts: list[tuple[Path, bool]]) -> None:
    """Put back what a change ``txid`` replaced, remove what it created."""
    folders = _folders(target for target, _existed in parts)
    for target, existed in parts:
        old = fs.old_name(target, txid)
        if existed:
            # The kept version exists only if no part was published before
            # every one of them was linked; without it nothing was replaced.
            if fs.kind_of(old) == "file":
                fs.publish(old, target)
                # Renaming a link over the same file does nothing: drop it.
                fs.remove(old)
        elif fs.kind_of(target) == "file":
            fs.remove(target)
        fs.remove(fs.staged_name(target, txid))
        fs.remove(fs.old_staged_name(old))
    for folder in folders:
        if folder.is_dir():
            fs.fsync_dir(folder)


def recover(root: Path, handlers: Mapping[str, UndoHandler] | None = None) -> list[str]:
    """Finish every change a process end interrupted under ``root``.

    Run at the start, before any state is read. A change that reached its
    commit point is completed; any other is undone, every part together.
    Returns the labels of the changes undone. Raises :class:`RecoveryFailed`
    if an undo cannot be done (the journal stays for the next start), and
    :class:`StateDamaged` for a journal palaia did not write.
    """
    folder = root / JOURNAL_DIR
    try:
        listed = os.listdir(folder)
    except FileNotFoundError:
        return []
    # A journal that never reached its name was written aside only: the
    # change it was for had not started.
    for name in listed:
        if name.startswith(".") and name.endswith(fs.NEW_SUFFIX):
            fs.remove(folder / name)
    names = sorted(n for n in listed if n.endswith(".json") and not n.startswith("."))
    undone: list[str] = []
    for name in names:
        journal = folder / name
        body = _read_journal(root, journal)
        txid = body["id"]
        parts = [(root / rel, existed) for rel, existed in body["parts"]]
        try:
            if body["state"] == "committed":
                for target, _existed in parts:
                    fs.remove(fs.old_name(target, txid))
                    fs.remove(fs.old_staged_name(fs.old_name(target, txid)))
                    fs.remove(fs.staged_name(target, txid))
            else:
                _undo_files(root, txid, parts)
                for intent in reversed(body["intents"]):
                    handler = (handlers or {}).get(intent["kind"])
                    if handler is None:
                        raise RuntimeError(f"no undo for a part of kind {intent['kind']!r}")
                    handler(intent["data"])
                undone.append(body["label"])
                logger.warning(
                    "undid the change %r that was interrupted before it completed", body["label"]
                )
            fs.remove(journal)
            fs.fsync_dir(folder)
        except (OSError, RuntimeError) as exc:
            raise RecoveryFailed(journal, exc) from exc
    return undone


def _read_journal(root: Path, journal: Path) -> dict[str, Any]:
    what = "a change journal"
    data = fs.read_bytes(journal, what)
    if data is None:  # pragma: no cover - raced with nothing; listed a moment ago
        raise StateDamaged(journal, what, "it vanished")
    try:
        raw = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise StateDamaged(journal, what, f"it is not valid JSON ({exc})") from exc
    if not (
        isinstance(raw, dict)
        and raw.get("version") == _JOURNAL_VERSION
        and isinstance(raw.get("id"), str)
        and raw["id"].isalnum()
        and f"{raw['id']}.json" == journal.name
        and raw.get("state") in ("prepared", "committed")
        and isinstance(raw.get("label"), str)
        and isinstance(raw.get("parts"), list)
        and isinstance(raw.get("intents"), list)
    ):
        raise StateDamaged(journal, what, "its fields are not those palaia writes")
    parts: list[tuple[str, bool]] = []
    for entry in raw["parts"]:
        rel = entry.get("path") if isinstance(entry, dict) else None
        if (
            not isinstance(rel, str)
            or not rel
            or PurePosixPath(rel).is_absolute()
            or ".." in PurePosixPath(rel).parts
            or not isinstance(entry.get("existed"), bool)
        ):
            raise StateDamaged(journal, what, f"it names a file outside {root}")
        parts.append((rel, entry["existed"]))
    for intent in raw["intents"]:
        if not (
            isinstance(intent, dict)
            and isinstance(intent.get("kind"), str)
            and isinstance(intent.get("data"), dict)
        ):
            raise StateDamaged(journal, what, "an entry for a non-file part is malformed")
    return {**raw, "parts": parts}


__all__ = ["JOURNAL_DIR", "STATE_DIR", "Transaction", "UndoHandler", "recover"]
