"""The durable delivery outbox (SPEC-201 deliverable #2).

A hub-level SQLite database (one file, not per-vault like
:mod:`palaia_hub.index.db` — a webhook delivery concerns the hub, not one
vault's search index) recording every queued webhook delivery. Enqueuing a
delivery and committing the SQLite row happen before the HTTP call is ever
attempted, so a hub crash or restart between "event happened" and
"delivery succeeded" loses nothing — the row is still ``pending`` on the
next startup and the delivery worker picks it back up (SPEC-201 acceptance:
"restart loses no queued outbox deliveries").

WAL + ``synchronous=NORMAL`` — the same durability posture
:mod:`palaia_hub.index.db` uses for the same reason: durable across a
process crash/restart, which is what this SPEC's acceptance criterion
tests, without paying for the extra fsync ``FULL`` costs against a
crash class (bare-metal power loss) nothing here is verified against.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ..i18n import Text, said_text, stored_text
from ..security.files import harden_sqlite_database
from ..sqlite_columns import AddedColumn, add_missing_columns

OUTBOX_RELATIVE_PATH = "hooks_outbox.sqlite3"

#: Retention for resolved rows (delivered or dead). Pending rows are never
#: pruned. Same reasoning as the automations outbox (issue #339).
RETENTION_PER_HOOK = 1000
RETENTION_MAX_AGE_SECONDS = 30 * 24 * 3600.0
#: The most rows one dead-letter listing returns.
MAX_PAGE = 500

#: ``not_run``: the address was removed or switched off before the event was
#: sent. That is no failure of the address (issue #1436).
DeliveryStatus = str  # "pending" | "delivered" | "dead" | "not_run"

#: What such an ending said before the column ``not_run`` was there: up to
#: 3.0.1, and in the 3.1.0 candidates up to rc9.
_WAS_NOT_RUN = (
    "hook was removed or disabled",
    "The address was removed or switched off before this event was sent.",
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hook_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    event_name TEXT NOT NULL,
    payload BLOB NOT NULL,
    signature TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    next_attempt_at REAL NOT NULL,
    last_error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    not_run INTEGER NOT NULL DEFAULT 0,
    UNIQUE(hook_id, event_id)
);
CREATE INDEX IF NOT EXISTS idx_deliveries_due
    ON deliveries(status, next_attempt_at);
CREATE INDEX IF NOT EXISTS idx_deliveries_hook
    ON deliveries(hook_id, status);
"""

_ADDED_COLUMNS: tuple[AddedColumn, ...] = (
    ("deliveries", "error_text", "TEXT NOT NULL DEFAULT ''"),  # before 3.1.0
    # Beside ``dead``, not a status of its own on disk: 3.0.1 lists only
    # ``dead`` ones, and going back to it must lose none.
    ("deliveries", "not_run", "INTEGER NOT NULL DEFAULT 0"),  # before 3.1.0
)


@dataclass(frozen=True, slots=True)
class OutboxRow:
    """One queued, delivered, dead-lettered or not run delivery."""

    id: int
    hook_id: str
    event_id: str
    event_name: str
    payload: bytes
    signature: str
    attempts: int
    status: str
    last_error: str
    created_at: str


def _row_to_outbox_row(row: sqlite3.Row) -> OutboxRow:
    status = str(row["status"])
    if status == "dead" and row["not_run"]:
        status = "not_run"
    return OutboxRow(
        id=int(row["id"]),
        hook_id=str(row["hook_id"]),
        event_id=str(row["event_id"]),
        event_name=str(row["event_name"]),
        payload=bytes(row["payload"]),
        signature=str(row["signature"]),
        attempts=int(row["attempts"]),
        status=status,
        last_error=said_text(str(row["last_error"]), row["error_text"]),
        created_at=str(row["created_at"]),
    )


