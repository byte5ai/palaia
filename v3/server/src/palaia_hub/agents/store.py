"""Where agents and their runs live (SPEC-704 deliverable 1).

- :class:`AgentStore`: the definitions, in ``agents.yaml`` in the hub's home
  (``0600``, atomic writes) — editable in the dashboard and over MCP.
- :class:`AgentJournal`: every run, the proactive messages each agent sent
  (for the daily cap) and each schedule's last firing (for the catch-up
  rule), in ``agents/journal.sqlite3``. Names, times, counts and outcomes;
  never a message's text or a page's content.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .. import taken_deliveries
from ..security.files import harden_file
from ..sqlite_columns import add_missing_columns
from ..vault.atomic import atomic_write_text
from .models import AgentDefinition, AgentSpec, RunOutcome, RunRecord, TriggerKind, check_name
from .texts import T

logger = logging.getLogger("palaia_hub.agents.store")

AGENTS_FILE = "agents.yaml"
JOURNAL_RELATIVE_PATH = Path("agents") / "journal.sqlite3"
#: Runs kept per agent; the oldest go first.
MAX_RUNS_PER_AGENT = 500
#: How much of a run's detail the journal keeps.
MAX_DETAIL_CHARS = 2000

_HEADER = (
    "# palaia agents (SPEC-704). Edit them in the dashboard (Agents) or over MCP\n"
    "# (palaia_agent_*); a hand edit takes effect at the next start.\n"
)


class AgentError(RuntimeError):
    """A caller-facing problem with an agent; the message says what to do."""


class AgentNotFound(AgentError):
    pass


def now_iso(moment: datetime | None = None) -> str:
    moment = moment or datetime.now(UTC)
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


class AgentStore:
    """The agent definitions, loaded at start and written on every change."""

    def __init__(self, home: Path) -> None:
        self.home = Path(home)
        self._agents: dict[str, AgentDefinition] = {}
        self._load()

    @property
    def path(self) -> Path:
        return self.home / AGENTS_FILE

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw: Any = yaml.safe_load(self.path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise AgentError(T("yaml_parse", path=self.path, error=exc)) from exc
        if not raw:
            return
        if not isinstance(raw, Mapping) or not isinstance(raw.get("agents"), list):
            raise AgentError(T("yaml_list", path=self.path))
        for index, item in enumerate(raw["agents"], start=1):
            try:
                agent = AgentDefinition.model_validate(item)
            except ValidationError as exc:
                problems = "; ".join(
                    f"{'.'.join(str(p) for p in error['loc']) or '<agent>'}: {error['msg']}"
                    for error in exc.errors()
                )
                raise AgentError(
                    T("yaml_invalid", path=self.path, index=index, problems=problems)
                ) from exc
            self._agents[agent.name] = agent

    def _save(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        payload = {
            "agents": [
                agent.model_dump(mode="json", exclude_none=True) for agent in self._agents.values()
            ]
        }
        atomic_write_text(
            self.path, _HEADER + yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
        )
        harden_file(self.path)

    def list(self) -> list[AgentDefinition]:
        return sorted(self._agents.values(), key=lambda a: a.name)

    def get(self, name: str) -> AgentDefinition | None:
        return self._agents.get(name)

    def require(self, name: str) -> AgentDefinition:
        agent = self._agents.get(name)
        if agent is None:
            if not self._agents:
                raise AgentNotFound(T("no_agent", name=name))
            known = ", ".join(sorted(self._agents))
            raise AgentNotFound(T("no_agent_known", name=name, known=known))
        return agent

    def build(
        self,
        name: str,
        spec: AgentSpec,
        *,
        existing: AgentDefinition | None,
        now: datetime | None = None,
    ) -> AgentDefinition:
        """The definition ``spec`` would become, validated, not saved."""
        check_name(name)
        stamp = now_iso(now)
        return AgentDefinition.model_validate(
            {
                **spec.model_dump(),
                "name": name,
                "created_at": existing.created_at if existing is not None else stamp,
                "updated_at": stamp,
            }
        )

    def put(self, agent: AgentDefinition) -> AgentDefinition:
        previous = self._agents.get(agent.name)
        self._agents[agent.name] = agent
        try:
            self._save()
        except OSError:
            if previous is None:
                del self._agents[agent.name]
            else:
                self._agents[agent.name] = previous
            raise
        return agent

    def delete(self, name: str) -> AgentDefinition:
        agent = self.require(name)
        del self._agents[name]
        try:
            self._save()
        except OSError:
            self._agents[name] = agent
            raise
        return agent


_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,
    trigger TEXT NOT NULL,
    trigger_detail TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_seconds REAL NOT NULL DEFAULT 0,
    outcome TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    tools_called TEXT NOT NULL DEFAULT '[]',
    messages_sent INTEGER NOT NULL DEFAULT 0,
    proactive_messages INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    test INTEGER NOT NULL DEFAULT 0,
    day TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_agent ON runs (agent, id);
CREATE TABLE IF NOT EXISTS proactive (
    agent TEXT NOT NULL,
    day TEXT NOT NULL,
    count INTEGER NOT NULL,
    PRIMARY KEY (agent, day)
);
CREATE TABLE IF NOT EXISTS schedule_state (
    agent TEXT PRIMARY KEY,
    last_fired TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS step_data (
    agent TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL,
    automation TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    delivery TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS taken_deliveries (
    delivery TEXT PRIMARY KEY,
    agent TEXT NOT NULL,
    at TEXT NOT NULL
);
"""

