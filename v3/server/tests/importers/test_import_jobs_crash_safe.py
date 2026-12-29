"""Import jobs on the crash-safe state mechanism (SPEC-707; #998, #999, #1000).

* one malformed ``job.json``, or a jobs folder that cannot be listed, never
  stops the hub's start (#998);
* a read error on an accepted batch's records keeps the batch, its files and
  its records for the next attempt (#999);
* the files of a batch are on stable storage before the job takes the batch
  over (#1000);
* adding a batch is all or nothing at every disk step, as an error, a
  process end and a power cut, with a restart afterwards.
"""

from __future__ import annotations

import asyncio
import errno
import json
import os
import pathlib
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.importers import items_from_batch
from palaia_hub.importers.jobs import ImportJobManager
from palaia_hub.startup import PROBLEMS
from palaia_hub.state.harness import Scenario, run_matrix

STAMP = datetime(2024, 3, 1, 12, 0, tzinfo=UTC)


def _manager(root: Path) -> ImportJobManager:
    async def engine_for(name: str) -> Any:
        # Adding files never writes into the memory; only its name is checked.
        if name != "work":
            raise LookupError(name)
        return _Memory()

    return ImportJobManager(root / "jobs", engine_for, free_bytes=lambda _path: 1 << 40)


class _Memory:
    """All adding files asks of a memory: which one it is."""

    async def identity(self) -> str:
        return "first-commit"


def _first(root: Path) -> str:
    async def run() -> str:
        jobs = _manager(root)
        job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
        await jobs.add_files(job.id, items_from_batch([("a.md", b"# a\n", STAMP)]))
        return job.id

    return asyncio.run(run())


def _second_batch() -> Any:
    return items_from_batch([("b.md", b"# b\n", STAMP), ("sub/c.md", b"# c\n", None)])


def _observe(root: Path) -> tuple[Any, ...]:
    async def run() -> tuple[Any, ...]:
        jobs = _manager(root)
        await jobs.start()
        (job,) = jobs.list()
        folder = root / "jobs" / job.id
        files = {
            p.relative_to(folder / "files").as_posix(): p.read_bytes()
            for p in sorted((folder / "files").rglob("*"))
            if p.is_file()
        }
        untimed_path = folder / "staged-untimed.json"
        untimed = json.loads(untimed_path.read_text()) if untimed_path.exists() else []
        return (job.batches, job.staged_files, job.staged_bytes, files, untimed)

    return asyncio.run(run())


def test_adding_a_batch_is_all_or_nothing_at_every_step(tmp_path: Path) -> None:
    def operation(root: Path) -> None:
        async def run() -> None:
            jobs = _manager(root)
            await jobs.start()
            (job,) = jobs.list()
            await jobs.add_files(job.id, _second_batch())

        asyncio.run(run())

    def setup(root: Path) -> None:
        _first(root)

    matrix = run_matrix(tmp_path, Scenario(setup=setup, operation=operation, observe=_observe))
    assert matrix.before[0] == 1
    assert matrix.after[0] == 2
    assert matrix.after[3] == {"a.md": b"# a\n", "b.md": b"# b\n", "sub/c.md": b"# c\n"}
    assert matrix.after[4] == ["sub/c.md"]


