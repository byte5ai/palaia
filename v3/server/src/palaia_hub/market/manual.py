"""Manual marketplace entries (SPEC-303 deliverable #3): the third source.

A REST-created entry, same :class:`~palaia_hub.market.models.MarketEntry`
shape as the other two sources, always ``verified=False`` and
``provenance="manual"`` — a human typed this in, palaia never vouches for
it. Stored in a small SQLite table, one row per entry, mirroring the
style of :mod:`palaia_hub.stash.store`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
from collections.abc import Sequence
from pathlib import Path

from ..config import palaia_home
from ..security.files import harden_sqlite_database
from .models import ManualEntryCreate, MarketEntry, SourceLocator, is_abolished_entry

logger = logging.getLogger("palaia_hub.market.manual")

DB_RELATIVE_PATH = "market_manual.sqlite3"

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS manual_entries (
    id TEXT PRIMARY KEY,
    entry_json TEXT NOT NULL
);
"""


class ManualEntryError(RuntimeError):
    """A manual-entry request was rejected (e.g. a duplicate id)."""


class ManualEntryChanged(ManualEntryError):
    """The entry under this id is not the one the caller was shown."""


class ListedIdError(ManualEntryError):
    """The id belongs to an entry of palaia's catalog or the configured index
    (owner decision 2026-12-23): an entry added by hand cannot take it."""

    def __init__(self, entry_id: str, *, listed_by: str) -> None:
        super().__init__(f"the id {entry_id!r} is already listed ({listed_by})")
        self.entry_id = entry_id
        #: ``official`` or ``curated``.
        self.listed_by = listed_by


#: Ids of abolished rows already logged in this process: the rows are read
#: on every marketplace request (#913).
_REPORTED: set[object] = set()


def _revision(entry_json: str) -> str:
    """Names exactly this content of a row: an id can be used again."""
    return hashlib.sha256(entry_json.encode("utf-8")).hexdigest()[:32]


def _row_to_entry(entry_json: str) -> MarketEntry | None:
    raw = json.loads(entry_json)
    # A row added under rc15 may point at a registry listing (``registry_ref``,
    # abolished since rc16). It stays on disk but is no longer listed, and its
    # id is answered like any id the marketplace does not offer.
    if is_abolished_entry(raw):
        if raw.get("id") in _REPORTED:
            return None
        _REPORTED.add(raw.get("id"))
        logger.warning(
            "manual add-on entry %r points at the public MCP registry, which palaia no "
            "longer offers; it is not listed",
            raw.get("id"),
        )
        return None
    return MarketEntry(
        id=raw["id"],
        name=raw["name"],
        one_liner=raw["one_liner"],
        kind=raw["kind"],
        source=SourceLocator(**raw["source"]),
        config_schema=raw.get("config_schema"),
        permissions=list(raw.get("permissions", [])),
        container=raw.get("container"),
        maintainer=raw["maintainer"],
        verified=False,
        provenance="manual",
    )


class ManualEntryStore:
    """SQLite-backed CRUD for the manual source."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (palaia_home() / DB_RELATIVE_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA_SQL)
            self._conn.commit()
        # SPEC-502: a manually added entry names an internal server and the
        # locator to reach it. Owner-only, siblings included.
        harden_sqlite_database(self.db_path)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
        harden_sqlite_database(self.db_path)

    def add(self, payload: ManualEntryCreate) -> MarketEntry:
        entry_dict = payload.model_dump(mode="json")
        container = entry_dict.get("container")
        if container is not None and container.get("memory_mb") is None:
            # A palaia from before #1351 refuses the field, and with it the
            # whole list, after the owner went back to it.
            container.pop("memory_mb", None)
        with self._lock:
            existing = self._conn.execute(
                "SELECT entry_json FROM manual_entries WHERE id = ?", (payload.id,)
            ).fetchone()
            # An abolished rc15 row is answered as "no such entry", so adding
            # the server again by its address under the same id replaces it.
            if existing is not None and not is_abolished_entry(json.loads(existing["entry_json"])):
                raise ManualEntryError(f"a manual entry with id {payload.id!r} already exists")
            self._conn.execute(
                "INSERT OR REPLACE INTO manual_entries (id, entry_json) VALUES (?, ?)",
                (payload.id, json.dumps(entry_dict)),
            )
            self._conn.commit()
        entry = _row_to_entry(json.dumps(entry_dict))
        assert entry is not None  # ManualEntryCreate admits no abolished locator
        return entry

    def get(self, entry_id: str) -> MarketEntry | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT entry_json FROM manual_entries WHERE id = ?", (entry_id,)
            ).fetchone()
        return _row_to_entry(row["entry_json"]) if row is not None else None

    def list(self) -> list[MarketEntry]:
        return [entry for entry, _revision in self.list_revisions()]

    def list_revisions(self) -> Sequence[tuple[MarketEntry, str]]:
        """Every entry with the revision :meth:`remove` takes."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT entry_json FROM manual_entries ORDER BY id"
            ).fetchall()
        found = ((_row_to_entry(row["entry_json"]), row["entry_json"]) for row in rows)
        return [(entry, _revision(raw)) for entry, raw in found if entry is not None]

    def remove(self, entry_id: str, *, revision: str | None) -> bool:
        """Remove the entry ``revision`` names; ``False`` when there is none
        under this id. Raises :class:`ManualEntryChanged` when the entry under
        it is another one by now."""
        with self._lock:
            row = self._conn.execute(
                "SELECT entry_json FROM manual_entries WHERE id = ?", (entry_id,)
            ).fetchone()
            if row is None or is_abolished_entry(json.loads(row["entry_json"])):
                return False
            if revision != _revision(row["entry_json"]):
                raise ManualEntryChanged(f"the manual entry {entry_id!r} changed")
            self._conn.execute("DELETE FROM manual_entries WHERE id = ?", (entry_id,))
            self._conn.commit()
        return True


__all__ = [
    "DB_RELATIVE_PATH",
    "ListedIdError",
    "ManualEntryChanged",
    "ManualEntryError",
    "ManualEntryStore",
]
