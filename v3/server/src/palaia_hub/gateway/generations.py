"""Which generation of an AI-app connection (a profile) a path names now.

A profile's ``path`` is its identity on the wire (``/mcp/<path>``, the OAuth
audience), and the owner may delete a profile and later create a new one
under the same path. Everything given to the deleted one — an access token,
an OAuth sign-in, a credential grant — must not reach the new one (SPEC-705
"Grants"). Cleaning up at deletion is not enough on its own: a dashboard
form loaded before the deletion still sends the old grant back, and a
token minted a moment before it still verifies by path.

So each profile path has a *generation*: a random id and the time it was
born. Creating a profile at a path begins a new generation; deleting it ends
the generation. Tokens are honoured only when issued at or after their
profile's birth (:class:`palaia_hub.oauth.verifier.ProfileAuth`), and a
credential grant to a profile stores the generation it was given to and
counts only while that generation is current
(:mod:`palaia_hub.credentials.service`).

A profile that existed before generations were recorded gets one on first
use, born at 0: everything issued for it so far stays valid. A path whose
generation ended — its profile deleted, or gone from ``config.yaml`` at a
start — is remembered as ended, so a profile that appears there again, by
any route, is born anew. The record is a small JSON file in the hub home,
written atomically, owner-only.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

FILE_NAME = "profile-generations.json"
#: The key the ended paths are kept under; never a profile path (those have
#: no leading dot).
_ENDED_KEY = ".ended"


@dataclass(frozen=True)
class Generation:
    """One generation of a profile path."""

    id: str
    #: Epoch seconds it was created; 0 for a profile older than this record.
    born: float


class ProfileGenerations:
    """The current generation of every profile path, kept in ``home``."""

    def __init__(self, home: Path | None, *, clock: Callable[[], float] = time.time) -> None:
        """``home`` ``None`` keeps the record in memory only (tests)."""
        self._file = home / FILE_NAME if home is not None else None
        self._clock = clock
        self._lock = threading.Lock()
        #: Paths whose generation ended; a profile there again is a new one.
        self._ended: set[str] = set()
        self._current: dict[str, Generation] = self._load()

    def _load(self) -> dict[str, Generation]:
        if self._file is None:
            return {}
        try:
            raw = json.loads(self._file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            # Unreadable: start over. Every existing profile then gets a
            # legacy generation again (born 0), which keeps what was issued
            # for it valid; grants carry an id that no longer matches and
            # must be given again — the safe direction.
            logger.warning("%s is unreadable; profile generations start over", self._file)
            return {}
        out: dict[str, Generation] = {}
        if isinstance(raw, dict):
            ended = raw.pop(_ENDED_KEY, [])
            if isinstance(ended, list):
                self._ended = {p for p in ended if isinstance(p, str)}
            for path, entry in raw.items():
                if (
                    isinstance(path, str)
                    and isinstance(entry, dict)
                    and isinstance(entry.get("id"), str)
                    and isinstance(entry.get("born"), int | float)
                ):
                    out[path] = Generation(id=entry["id"], born=float(entry["born"]))
        return out

    def _save(self) -> None:
        if self._file is None:
            return
        data: dict[str, object] = {
            p: {"id": g.id, "born": g.born} for p, g in sorted(self._current.items())
        }
        data[_ENDED_KEY] = sorted(self._ended)
        self._file.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self._file.parent, prefix=".profile-generations-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self._file)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def current(self, path: str) -> Generation:
        """The generation ``path`` is in, recorded as a legacy one if it has none.

        Call only for a path that is a profile now.
        """
        with self._lock:
            generation = self._current.get(path)
            if generation is None:
                # Never seen: a profile older than this record. Seen ended:
                # it came back without being created here (a hand-edited
                # config) — still a new connection, born now.
                born = self._clock() if path in self._ended else 0.0
                generation = Generation(id=secrets.token_hex(8), born=born)
                self._current[path] = generation
                self._ended.discard(path)
                self._save()
            return generation

    def begin(self, path: str) -> Generation:
        """A profile was created at ``path``: a new generation, born now."""
        with self._lock:
            generation = Generation(id=secrets.token_hex(8), born=self._clock())
            self._current[path] = generation
            self._ended.discard(path)
            self._save()
            return generation

    def end(self, path: str) -> None:
        """The profile at ``path`` was deleted: its generation is over."""
        with self._lock:
            self._current.pop(path, None)
            self._ended.add(path)
            self._save()

    def retain(self, paths: Iterable[str]) -> None:
        """Forget every path that is not a profile any more (a hand-edited config)."""
        keep = set(paths)
        with self._lock:
            gone = [p for p in self._current if p not in keep]
            for path in gone:
                del self._current[path]
                self._ended.add(path)
            if gone:
                self._save()


__all__ = ["FILE_NAME", "Generation", "ProfileGenerations"]
