"""Which generation of an AI-app connection (a profile) a path names now.

A profile's ``path`` is its identity on the wire (``/mcp/<path>``, the OAuth
audience), and the owner may delete a profile and later create a new one
under the same path. Everything given to the deleted one — an access key, an
OAuth sign-in, a credential grant — must not reach the new one (SPEC-705
"Grants"). Cleaning up at deletion is not enough on its own: a dashboard
form loaded before the deletion still sends the old grant back, and a token
minted a moment before it still names the path.

So each profile path has a *generation*: a random id. Creating a profile at
a path begins a new generation; deleting it ends the generation. Everything
issued for a profile carries the id of the generation it was issued to — an
access key (:class:`palaia_hub.auth.store.TokenStore`), an OAuth code, grant
and access token (:mod:`palaia_hub.oauth`), a credential grant
(:mod:`palaia_hub.credentials.service`) — and counts only while that id is
the current one. An id, not a time: two issuances in the same second on
either side of a re-creation are told apart all the same.

**The first start with this record** adopts the profiles ``config.yaml``
names then as *legacy* generations: what was issued for them before the
record existed carries no id, and stays valid exactly as long as that
legacy generation is current. That first adoption is marked durably, in a
file of its own (:data:`MIGRATED_FILE_NAME`); every profile seen after it —
created in the dashboard, added to ``config.yaml`` by hand, back after a
removal — is a new generation, and nothing issued without an id reaches it.

**A damaged record locks every connection.** If the file is there but cannot
be read, palaia cannot tell which keys belong to which connection, and
guessing "legacy" would let old keys in again. So no generation is current,
every connection refuses every key, and the log says what to do. Deleting
the damaged file is the way out: the next start finds the migration marker
without a record and gives every profile a new generation, so every app
connects again — the safe direction.

**Every change is all or nothing.** The record is written aside and swapped
in atomically (``os.replace``), and a change that cannot be written is undone
in memory before the error reaches the caller: what the hub acts on is
always what is on disk. The files are owner-only.
"""

from __future__ import annotations

import json
import logging
import math
import secrets
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from .state import (
    StateDamaged,
    StateError,
    StateUnreadable,
    Transaction,
    read_bytes,
    write_file,
)

logger = logging.getLogger(__name__)

FILE_NAME = "profile-generations.json"
#: The claim an access token (an OAuth JWT, or the ``AccessToken`` built for
#: an access key) carries the generation it was issued to in.
GENERATION_CLAIM = "palaia_generation"
#: Written once the first start adopted its profiles as legacy generations.
MIGRATED_FILE_NAME = "profile-generations.migrated"
#: The record's layout version.
_VERSION = 2
#: The key the ended paths were kept under in the first (pre-release)
#: layout; never a profile path (those have no leading dot).
_OLD_ENDED_KEY = ".ended"


@dataclass(frozen=True)
class Generation:
    """One generation of a profile path."""

    id: str
    #: Epoch seconds it was created; 0 for a legacy generation.
    born: float
    #: Adopted at the first start with this record: what was issued before
    #: the record existed (with no generation id) belongs to it.
    legacy: bool = False

    def admits(self, issued_to: str | None) -> bool:
        """Whether something issued to generation ``issued_to`` counts now.

        ``None`` is what was issued before generations were recorded: it
        counts only for a legacy generation.
        """
        if issued_to is None:
            return self.legacy
        return secrets.compare_digest(issued_to, self.id)


class GenerationsLocked(RuntimeError):
    """The record is damaged: no connection has a current generation."""


@dataclass(frozen=True)
class Snapshot:
    """The record as it was, for :meth:`ProfileGenerations.restore`."""

    current: dict[str, Generation]
    ended: frozenset[str]


