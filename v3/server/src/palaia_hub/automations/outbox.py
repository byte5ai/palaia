"""The durable delivery log (SPEC-307 deliverable #1: "same outbox/delivery
discipline" as :mod:`palaia_hub.hooks.outbox` — durable, retried, never
blocking the bus).

One hub-level SQLite database, same WAL + ``synchronous=NORMAL`` posture as
:class:`palaia_hub.hooks.outbox.HookOutbox` and the same reasoning: a
delivery row commits before any action is attempted, so a crash between
"event matched" and "action executed" loses nothing — the row is still
``pending`` on the next startup.

Unlike the hooks outbox, a row here does not carry a signature (no action
kind signs anything) — instead it carries the *rendered* action payload
(the templated fields, already substituted), so a retry replays exactly
what was decided at match time rather than re-rendering against
whatever the envelope's data might be by then (there is no re-read of the
original envelope on retry).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..i18n import Text, said_text, stored_text
from ..security.files import harden_sqlite_database
from ..sqlite_columns import AddedColumn, add_missing_columns

OUTBOX_RELATIVE_PATH = "automations_outbox.sqlite3"

#: Retention for resolved rows — delivered, dead, test-fired. A pending row
#: is never pruned. The per-automation log stays a useful window into recent
#: behaviour without the file growing for the life of the hub (issue #339).
RETENTION_PER_AUTOMATION = 1000
RETENTION_MAX_AGE_SECONDS = 30 * 24 * 3600.0
#: The most rows one ``GET …/deliveries`` page returns.
MAX_PAGE = 500

#: What a delivery that was not run said before the column ``not_run`` was
#: there (issue #1436): up to 3.0.1, and in the 3.1.0 candidates up to rc9.
_WAS_NOT_RUN = (
    "automation stayed disabled for more than 7 days",
    "The automation stayed off for more than 7 days, so this was dropped.",
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    automation_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    event_name TEXT NOT NULL,
    action_kind TEXT NOT NULL,
    rendered_action TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    next_attempt_at REAL NOT NULL,
    last_error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    test INTEGER NOT NULL DEFAULT 0,
    caused_by TEXT NOT NULL DEFAULT '[]',
    attempt_state TEXT NOT NULL DEFAULT '',
    error_text TEXT NOT NULL DEFAULT '',
    not_run INTEGER NOT NULL DEFAULT 0,
    UNIQUE(automation_id, event_id)
);
CREATE INDEX IF NOT EXISTS idx_automation_deliveries_due
    ON deliveries(status, next_attempt_at);
CREATE INDEX IF NOT EXISTS idx_automation_deliveries_automation
    ON deliveries(automation_id, status);
"""

_ADDED_COLUMNS: tuple[AddedColumn, ...] = (
    ("deliveries", "caused_by", "TEXT NOT NULL DEFAULT '[]'"),  # before rc19
    ("deliveries", "attempt_state", "TEXT NOT NULL DEFAULT ''"),  # before rc23
    ("deliveries", "error_text", "TEXT NOT NULL DEFAULT ''"),  # before 3.1.0
    # Beside ``dead``, not a status of its own on disk: 3.0.1 answers a status
    # it does not know with an error, and going back to it must work.
    ("deliveries", "not_run", "INTEGER NOT NULL DEFAULT 0"),  # before 3.1.0
)


@dataclass(frozen=True, slots=True)
class DeliveryRow:
    """One queued/delivered/dead/test-fired delivery."""

    id: int
    automation_id: str
    event_id: str
    event_name: str
    action_kind: str
    rendered_action: dict[str, Any]
    attempts: int
    status: str
    last_error: str
    created_at: str
    test: bool
    #: The automations whose actions led to the event this row answers, in
    #: order (empty for an event nothing automated caused). The dispatcher
    #: never fires an automation on an event its own chain caused.
    caused_by: tuple[str, ...] = ()
    #: Where the attempt under way stands (issue #1153): ``""`` none,
    #: ``sending`` handed to the action right now, ``interrupted`` the hub
    #: stopped while it was being handed over, so it may have arrived.
    attempt_state: str = ""