class HookOutbox:
    """The durable delivery queue: one connection, one lock, guarded by WAL."""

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
        add_missing_columns(self._conn, _ADDED_COLUMNS)
        self._conn.execute(
            "UPDATE deliveries SET not_run = 1 "
            "WHERE status = 'dead' AND not_run = 0 AND last_error IN (?, ?)",
            _WAS_NOT_RUN,
        )
        self._conn.commit()
        # SPEC-502: queued payloads carry the event bodies a webhook will
        # receive, and each row's signature is computed from a hook secret.
        # Owner-only, write-ahead siblings included.
        harden_sqlite_database(self.path)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
        harden_sqlite_database(self.path)

    # ------------------------------------------------------------- mutations

    def enqueue(
        self,
        *,
        hook_id: str,
        event_id: str,
        event_name: str,
        payload: bytes,
        signature: str,
    ) -> None:
        """Queue one delivery. Idempotent per ``(hook_id, event_id)``: enqueuing
        the same event for the same hook twice (e.g. a subscriber re-notified
        after a restart) is a no-op, not a duplicate delivery."""
        with self._lock:
            self._conn.execute(
                "INSERT INTO deliveries "
                "(hook_id, event_id, event_name, payload, signature, next_attempt_at, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(hook_id, event_id) DO NOTHING",
                (hook_id, event_id, event_name, payload, signature, time.time(), _now_iso()),
            )
            self._conn.commit()

    def claim_due(self, *, limit: int = 20) -> list[OutboxRow]:
        """Rows ready to attempt now, oldest first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM deliveries WHERE status = 'pending' AND next_attempt_at <= ? "
                "ORDER BY id LIMIT ?",
                (time.time(), limit),
            ).fetchall()
        return [_row_to_outbox_row(row) for row in rows]

    def mark_delivered(self, row_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET status = 'delivered', last_error = '', error_text = '' "
                "WHERE id = ?",
                (row_id,),
            )
            self._conn.commit()

    def mark_retry(self, row_id: int, *, delay_seconds: float, error: str | Text) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET attempts = attempts + 1, "
                "next_attempt_at = ?, last_error = ?, error_text = ? WHERE id = ?",
                (time.time() + delay_seconds, *_kept(error), row_id),
            )
            self._conn.commit()

    def mark_dead(self, row_id: int, *, error: str | Text) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET attempts = attempts + 1, "
                "status = 'dead', not_run = 0, last_error = ?, error_text = ? WHERE id = ?",
                (*_kept(error), row_id),
            )
            self._conn.commit()

    def mark_not_run(self, row_id: int, *, reason: str | Text) -> None:
        """End a row nothing was tried for: the address is off or gone."""
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET status = 'dead', not_run = 1, last_error = ?, "
                "error_text = ? WHERE id = ?",
                (*_kept(reason), row_id),
            )
            self._conn.commit()

    def prune(
        self,
        *,
        keep_per_hook: int = RETENTION_PER_HOOK,
        max_age_seconds: float = RETENTION_MAX_AGE_SECONDS,
        now: float | None = None,
    ) -> int:
        """Delete resolved rows past retention; return how many went.

        Rows older than ``max_age_seconds``, and per hook everything beyond
        the newest ``keep_per_hook`` resolved rows. ``pending`` rows are work
        still owed and are never touched.
        """
        current = time.time() if now is None else now
        cutoff = (
            datetime.fromtimestamp(current - max_age_seconds, UTC)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
        )
        removed = 0
        with self._lock:
            cursor = self._conn.execute(
                "DELETE FROM deliveries WHERE status != 'pending' AND created_at < ?",
                (cutoff,),
            )
            removed += int(cursor.rowcount or 0)
            crowded = self._conn.execute(
                "SELECT hook_id FROM deliveries WHERE status != 'pending' "
                "GROUP BY hook_id HAVING COUNT(*) > ?",
                (keep_per_hook,),
            ).fetchall()
            for row in crowded:
                cursor = self._conn.execute(
                    "DELETE FROM deliveries WHERE hook_id = ? AND status != 'pending' "
                    "AND id NOT IN (SELECT id FROM deliveries WHERE hook_id = ? "
                    "AND status != 'pending' ORDER BY id DESC LIMIT ?)",
                    (row["hook_id"], row["hook_id"], keep_per_hook),
                )
                removed += int(cursor.rowcount or 0)
            self._conn.commit()
        return removed

    # ----------------------------------------------------------------- queries

    def list_dead_letters(self, hook_id: str | None = None, *, limit: int = 200) -> list[OutboxRow]:
        """The events palaia dropped, after its attempts or because the address
        was off, newest first, at most ``limit`` of them."""
        limit = max(1, min(int(limit), MAX_PAGE))
        with self._lock:
            if hook_id is None:
                rows = self._conn.execute(
                    "SELECT * FROM deliveries WHERE status = 'dead' ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM deliveries WHERE status = 'dead' AND hook_id = ? "
                    "ORDER BY id DESC LIMIT ?",
                    (hook_id, limit),
                ).fetchall()
        return [_row_to_outbox_row(row) for row in rows]

    def failure_of(self, hook_id: str) -> str | None:
        """Why the newest delivery palaia tried did not arrive, or ``None``
        when it did (issue #1389)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM deliveries WHERE hook_id = ? AND status IN ('delivered', 'dead') "
                "AND NOT (status = 'dead' AND not_run = 1) "
                "ORDER BY id DESC LIMIT 1",
                (hook_id,),
            ).fetchone()
        if row is None or row["status"] != "dead":
            return None
        return _row_to_outbox_row(row).last_error

    def count_pending(self, hook_id: str | None = None) -> int:
        with self._lock:
            if hook_id is None:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS n FROM deliveries WHERE status = 'pending'"
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS n FROM deliveries WHERE status = 'pending' AND hook_id = ?",
                    (hook_id,),
                ).fetchone()
        return int(row["n"])

    def all_rows(self) -> Sequence[OutboxRow]:
        """Every row regardless of status — test/debug helper."""
        with self._lock:
            rows = self._conn.execute("SELECT * FROM deliveries ORDER BY id").fetchall()
        return [_row_to_outbox_row(row) for row in rows]


def _kept(error: str | Text) -> tuple[str, str]:
    """The columns ``last_error`` and ``error_text`` for ``error``."""
    words, stored = stored_text(error)
    return words, stored or ""


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


__all__ = [
    "MAX_PAGE",
    "OUTBOX_RELATIVE_PATH",
    "RETENTION_MAX_AGE_SECONDS",
    "RETENTION_PER_HOOK",
    "HookOutbox",
    "OutboxRow",
]
