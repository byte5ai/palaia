from __future__ import annotations

import errno
import os
from pathlib import Path

import pytest

from palaia_hub.market.installed_store import InstalledAddonRecord, InstalledAddonStore
from palaia_hub.state import StateDamaged, StateUnreadable


def _record(upstream_key: str = "palaia-fetch") -> InstalledAddonRecord:
    return InstalledAddonRecord(
        upstream_key=upstream_key,
        entry_id="palaia.fetch",
        name="Fetch",
        kind="container",
        provenance="curated",
        installed_ref="ghcr.io/palaia/addon-fetch:1.0.0",
        image="ghcr.io/palaia/addon-fetch:1.0.0",
        container_name="palaia-addon-fetch",
        installed_at=1234.5,
    )


def test_put_then_get_round_trips(tmp_path: Path) -> None:
    store = InstalledAddonStore(tmp_path / "installed.json")
    store.put(_record())

    got = store.get("palaia-fetch")
    assert got == _record()


def test_get_missing_returns_none(tmp_path: Path) -> None:
    store = InstalledAddonStore(tmp_path / "installed.json")
    assert store.get("nothing-here") is None


def test_list_is_sorted_by_key(tmp_path: Path) -> None:
    store = InstalledAddonStore(tmp_path / "installed.json")
    store.put(_record("zeta"))
    store.put(_record("alpha"))

    assert [r.upstream_key for r in store.list()] == ["alpha", "zeta"]


def test_delete_removes_the_record(tmp_path: Path) -> None:
    store = InstalledAddonStore(tmp_path / "installed.json")
    store.put(_record())

    assert store.delete("palaia-fetch") is True
    assert store.get("palaia-fetch") is None
    assert store.delete("palaia-fetch") is False


def test_a_fresh_store_with_no_file_yet_lists_empty(tmp_path: Path) -> None:
    store = InstalledAddonStore(tmp_path / "does-not-exist-yet.json")
    assert store.list() == []


def test_write_is_atomic_no_half_written_file_survives_a_second_write(tmp_path: Path) -> None:
    path = tmp_path / "installed.json"
    store = InstalledAddonStore(path)
    store.put(_record("one"))
    store.put(_record("two"))

    # No leftover .tmp sibling after two successful writes.
    assert not path.with_suffix(".tmp").exists()
    assert {r.upstream_key for r in store.list()} == {"one", "two"}


# ----------------------------------------------- SPEC-707: never fewer records (#995)


def _plain_record(key: str) -> InstalledAddonRecord:
    return InstalledAddonRecord(
        upstream_key=key,
        entry_id=key,
        name=key,
        kind="remote",
        provenance="curated",
        installed_ref="https://example.test/mcp",
        image=None,
        container_name=None,
        installed_at=1.0,
    )


def test_a_read_error_never_drops_the_installed_add_ons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#995: one read error while saving the third add-on removed the two
    already there."""
    store = InstalledAddonStore(tmp_path / "market_installed.json")
    store.put(_plain_record("one"))
    store.put(_plain_record("two"))
    real_read = os.read
    left = [1]

    def failing(fd: int, n: int) -> bytes:
        if left[0]:
            left[0] -= 1
            raise OSError(errno.EIO, "I/O error")
        return real_read(fd, n)

    monkeypatch.setattr(os, "read", failing)
    with pytest.raises(StateUnreadable):
        store.put(_plain_record("three"))
    monkeypatch.undo()
    assert [r.upstream_key for r in store.list()] == ["one", "two"]


@pytest.mark.parametrize("content", [b"[]", b"{", b'{"one": {"upstream_key": "two"}}'])
def test_a_damaged_list_is_never_written_over(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "market_installed.json"
    path.write_bytes(content)
    store = InstalledAddonStore(path)
    with pytest.raises(StateDamaged, match="Fix:"):
        store.put(_plain_record("three"))
    assert path.read_bytes() == content