def test_the_files_of_a_batch_are_synced_before_the_job_takes_it_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1000: a power cut right after the job stored the batch as taken
    over must not leave its files empty."""
    job_id = _first(tmp_path)
    folder = tmp_path / "jobs" / job_id
    synced: set[int] = set()
    checked: list[int] = []
    real_fsync, real_replace = os.fsync, os.replace

    def fsync(fd: int) -> None:
        real_fsync(fd)
        synced.add(os.fstat(fd).st_ino)

    def replace(src: Any, dst: Any, **kwargs: Any) -> None:
        if Path(dst) == folder / "job.json" and json.loads(Path(src).read_bytes())["batches"] == 2:
            batch = folder / "incoming" / "2"
            entries = [p for p in batch.rglob("*")]
            assert entries
            unsynced = [p for p in [batch, *entries] if os.lstat(p).st_ino not in synced]
            assert not unsynced, f"taken over before these reached the disk: {unsynced}"
            checked.append(2)
        real_replace(src, dst, **kwargs)

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "replace", replace)

    async def run() -> None:
        jobs = _manager(tmp_path)
        await jobs.start()
        await jobs.add_files(job_id, _second_batch())

    asyncio.run(run())
    assert checked == [2]


def test_a_read_error_on_an_accepted_batch_keeps_it_for_the_next_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#999: one read error on the batch's records drops nothing."""
    job_id = _first(tmp_path)
    folder = tmp_path / "jobs" / job_id
    failures = {"left": 1}
    real_open, real_read_text = os.open, pathlib.Path.read_text

    def failing(path: Any) -> None:
        if Path(path).name == "batch.json" and failures["left"]:
            failures["left"] -= 1
            raise OSError(errno.EIO, "I/O error")

    def open_(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        failing(path)
        return real_open(path, flags, *args, **kwargs)

    def read_text(self: pathlib.Path, *args: Any, **kwargs: Any) -> str:
        failing(self)
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(os, "open", open_)
    monkeypatch.setattr(pathlib.Path, "read_text", read_text)

    async def run() -> None:
        jobs = _manager(tmp_path)
        await jobs.start()
        await jobs.add_files(job_id, _second_batch())

    asyncio.run(run())
    assert failures["left"] == 0
    # Kept for the next attempt: the batch, its files and its records.
    assert (folder / "incoming" / "2" / "batch.json").is_file()
    assert (folder / "incoming" / "2" / "files" / "b.md").read_bytes() == b"# b\n"
    # The next start takes it over with its times intact.
    state = _observe(tmp_path)
    assert state[0] == 2
    assert state[3] == {"a.md": b"# a\n", "b.md": b"# b\n", "sub/c.md": b"# c\n"}
    assert state[4] == ["sub/c.md"]
    assert not (folder / "incoming").exists()


def _write_job(root: Path, name: str, body: bytes) -> None:
    (root / "jobs" / name).mkdir(parents=True)
    (root / "jobs" / name / "job.json").write_bytes(body)


def test_one_malformed_job_never_stops_the_start(tmp_path: Path) -> None:
    """#998: a list as root or as id, invalid UTF-8, a wrong type, or a
    job.json in another job's folder is set aside with a plain message."""
    good_id = _first(tmp_path)
    good = json.loads((tmp_path / "jobs" / good_id / "job.json").read_text())
    PROBLEMS.clear()
    _write_job(tmp_path, "0-list", b"[1, 2]")
    _write_job(tmp_path, "1-id-list", json.dumps({**good, "id": ["x"]}).encode())
    _write_job(tmp_path, "2-utf8", b"\xff\xfe{")
    _write_job(tmp_path, "3-type", json.dumps({**good, "id": "3-type", "batches": "x"}).encode())
    _write_job(tmp_path, "4-elsewhere", json.dumps(good).encode())

    async def run() -> list[str]:
        jobs = _manager(tmp_path)
        await jobs.start()
        return [job.id for job in jobs.list()]

    assert asyncio.run(run()) == [good_id]
    joined = "\n".join(str(p) for p in PROBLEMS)
    for name in ("0-list", "1-id-list", "2-utf8", "3-type", "4-elsewhere"):
        assert name in joined
    PROBLEMS.clear()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every folder")
def test_a_jobs_folder_that_cannot_be_listed_never_stops_the_start(tmp_path: Path) -> None:
    _first(tmp_path)
    jobs_root = tmp_path / "jobs"
    jobs_root.chmod(0)
    PROBLEMS.clear()
    try:

        async def run() -> list[str]:
            jobs = _manager(tmp_path)
            await jobs.start()
            return [job.id for job in jobs.list()]

        assert asyncio.run(run()) == []
        assert any("import" in str(p) and "Fix:" in str(p) for p in PROBLEMS)
    finally:
        jobs_root.chmod(stat.S_IRWXU)
        PROBLEMS.clear()
