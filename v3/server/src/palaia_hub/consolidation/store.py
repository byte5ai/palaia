"""Where consolidation keeps its state: one SQLite file in the hub home.

- **settings** — each memory's answer (:class:`ConsolidationSettings`). A
  memory with no row is ``unset``: that is the whole "migration of existing
  memories to unset" — nothing to migrate, the absence *is* the state.
- **runs** and **changes** — the journal, with every touched note's
  pre-image, which is what undo restores.
- **undo_steps** — how far an undo that was not finished got with each note
  (:class:`UndoStep`), so the next start finishes it. A table of its own: an
  earlier version, which does not know it, still reads the journal.
- **links_before** — which notes the links of a note led to before a change,
  so an undo can point them to where those are now. A table of its own for
  the same reason.
- **run_left** — the groups one run left as they were, with the reason: a
  part of the journal, for the person who reads it.
- **left** — groups the model left alone or whose plan failed a check, by
  their signature (paths plus checksums). Such a group is looked at again
  only once one of its notes changes, because then its signature differs.
- **seen** — the state of every note as the last run saw it (checksum and a
  normalised body hash), so the next run looks only at what changed since.
- **state** — small per-memory values (the last scheduled slot that ran,
  why runs are paused, consecutive failures).

State about the vault, not in it: the vault stays the user's notes, and the
journal note under ``meta/consolidation/`` is the readable copy.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..i18n import Text
from ..security.files import harden_sqlite_database
from ..sqlite_columns import AddedColumn, add_missing_columns
from .models import ChangeRecord, ConsolidationSettings, LeftGroup, RunCounts, RunRecord

FILENAME = "consolidation.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    vault TEXT PRIMARY KEY,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    vault TEXT NOT NULL,
    trigger TEXT NOT NULL,
    mode TEXT NOT NULL,
    state TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    model TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    counts TEXT NOT NULL DEFAULT '{}',
    error TEXT,
    memory_id TEXT
);
CREATE INDEX IF NOT EXISTS runs_by_vault ON runs (vault, started_at);
CREATE TABLE IF NOT EXISTS changes (
    run_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    data TEXT NOT NULL,
    undone_at TEXT,
    pending INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, idx)
);
CREATE TABLE IF NOT EXISTS touched (
    vault TEXT NOT NULL,
    permalink TEXT NOT NULL,
    run_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS touched_by_note ON touched (vault, permalink, created_at);
CREATE TABLE IF NOT EXISTS undo_steps (
    run_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    permalink TEXT NOT NULL,
    path TEXT NOT NULL,
    checksum TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, idx, permalink)
);
CREATE TABLE IF NOT EXISTS links_before (
    run_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    permalink TEXT NOT NULL,
    links TEXT NOT NULL,
    PRIMARY KEY (run_id, idx, permalink)
);
CREATE TABLE IF NOT EXISTS run_left (
    run_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (run_id, idx)
);
CREATE TABLE IF NOT EXISTS left_groups (
    vault TEXT NOT NULL,
    signature TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (vault, signature)
);
CREATE TABLE IF NOT EXISTS seen (
    vault TEXT NOT NULL,
    path TEXT NOT NULL,
    checksum TEXT NOT NULL,
    body_hash TEXT NOT NULL,
    PRIMARY KEY (vault, path)
);
CREATE TABLE IF NOT EXISTS state (
    vault TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (vault, key)
);
"""


#: ``(table, column, declaration)`` added after the first build: what
#: :meth:`ConsolidationStore._migrate` adds to an older database.
_ADDED_COLUMNS: tuple[AddedColumn, ...] = (
    ("changes", "pending", "INTEGER NOT NULL DEFAULT 0"),
    ("runs", "memory_id", "TEXT"),
    ("runs", "error_text", "TEXT"),
    ("runs", "found", "INTEGER NOT NULL DEFAULT 0"),
    ("runs", "judged", "INTEGER NOT NULL DEFAULT 0"),
    ("changes", "summary_text", "TEXT"),
)


@dataclass(frozen=True, slots=True)
class UndoStep:
    """How far an unfinished undo of a change got with one note."""

    #: Where the note is, and with which text, between the undo's two writes:
    #: moved back to its old path, still with the text the change gave it.
    path: str
    checksum: str
    #: Both writes are through: this undo is finished with the note.
    done: bool


