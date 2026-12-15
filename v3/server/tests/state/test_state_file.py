"""SPEC-707: a state file tells missing, unreadable and damaged apart.

Damage locks the object with a plain message, and nothing palaia does
afterwards writes over the damaged file.
"""

from __future__ import annotations

import asyncio
import errno
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.state import StateBusy, StateDamaged, StateFile, StateUnreadable, lock_for
from palaia_hub.state.harness import Scenario, run_matrix


def _parse(data: bytes) -> list[str]:
    raw = json.loads(data.decode("utf-8"))
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        raise ValueError("the entries are not a list of names")
    return raw


def _dump(value: list[str]) -> bytes:
    return json.dumps(value).encode("utf-8")


def _file(path: Path) -> StateFile[list[str]]:
    return StateFile(path, what="the add-on list", parse=_parse, dump=_dump, default=list)


def test_missing_is_the_default(tmp_path: Path) -> None:
    assert _file(tmp_path / "list.json").load() == []


def test_a_read_error_is_never_an_empty_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "list.json"
    path.write_bytes(b'["a", "b"]')
    real_read = os.read

    def failing_read(fd: int, n: int) -> bytes:
        raise OSError(errno.EIO, "I/O error")

    monkeypatch.setattr(os, "read", failing_read)
    state = _file(path)
    with pytest.raises(StateUnreadable, match="could not read the add-on list"):
        state.load()
    monkeypatch.setattr(os, "read", real_read)
    # Unreadable is not damage: the next try works.
    assert state.load() == ["a", "b"]


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (b"\xff\xfe\x00", "not valid UTF-8"),
        (b"{", "Expecting"),
        (b'{"a": 1}', "not a list of names"),
    ],
)
def test_damage_locks_the_object_and_is_never_overwritten(
    tmp_path: Path, content: bytes, reason: str
) -> None:
    path = tmp_path / "list.json"
    path.write_bytes(content)
    state = _file(path)
    with pytest.raises(StateDamaged, match=reason) as caught:
        state.load()
    assert "palaia changes nothing in it" in str(caught.value)
    with pytest.raises(StateDamaged):
        state.save(["c"])
    assert path.read_bytes() == content
    path.write_bytes(b'["fixed"]')
    state.reset()
    assert state.load() == ["fixed"]


def test_a_named_pipe_is_damage_and_does_not_block(tmp_path: Path) -> None:
    path = tmp_path / "list.json"
    os.mkfifo(path)
    with pytest.raises(StateDamaged, match="named pipe"):
        _file(path).load()


def test_a_link_is_damage_and_its_target_untouched(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere"
    target.write_bytes(b'["x"]')
    target.chmod(0o644)
    path = tmp_path / "list.json"
    path.symlink_to(target)
    state = _file(path)
    with pytest.raises(StateDamaged, match="link"):
        state.load()
    with pytest.raises(StateDamaged):
        state.save([])
    assert target.read_bytes() == b'["x"]'
    assert target.stat().st_mode & 0o777 == 0o644


def test_saving_one_file_is_all_or_nothing_at_every_step(tmp_path: Path) -> None:
    def setup(root: Path) -> None:
        (root / "list.json").write_bytes(b'["a"]')

    def operation(root: Path) -> None:
        state = _file(root / "list.json")
        with state.lock:
            state.save([*state.load(), "b"])

    def observe(root: Path) -> list[str]:
        state = _file(root / "list.json")
        state.sweep()
        return state.load()

    matrix = run_matrix(tmp_path, Scenario(setup=setup, operation=operation, observe=observe))
    assert (matrix.before, matrix.after) == (["a"], ["a", "b"])


def test_parallel_changes_of_one_object_are_serialised(tmp_path: Path) -> None:
    state = _file(tmp_path / "list.json")

    def add(name: str) -> None:
        with state.lock:
            current = state.load()
            time.sleep(0.01)
            state.save([*current, name])

    threads = [threading.Thread(target=add, args=(f"n{i}",)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(state.load()) == sorted(f"n{i}" for i in range(8))


def test_the_lock_works_from_the_event_loop_and_a_cancelled_waiter_never_holds_it() -> None:
    lock = lock_for("test:loop")
    order: list[Any] = []

    async def main() -> None:
        await lock.acquire_async()
        waiter = asyncio.create_task(lock.acquire_async())
        await asyncio.sleep(0.01)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        lock.release()
        async with lock:
            order.append("second")

    asyncio.run(main())
    assert order == ["second"]
    assert not lock.locked()
    with lock:
        with pytest.raises(StateBusy, match="still running"):
            lock.acquire(wait=False)
