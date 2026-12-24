"""Columns added to a SQLite table after it first shipped.

``CREATE TABLE IF NOT EXISTS`` leaves an existing table as it is, so a store
adds what an older database lacks when it opens it. Python's :mod:`sqlite3`
opens no transaction for DDL: every ``ALTER TABLE`` commits on its own, and a
hub stopped between two of them leaves a table with one of the columns.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

#: ``(table, column, declaration)``, e.g. ``("orders", "delivery", "TEXT")``.
AddedColumn = tuple[str, str, str]


def _missing(conn: sqlite3.Connection, columns: Sequence[AddedColumn]) -> list[AddedColumn]:
    present = {
        table: {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})")}
        for table in {table for table, _, _ in columns}
    }
    return [item for item in columns if item[1] not in present[item[0]]]


def add_missing_columns(conn: sqlite3.Connection, columns: Sequence[AddedColumn]) -> None:
    """Add each of ``columns`` its table lacks, all of them or none.

    Every column is looked for on its own, so a table an interrupted
    migration of an earlier build left with some of them gets the rest. The
    transaction is explicit and takes the write lock before it looks, so two
    connections opening the same database do not both add a column."""
    if not _missing(conn, columns):
        return
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        for table, column, declaration in _missing(conn, columns):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
    except BaseException:
        conn.rollback()
        raise
    conn.commit()


__all__ = ["AddedColumn", "add_missing_columns"]