#: How long the journal remembers which automation deliveries an agent took
#: (#1260) once the automations' outbox can no longer send them again.
TAKEN_DELIVERIES_DAYS = 30


@dataclass(frozen=True)
class Order:
    """An automation's order an agent took and has not started a run for
    yet (#1189): kept on disk, so a restart in between does not lose it."""

    id: int
    agent: str
    automation: str
    text: str


class AgentJournal:
    """Runs, proactive-message counts and schedule state, in one SQLite file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        # A journal from before rc24.
        add_missing_columns(self._conn, (("orders", "delivery", "TEXT NOT NULL DEFAULT ''"),))
        self._conn.commit()
        harden_file(self.path)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------ runs

    def start_run(
        self,
        agent: str,
        trigger: TriggerKind,
        detail: str,
        *,
        day: str,
        test: bool,
        order: int | None = None,
    ) -> int:
        """Journal a run as running. ``order``: the automation's order it
        carries out, taken off the waiting orders in the same transaction, so
        a stop at any moment leaves either the order or its run (#1260)."""
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "INSERT INTO runs (agent, trigger, trigger_detail, started_at, outcome, test, "
                "day) VALUES (?, ?, ?, ?, 'running', ?, ?)",
                (agent, trigger, detail[:300], now_iso(), int(test), day),
            )
            if order is not None:
                self._conn.execute("DELETE FROM orders WHERE id = ?", (order,))
            return int(cursor.lastrowid or 0)

    def record_skipped(
        self,
        agent: str,
        trigger: TriggerKind,
        detail: str,
        reason: str,
        *,
        day: str,
        test: bool = False,
        order: int | None = None,
    ) -> int:
        run_id = self.start_run(agent, trigger, detail, day=day, test=test, order=order)
        self.finish_run(run_id, outcome="skipped", detail=reason, duration=0.0)
        return run_id

    def finish_run(
        self,
        run_id: int,
        *,
        outcome: RunOutcome,
        detail: str,
        duration: float,
        tools_called: list[str] | None = None,
        messages_sent: int = 0,
        proactive_messages: int = 0,
        cost_usd: float = 0.0,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE runs SET finished_at = ?, duration_seconds = ?, outcome = ?, detail = ?, "
                "tools_called = ?, messages_sent = ?, proactive_messages = ?, cost_usd = ? "
                "WHERE id = ?",
                (
                    now_iso(),
                    round(duration, 3),
                    outcome,
                    detail[:MAX_DETAIL_CHARS],
                    json.dumps(tools_called or []),
                    messages_sent,
                    proactive_messages,
                    round(cost_usd, 6),
                    run_id,
                ),
            )
            row = self._conn.execute("SELECT agent FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is not None:
                self._conn.execute(
                    "DELETE FROM runs WHERE agent = ? AND id NOT IN (SELECT id FROM runs WHERE "
                    "agent = ? ORDER BY id DESC LIMIT ?)",
                    (row["agent"], row["agent"], MAX_RUNS_PER_AGENT),
                )
            self._conn.commit()

    def fail_unfinished(self) -> int:
        """Runs a stopped hub left ``running`` end as failed (at start)."""
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE runs SET outcome = 'failed', finished_at = ?, detail = "
                "'the hub stopped during this run' WHERE outcome = 'running'",
                (now_iso(),),
            )
            self._conn.commit()
            return cursor.rowcount

    @staticmethod
    def _record(row: sqlite3.Row) -> RunRecord:
        return RunRecord(
            id=row["id"],
            agent=row["agent"],
            trigger=row["trigger"],
            trigger_detail=row["trigger_detail"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            duration_seconds=row["duration_seconds"],
            outcome=row["outcome"],
            detail=row["detail"],
            tools_called=json.loads(row["tools_called"] or "[]"),
            messages_sent=row["messages_sent"],
            proactive_messages=row["proactive_messages"],
            cost_usd=row["cost_usd"],
            test=bool(row["test"]),
        )

    def runs(self, agent: str, *, limit: int = 50, before: int | None = None) -> list[RunRecord]:
        with self._lock:
            if before is None:
                rows = self._conn.execute(
                    "SELECT * FROM runs WHERE agent = ? ORDER BY id DESC LIMIT ?", (agent, limit)
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM runs WHERE agent = ? AND id < ? ORDER BY id DESC LIMIT ?",
                    (agent, before, limit),
                ).fetchall()
        return [self._record(row) for row in rows]

    def run(self, run_id: int) -> RunRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        return self._record(row) if row is not None else None

    def runs_on(self, agent: str, day: str) -> int:
        """Runs that really ran on ``day``, dry runs included (they cost the
        same); skipped ones do not count."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM runs WHERE agent = ? AND day = ? AND "
                "outcome != 'skipped'",
                (agent, day),
            ).fetchone()
        return int(row["n"])

    def recent_outcomes(self, agent: str, count: int) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT outcome FROM runs WHERE agent = ? AND test = 0 AND outcome NOT IN "
                "('running', 'skipped') ORDER BY id DESC LIMIT ?",
                (agent, count),
            ).fetchall()
        return [str(row["outcome"]) for row in rows]

    def forget(self, agent: str) -> None:
        """Remove everything about ``agent``, except that the orders it ran
        were taken: the outbox may still send one of them again, and a new
        agent of the same name must not run it a second time."""
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM taken_deliveries WHERE delivery IN "
                "(SELECT delivery FROM orders WHERE agent = ? AND delivery != '')",
                (agent,),
            )
            for table in ("runs", "proactive", "schedule_state", "step_data", "orders"):
                self._conn.execute(f"DELETE FROM {table} WHERE agent = ?", (agent,))  # noqa: S608

    # ------------------------------------------------------------- orders

    def add_order(self, agent: str, automation: str, text: str, delivery: str = "") -> int | None:
        """Keep an order, and that ``delivery`` (the automation's durable id
        for it) was taken; ``None`` when that delivery was taken before."""
        with self._lock, self._conn:
            if delivery:
                taken = self._conn.execute(
                    "INSERT INTO taken_deliveries (delivery, agent, at) VALUES (?, ?, ?) "
                    "ON CONFLICT (delivery) DO NOTHING",
                    (delivery, agent, now_iso()),
                )
                if not taken.rowcount:
                    return None
            cursor = self._conn.execute(
                "INSERT INTO orders (agent, automation, text, created_at, delivery) "
                "VALUES (?, ?, ?, ?, ?)",
                (agent, automation, text, now_iso(), delivery),
            )
            return int(cursor.lastrowid or 0)

    def is_taken(self, delivery: str) -> bool:
        """Whether an agent took the order of ``delivery`` before."""
        with self._lock:
            return bool(delivery) and taken_deliveries.is_taken(self._conn, delivery)

    def forget_deliveries(self, keep: Collection[str]) -> int:
        """Drop the old receipts except those of the deliveries in ``keep``,
        which the outbox can still send again (rc24 review); how many went."""
        before = now_iso(datetime.now(UTC) - timedelta(days=TAKEN_DELIVERIES_DAYS))
        with self._lock, self._conn:
            return taken_deliveries.forget(self._conn, before=before, keep=keep)

    def drop_order(self, order_id: int) -> None:
        """Remove an order no run carries out. Its delivery counts as not
        taken again: handed over once more, it gets an honest answer."""
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM taken_deliveries WHERE delivery != '' AND delivery = "
                "(SELECT delivery FROM orders WHERE id = ?)",
                (order_id,),
            )
            self._conn.execute("DELETE FROM orders WHERE id = ?", (order_id,))

    def orders(self) -> list[Order]:
        """The orders taken and not started yet, oldest first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, agent, automation, text FROM orders ORDER BY id"
            ).fetchall()
        return [Order(row["id"], row["agent"], row["automation"], row["text"]) for row in rows]

    # ---------------------------------------------------------- step data

    def mark_step_data(self, agent: str) -> None:
        """``agent``'s script steps ran, so the supervisor may keep a volume
        of theirs: deleting the agent removes it even once the steps are gone."""
        with self._lock:
            self._conn.execute("INSERT OR IGNORE INTO step_data (agent) VALUES (?)", (agent,))
            self._conn.commit()

    def has_step_data(self, agent: str) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT 1 FROM step_data WHERE agent = ?", (agent,)).fetchone()
        return row is not None

    # ------------------------------------------------------- proactive cap

    def proactive_count(self, agent: str, day: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT count FROM proactive WHERE agent = ? AND day = ?", (agent, day)
            ).fetchone()
        return int(row["count"]) if row is not None else 0

    def reserve_proactive(self, agent: str, day: str, cap: int) -> bool:
        """Take one of ``agent``'s ``cap`` proactive messages for ``day``, or
        say there is none left. Checked and counted in one step, so two sends
        at once can never both take the last one."""
        with self._lock:
            row = self._conn.execute(
                "SELECT count FROM proactive WHERE agent = ? AND day = ?", (agent, day)
            ).fetchone()
            if (int(row["count"]) if row is not None else 0) >= cap:
                return False
            self._conn.execute(
                "INSERT INTO proactive (agent, day, count) VALUES (?, ?, 1) "
                "ON CONFLICT (agent, day) DO UPDATE SET count = count + 1",
                (agent, day),
            )
            self._conn.execute("DELETE FROM proactive WHERE day < date(?, '-30 day')", (day,))
            self._conn.commit()
            return True

    def release_proactive(self, agent: str, day: str) -> None:
        """Give back a reserved message that was clearly never sent."""
        with self._lock:
            self._conn.execute(
                "UPDATE proactive SET count = count - 1 WHERE agent = ? AND day = ? AND count > 0",
                (agent, day),
            )
            self._conn.commit()

    # ------------------------------------------------------- schedule state

    def last_fired(self, agent: str) -> datetime | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT last_fired FROM schedule_state WHERE agent = ?", (agent,)
            ).fetchone()
        if row is None:
            return None
        return datetime.fromisoformat(str(row["last_fired"]))

    def set_last_fired(self, agent: str, moment: datetime) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO schedule_state (agent, last_fired) VALUES (?, ?) "
                "ON CONFLICT (agent) DO UPDATE SET last_fired = excluded.last_fired",
                (agent, moment.astimezone(UTC).isoformat()),
            )
            self._conn.commit()


__all__ = [
    "AGENTS_FILE",
    "JOURNAL_RELATIVE_PATH",
    "MAX_RUNS_PER_AGENT",
    "AgentError",
    "AgentJournal",
    "AgentNotFound",
    "AgentStore",
    "Order",
    "now_iso",
]