class ProfileGenerations:
    """The current generation of every profile path, kept in ``home``.

    A change is written alone (:meth:`begin`, :meth:`end` without ``tx``),
    or as one part of a :class:`~palaia_hub.state.Transaction` with the
    other files of the same change (``config.yaml``): then memory changes
    only when the transaction commits, and a rollback or a process end
    leaves the record as it was (SPEC-707, #992).
    """

    def __init__(self, home: Path | None, *, clock: Callable[[], float] = time.time) -> None:
        """``home`` ``None`` keeps the record in memory only (tests)."""
        self._home = home
        self._file = home / FILE_NAME if home is not None else None
        self._marker = home / MIGRATED_FILE_NAME if home is not None else None
        self._clock = clock
        self._lock = threading.Lock()
        #: Paths whose generation ended; a profile there again is a new one.
        self._ended: set[str] = set()
        self._current: dict[str, Generation] = {}
        #: The record as each open transaction will leave it, by its id.
        self._staged: dict[str, tuple[dict[str, Generation], set[str]]] = {}
        #: Why every connection is locked, ``None`` when none is.
        self.problem: str | None = None
        #: Whether this start still has to adopt the profiles as legacy.
        self._first = False
        self._load()

    @property
    def home(self) -> Path | None:
        """The hub home the record is kept in (``None``: memory only)."""
        return self._home

    # ------------------------------------------------------------- reading

    def _load(self) -> None:
        if self._file is None:
            self._first = True
            return
        migrated = self._marker is not None and self._marker.exists()
        try:
            data = read_bytes(self._file, _WHAT)
        except StateDamaged as exc:
            self._lock_all(f"it is damaged ({exc.reason})")
            return
        except StateUnreadable as exc:
            self._lock_all(f"it cannot be read ({exc.cause})")
            return
        if data is None:
            # No record: the first start, or a record deleted after the
            # migration (the way out of a damaged one) — then every profile
            # becomes a new connection at adoption.
            self._first = not migrated
            if migrated:
                logger.warning(
                    "%s is missing; every AI-app connection starts anew and each app "
                    "has to connect again",
                    self._file,
                )
            return
        try:
            self._current, self._ended = _parse_bytes(data)
        except ValueError as exc:
            self._lock_all(f"it is damaged ({exc})")
            return

    def _lock_all(self, why: str, fix: str | None = None) -> None:
        self.problem = (
            f"palaia cannot use {self._file}: {why}. Without it palaia cannot tell which "
            "access keys and sign-ins belong to which AI-app connection, so every "
            "connection is closed. "
            + (
                fix
                or "Fix: delete that file and restart palaia; every connection then "
                "starts anew and each AI app has to connect again."
            )
        )
        logger.error("%s", self.problem)

    # ------------------------------------------------------------- writing

    def _working(self, tx: Transaction | None) -> tuple[dict[str, Generation], set[str]]:
        """The record as ``tx`` will leave it so far (as it is, without one)."""
        if tx is not None and tx.id in self._staged:
            current, ended = self._staged[tx.id]
            return dict(current), set(ended)
        return dict(self._current), set(self._ended)

    def _commit(
        self, current: dict[str, Generation], ended: set[str], tx: Transaction | None = None
    ) -> None:
        """Write the new state, then take it; nothing changes if the write fails.

        With ``tx`` the write is one part of that change, and memory takes
        the new state only when it commits.
        """
        if self.problem is not None:
            raise GenerationsLocked(self.problem)
        if tx is None:
            if self._file is not None:
                write_file(self._file, _dump(current, ended), what=_WHAT)
            self._current, self._ended = current, ended
            return
        first = tx.id not in self._staged
        self._staged[tx.id] = (current, ended)
        if self._file is not None:
            tx.write(self._file, _dump(current, ended), what=_WHAT, check=_parse_bytes)
        if first:
            txid = tx.id

            def take() -> None:
                with self._lock:
                    staged = self._staged.pop(txid, None)
                    if staged is not None:
                        self._current, self._ended = staged

            def drop() -> None:
                with self._lock:
                    self._staged.pop(txid, None)

            tx.on_commit(take)
            tx.on_rollback(drop)

    # ---------------------------------------------------------------- API

    def adopt(self, paths: Iterable[str]) -> list[str]:
        """Record the profiles ``config.yaml`` names at a start.

        The first start adopts them as legacy generations and marks that
        durably, the record and the mark in one change. Later, a path with
        no current generation is a new connection, and a current path
        missing from ``paths`` ended (its profile was removed from
        ``config.yaml``). Returns the paths whose generation ended here, for
        the caller to revoke what was issued to them. A record that cannot
        be written locks every connection.
        """
        keep = list(dict.fromkeys(paths))
        with self._lock:
            if self.problem is not None:
                return []
            current = dict(self._current)
            ended = set(self._ended)
            now = self._clock()
            for path in keep:
                if path not in current:
                    current[path] = (
                        Generation(id=secrets.token_hex(8), born=0.0, legacy=True)
                        if self._first
                        else Generation(id=secrets.token_hex(8), born=now)
                    )
                    ended.discard(path)
            gone = sorted(p for p in current if p not in set(keep))
            for path in gone:
                del current[path]
                ended.add(path)
            if self._home is not None and self._file is not None and self._marker is not None:
                changed = current != self._current or ended != self._ended
                try:
                    with Transaction(self._home, "adopt the tool sets of config.yaml") as tx:
                        if changed or not self._file.exists():
                            tx.write(
                                self._file, _dump(current, ended), what=_WHAT, check=_parse_bytes
                            )
                        if not self._marker.exists():
                            tx.write(
                                self._marker,
                                json.dumps({"migrated": now}).encode("utf-8"),
                                what="the tool set generation mark",
                            )
                except (OSError, StateError) as exc:
                    # Nothing may verify against generations that are not on
                    # disk; the next start adopts again from what is.
                    self._lock_all(
                        f"it could not be written ({exc})",
                        "Fix: free disk space and restart palaia.",
                    )
                    return []
            self._current, self._ended = current, ended
            self._first = False
            return gone

    def current(self, path: str) -> Generation | None:
        """The generation ``path`` is in; ``None`` for no profile, or when locked."""
        with self._lock:
            if self.problem is not None:
                return None
            return self._current.get(path)

    def begin(self, path: str, tx: Transaction | None = None) -> Generation:
        """A profile was created at ``path``: a new generation, born now.

        Raises :class:`OSError` when it cannot be written, and
        :class:`GenerationsLocked` when the record is damaged; either way
        nothing changed. With ``tx``, it counts once ``tx`` commits.
        """
        with self._lock:
            generation = Generation(id=secrets.token_hex(8), born=self._clock())
            current, ended = self._working(tx)
            current[path] = generation
            ended.discard(path)
            self._commit(current, ended, tx)
            return generation

    def end(self, path: str, tx: Transaction | None = None) -> None:
        """The profile at ``path`` was deleted: its generation is over.

        Raises :class:`OSError` when it cannot be written; nothing changed
        then. A locked record changes nothing either: no generation is
        current anyway. With ``tx``, it ends once ``tx`` commits.
        """
        with self._lock:
            if self.problem is not None:
                return
            current, ended = self._working(tx)
            current.pop(path, None)
            ended.add(path)
            self._commit(current, ended, tx)

    def snapshot(self) -> Snapshot:
        """The record as it is now, to put back with :meth:`restore`."""
        with self._lock:
            return Snapshot(current=dict(self._current), ended=frozenset(self._ended))

    def restore(self, snapshot: Snapshot) -> None:
        """Undo the changes since ``snapshot`` (a step after them failed).

        Memory is restored in any case. If the record cannot be written, the
        file keeps the later state, which only ever ends or begins
        generations that memory does not: at the next start ``config.yaml``
        decides, and a path whose generation the file ended starts anew —
        nothing issued is let through that was not.
        """
        with self._lock:
            current, ended = dict(snapshot.current), set(snapshot.ended)
            try:
                if self.problem is None and self._file is not None:
                    write_file(self._file, _dump(current, ended), what=_WHAT)
            except OSError as exc:
                logger.warning("could not write %s while undoing a change: %s", self._file, exc)
            self._current, self._ended = current, ended

    def ended(self) -> list[str]:
        """Every path whose generation ended (for revocation at a start)."""
        with self._lock:
            return sorted(self._ended)


