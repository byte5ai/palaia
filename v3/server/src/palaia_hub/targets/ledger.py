"""What the hub remembers about calls to targets (issue #1103): how many
were made in the last hour, and which session or conversation a target keeps
for which conversation on palaia's side.

**Calls**, for the cost and loop guard: every call a target accepts is one
row ``(target, rule, at)``. A call is refused when its target has had
``max_calls_per_hour`` calls in the last hour, or the rule that wants to
make it (one automation, one Telegram route) has had its own limit. Kept on
disk, so a restart does not reset the count, and pruned to the last hour.

**Operations**, so one message is handed over once: a caller that can be
handed the same thing twice (Telegram redelivers an update it saw no answer
to, also across a hub restart) names it with a key, and the key is kept
together with the call it took, in the same transaction. A second
admission under the same key is refused as a duplicate and takes no slot,
unless every attempt so far certainly did not reach the target and none is
running (:data:`UNDELIVERED`): then it resumes under the same key and slot,
so a message whose in-memory retries a restart cut off is still delivered
once Telegram hands it over again (issue #1198). The key also keeps which
target and rule it was admitted for: resumed for another one (its route
changed meanwhile), it needs a slot under that one's limits (issue #1260).
Kept for
:data:`OPERATION_WINDOW_SECONDS`: an id and its state, never content.

**Conversations**, for targets that continue a session: ``(target,
conversation) -> session id``, so the next message from the same Telegram
chat continues the same Managed Agents session. An id only, never content:
ADR-006's "no message store" holds.

Each kept session belongs to a **generation**: the target's provider
identity when the session was created (agent, version, environment, API key
secret; :meth:`~palaia_hub.targets.models.ClaudeManagedAgentTarget.
session_generation`). Changing a target's label or limit keeps its sessions;
pointing it at another agent starts a new generation and drops the old
generation's sessions (:meth:`TargetLedger.set_generation`). A session
created for an older generation, by a call that began before the change, is
never written back, and a mapping of another generation is never read
(issue #1154).
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..security.files import harden_sqlite_database

LEDGER_RELATIVE_PATH = "targets.sqlite3"

#: The window both limits count over.
WINDOW_SECONDS = 3600.0
#: How long an operation's key is remembered. Telegram keeps an update for
#: at most a day before it gives up on it; two days leave a margin.
OPERATION_WINDOW_SECONDS = 2 * 24 * 3600.0

#: An operation's state: admitted, with an attempt running or one that may
#: have reached the target (a duplicate is refused)...
PENDING = "pending"
#: ...every attempt so far certainly did not reach it, and none runs now
#: (a redelivery resumes it)...
UNDELIVERED = "undelivered"
#: ...or the target took it.
DONE = "done"

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target TEXT NOT NULL,
    rule TEXT NOT NULL,
    at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_target_calls_target ON calls(target, at);
CREATE INDEX IF NOT EXISTS idx_target_calls_rule ON calls(rule, at);
CREATE TABLE IF NOT EXISTS operations (
    key TEXT PRIMARY KEY,
    at REAL NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending',
    target TEXT NOT NULL DEFAULT '',
    rule TEXT NOT NULL DEFAULT '',
    call INTEGER
);
CREATE TABLE IF NOT EXISTS conversations (
    target TEXT NOT NULL,
    conversation TEXT NOT NULL,
    session TEXT NOT NULL,
    updated_at REAL NOT NULL,
    generation TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (target, conversation)
);
CREATE TABLE IF NOT EXISTS generations (
    target TEXT PRIMARY KEY,
    generation TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Admission:
    """Whether a call may go ahead, and if not, which limit stopped it."""

    allowed: bool
    #: ``"target"`` or ``"rule"`` when refused by a limit.
    limit: str | None = None
    #: The limit that was reached.
    maximum: int = 0
    #: Refused because this operation was admitted before.
    duplicate: bool = False
    #: Allowed as the resumption of an operation whose earlier attempts
    #: certainly did not arrive; it took no new slot, unless it now goes to
    #: another target or belongs to another rule.
    resumed: bool = False


class TargetLedger:
    """Call counts and kept sessions, in one small SQLite file."""

    def __init__(self, path: Path, *, now: Callable[[], float] = time.time) -> None:
        self.path = Path(path)
        self._now = now
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.executescript(_SCHEMA_SQL)
        operation_columns = {row[1] for row in self._conn.execute("PRAGMA table_info(operations)")}
        if "state" not in operation_columns:
            # A ledger from before issue #1198: its operations count as
            # pending, which refuses a redelivery as before.
            self._conn.execute(
                "ALTER TABLE operations ADD COLUMN state TEXT NOT NULL DEFAULT 'pending'"
            )
        if "target" not in operation_columns:
            # A ledger from before rc24: what an operation was admitted for is
            # not known, so resuming one checks the limits again.
            self._conn.execute("ALTER TABLE operations ADD COLUMN target TEXT NOT NULL DEFAULT ''")
            self._conn.execute("ALTER TABLE operations ADD COLUMN rule TEXT NOT NULL DEFAULT ''")
            self._conn.execute("ALTER TABLE operations ADD COLUMN call INTEGER")
        columns = {row[1] for row in self._conn.execute("PRAGMA table_info(conversations)")}
        if "generation" not in columns:
            # A ledger from before issue #1154: its sessions have no
            # generation yet ('') and are adopted by the target's first one.
            self._conn.execute(
                "ALTER TABLE conversations ADD COLUMN generation TEXT NOT NULL DEFAULT ''"
            )
        self._conn.commit()
        harden_sqlite_database(self.path)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
        harden_sqlite_database(self.path)

    # ---------------------------------------------------------------- calls

    def admit(
        self,
        *,
        target: str,
        rule: str,
        target_limit: int,
        rule_limit: int | None,
        operation: str | None = None,
        resume: bool = False,
    ) -> Admission:
        """Count one call of ``rule`` to ``target`` if both limits allow it,
        and, when ``operation`` names it, only if that operation was never
        admitted before. With ``resume`` (the caller runs no attempt of it
        now), an operation whose attempts so far certainly did not arrive is
        allowed again, under its first slot; for another target or rule than
        it was admitted for, only if their limits allow it, and its slot moves
        there.

        The checks, the count and the operation's key are one transaction,
        so two calls racing for the last slot cannot both get it, and a
        repeated operation neither runs again nor takes a slot.
        """
        now = self._now()
        since = now - WINDOW_SECONDS
        #: The slot a resumed operation gives up for its new one.
        moved: int | None = None
        resumed = False
        with self._lock:
            self._conn.execute("DELETE FROM calls WHERE at < ?", (since,))
            if operation is not None:
                self._conn.execute(
                    "DELETE FROM operations WHERE at < ?", (now - OPERATION_WINDOW_SECONDS,)
                )
                seen = self._conn.execute(
                    "SELECT state, target, rule, call FROM operations WHERE key = ?", (operation,)
                ).fetchone()
                if seen is not None:
                    if not resume or seen[0] != UNDELIVERED:
                        self._conn.commit()
                        return Admission(False, duplicate=True)
                    if (seen[1], seen[2]) == (target, rule):
                        self._conn.execute(
                            "UPDATE operations SET state = ? WHERE key = ?", (PENDING, operation)
                        )
                        self._conn.commit()
                        return Admission(True, resumed=True)
                    resumed, moved = True, seen[3]
            # ``IS NOT``: with no slot to give up, every call counts.
            (target_count,) = self._conn.execute(
                "SELECT COUNT(*) FROM calls WHERE target = ? AND at >= ? AND id IS NOT ?",
                (target, since, moved),
            ).fetchone()
            if int(target_count) >= target_limit:
                self._conn.commit()
                return Admission(False, "target", target_limit)
            if rule_limit is not None:
                (rule_count,) = self._conn.execute(
                    "SELECT COUNT(*) FROM calls WHERE rule = ? AND at >= ? AND id IS NOT ?",
                    (rule, since, moved),
                ).fetchone()
                if int(rule_count) >= rule_limit:
                    self._conn.commit()
                    return Admission(False, "rule", rule_limit)
            if moved is not None:
                self._conn.execute("DELETE FROM calls WHERE id = ?", (moved,))
            slot = self._conn.execute(
                "INSERT INTO calls(target, rule, at) VALUES (?, ?, ?)", (target, rule, now)
            ).lastrowid
            if operation is not None:
                self._conn.execute(
                    "INSERT INTO operations(key, at, state, target, rule, call) "
                    "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(key) DO UPDATE SET "
                    "state = excluded.state, target = excluded.target, rule = excluded.rule, "
                    "call = excluded.call",
                    (operation, now, PENDING, target, rule, slot),
                )
            self._conn.commit()
        return Admission(True, resumed=resumed)

    def mark_operation(self, operation: str, state: str) -> None:
        """Record what the attempts of ``operation`` did so far
        (:data:`PENDING`, :data:`UNDELIVERED` or :data:`DONE`)."""
        with self._lock:
            self._conn.execute("UPDATE operations SET state = ? WHERE key = ?", (state, operation))
            self._conn.commit()

    def calls_last_hour(self, target: str) -> int:
        since = self._now() - WINDOW_SECONDS
        with self._lock:
            (count,) = self._conn.execute(
                "SELECT COUNT(*) FROM calls WHERE target = ? AND at >= ?", (target, since)
            ).fetchone()
        return int(count)

    # -------------------------------------------------------- conversations

    def _stored_generation(self, target: str) -> str | None:
        row = self._conn.execute(
            "SELECT generation FROM generations WHERE target = ?", (target,)
        ).fetchone()
        return str(row[0]) if row is not None else None

    def session_for(self, target: str, conversation: str, generation: str = "") -> str | None:
        """The session kept for ``conversation`` in ``generation``, or
        ``None``. A session of another generation is not returned."""
        with self._lock:
            row = self._conn.execute(
                "SELECT session, generation FROM conversations "
                "WHERE target = ? AND conversation = ?",
                (target, conversation),
            ).fetchone()
            if row is None:
                return None
            session, kept = str(row[0]), str(row[1])
            if kept == generation:
                return session
            if kept == "" and self._stored_generation(target) in (None, generation):
                # Kept before sessions had a generation, and the target has
                # not been pointed elsewhere since: it is this generation's.
                self._conn.execute(
                    "UPDATE conversations SET generation = ? WHERE target = ? AND conversation = ?",
                    (generation, target, conversation),
                )
                self._conn.commit()
                return session
            return None

    def remember_session(
        self, target: str, conversation: str, session: str, generation: str = ""
    ) -> bool:
        """Keep ``session`` for ``conversation``, unless ``generation`` is
        no longer the target's: a call that began before the target was
        pointed elsewhere must not bring its session back. ``True`` when
        it was kept."""
        with self._lock:
            stored = self._stored_generation(target)
            if stored is None:
                self._conn.execute(
                    "INSERT INTO generations(target, generation) VALUES (?, ?)",
                    (target, generation),
                )
            elif stored != generation:
                self._conn.commit()
                return False
            self._conn.execute(
                "INSERT INTO conversations(target, conversation, session, updated_at, generation) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(target, conversation) DO UPDATE SET "
                "session = excluded.session, updated_at = excluded.updated_at, "
                "generation = excluded.generation",
                (target, conversation, session, self._now(), generation),
            )
            self._conn.commit()
        return True

    def forget_session(self, target: str, conversation: str) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM conversations WHERE target = ? AND conversation = ?",
                (target, conversation),
            )
            self._conn.commit()

    def set_generation(self, target: str, generation: str, *, previous: str) -> None:
        """The target's provider identity is now ``generation`` (it was
        ``previous``): a target created, or changed. When it changed, the
        sessions of every other generation are dropped; when only something
        else changed (a label, a limit), they stay."""
        with self._lock:
            # Sessions kept before they had a generation were the previous one's.
            self._conn.execute(
                "UPDATE conversations SET generation = ? WHERE target = ? AND generation = ''",
                (previous, target),
            )
            self._conn.execute(
                "DELETE FROM conversations WHERE target = ? AND generation != ?",
                (target, generation),
            )
            self._conn.execute(
                "INSERT INTO generations(target, generation) VALUES (?, ?) "
                "ON CONFLICT(target) DO UPDATE SET generation = excluded.generation",
                (target, generation),
            )
            self._conn.commit()

    def sync_generation(self, target: str, generation: str) -> None:
        """At the hub's start: ``generation`` is the target's as loaded. When
        ``targets.yaml`` was changed by hand while the hub was stopped, the
        kept sessions belong to the old one and are dropped, as after a change
        in the dashboard (issue #1260)."""
        with self._lock:
            stored = self._stored_generation(target)
        if stored is not None and stored != generation:
            self.set_generation(target, generation, previous=stored)

    def forget_target(self, target: str) -> None:
        """Drop the sessions kept for a deleted target. Its calls stay
        counted: deleting and re-creating a target does not reset its hourly
        limit."""
        with self._lock:
            self._conn.execute("DELETE FROM conversations WHERE target = ?", (target,))
            self._conn.execute("DELETE FROM generations WHERE target = ?", (target,))
            self._conn.commit()


__all__ = [
    "DONE",
    "LEDGER_RELATIVE_PATH",
    "OPERATION_WINDOW_SECONDS",
    "PENDING",
    "UNDELIVERED",
    "WINDOW_SECONDS",
    "Admission",
    "TargetLedger",
]
