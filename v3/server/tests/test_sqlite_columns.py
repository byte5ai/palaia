"""rc24 review, M2: columns added to an existing table, all of them or none."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from palaia_hub.sqlite_columns import add_missing_columns


def _columns(conn: sqlite3.Connection) -> list[str]:
    return [row[1] for row in conn.execute("PRAGMA table_info(t)")]


def test_a_migration_that_fails_halfway_adds_nothing(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "a.sqlite3")
    conn.execute("CREATE TABLE t (id INTEGER)")
    with pytest.raises(sqlite3.OperationalError):
        # SQLite adds no primary key to an existing table: the second fails.
        add_missing_columns(conn, [("t", "one", "TEXT"), ("t", "two", "TEXT PRIMARY KEY")])
    assert _columns(conn) == ["id"]
    assert not conn.in_transaction


def test_a_half_migrated_table_gets_the_rest(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "a.sqlite3", isolation_level=None)
    conn.execute("CREATE TABLE t (id INTEGER, one TEXT)")
    add_missing_columns(conn, [("t", "one", "TEXT"), ("t", "two", "TEXT")])
    assert _columns(conn) == ["id", "one", "two"]
    assert not conn.in_transaction