_WHAT = "the tool set generation record"


def _dump(current: dict[str, Generation], ended: set[str]) -> bytes:
    data = {
        "version": _VERSION,
        "profiles": {
            p: {"id": g.id, "born": g.born, "legacy": g.legacy} for p, g in sorted(current.items())
        },
        "ended": sorted(ended),
    }
    return json.dumps(data).encode("utf-8")


def _parse_bytes(data: bytes) -> tuple[dict[str, Generation], set[str]]:
    """The record in ``data``; :class:`ValueError` when it is not one."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"it is not valid UTF-8 text ({exc.reason})") from exc
    return _parse(json.loads(text))


def _parse(raw: object) -> tuple[dict[str, Generation], set[str]]:
    """The record's content; :class:`ValueError` when it is not one."""
    if not isinstance(raw, dict):
        raise ValueError("not a JSON object")
    profiles_raw: object
    if "version" not in raw:
        # The first (pre-release) layout: {path: {id, born}, ".ended": [...]}.
        # Born 0 was its legacy generation.
        ended_raw = raw.get(_OLD_ENDED_KEY, [])
        profiles_raw = {k: v for k, v in raw.items() if k != _OLD_ENDED_KEY}
        legacy_by_born = True
    else:
        if raw.get("version") != _VERSION:
            raise ValueError(f"unknown version {raw.get('version')!r}")
        ended_raw = raw.get("ended", [])
        profiles_raw = raw.get("profiles")
        legacy_by_born = False
    if not isinstance(ended_raw, list) or not all(isinstance(p, str) for p in ended_raw):
        raise ValueError("the ended paths are not a list of strings")
    if not isinstance(profiles_raw, dict):
        raise ValueError("the tool sets are not an object")
    current: dict[str, Generation] = {}
    for path, entry in profiles_raw.items():
        if not (
            isinstance(path, str)
            and isinstance(entry, dict)
            and isinstance(entry.get("id"), str)
            and entry["id"]
            and isinstance(entry.get("born"), int | float)
            and not isinstance(entry.get("born"), bool)
        ):
            raise ValueError(f"the entry for {path!r} is not a generation")
        born = float(entry["born"])
        if not math.isfinite(born) or born < 0:
            raise ValueError(f"the entry for {path!r} has an impossible birth date")
        legacy_raw = entry.get("legacy", False)
        if not legacy_by_born and not isinstance(legacy_raw, bool):
            raise ValueError(f"the entry for {path!r} is not a generation")
        legacy = born == 0.0 if legacy_by_born else legacy_raw is True
        if legacy and born != 0.0:
            # #990: a legacy generation is the first start's, born 0.
            raise ValueError(f"the entry for {path!r} is legacy with a later birth date")
        current[path] = Generation(id=entry["id"], born=born, legacy=legacy)
    ended = set(ended_raw)
    both = sorted(ended & set(current))
    if both:
        # #990: a path whose generation is current cannot have ended.
        raise ValueError(f"the tool set {both[0]!r} is both current and ended")
    ids = [g.id for g in current.values()]
    if len(ids) != len(set(ids)):
        raise ValueError("two tool sets share one generation")
    return current, ended


