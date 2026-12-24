"""Receipts for automation deliveries, kept by the store that received them.

The automations' outbox hands a delivery over again when the hub stopped, or
could not write, between the action and the note that it was done. Whatever
palaia itself receives (a message, a notification, a stash entry, an agent's
order) is therefore stored together with the delivery's durable id, **in the
same transaction**: either both are there and the second hand-over changes
nothing, or neither is and it is the first.

A receipt outlives what was delivered: a message that was read, acknowledged
or has expired was still delivered. It may go only once nothing can send its
delivery again, which its age alone does not say: the outbox never drops a
row it still owes, however long the hub was off. So the outbox's worker names
the deliveries it still holds (:func:`forget`'s ``keep``), and only the others
are dropped once they are old.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Collection

#: How long a receipt stays after its delivery is resolved.
RETENTION_SECONDS = 30 * 24 * 3600.0

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS taken_deliveries (
    delivery TEXT PRIMARY KEY,
    at REAL NOT NULL
);
"""


def is_taken(conn: sqlite3.Connection, delivery: str) -> bool:
    row = conn.execute("SELECT 1 FROM taken_deliveries WHERE delivery = ?", (delivery,)).fetchone()
    return row is not None


def take(conn: sqlite3.Connection, delivery: str, at: float) -> bool:
    """Note ``delivery`` as taken, in the caller's transaction; ``False``
    when it was taken before."""
    cursor = conn.execute(
        "INSERT INTO taken_deliveries (delivery, at) VALUES (?, ?) "
        "ON CONFLICT (delivery) DO NOTHING",
        (delivery, at),
    )
    return bool(cursor.rowcount)


def forget(conn: sqlite3.Connection, *, before: float | str, keep: Collection[str]) -> int:
    """Drop the receipts from before ``before`` (in the unit of the table's
    ``at``) except those of the deliveries in ``keep``, in the caller's
    transaction; how many went."""
    held = frozenset(keep)
    old = [
        (str(row[0]),)
        for row in conn.execute("SELECT delivery FROM taken_deliveries WHERE at < ?", (before,))
        if str(row[0]) not in held
    ]
    conn.executemany("DELETE FROM taken_deliveries WHERE delivery = ?", old)
    return len(old)


__all__ = ["RETENTION_SECONDS", "SCHEMA_SQL", "forget", "is_taken", "take"]
