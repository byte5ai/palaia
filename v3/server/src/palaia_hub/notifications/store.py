"""The notification store: a small, durable SQLite log backing the
dashboard's notification bell (SPEC-307 deliverable #1).

Same WAL posture as :mod:`palaia_hub.hooks.outbox` /
:mod:`palaia_hub.automations.outbox` for the same reason: a notification
must survive a hub restart between "the automation fired" and "the person
opened the dashboard next". Capped at :data:`MAX_NOTIFICATIONS` — a
notification center is a recent-activity feed, not an archive; the oldest
entries are trimmed on insert once the cap is exceeded.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Collection
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from .. import taken_deliveries
from ..i18n import Text, text_from_json
from ..security.files import harden_sqlite_database
from ..sqlite_columns import AddedColumn, add_missing_columns
from .models import NotificationRecord

NOTIFICATIONS_RELATIVE_PATH = "notifications.sqlite3"

#: A notification center is a recent-activity feed, not an archive.
MAX_NOTIFICATIONS = 500

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    read INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_notifications_read ON notifications(read);
"""

#: ``title_text``/``body_text``: a translatable text in its stored form
#: (:meth:`~palaia_hub.i18n.Text.to_json`), said in the language of the
#: request that lists it; ``title``/``body`` hold its English words.
_ADDED_COLUMNS: tuple[AddedColumn, ...] = (
    ("notifications", "link", "TEXT"),
    ("notifications", "title_text", "TEXT"),
    ("notifications", "body_text", "TEXT"),
)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _stored(text: str | Text) -> tuple[str, str | None]:
    """``text`` as English words and, when translatable, its stored form."""
    if isinstance(text, Text):
        return text.render("en"), json.dumps(text.to_json())
    return text, None


def _said(words: str, stored: str | None) -> str:
    """The text in the current language; its English words when this palaia
    no longer knows it."""
    if stored is None:
        return words
    try:
        text = text_from_json(json.loads(stored))
    except ValueError:
        return words
    return words if text is None else str(text)


def _row_to_record(row: sqlite3.Row) -> NotificationRecord:
    return NotificationRecord(
        id=int(row["id"]),
        title=_said(str(row["title"]), row["title_text"]),
        body=_said(str(row["body"]), row["body_text"]),
        source=str(row["source"]),
        created_at=str(row["created_at"]),
        read=bool(row["read"]),
        link=row["link"],
    )


class NotificationStore:
    """Create, list, mark-read, and count notifications."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.executescript(_SCHEMA_SQL + taken_deliveries.SCHEMA_SQL)
        add_missing_columns(self._conn, _ADDED_COLUMNS)
        self._conn.commit()
        # SPEC-502: notification bodies quote whatever triggered them, which
        # can be a note title or an automation payload. Owner-only, siblings
        # included.
        harden_sqlite_database(self.path)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
        harden_sqlite_database(self.path)

    def create(
        self,
        *,
        title: str | Text,
        body: str | Text = "",
        source: str = "",
        link: str | None = None,
    ) -> NotificationRecord:
        """Post an entry. A :class:`~palaia_hub.i18n.Text` is said in the
        language of whoever lists it; ``link`` is a dashboard path."""
        with self._lock, self._conn:
            row = self._insert_locked(title, body, source, link)
        return _row_to_record(row)

    def create_once(
        self, *, delivery: str, title: str, body: str = "", source: str = ""
    ) -> NotificationRecord | None:
        """:meth:`create`, once per ``delivery`` (an automation's durable id
        for it); ``None`` when that delivery was posted before. The entry and
        its receipt are one transaction."""
        with self._lock, self._conn:
            if not taken_deliveries.take(self._conn, delivery, time.time()):
                return None
            row = self._insert_locked(title, body, source)
        return _row_to_record(row)

    def forget_deliveries(self, keep: Collection[str]) -> int:
        """Drop the old receipts except those of the deliveries in ``keep``,
        which the outbox can still send again; how many went."""
        before = time.time() - taken_deliveries.RETENTION_SECONDS
        with self._lock, self._conn:
            return taken_deliveries.forget(self._conn, before=before, keep=keep)

    def _insert_locked(
        self, title: str | Text, body: str | Text, source: str, link: str | None = None
    ) -> sqlite3.Row:
        title_words, title_text = _stored(title)
        body_words, body_text = _stored(body)
        cursor = self._conn.execute(
            "INSERT INTO notifications "
            "(title, body, source, created_at, link, title_text, body_text) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (title_words, body_words, source, _now_iso(), link, title_text, body_text),
        )
        self._conn.execute(
            "DELETE FROM notifications WHERE id IN ("
            "SELECT id FROM notifications ORDER BY id DESC "
            "LIMIT -1 OFFSET ?)",
            (MAX_NOTIFICATIONS,),
        )
        row = self._conn.execute(
            "SELECT * FROM notifications WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return cast("sqlite3.Row", row)

    def list(self, *, unread_only: bool = False, limit: int = 100) -> list[NotificationRecord]:
        with self._lock:
            if unread_only:
                rows = self._conn.execute(
                    "SELECT * FROM notifications WHERE read = 0 ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
        return [_row_to_record(row) for row in rows]

    def unread_count(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM notifications WHERE read = 0"
            ).fetchone()
        return int(row["n"])

    def mark_read(self, notification_id: int) -> NotificationRecord | None:
        with self._lock:
            self._conn.execute("UPDATE notifications SET read = 1 WHERE id = ?", (notification_id,))
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM notifications WHERE id = ?", (notification_id,)
            ).fetchone()
        return _row_to_record(row) if row is not None else None

    def mark_all_read(self) -> None:
        with self._lock:
            self._conn.execute("UPDATE notifications SET read = 1 WHERE read = 0")
            self._conn.commit()


__all__ = ["MAX_NOTIFICATIONS", "NOTIFICATIONS_RELATIVE_PATH", "NotificationStore"]