def read_generation(home: Path, path: str) -> Generation | None:
    """The current generation of ``path`` as the record in ``home`` says.

    For a process that is not the hub (``palaia token create``): it reads,
    never writes. ``None`` when the path has none, or the record is missing
    or damaged — what is then issued counts for a legacy generation only.
    """
    try:
        data = read_bytes(home / FILE_NAME, _WHAT)
        if data is None:
            return None
        current, _ended = _parse_bytes(data)
    except (StateError, ValueError):
        return None
    return current.get(path)


def read_status(home: Path, path: str) -> str:
    """What the record in ``home`` says of ``path``, for a process that is
    not the hub: ``current``, ``ended``, ``none`` (never a profile, or no
    record yet) or ``locked`` (the record cannot be read or is damaged)."""
    try:
        data = read_bytes(home / FILE_NAME, _WHAT)
        if data is None:
            return "none"
        current, ended = _parse_bytes(data)
    except (StateError, ValueError):
        return "locked"
    if path in current:
        return "current"
    return "ended" if path in ended else "none"


__all__ = [
    "FILE_NAME",
    "GENERATION_CLAIM",
    "MIGRATED_FILE_NAME",
    "Generation",
    "GenerationsLocked",
    "ProfileGenerations",
    "Snapshot",
    "read_generation",
    "read_status",
]