def _row_to_delivery(row: sqlite3.Row) -> DeliveryRow:
    status = str(row["status"])
    if status == "dead" and row["not_run"]:
        status = "not_run"
    return DeliveryRow(
        id=int(row["id"]),
        automation_id=str(row["automation_id"]),
        event_id=str(row["event_id"]),
        event_name=str(row["event_name"]),
        action_kind=str(row["action_kind"]),
        rendered_action=json.loads(row["rendered_action"]),
        attempts=int(row["attempts"]),
        status=status,
        last_error=said_text(str(row["last_error"]), row["error_text"]),
        created_at=str(row["created_at"]),
        test=bool(row["test"]),
        caused_by=tuple(str(item) for item in json.loads(row["caused_by"] or "[]")),
        attempt_state=str(row["attempt_state"] or ""),
    )


def _kept(error: str | Text) -> tuple[str, str]:
    """The columns ``last_error`` and ``error_text`` for ``error``."""
    words, stored = stored_text(error)
    return words, stored or ""


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True, slots=True)
class PendingDelivery:
    """One delivery to queue — the arguments of :meth:`AutomationOutbox.enqueue`."""

    automation_id: str
    event_id: str
    event_name: str
    action_kind: str
    rendered_action: dict[str, Any]
    caused_by: tuple[str, ...] = ()