#: Closes a change: its undo time, and no longer pending (issue #1258), in
#: the column and in the record alike.
_CLOSE_UNDONE = (
    "UPDATE changes SET undone_at = ?, pending = 0, "
    "data = json_set(data, '$.pending', json('false')) WHERE run_id = ? AND idx = ?"
)


#: Fields of a change with a column of their own, not in its ``data``.
_BESIDE = {"undone_at", "summary_text"}


def _dumped(text: dict[str, Any] | None) -> str | None:
    return None if text is None else json.dumps(text, ensure_ascii=False)


def _loaded(stored: str | None) -> dict[str, Any] | None:
    return None if stored is None else json.loads(stored)


def _change(row: sqlite3.Row) -> ChangeRecord:
    beside = {"undone_at": row["undone_at"], "summary_text": _loaded(row["summary_text"])}
    return ChangeRecord.model_validate_json(row["data"]).model_copy(update=beside)


class ConsolidationStore:
    """The consolidation database (thread-safe; every call is short)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.executescript(_SCHEMA)
            self._migrate()
            self._conn.commit()
        harden_sqlite_database(self.path)

    def _migrate(self) -> None:
        """Add the columns a database from an earlier build lacks.

        ``CREATE TABLE IF NOT EXISTS`` leaves an existing table as it is, so
        a column added later (``changes.pending``, ``runs.memory_id``) is
        added here, with the default every row of that build had."""
        add_missing_columns(self._conn, _ADDED_COLUMNS)
        # Until rc23 a finished undo left its change marked pending.
        self._conn.execute(
            "UPDATE changes SET pending = 0, data = json_set(data, '$.pending', json('false')) "
            "WHERE undone_at IS NOT NULL AND pending != 0"
        )

    def close(self) -> None:
        with self._lock:
            self._conn.close()
        harden_sqlite_database(self.path)

    # ------------------------------------------------------------- settings

    def settings(self, vault: str) -> ConsolidationSettings:
        with self._lock:
            row = self._conn.execute(
                "SELECT data FROM settings WHERE vault = ?", (vault,)
            ).fetchone()
        if row is None:
            return ConsolidationSettings()
        return ConsolidationSettings.model_validate_json(row["data"])

    def all_settings(self) -> dict[str, ConsolidationSettings]:
        with self._lock:
            rows = self._conn.execute("SELECT vault, data FROM settings").fetchall()
        return {
            row["vault"]: ConsolidationSettings.model_validate_json(row["data"]) for row in rows
        }

    def save_settings(self, vault: str, settings: ConsolidationSettings) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings (vault, data) VALUES (?, ?) "
                "ON CONFLICT(vault) DO UPDATE SET data = excluded.data",
                (vault, settings.model_dump_json()),
            )
            self._conn.commit()

    # ------------------------------------------------------------------ runs

    def save_run(self, run: RunRecord) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO runs (id, vault, trigger, mode, state, started_at, finished_at, "
                "model, summary, counts, error, memory_id, error_text, found, judged) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET state = excluded.state, "
                "mode = excluded.mode, trigger = excluded.trigger, "
                "finished_at = excluded.finished_at, model = excluded.model, "
                "summary = excluded.summary, counts = excluded.counts, error = excluded.error, "
                "memory_id = excluded.memory_id, error_text = excluded.error_text, "
                "found = excluded.found, judged = excluded.judged",
                (
                    run.id,
                    run.vault,
                    run.trigger,
                    run.mode,
                    run.state,
                    run.started_at,
                    run.finished_at,
                    run.model,
                    run.summary,
                    run.counts.model_dump_json(),
                    run.error,
                    run.memory_id,
                    _dumped(run.error_text),
                    run.found,
                    run.judged,
                ),
            )
            self._conn.commit()

    def _run_from_row(
        self,
        row: sqlite3.Row,
        changes: list[ChangeRecord],
        left: list[LeftGroup] | None = None,
    ) -> RunRecord:
        return RunRecord(
            id=row["id"],
            vault=row["vault"],
            trigger=row["trigger"],
            mode=row["mode"],
            state=row["state"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            model=row["model"],
            summary=row["summary"],
            counts=RunCounts.model_validate_json(row["counts"] or "{}"),
            error=row["error"],
            memory_id=row["memory_id"],
            changes=changes,
            error_text=_loaded(row["error_text"]),
            found=row["found"],
            judged=row["judged"],
            left=left or [],
        )

    def run(self, run_id: str, *, with_changes: bool = True) -> RunRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        if not with_changes:
            return self._run_from_row(row, [])
        return self._run_from_row(row, self.changes(run_id), self.left(run_id))

    def runs(self, vault: str, *, limit: int = 20) -> list[RunRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM runs WHERE vault = ? ORDER BY started_at DESC, rowid DESC LIMIT ?",
                (vault, max(1, limit)),
            ).fetchall()
        return [self._run_from_row(row, []) for row in rows]

    def add_left(self, run_id: str, group: LeftGroup) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO run_left (run_id, idx, data) "
                "SELECT ?, COALESCE(MAX(idx) + 1, 0), ? FROM run_left WHERE run_id = ?",
                (run_id, group.model_dump_json(), run_id),
            )
            self._conn.commit()

    def left(self, run_id: str) -> list[LeftGroup]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT data FROM run_left WHERE run_id = ? ORDER BY idx", (run_id,)
            ).fetchall()
        return [LeftGroup.model_validate_json(row["data"]) for row in rows]

    def mark_interrupted_runs(self, reason: Text) -> int:
        """Runs left ``running`` by a hub that stopped: they are over."""
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE runs SET state = 'stopped', error = ?, error_text = ? "
                "WHERE state = 'running'",
                (reason.render("en"), _dumped(reason.to_json())),
            )
            self._conn.commit()
            return cursor.rowcount

    # --------------------------------------------------------------- changes

    def add_change(
        self,
        vault: str,
        change: ChangeRecord,
        *,
        links: Mapping[str, Mapping[str, str]] | None = None,
    ) -> None:
        """Journal a change. ``links``: per note it touches, where its links
        led before (:meth:`~palaia_hub.vault.VaultEngine.links_by_path`)."""
        with self._lock:
            self._conn.executemany(
                "INSERT INTO links_before (run_id, idx, permalink, links) VALUES (?, ?, ?, ?)",
                [
                    (change.run_id, change.index, permalink, json.dumps(dict(found)))
                    for permalink, found in (links or {}).items()
                ],
            )
            self._conn.execute(
                "INSERT INTO changes (run_id, idx, data, undone_at, pending, summary_text) "
                "VALUES (?, ?, ?, NULL, ?, ?)",
                (
                    change.run_id,
                    change.index,
                    change.model_dump_json(exclude=_BESIDE),
                    int(change.pending),
                    _dumped(change.summary_text),
                ),
            )
            self._insert_touched(vault, change)
            self._conn.commit()

    def update_change(self, vault: str, change: ChangeRecord) -> None:
        """Rewrite a journaled change (a pending one records its progress)."""
        self.update_changes(vault, [change])

    def update_changes(self, vault: str, changes: Sequence[ChangeRecord]) -> None:
        """Rewrite journaled changes together, in one SQLite transaction
        (issue #1176: a group is closed whole or not at all)."""
        with self._lock:
            try:
                for change in changes:
                    self._conn.execute(
                        "UPDATE changes SET data = ?, pending = ?, summary_text = ? "
                        "WHERE run_id = ? AND idx = ?",
                        (
                            change.model_dump_json(exclude=_BESIDE),
                            int(change.pending),
                            _dumped(change.summary_text),
                            change.run_id,
                            change.index,
                        ),
                    )
                    self._conn.execute(
                        "DELETE FROM touched WHERE run_id = ? AND idx = ?",
                        (change.run_id, change.index),
                    )
                    self._insert_touched(vault, change)
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def set_pending(self, pending: Mapping[tuple[str, int], bool]) -> None:
        """Set ``{(run_id, index): pending}`` together, in one transaction.

        An undo marks its changes pending before its first write (issue
        #1176), so a stop in the middle is finished at the next start."""
        with self._lock:
            try:
                for (run_id, index), value in pending.items():
                    row = self._conn.execute(
                        "SELECT data FROM changes WHERE run_id = ? AND idx = ?", (run_id, index)
                    ).fetchone()
                    if row is None:
                        continue
                    record = ChangeRecord.model_validate_json(row["data"])
                    record.pending = value
                    self._conn.execute(
                        "UPDATE changes SET data = ?, pending = ? WHERE run_id = ? AND idx = ?",
                        (
                            record.model_dump_json(exclude=_BESIDE),
                            int(value),
                            run_id,
                            index,
                        ),
                    )
                    if not value:
                        self._forget_undo_steps(run_id, index)
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def note_undo_step(self, run_id: str, index: int, permalink: str, step: UndoStep) -> None:
        """Record how far the undo of a change got with ``permalink``; kept
        until the change is no longer pending."""
        with self._lock:
            self._conn.execute(
                "INSERT INTO undo_steps (run_id, idx, permalink, path, checksum, done) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(run_id, idx, permalink) DO UPDATE SET "
                "path = excluded.path, checksum = excluded.checksum, done = excluded.done",
                (run_id, index, permalink, step.path, step.checksum, int(step.done)),
            )
            self._conn.commit()

    def links_before(self, run_id: str, index: int, permalink: str) -> dict[str, str] | None:
        """Where the links of a note led before a change, ``None`` when an
        earlier palaia journaled the change without that."""
        with self._lock:
            row = self._conn.execute(
                "SELECT links FROM links_before WHERE run_id = ? AND idx = ? AND permalink = ?",
                (run_id, index, permalink),
            ).fetchone()
        return None if row is None else json.loads(row["links"])

    def undo_steps(self, run_id: str, index: int) -> dict[str, UndoStep]:
        """``{permalink: step}`` of an unfinished undo of the change."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT permalink, path, checksum, done FROM undo_steps "
                "WHERE run_id = ? AND idx = ?",
                (run_id, index),
            ).fetchall()
        return {
            row["permalink"]: UndoStep(row["path"], row["checksum"], bool(row["done"]))
            for row in rows
        }

    def _forget_undo_steps(self, run_id: str, index: int) -> None:
        self._conn.execute("DELETE FROM undo_steps WHERE run_id = ? AND idx = ?", (run_id, index))

    def _insert_touched(self, vault: str, change: ChangeRecord) -> None:
        for touched in change.touched:
            self._conn.execute(
                "INSERT INTO touched (vault, permalink, run_id, idx, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (vault, touched.permalink, change.run_id, change.index, change.created_at),
            )

    def pending_changes(self) -> list[tuple[str, ChangeRecord]]:
        """``(vault, change)`` for every change a stop left half-done."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT r.vault, c.data, c.undone_at, c.summary_text FROM changes c JOIN runs r "
                "ON r.id = c.run_id WHERE c.pending = 1 AND c.undone_at IS NULL "
                "ORDER BY c.run_id, c.idx DESC"
            ).fetchall()
        return [
            (
                row["vault"],
                _change(row),
            )
            for row in rows
        ]

    def changes(self, run_id: str) -> list[ChangeRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT data, undone_at, summary_text FROM changes WHERE run_id = ? ORDER BY idx",
                (run_id,),
            ).fetchall()
        return [_change(row) for row in rows]

    def next_index(self, run_id: str) -> int:
        """The first journal number no change of ``run_id`` holds yet — also
        past changes a failed group journaled and rolled back again."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(idx) + 1, 0) AS next FROM changes WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        return int(row["next"])

    def change(self, run_id: str, index: int) -> ChangeRecord | None:
        for record in self.changes(run_id):
            if record.index == index:
                return record
        return None

    def mark_undone(self, run_id: str, index: int, when: str) -> None:
        self.mark_all_undone([(run_id, index)], when)

    def mark_all_undone(self, keys: Sequence[tuple[str, int]], when: str) -> None:
        """Close an undo: every change in ``keys`` together (issue #1176),
        undone and no longer pending in the same transaction (issue #1258)."""
        with self._lock:
            try:
                for run_id, index in keys:
                    self._conn.execute(_CLOSE_UNDONE, (when, run_id, index))
                    self._forget_undo_steps(run_id, index)
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def later_changes(
        self, vault: str, permalink: str, after: str, *, exclude: tuple[str, int]
    ) -> list[tuple[str, int]]:
        """Changes (not undone) that touched ``permalink`` after ``after``."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT t.run_id, t.idx FROM touched t JOIN changes c "
                "ON c.run_id = t.run_id AND c.idx = t.idx "
                "WHERE t.vault = ? AND t.permalink = ? AND t.created_at >= ? "
                "AND c.undone_at IS NULL ORDER BY t.created_at, t.idx",
                (vault, permalink, after),
            ).fetchall()
        return [
            (row["run_id"], row["idx"])
            for row in rows
            if (row["run_id"], row["idx"]) != exclude
            and not (row["run_id"] == exclude[0] and row["idx"] < exclude[1])
        ]

    # ------------------------------------------------------------ left groups

    def left_signatures(self, vault: str) -> set[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT signature FROM left_groups WHERE vault = ?", (vault,)
            ).fetchall()
        return {row["signature"] for row in rows}

    def remember_left(self, vault: str, signature: str, reason: str, when: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO left_groups (vault, signature, reason, created_at) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(vault, signature) DO UPDATE SET "
                "reason = excluded.reason, created_at = excluded.created_at",
                (vault, signature, reason[:500], when),
            )
            self._conn.commit()

    def proposed(self, vault: str) -> set[str]:
        """The permalinks of every note a run suggested a change of."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT c.data, c.undone_at, c.summary_text FROM changes c JOIN runs r "
                "ON r.id = c.run_id WHERE r.vault = ?",
                (vault,),
            ).fetchall()
        changes = [_change(row) for row in rows]
        return {ref for change in changes if change.op == "proposal" for ref in change.targets}

    def reopen_left(self, vault: str, *, keep: Collection[str] = ()) -> None:
        """Forget what was left, and that its notes were seen: the next scan
        finds those groups again. A signature names its notes' paths. Those
        in ``keep`` stay seen."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT signature FROM left_groups WHERE vault = ?", (vault,)
            ).fetchall()
            paths = {
                part.rpartition("@")[0] for row in rows for part in row["signature"].split("|")
            }.difference(keep)
            self._conn.executemany(
                "DELETE FROM seen WHERE vault = ? AND path = ?", [(vault, p) for p in paths]
            )
            self._conn.execute("DELETE FROM left_groups WHERE vault = ?", (vault,))
            self._conn.commit()

    # ------------------------------------------------------------------- seen

    def seen(self, vault: str) -> dict[str, tuple[str, str]]:
        """``{path: (checksum, body_hash)}`` as the last run saw the memory."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT path, checksum, body_hash FROM seen WHERE vault = ?", (vault,)
            ).fetchall()
        return {row["path"]: (row["checksum"], row["body_hash"]) for row in rows}

    def replace_seen(self, vault: str, entries: Mapping[str, tuple[str, str]]) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM seen WHERE vault = ?", (vault,))
            self._conn.executemany(
                "INSERT INTO seen (vault, path, checksum, body_hash) VALUES (?, ?, ?, ?)",
                [(vault, path, checksum, body) for path, (checksum, body) in entries.items()],
            )
            self._conn.commit()

    # ------------------------------------------------------------------ state

    def get_state(self, vault: str, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM state WHERE vault = ? AND key = ?", (vault, key)
            ).fetchone()
        return None if row is None else str(row["value"])

    def set_state(self, vault: str, key: str, value: str | None) -> None:
        with self._lock:
            if value is None:
                self._conn.execute("DELETE FROM state WHERE vault = ? AND key = ?", (vault, key))
            else:
                self._conn.execute(
                    "INSERT INTO state (vault, key, value) VALUES (?, ?, ?) "
                    "ON CONFLICT(vault, key) DO UPDATE SET value = excluded.value",
                    (vault, key, value),
                )
            self._conn.commit()

    def forget_vault(self, vault: str) -> None:
        """Drop what belongs to ``vault`` while it is served — its settings
        included, so a new memory of the same name starts unanswered (the
        journal of past runs stays)."""
        with self._lock:
            for table in ("settings", "seen", "left_groups", "state"):
                self._conn.execute(f"DELETE FROM {table} WHERE vault = ?", (vault,))  # noqa: S608
            self._conn.commit()


__all__ = ["FILENAME", "ConsolidationStore", "UndoStep"]
