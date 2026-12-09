"""The admin journal: every call of an admin tool, kept for the owner (SPEC-703).

Principle 6: "Every admin tool call (who, which connection, which tool,
arguments without secrets, outcome) goes to an admin journal shown in the
dashboard (Settings › Activity) and to the event bus (``admin.action``)."

A small SQLite log next to the other hub stores, capped at
:data:`MAX_ENTRIES` (a record of recent administration, not an archive),
owner-only on disk like every store that quotes what a client sent.

Arguments are stored only after :func:`redact` ran over them: the tool's
declared secret arguments are replaced by a marker, and so is any string
that equals — or contains — a secret this hub stores (the caller hands the
values in; this module never reads the secret store itself).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from ..security.files import harden_sqlite_database

JOURNAL_RELATIVE_PATH = "admin_journal.sqlite3"

#: How many entries the journal keeps; the oldest go first.
MAX_ENTRIES = 2000

#: What a hidden value reads as, in the journal and in tool answers.
HIDDEN = "[hidden]"

#: A stored secret shorter than this is not searched for inside longer text:
#: it would hide ordinary words. It is still hidden where it is a whole value.
MIN_SCANNED_SECRET = 6

Outcome = Literal["done", "preview", "failed"]

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS admin_journal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    tool TEXT NOT NULL,
    connection TEXT NOT NULL,
    arguments TEXT NOT NULL,
    outcome TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT ''
);
"""


class JournalEntry(BaseModel):
    """One admin tool call, as the dashboard shows it."""

    model_config = ConfigDict(extra="forbid")

    id: int
    #: ISO 8601, UTC.
    at: str
    tool: str
    #: Which connection called: kind, id, name, tool set, whether through the
    #: public tunnel (:class:`palaia_hub.admin.guard.AdminCaller`).
    connection: dict[str, Any]
    #: The arguments, secrets hidden.
    arguments: dict[str, Any]
    #: ``done``: it ran; ``preview``: described, nothing changed; ``failed``:
    #: refused or went wrong (``message`` says why).
    outcome: Outcome
    message: str


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def redact(
    value: Any,
    *,
    secret_keys: Iterable[str] = (),
    secret_values: Iterable[str] = (),
) -> Any:
    """``value`` with secrets replaced by :data:`HIDDEN`, recursively.

    ``secret_keys``: mapping keys whose value is hidden whatever it is (a
    tool's declared secret arguments). ``secret_values``: stored secrets;
    a string equal to one is hidden, and so is one that contains one of
    :data:`MIN_SCANNED_SECRET` characters or more.
    """
    keys = frozenset(secret_keys)
    values = [v for v in secret_values if v]
    return _redact(value, keys, values)


def _redact(value: Any, keys: frozenset[str], values: list[str]) -> Any:
    if isinstance(value, Mapping):
        return {
            str(k): (HIDDEN if str(k) in keys and v not in (None, "") else _redact(v, keys, values))
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [_redact(item, keys, values) for item in value]
    if isinstance(value, str):
        for secret in values:
            if value == secret or (len(secret) >= MIN_SCANNED_SECRET and secret in value):
                return HIDDEN
    return value


class AdminJournal:
    """Append and list admin tool calls."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.executescript(_SCHEMA_SQL)
        self._conn.commit()
        harden_sqlite_database(self.path)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
        harden_sqlite_database(self.path)

    def record(
        self,
        *,
        tool: str,
        connection: Mapping[str, Any],
        arguments: Mapping[str, Any],
        outcome: Outcome,
        message: str = "",
    ) -> JournalEntry:
        """Append one entry. ``arguments`` must already be redacted."""
        at = _now_iso()
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO admin_journal(at, tool, connection, arguments, outcome, message) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    at,
                    tool,
                    json.dumps(dict(connection), default=str),
                    json.dumps(dict(arguments), default=str),
                    outcome,
                    message,
                ),
            )
            entry_id = int(cursor.lastrowid or 0)
            self._conn.execute("DELETE FROM admin_journal WHERE id <= ?", (entry_id - MAX_ENTRIES,))
            self._conn.commit()
        return JournalEntry(
            id=entry_id,
            at=at,
            tool=tool,
            connection=dict(connection),
            arguments=json.loads(json.dumps(dict(arguments), default=str)),
            outcome=outcome,
            message=message,
        )

    def entries(self, *, limit: int = 100, before: int | None = None) -> list[JournalEntry]:
        """The newest entries first; ``before`` pages back from an entry id."""
        with self._lock:
            if before is None:
                rows = self._conn.execute(
                    "SELECT * FROM admin_journal ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM admin_journal WHERE id < ? ORDER BY id DESC LIMIT ?",
                    (before, limit),
                ).fetchall()
        return [
            JournalEntry(
                id=int(row["id"]),
                at=str(row["at"]),
                tool=str(row["tool"]),
                connection=json.loads(str(row["connection"])),
                arguments=json.loads(str(row["arguments"])),
                outcome=row["outcome"],
                message=str(row["message"]),
            )
            for row in rows
        ]


__all__ = [
    "HIDDEN",
    "JOURNAL_RELATIVE_PATH",
    "MAX_ENTRIES",
    "AdminJournal",
    "JournalEntry",
    "Outcome",
    "redact",
]