class AutomationOutbox:
    """The durable delivery queue + log: one connection, one lock, WAL."""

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
        # SPEC-502: same reasoning as the hooks outbox — queued rows hold
        # rendered action payloads. Owner-only, siblings included.
        harden_sqlite_database(self.path)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
        harden_sqlite_database(self.path)

    # ------------------------------------------------------------- mutations

    def enqueue(
        self,
        *,
        automation_id: str,
        event_id: str,
        event_name: str,
        action_kind: str,
        rendered_action: dict[str, Any],
    ) -> None:
        """Queue one pending delivery. Idempotent per ``(automation_id, event_id)``."""
        self.enqueue_many(
            [
                PendingDelivery(
                    automation_id=automation_id,
                    event_id=event_id,
                    event_name=event_name,
                    action_kind=action_kind,
                    rendered_action=rendered_action,
                )
            ]
        )

    def enqueue_many(self, pending: Sequence[PendingDelivery]) -> None:
        """Queue several deliveries in one transaction (issue #396): the bus
        fans events out synchronously on the event loop, so one event that
        matches several automations used to cost one fsync per match."""
        if not pending:
            return
        now = time.time()
        created = _now_iso()
        with self._lock:
            self._conn.executemany(
                "INSERT INTO deliveries "
                "(automation_id, event_id, event_name, action_kind, rendered_action, "
                "next_attempt_at, created_at, caused_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(automation_id, event_id) DO NOTHING",
                [
                    (
                        item.automation_id,
                        item.event_id,
                        item.event_name,
                        item.action_kind,
                        json.dumps(item.rendered_action),
                        now,
                        created,
                        json.dumps(list(item.caused_by)),
                    )
                    for item in pending
                ],
            )
            self._conn.commit()

    def record_resolved(
        self,
        *,
        automation_id: str,
        event_id: str,
        event_name: str,
        action_kind: str,
        rendered_action: dict[str, Any],
        status: str,
        last_error: str | Text,
        test: bool,
    ) -> DeliveryRow:
        """Insert one already-resolved row (used by test-fire, which runs
        synchronously rather than going through the pending queue)."""
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO deliveries "
                "(automation_id, event_id, event_name, action_kind, rendered_action, "
                "attempts, status, next_attempt_at, last_error, error_text, created_at, test) "
                "VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?)",
                (
                    automation_id,
                    event_id,
                    event_name,
                    action_kind,
                    json.dumps(rendered_action),
                    status,
                    time.time(),
                    *_kept(last_error),
                    _now_iso(),
                    1 if test else 0,
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM deliveries WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
        return _row_to_delivery(row)

    def claim_due(self, *, limit: int = 20) -> list[DeliveryRow]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM deliveries WHERE status = 'pending' AND next_attempt_at <= ? "
                "ORDER BY id LIMIT ?",
                (time.time(), limit),
            ).fetchall()
        return [_row_to_delivery(row) for row in rows]

    def mark_sending(self, row_id: int, *, rendered_action: dict[str, Any] | None = None) -> None:
        """Record, durably and before anything is sent, that an attempt is
        being handed over now (issue #1153): a stop before its outcome is
        written leaves the row ``interrupted`` (:meth:`recover_interrupted`)
        instead of looking as if nothing had been tried.

        ``rendered_action`` replaces the row's payload in the same commit:
        a row an earlier version queued without everything its request is
        made of, so that every attempt sends the same (issues #1258, #1260)."""
        with self._lock:
            if rendered_action is not None:
                self._conn.execute(
                    "UPDATE deliveries SET rendered_action = ? WHERE id = ?",
                    (json.dumps(rendered_action), row_id),
                )
            self._conn.execute(
                "UPDATE deliveries SET attempt_state = 'sending' WHERE id = ?", (row_id,)
            )
            self._conn.commit()

    def mark_interrupted(self, row_id: int) -> None:
        """An attempt whose outcome could not be written: it may have arrived."""
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET attempt_state = 'interrupted' WHERE id = ?", (row_id,)
            )
            self._conn.commit()

    def recover_interrupted(self) -> int:
        """At the delivery worker's start: attempts a stopped hub left
        ``sending`` become ``interrupted`` (they may have arrived); how many."""
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE deliveries SET attempt_state = 'interrupted' "
                "WHERE attempt_state = 'sending' AND status = 'pending'"
            )
            self._conn.commit()
            return int(cursor.rowcount or 0)

    def mark_delivered(self, row_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET status = 'delivered', last_error = '', error_text = '', "
                "attempt_state = '' WHERE id = ?",
                (row_id,),
            )
            self._conn.commit()

    def mark_retry(self, row_id: int, *, delay_seconds: float, error: str | Text) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET attempts = attempts + 1, "
                "next_attempt_at = ?, last_error = ?, error_text = ?, attempt_state = '' "
                "WHERE id = ?",
                (time.time() + delay_seconds, *_kept(error), row_id),
            )
            self._conn.commit()

    def defer(self, row_id: int, *, delay_seconds: float, note: str | Text) -> None:
        """Look at a pending row again later *without* counting an attempt
        (issue #367) — nothing was tried, the automation is merely disabled,
        or the receiver did not take it. An ``interrupted`` mark stays: the
        earlier attempt may still have arrived."""
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET next_attempt_at = ?, last_error = ?, error_text = ?, "
                "attempt_state = CASE WHEN attempt_state = 'sending' THEN '' "
                "ELSE attempt_state END WHERE id = ?",
                (time.time() + delay_seconds, *_kept(note), row_id),
            )
            self._conn.commit()

    def mark_dead(self, row_id: int, *, error: str | Text) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET attempts = attempts + 1, "
                "status = 'dead', last_error = ?, error_text = ?, attempt_state = '' WHERE id = ?",
                (*_kept(error), row_id),
            )
            self._conn.commit()

    def mark_not_run(self, row_id: int, *, error: str | Text) -> None:
        """Resolve a row nothing was tried for, because its automation was
        removed or stayed off (issue #1436): no failure of the automation."""
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET status = 'dead', not_run = 1, last_error = ?, "
                "error_text = ?, attempt_state = '' WHERE id = ?",
                (*_kept(error), row_id),
            )
            self._conn.commit()

    def mark_unclear(self, row_id: int, *, error: str | Text) -> None:
        """Resolve a row whose interrupted attempt may have arrived at a
        receiver that would act twice on a second one (issue #1153): it is
        not sent again, and the log says the delivery is unclear."""
        with self._lock:
            self._conn.execute(
                "UPDATE deliveries SET attempts = attempts + 1, "
                "status = 'unclear', last_error = ?, error_text = ?, attempt_state = '' "
                "WHERE id = ?",
                (*_kept(error), row_id),
            )
            self._conn.commit()

    def prune(
        self,
        *,
        keep_per_automation: int = RETENTION_PER_AUTOMATION,
        max_age_seconds: float = RETENTION_MAX_AGE_SECONDS,
        now: float | None = None,
    ) -> int:
        """Delete resolved rows past retention; return how many went.

        Two bounds, either is enough: rows older than ``max_age_seconds``,
        and per automation everything beyond the newest ``keep_per_automation``
        resolved rows. ``pending`` rows are never touched — they are work
        still owed, not history.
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
                "SELECT automation_id FROM deliveries WHERE status != 'pending' "
                "GROUP BY automation_id HAVING COUNT(*) > ?",
                (keep_per_automation,),
            ).fetchall()
            for row in crowded:
                cursor = self._conn.execute(
                    "DELETE FROM deliveries WHERE automation_id = ? AND status != 'pending' "
                    "AND id NOT IN (SELECT id FROM deliveries WHERE automation_id = ? "
                    "AND status != 'pending' ORDER BY id DESC LIMIT ?)",
                    (row["automation_id"], row["automation_id"], keep_per_automation),
                )
                removed += int(cursor.rowcount or 0)
            self._conn.commit()
        return removed

    # ----------------------------------------------------------------- queries

    def list_for_automation(
        self, automation_id: str, *, limit: int = 100, before_id: int | None = None
    ) -> list[DeliveryRow]:
        """Newest first, one page: at most ``limit`` rows, older than
        ``before_id`` when given (pass the last id of the previous page)."""
        limit = max(1, min(int(limit), MAX_PAGE))
        with self._lock:
            if before_id is None:
                rows = self._conn.execute(
                    "SELECT * FROM deliveries WHERE automation_id = ? ORDER BY id DESC LIMIT ?",
                    (automation_id, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM deliveries WHERE automation_id = ? AND id < ? "
                    "ORDER BY id DESC LIMIT ?",
                    (automation_id, before_id, limit),
                ).fetchall()
        return [_row_to_delivery(row) for row in rows]

    def failure_of(self, automation_id: str) -> str | None:
        """Why the newest finished delivery did not work, or ``None`` when it
        did (issue #1389). A failed test marks nothing, a successful one
        clears the mark: that is how a repair is tried."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM deliveries WHERE automation_id = ? AND (status = 'delivered' "
                "OR (status IN ('dead', 'unclear') AND test = 0 AND not_run = 0)) "
                "ORDER BY id DESC LIMIT 1",
                (automation_id,),
            ).fetchone()
        if row is None or row["status"] == "delivered":
            return None
        return _row_to_delivery(row).last_error

    def count_recent(self, automation_id: str, *, window_seconds: float) -> int:
        """Rows created for ``automation_id`` within the last ``window_seconds``
        (the dispatcher's per-automation rate limit, issue #338)."""
        cutoff = (
            datetime.fromtimestamp(time.time() - window_seconds, UTC)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
        )
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM deliveries WHERE automation_id = ? AND created_at >= ?",
                (automation_id, cutoff),
            ).fetchone()
        return int(row["n"])

    def pending_keys(self) -> list[tuple[str, str]]:
        """``(automation_id, event_id)`` of every row that may still be sent."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT automation_id, event_id FROM deliveries WHERE status = 'pending'"
            ).fetchall()
        return [(str(row["automation_id"]), str(row["event_id"])) for row in rows]

    def count_pending(self, automation_id: str | None = None) -> int:
        with self._lock:
            if automation_id is None:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS n FROM deliveries WHERE status = 'pending'"
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS n FROM deliveries WHERE status = 'pending' "
                    "AND automation_id = ?",
                    (automation_id,),
                ).fetchone()
        return int(row["n"])

    def all_rows(self) -> Sequence[DeliveryRow]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM deliveries ORDER BY id").fetchall()
        return [_row_to_delivery(row) for row in rows]


__all__ = [
    "MAX_PAGE",
    "OUTBOX_RELATIVE_PATH",
    "RETENTION_MAX_AGE_SECONDS",
    "RETENTION_PER_AUTOMATION",
    "AutomationOutbox",
    "DeliveryRow",
]
