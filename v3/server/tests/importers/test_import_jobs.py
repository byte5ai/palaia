"""Import jobs (issue #782): one import across batches, resume, report, disk.

Through :class:`~palaia_hub.importers.jobs.ImportJobManager` over a real
vault engine (git history, batches of commits), the same objects the hub
wires into the dashboard and the MCP import-session tools.
"""

from __future__ import annotations

import asyncio
import dataclasses
import errno
import io
import json
import shutil
import threading
import zipfile
import zlib
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.importers import ImportService, items_from_batch, items_from_directory
from palaia_hub.importers import jobs as jobs_module
from palaia_hub.importers.items import CLI_LIMITS, ImportLimitError, LoadResult
from palaia_hub.importers.jobs import (
    ImportJob,
    ImportJobError,
    ImportJobManager,
    InsufficientDiskError,
    _Journal,
)
from palaia_hub.state import fs as state_fs
from palaia_hub.vault import VaultEngine

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
async def engine(tmp_path: Path) -> VaultEngine:
    vault = VaultEngine(tmp_path / "vault", "work")
    await vault.open(purpose="import jobs test vault")
    return vault


def _manager(
    tmp_path: Path, engine: VaultEngine, *, batch_size: int = 3, **kwargs: Any
) -> ImportJobManager:
    async def engine_for(name: str) -> VaultEngine:
        if name != engine.name:
            raise LookupError(name)
        return engine

    return ImportJobManager(
        tmp_path / "jobs",
        engine_for,
        batch_size=batch_size,
        free_bytes=kwargs.pop("free_bytes", lambda _path: 1 << 40),
        **kwargs,
    )


def _batches(root: Path, size: int) -> list[LoadResult]:
    """Every file under ``root`` as an agent sends it, ``size`` per batch."""
    files = sorted(p for p in root.rglob("*") if p.is_file())
    entries = [(p.relative_to(root).as_posix(), p.read_bytes(), None) for p in files]
    return [
        items_from_batch(entries[start : start + size]) for start in range(0, len(entries), size)
    ]


def _bodies(engine: VaultEngine) -> dict[str, str]:
    """Every imported note's permalink -> body (frontmatter times aside)."""
    return {
        entry.permalink: engine.read_note_at(path).body
        for path, entry in engine.catalog.items()
        if entry.permalink and not path.startswith("meta/")
    }


async def _finish(jobs: ImportJobManager, job: ImportJob) -> ImportJob:
    return await jobs.wait(job.id, 60)


@pytest.mark.parametrize(
    ("fixture", "source"),
    [
        ("import-notion", "notion"),
        ("import-obsidian", "obsidian"),
        ("import-logseq", "logseq"),
        ("import-letta", "letta"),
    ],
)
async def test_a_session_of_many_batches_is_one_import(
    tmp_path: Path, engine: VaultEngine, fixture: str, source: str
) -> None:
    """The acceptance criterion: an MCP import split into several batches
    resolves links between batches — the vault equals a one-shot import of
    the same files (Notion databases meet their row pages, Logseq and Letta
    are read across their files)."""
    root = FIXTURES / fixture / "source"
    reference = VaultEngine(tmp_path / "reference", "work")
    await reference.open(purpose="one-shot import")

    async def reference_for(_name: str) -> VaultEngine:
        return reference

    whole = items_from_directory(root, limits=CLI_LIMITS)
    expected = await ImportService(reference_for, limits=CLI_LIMITS).apply(
        whole, source=source, vault="work"
    )
    assert expected.created_count > 0

    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source=source, transport="session", origin="test")
    for batch in _batches(root, 2):
        await jobs.add_files(job.id, batch)
    await jobs.start_apply(job.id)
    job = await _finish(jobs, job)

    assert job.state == "done", job.error
    assert job.counts is not None
    assert job.counts["created"] == expected.created_count
    assert _bodies(engine) == _bodies(reference)


async def test_preview_then_apply_report_and_notification(
    tmp_path: Path, engine: VaultEngine
) -> None:
    told: list[tuple[str, str]] = []
    jobs = _manager(
        tmp_path, engine, notify=lambda title, body, _link: told.append((str(title), str(body)))
    )
    job = await jobs.create(vault="work", source="auto", transport="session", origin="agent")
    for batch in _batches(FIXTURES / "import-obsidian" / "source", 3):
        await jobs.add_files(job.id, batch)
    head = engine.git.head()

    await jobs.preview(job.id)
    job = await _finish(jobs, job)
    assert job.state == "open" and job.preview_counts is not None
    assert engine.git.head() == head  # a preview writes nothing
    preview = jobs.report(job.id, "preview")
    assert preview is not None and preview["dry_run"] is True

    await jobs.start_apply(job.id)
    job = await _finish(jobs, job)
    assert job.state == "done"
    assert job.counts is not None
    assert job.counts["created"] == job.preview_counts["created"]
    report = jobs.report(job.id, "apply")
    assert report is not None and report["created"] == job.counts["created"]
    assert [title for title, _ in told] == ["Import finished"]
    # The staged files are gone; the job and its report stay.
    assert not (jobs.root / job.id / "files").exists()
    # Visible to a later reader of the same folder (a reopened dashboard).
    again = _manager(tmp_path, engine)
    assert again.get(job.id).counts == job.counts


async def test_one_bad_item_lands_in_the_report_and_the_rest_imports(
    tmp_path: Path, engine: VaultEngine
) -> None:
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    good = [(f"note {i}.md", f"# Note {i}\n\nText {i}.\n".encode(), None) for i in range(5)]
    await jobs.add_files(job.id, items_from_batch([*good, ("broken.md", b"\xff\xfe\x00bad", None)]))
    await jobs.start_apply(job.id)
    job = await _finish(jobs, job)

    assert job.state == "done"
    assert job.counts is not None and job.counts["created"] == 5
    report = jobs.report(job.id, "apply")
    assert report is not None
    assert [skip["source_path"] for skip in report["skipped"]] == ["broken.md"]


def _notes(count: int) -> list[tuple[str, bytes, None]]:
    return [
        (
            f"folder/note {i:03d}.md",
            f"# Note {i}\n\nSee [[note {(i + 1) % count:03d}]].\n".encode(),
            None,
        )
        for i in range(count)
    ]


async def _stop_after_commits(
    monkeypatch: pytest.MonkeyPatch, commits: int, *, before_record: bool
) -> None:
    """Make the hub "stop" (the job's task is cancelled) after ``commits``
    batches — after recording the last one, or between its write and its
    record (the worst moment: notes on disk, journal not updated)."""
    original = _Journal.commit
    seen = 0

    async def commit(self: _Journal, items: Sequence[Any]) -> None:
        nonlocal seen
        seen += 1
        if seen == commits and before_record:
            raise asyncio.CancelledError
        await original(self, items)
        if seen == commits:
            raise asyncio.CancelledError

    monkeypatch.setattr(_Journal, "commit", commit)


@pytest.mark.parametrize("before_record", [False, True])
async def test_a_restart_in_the_middle_continues_without_duplicates(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch, before_record: bool
) -> None:
    """The acceptance criterion: a hub restart in the middle continues the
    import, and the final count equals a run without restart."""
    jobs = _manager(tmp_path, engine, batch_size=4)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, items_from_batch(_notes(10)))
    await _stop_after_commits(monkeypatch, 2, before_record=before_record)
    await jobs.start_apply(job.id)
    await jobs.wait(job.id, 60)
    stopped = json.loads((jobs.root / job.id / "job.json").read_text())
    assert stopped["state"] == "queued"
    assert 4 <= len(_bodies(engine)) < 10
    monkeypatch.undo()

    # The hub starts again: a new manager over the same folder resumes.
    restarted = _manager(tmp_path, engine, batch_size=4)
    await restarted.start()
    job = await _finish(restarted, restarted.get(job.id))

    assert job.state == "done", job.error
    assert job.counts == {
        "created": 10,
        "already_imported": 0,
        "not_written": 0,
        "unmappable": 0,
        "total": 10,
    }
    assert len(_bodies(engine)) == 10
    report = restarted.report(job.id, "apply")
    assert report is not None
    assert [item["outcome"] for item in report["items"]] == ["created"] * 10
    # No note was written twice, and every write is the import's own.
    log = engine.git._run(["log", "--format=%an%x09%s"]).stdout.splitlines()
    assert all("external edits" not in line for line in log)


async def test_disk_space_is_checked_before_staging_and_writing(
    tmp_path: Path, engine: VaultEngine
) -> None:
    jobs = _manager(tmp_path, engine, free_bytes=lambda _path: 10 * 1024 * 1024)
    with pytest.raises(InsufficientDiskError, match="not enough free disk space"):
        await jobs.create(
            vault="work", source="auto", transport="upload", origin="x", upload_size=1 << 30
        )
    job = await jobs.create(vault="work", source="auto", transport="session", origin="x")
    with pytest.raises(InsufficientDiskError):
        await jobs.add_files(job.id, items_from_batch(_notes(3)))


async def test_a_resumable_upload_takes_chunks_in_order_only(
    tmp_path: Path, engine: VaultEngine
) -> None:
    jobs = _manager(tmp_path, engine)
    data = "".join(f"# Note {i}\n\nbody\n" for i in range(3)).encode()
    job = await jobs.create(
        vault="work",
        source="markdown",
        transport="upload",
        origin="notes.md",
        upload_name="notes.md",
        upload_size=len(data),
    )
    await jobs.receive_chunk(job.id, 0, data[:10])
    with pytest.raises(ImportJobError, match="stands at byte 10"):
        await jobs.receive_chunk(job.id, 20, data[20:])
    await jobs.receive_chunk(job.id, 0, data[:10])  # sent again after a drop: fine
    with pytest.raises(ImportJobError, match="not complete"):
        await jobs.start_apply(job.id)
    await jobs.receive_chunk(job.id, 10, data[10:])
    await jobs.start_apply(job.id)
    job = await _finish(jobs, job)
    assert job.state == "done", job.error
    assert job.counts is not None and job.counts["created"] == 1


# ------------------------------------------------ rc15 review: resume, times, staging, report


def _fail_once(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """The job's next durable write of the file ``name`` fails as on a full disk."""
    original = jobs_module._write_json
    failed = False

    def write(path: Path, payload: Any) -> None:
        nonlocal failed
        if path.name == name and not failed:
            failed = True
            raise OSError(errno.ENOSPC, "No space left on device", str(path))
        original(path, payload)

    monkeypatch.setattr(jobs_module, "_write_json", write)


async def test_a_session_that_wrote_notes_keeps_its_files_and_source(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """rc15 review: a session with B and C, a write error after B, then A
    added: the resume took A's place for B's (the outcomes are recorded by
    position) and reported three notes while the memory held B and C. Once
    an apply wrote notes, the session's files and source stay as they were."""
    jobs = _manager(tmp_path, engine, batch_size=1)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(
        job.id, items_from_batch([("b.md", b"# B\n\nbee\n", None), ("c.md", b"# C\n\nsea\n", None)])
    )
    original = engine.create_notes
    calls = 0

    async def create_notes(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError(errno.ENOSPC, "No space left on device")
        return await original(*args, **kwargs)

    monkeypatch.setattr(engine, "create_notes", create_notes)
    await jobs.start_apply(job.id)
    job = await _finish(jobs, job)
    assert job.state == "failed"
    assert len(_bodies(engine)) == 1
    monkeypatch.undo()

    with pytest.raises(ImportJobError, match="written notes into the memory already"):
        await jobs.add_files(job.id, items_from_batch([("a.md", b"# A\n\nay\n", None)]))
    with pytest.raises(ImportJobError, match="its source cannot change"):
        await jobs.start_apply(job.id, source="markdown")

    await jobs.start_apply(job.id)
    job = await _finish(jobs, job)
    assert job.state == "done", job.error
    assert job.counts is not None and job.counts["created"] == 2 and job.counts["total"] == 2
    report = jobs.report(job.id, "apply")
    assert report is not None
    assert sorted(item["permalink"] for item in report["items"]) == sorted(_bodies(engine))


_EXPIRED_MEM0 = json.dumps(
    {"results": [{"id": "m1", "memory": "Plans the offsite", "expiration_date": "2026-03-31"}]}
).encode()


def _zip_of(entries: dict[str, tuple[bytes, tuple[int, ...]]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, (data, date_time) in entries.items():
            archive.writestr(zipfile.ZipInfo(name, date_time=date_time), data)  # type: ignore[arg-type]
    return buffer.getvalue()


async def _preview_upload(
    jobs: ImportJobManager, name: str, data: bytes, *, source: str = "mem0", **kwargs: Any
) -> dict[str, int] | None:
    job = await jobs.create(
        vault="work",
        source=source,
        transport="upload",
        origin=name,
        upload_name=name,
        upload_size=len(data),
        **kwargs,
    )
    await jobs.receive_chunk(job.id, 0, data)
    await jobs.preview(job.id)
    job = await _finish(jobs, job)
    assert job.error is None, job.error
    return job.preview_counts


async def test_a_job_keeps_a_files_known_or_missing_time(
    tmp_path: Path, engine: VaultEngine
) -> None:
    """rc15 review: staging gave a file without a time of its own the time
    it was staged, and Mem0 judged expiry against that invented export date:
    a memory imported directly was skipped as an MCP session or a dashboard
    upload of the same file."""

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    direct = await ImportService(engine_for, limits=CLI_LIMITS).preview(
        items_from_batch([("alex.json", _EXPIRED_MEM0, None)]), source="mem0", vault="work"
    )
    assert direct.created_count == 1

    jobs = _manager(tmp_path, engine)
    session = await jobs.create(vault="work", source="mem0", transport="session", origin="t")
    await jobs.add_files(session.id, items_from_batch([("alex.json", _EXPIRED_MEM0, None)]))
    await jobs.preview(session.id)
    session = await _finish(jobs, session)
    assert session.preview_counts is not None and session.preview_counts["created"] == 1

    # A single file from the browser: its File.lastModified, else no time.
    untimed = await _preview_upload(jobs, "alex.json", _EXPIRED_MEM0)
    assert untimed is not None and untimed["created"] == 1
    june = datetime(2026, 6, 1, tzinfo=UTC).timestamp()
    late = await _preview_upload(jobs, "alex.json", _EXPIRED_MEM0, upload_modified=june)
    assert late is not None and late["created"] == 0
    march = datetime(2026, 3, 1, tzinfo=UTC).timestamp()
    early = await _preview_upload(jobs, "alex.json", _EXPIRED_MEM0, upload_modified=march)
    assert early is not None and early["created"] == 1

    # A zip entry keeps its own time, or none.
    no_time = _zip_of({"alex.json": (_EXPIRED_MEM0, (1980, 1, 1, 0, 0, 0))})
    counts = await _preview_upload(jobs, "export.zip", no_time)
    assert counts is not None and counts["created"] == 1
    in_june = _zip_of({"alex.json": (_EXPIRED_MEM0, (2026, 6, 1, 12, 0, 0))})
    counts = await _preview_upload(jobs, "export.zip", in_june)
    assert counts is not None and counts["created"] == 0


_TWO_NOTES = b"# One\n\nfirst\n\n# Two\n\nsecond\n"


async def test_a_bear_backup_is_uploaded_under_its_own_name(
    tmp_path: Path, engine: VaultEngine
) -> None:
    """The migration guide tells people to upload the ``.bear2bk`` as it is:
    an upload is unpacked by what it holds, not by its name (issue #1289)."""
    root = FIXTURES / "import-bear" / "source"
    backup = _zip_of(
        {
            f"Backup/{path.relative_to(root).as_posix()}": (
                path.read_bytes(),
                (2026, 1, 1, 0, 0, 0),
            )
            for path in sorted(root.rglob("*"))
            if path.is_file()
        }
    )
    jobs = _manager(tmp_path, engine)

    counts = await _preview_upload(jobs, "Notes.bear2bk", backup, source="auto")

    expected = json.loads((root.parent / "expected" / "report.json").read_text(encoding="utf-8"))
    assert counts is not None
    assert counts["created"] == expected["created"] > 0


@pytest.mark.parametrize("kind", ["zip", "file"])
@pytest.mark.parametrize("failing", ["staged-skipped.json", "staged-untimed.json", "job.json"])
async def test_staging_cut_off_by_a_full_disk_continues_after_a_restart(
    tmp_path: Path,
    engine: VaultEngine,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    failing: str,
) -> None:
    """rc15 review: the zip was removed, or the single file moved, before
    the staging was stored; after a full disk on that write and a restart
    the job said "fully uploaded" and every start failed on the missing
    upload."""
    if kind == "zip":
        name = "export.zip"
        data = _zip_of(
            {
                "export/one.md": (b"# One\n\nfirst\n", (2026, 1, 2, 3, 4, 6)),
                "export/two.md": (b"# Two\n\nsecond\n", (1980, 1, 1, 0, 0, 0)),
            }
        )
        source, expected = "obsidian", 2
    else:
        name, data, source, expected = "notes.md", _TWO_NOTES, "markdown", 1
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(
        vault="work",
        source=source,
        transport="upload",
        origin=name,
        upload_name=name,
        upload_size=len(data),
    )
    await jobs.receive_chunk(job.id, 0, data)
    _fail_once(monkeypatch, failing)
    with pytest.raises(OSError, match="No space left"):
        await jobs.start_apply(job.id)
    monkeypatch.undo()

    # Space freed, the hub restarted: the job starts and imports everything.
    restarted = _manager(tmp_path, engine)
    await restarted.start()
    await restarted.start_apply(job.id)
    job = await _finish(restarted, restarted.get(job.id))
    assert job.state == "done", job.error
    assert job.counts is not None and job.counts["created"] == expected
    assert len(_bodies(engine)) == expected


async def test_a_failed_report_write_leaves_a_job_that_starts_again(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """rc15 review: a full disk on the final report left the notes in the
    memory and the job "running" with no worker, and starting it again was
    refused. Now it fails, starts again, finishes without writing anything
    twice, and stores "done" before its staged files go."""
    told: list[str] = []
    jobs = _manager(tmp_path, engine, notify=lambda title, _body, _link: told.append(str(title)))
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, items_from_batch(_notes(5)))
    _fail_once(monkeypatch, "report.json")
    await jobs.start_apply(job.id)
    job = await _finish(jobs, job)
    assert job.state == "failed"
    assert job.error is not None and "No space left" in job.error
    assert json.loads((jobs.root / job.id / "job.json").read_text())["state"] == "failed"
    assert len(_bodies(engine)) == 5
    monkeypatch.undo()

    stored: list[str] = []
    drop = jobs_module._drop_staging

    def drop_staging(folder: Path) -> None:
        stored.append(json.loads((folder / "job.json").read_text())["state"])
        drop(folder)

    monkeypatch.setattr(jobs_module, "_drop_staging", drop_staging)
    head = engine.git.head()
    await jobs.start_apply(job.id)
    job = await _finish(jobs, job)
    assert job.state == "done", job.error
    assert job.counts is not None and job.counts["created"] == 5
    assert engine.git.head() == head
    assert stored == ["done"]
    assert jobs.report(job.id, "apply") is not None
    assert told == ["Import stopped", "Import finished"]


# ------------------------------------------------ rc16 review: one change at a time, stored states


class _Hold:
    """Holds the job's first thread work named one of ``names`` (staging a
    batch, appending a chunk, unpacking an upload) until :meth:`release`,
    so a second request arrives while it is under way."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
        self.entered = threading.Event()
        self.released = threading.Event()
        self.used = False
        original = asyncio.to_thread
        hold = self

        async def to_thread(fn: Any, /, *args: Any, **kwargs: Any) -> Any:
            if getattr(fn, "__name__", "") in names and not hold.used:
                hold.used = True

                def held() -> Any:
                    hold.entered.set()
                    hold.released.wait(30)
                    return fn(*args, **kwargs)

                return await original(held)
            return await original(fn, *args, **kwargs)

        monkeypatch.setattr(asyncio, "to_thread", to_thread)

    async def overlap(
        self,
        jobs: ImportJobManager,
        job_id: str,
        first: Any,
        second: Any,
        *,
        cancel_first: bool = False,
    ) -> tuple[Any, Any, bool]:
        """Run ``first`` until its held work, then ``second``; release.
        Returns both outcomes and whether ``second`` finished while
        ``first``'s work was held (it must wait for it)."""
        one = asyncio.create_task(first)
        while not self.entered.is_set():
            await asyncio.sleep(0.01)
        if cancel_first:
            one.cancel()  # the caller went away; its work goes on
        two = asyncio.create_task(second)
        try:
            await asyncio.wait_for(asyncio.shield(two), 1)
        except TimeoutError:
            overlapped = False
        else:
            overlapped = True
            await jobs.wait(job_id, 60)  # what it started ran on meanwhile
        self.released.set()
        outcomes = await asyncio.gather(one, two, return_exceptions=True)
        await jobs.wait(job_id, 60)
        return outcomes[0], outcomes[1], overlapped


def _failing_create(monkeypatch: pytest.MonkeyPatch, engine: VaultEngine, call: int) -> None:
    """The engine's ``call``-th batch write fails as on a full disk."""
    original = engine.create_notes
    calls = 0

    async def create_notes(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == call:
            raise OSError(errno.ENOSPC, "No space left on device")
        return await original(*args, **kwargs)

    monkeypatch.setattr(engine, "create_notes", create_notes)


def _two_note_session_files() -> LoadResult:
    return items_from_batch([("a.md", b"# A\n\nay\n", None), ("c.md", b"# C\n\nsea\n", None)])


def _consistent(jobs: ImportJobManager, job: ImportJob, engine: VaultEngine, notes: int) -> None:
    assert job.state == "done", job.error
    assert job.counts is not None
    assert job.counts["created"] == notes and job.counts["total"] == notes
    report = jobs.report(job.id, "apply")
    assert report is not None
    assert sorted(item["permalink"] for item in report["items"]) == sorted(_bodies(engine))
    assert len(_bodies(engine)) == notes


async def test_files_added_while_the_import_starts_are_part_of_it(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """rc16 review: a batch was still being staged when the import
    started; it landed after the first journal entry, a write error
    stopped the apply, and the resume reported three notes with two in the
    memory. A start now waits for a batch under way and freezes the set."""
    jobs = _manager(tmp_path, engine, batch_size=1)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _two_note_session_files())
    _failing_create(monkeypatch, engine, 2)
    hold = _Hold(monkeypatch, "stage")
    added, started, overlapped = await hold.overlap(
        jobs,
        job.id,
        jobs.add_files(job.id, items_from_batch([("b.md", b"# B\n\nbee\n", None)])),
        jobs.start_apply(job.id),
    )
    assert not overlapped, "the start went ahead while a batch was being staged"
    assert isinstance(added, ImportJob) and isinstance(started, ImportJob)
    assert jobs.get(job.id).state == "failed"
    monkeypatch.undo()

    with pytest.raises(ImportJobError):
        await jobs.add_files(job.id, items_from_batch([("d.md", b"# D\n\ndee\n", None)]))
    await jobs.start_apply(job.id)
    _consistent(jobs, await _finish(jobs, job), engine, 3)


async def test_a_batch_cut_off_by_its_caller_still_ends_before_the_start(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The caller of a batch goes away while it is staged (a dropped MCP
    call): its staging thread wrote on after the job's lock would have
    been free. A start waits for it to end."""
    jobs = _manager(tmp_path, engine, batch_size=1)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _two_note_session_files())
    hold = _Hold(monkeypatch, "stage")
    added, started, overlapped = await hold.overlap(
        jobs,
        job.id,
        jobs.add_files(job.id, items_from_batch([("b.md", b"# B\n\nbee\n", None)])),
        jobs.start_apply(job.id),
        cancel_first=True,
    )
    assert not overlapped
    assert isinstance(added, asyncio.CancelledError) and isinstance(started, ImportJob)
    _consistent(jobs, await _finish(jobs, job), engine, 3)


async def test_a_cancel_waits_for_a_batch_under_way(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cancel removed the staged files while a batch was being staged:
    the batch landed afterwards in the cancelled job and stayed there."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _two_note_session_files())
    hold = _Hold(monkeypatch, "stage")
    _added, cancelled, overlapped = await hold.overlap(
        jobs,
        job.id,
        jobs.add_files(job.id, items_from_batch([("b.md", b"# B\n\nbee\n", None)])),
        jobs.cancel(job.id),
    )
    assert not overlapped
    assert isinstance(cancelled, ImportJob) and cancelled.state == "cancelled"
    folder = jobs.root / job.id
    assert not [path for path in folder.rglob("*") if path.is_file() and _staged(folder, path)]
    assert json.loads((folder / "job.json").read_text())["state"] == "cancelled"
    with pytest.raises(ImportJobError):
        await jobs.add_files(job.id, items_from_batch([("d.md", b"# D\n\ndee\n", None)]))


async def test_a_cancel_waits_for_a_chunk_under_way(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same for an upload: a chunk written after the cancel stayed."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(
        vault="work",
        source="markdown",
        transport="upload",
        origin="n.md",
        upload_name="n.md",
        upload_size=len(_TWO_NOTES),
    )
    hold = _Hold(monkeypatch, "append")
    _received, cancelled, overlapped = await hold.overlap(
        jobs, job.id, jobs.receive_chunk(job.id, 0, _TWO_NOTES), jobs.cancel(job.id)
    )
    assert not overlapped
    assert isinstance(cancelled, ImportJob) and cancelled.state == "cancelled"
    folder = jobs.root / job.id
    assert not [path for path in folder.rglob("*") if path.is_file() and _staged(folder, path)]


def _staged(folder: Path, path: Path) -> bool:
    """Whether ``path`` is a staged file or an upload (what a cancel removes)."""
    return path.name == "upload.part" or (folder / "files") in path.parents


def _upload_zip() -> bytes:
    return _zip_of(
        {
            "export/one.md": (b"# One\n\nfirst\n", (2026, 1, 2, 3, 4, 6)),
            "export/two.md": (b"# Two\n\nsecond\n", (2026, 1, 2, 3, 4, 6)),
        }
    )


@pytest.mark.parametrize("second", ["preview", "start", "cancel"])
async def test_a_start_unpacking_its_upload_takes_no_second_request(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch, second: str
) -> None:
    """A start unpacks the upload before it queues the job: a preview, a
    second start or a cancel in between unpacked the same zip a second
    time, ran next to the apply, or revived a cancelled job."""
    jobs = _manager(tmp_path, engine)
    data = _upload_zip()
    job = await jobs.create(
        vault="work",
        source="obsidian",
        transport="upload",
        origin="e.zip",
        upload_name="e.zip",
        upload_size=len(data),
    )
    await jobs.receive_chunk(job.id, 0, data)
    other = {
        "preview": lambda: jobs.preview(job.id),
        "start": lambda: jobs.start_apply(job.id),
        "cancel": lambda: jobs.cancel(job.id),
    }[second]()
    hold = _Hold(monkeypatch, "_stage_upload")
    started, refused, overlapped = await hold.overlap(jobs, job.id, jobs.start_apply(job.id), other)
    assert not overlapped
    assert isinstance(started, ImportJob)
    assert isinstance(refused, ImportJobError), refused
    _consistent(jobs, await _finish(jobs, job), engine, 2)


async def test_a_running_preview_is_not_cancelled_under_its_reads(
    tmp_path: Path, engine: VaultEngine
) -> None:
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _two_note_session_files())
    await jobs.preview(job.id)
    assert jobs.get(job.id).state == "previewing"
    with pytest.raises(ImportJobError, match="preview of this import is running"):
        await jobs.cancel(job.id)
    job = await _finish(jobs, job)
    assert job.state == "open" and job.preview_counts is not None
    assert (await jobs.cancel(job.id)).state == "cancelled"


def _fail_stored_state(monkeypatch: pytest.MonkeyPatch, state: str, times: int = 1) -> None:
    """The next ``times`` writes of ``job.json`` that store ``state`` fail
    as on a full disk."""
    original = jobs_module._write_json
    left = times

    def write(path: Path, payload: Any) -> None:
        nonlocal left
        if path.name == "job.json" and payload.get("state") == state and left:
            left -= 1
            raise OSError(errno.ENOSPC, "No space left on device", str(path))
        original(path, payload)

    monkeypatch.setattr(jobs_module, "_write_json", write)


def _stored(jobs: ImportJobManager, job_id: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((jobs.root / job_id / "job.json").read_text())
    return data


async def test_a_start_that_cannot_store_queued_leaves_the_job_startable(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """rc16 review: a full disk exactly when "queued" was stored left the
    job "queued" in the running hub with no worker, and freeing space did
    not let it start again."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _two_note_session_files())
    _fail_stored_state(monkeypatch, "queued")
    with pytest.raises(OSError, match="No space left"):
        await jobs.start_apply(job.id, consolidation="weekly")
    job = jobs.get(job.id)
    assert job.state == "open" and job.consolidation is None
    assert _stored(jobs, job.id)["state"] == "open"
    assert jobs.list()[0].state == "open"

    await jobs.start_apply(job.id)  # space freed: it starts
    _consistent(jobs, await _finish(jobs, job), engine, 2)


async def test_a_preview_that_cannot_store_its_state_changes_nothing(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same for a preview (stuck "previewing", taking no start) and its
    source change (shown, never stored)."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _two_note_session_files())
    _fail_stored_state(monkeypatch, "previewing")
    with pytest.raises(OSError, match="No space left"):
        await jobs.preview(job.id, source="markdown")
    job = jobs.get(job.id)
    assert job.state == "open" and job.source == "obsidian"
    assert _stored(jobs, job.id)["source"] == "obsidian"
    await jobs.preview(job.id)
    job = await _finish(jobs, job)
    assert job.state == "open" and job.preview_counts is not None


async def test_a_cancel_that_cannot_store_keeps_the_job_and_its_files(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cancel removed the staged files, then failed to store "cancelled":
    the hub showed a cancelled job, the stored one was open without files."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _two_note_session_files())
    _fail_stored_state(monkeypatch, "cancelled")
    with pytest.raises(OSError, match="No space left"):
        await jobs.cancel(job.id)
    assert jobs.get(job.id).state == "open"
    await jobs.start_apply(job.id)
    _consistent(jobs, await _finish(jobs, job), engine, 2)


async def test_a_job_that_cannot_be_stored_is_not_listed(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    jobs = _manager(tmp_path, engine)
    _fail_stored_state(monkeypatch, "open")
    with pytest.raises(OSError, match="No space left"):
        await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    assert jobs.list() == []
    assert not any(jobs.root.iterdir())


@pytest.mark.parametrize("state", ["running", "failed"])
async def test_a_worker_that_cannot_store_its_state_leaves_the_job_startable(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    """The worker's own transitions: "running" not stored ends the run as
    failed; "failed" not stored (the disk still full) still leaves no job
    that claims a worker, so it starts again once there is room."""
    jobs = _manager(tmp_path, engine, batch_size=1)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _two_note_session_files())
    if state == "failed":
        _failing_create(monkeypatch, engine, 2)
    _fail_stored_state(monkeypatch, state)
    await jobs.start_apply(job.id)
    job = await _finish(jobs, job)
    assert job.state == "failed"
    assert _stored(jobs, job.id)["state"] == ("failed" if state == "running" else "running")
    monkeypatch.undo()
    await jobs.start_apply(job.id)
    _consistent(jobs, await _finish(jobs, job), engine, 2)


async def test_a_resume_that_cannot_store_queued_still_resumes(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The hub's start: a resume whose "queued" could not be stored stopped
    the hub's start with the error."""
    jobs = _manager(tmp_path, engine, batch_size=4)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, items_from_batch(_notes(10)))
    await _stop_after_commits(monkeypatch, 1, before_record=False)
    await jobs.start_apply(job.id)
    await jobs.wait(job.id, 60)
    monkeypatch.undo()
    _fail_stored_state(monkeypatch, "queued")
    restarted = _manager(tmp_path, engine, batch_size=4)
    await restarted.start()
    _consistent(restarted, await _finish(restarted, restarted.get(job.id)), engine, 10)


async def test_files_left_by_a_stop_after_a_cancel_go_at_the_next_start(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cancel stores "cancelled" before it removes the staged files; a
    stop in between left them behind, so the hub's start removes them."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _two_note_session_files())
    monkeypatch.setattr(jobs_module, "_drop_staging", lambda _folder: None)
    await jobs.cancel(job.id)
    folder = jobs.root / job.id
    assert [path for path in folder.rglob("*") if path.is_file() and _staged(folder, path)]
    monkeypatch.undo()

    restarted = _manager(tmp_path, engine)
    await restarted.start()
    assert restarted.get(job.id).state == "cancelled"
    assert not [path for path in folder.rglob("*") if path.is_file() and _staged(folder, path)]


# ------------------------------------------------ extra round J6: published rest, batches, start


def _fail_in_turn(monkeypatch: pytest.MonkeyPatch, *states: str) -> None:
    """The writes of ``job.json`` that store ``states``, in this order, fail
    once each as on a full disk; every other write goes through."""
    original = jobs_module._write_json
    left = list(states)

    def write(path: Path, payload: Any) -> None:
        if path.name == "job.json" and left and payload.get("state") == left[0]:
            left.pop(0)
            raise OSError(errno.ENOSPC, "No space left on device", str(path))
        original(path, payload)

    monkeypatch.setattr(jobs_module, "_write_json", write)


def _store_state(jobs: ImportJobManager, job_id: str, state: str) -> None:
    """``job.json`` as a hub leaves it that stopped with the job ``state``."""
    data = _stored(jobs, job_id)
    data["state"] = state
    (jobs.root / job_id / "job.json").write_text(json.dumps(data))


_NEXT_CHANGE: dict[str, tuple[str, Any]] = {
    "cancel": ("cancelled", lambda jobs, job_id: jobs.cancel(job_id)),
    "preview": ("previewing", lambda jobs, job_id: jobs.preview(job_id)),
    "start": ("queued", lambda jobs, job_id: jobs.start_apply(job_id)),
    "add_files": (
        "failed",
        lambda jobs, job_id: jobs.add_files(
            job_id, items_from_batch([("b.md", b"# B\n\nbee\n", None)])
        ),
    ),
}


@pytest.mark.parametrize("change", list(_NEXT_CHANGE))
async def test_a_change_after_a_rest_that_was_not_stored_returns_to_that_rest(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    """Extra round J6: a full disk on "running" and on "failed" left a job
    failed in the hub but queued on disk; a cancel that could not be stored
    then copied "queued" back, with no worker, and no start was taken any
    more once there was room. A failed change returns to the published
    rest, whatever the next change is."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _two_note_session_files())
    state, run = _NEXT_CHANGE[change]
    _fail_in_turn(monkeypatch, "running", "failed", state)
    await jobs.start_apply(job.id)
    job = await _finish(jobs, job)
    assert job.state == "failed"
    assert _stored(jobs, job.id)["state"] == "queued"  # resumes at the next start

    with pytest.raises(OSError, match="No space left"):
        await run(jobs, job.id)
    job = jobs.get(job.id)
    assert job.state == "failed" and job.staged_files == 2
    monkeypatch.undo()

    await jobs.start_apply(job.id)  # space freed: it starts
    _consistent(jobs, await _finish(jobs, job), engine, 2)


async def test_a_rest_the_hubs_start_could_not_store_is_what_a_failed_change_returns_to(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same for the rest the hub's start puts a job at: a preview the
    hub stopped in is open again, also when "open" cannot be stored; a
    preview that then cannot store "previewing" left it previewing for good."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _two_note_session_files())
    _store_state(jobs, job.id, "previewing")
    _fail_in_turn(monkeypatch, "open", "previewing")
    restarted = _manager(tmp_path, engine)
    await restarted.start()
    assert restarted.get(job.id).state == "open"
    assert _stored(restarted, job.id)["state"] == "previewing"

    with pytest.raises(OSError, match="No space left"):
        await restarted.preview(job.id)
    assert restarted.get(job.id).state == "open"
    monkeypatch.undo()
    await restarted.start_apply(job.id)
    _consistent(restarted, await _finish(restarted, restarted.get(job.id)), engine, 2)


@pytest.mark.parametrize(
    ("change", "refusal"), [("preview", "incomplete"), ("start", "incomplete"), ("start", "disk")]
)
async def test_a_refused_change_leaves_the_job_as_it_was(
    tmp_path: Path, engine: VaultEngine, change: str, refusal: str
) -> None:
    """A preview or start that sets the source and is then refused (the
    upload not complete, too little disk) showed the new source, never
    stored."""
    free = [1 << 40]
    jobs = _manager(tmp_path, engine, free_bytes=lambda _path: free[0])
    if refusal == "incomplete":
        job = await jobs.create(
            vault="work",
            source="obsidian",
            transport="upload",
            origin="n.md",
            upload_name="n.md",
            upload_size=len(_TWO_NOTES),
        )
        await jobs.receive_chunk(job.id, 0, _TWO_NOTES[:5])
    else:
        job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
        await jobs.add_files(job.id, _two_note_session_files())
        free[0] = 0
    with pytest.raises(ImportJobError):
        if change == "preview":
            await jobs.preview(job.id, source="markdown")
        else:
            await jobs.start_apply(job.id, source="markdown", consolidation="weekly")
    job = jobs.get(job.id)
    assert (job.state, job.source, job.consolidation) == ("open", "obsidian", None)
    assert _stored(jobs, job.id)["source"] == "obsidian"


def _first_note() -> LoadResult:
    return items_from_batch([("a.md", b"# A\n\nfirst\n", None)])


def _imported_only_the_first(jobs: ImportJobManager, job: ImportJob, engine: VaultEngine) -> None:
    _consistent(jobs, job, engine, 1)
    bodies = list(_bodies(engine).values())
    assert any("first" in body for body in bodies) and not any("refused" in b for b in bodies)


@pytest.mark.parametrize("second", ["new", "replacement"])
async def test_a_batch_the_job_could_not_store_is_never_imported(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch, second: str
) -> None:
    """Extra round J6: a second batch whose job.json write met a full disk
    was already in files/: the status counted one file and the import
    wrote two notes, the refused one among them (or the refused copy in
    place of the accepted one)."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _first_note())
    path = "b.md" if second == "new" else "a.md"
    _fail_stored_state(monkeypatch, "open")
    with pytest.raises(OSError, match="No space left"):
        await jobs.add_files(job.id, items_from_batch([(path, b"# R\n\nrefused\n", None)]))
    assert jobs.get(job.id).staged_files == 1
    monkeypatch.undo()
    await jobs.start_apply(job.id)
    _imported_only_the_first(jobs, await _finish(jobs, job), engine)


@pytest.mark.parametrize("step", ["copy", "record", "job"])
async def test_a_batch_cut_off_at_any_step_leaves_the_files_and_records_taken_before(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """Every step of staging a batch fails in turn (a file's copy, the
    batch's records, the job's state): nothing of the batch counts, neither
    its files (a replacement of an accepted file included) nor its records
    of file times and left-out entries."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _first_note())  # a.md without a time of its own
    folder = jobs.root / job.id
    assert json.loads((folder / "staged-untimed.json").read_text()) == ["a.md"]
    batch = items_from_batch(
        [
            ("a.md", b"# A\n\nrefused\n", datetime(2026, 1, 2, tzinfo=UTC)),
            ("b.md", b"# B\n\nrefused\n", None),
            ("x.png", b"\x89PNG\x00\x00", None),
        ]
    )
    if step == "copy":
        original = state_fs.write_new_from
        copies = 0

        def copy(*args: Any, **kwargs: Any) -> Any:
            nonlocal copies
            copies += 1
            if copies == 2:
                raise OSError(errno.ENOSPC, "No space left on device")
            return original(*args, **kwargs)

        monkeypatch.setattr(state_fs, "write_new_from", copy)
    elif step == "record":
        _fail_once(monkeypatch, "batch.json")
    else:
        _fail_stored_state(monkeypatch, "open")
    with pytest.raises(OSError, match="No space left"):
        await jobs.add_files(job.id, batch)
    monkeypatch.undo()
    assert jobs.get(job.id).staged_files == 1
    assert json.loads((folder / "staged-untimed.json").read_text()) == ["a.md"]
    assert not (folder / "staged-skipped.json").exists()
    assert [p.name for p in (folder / "files").rglob("*")] == ["a.md"]
    assert not (folder / "incoming").exists()
    await jobs.start_apply(job.id)
    _imported_only_the_first(jobs, await _finish(jobs, job), engine)


@pytest.mark.parametrize("restart", [False, True])
@pytest.mark.parametrize("stop", ["before_the_move", "after_the_move"])
async def test_a_batch_taken_over_but_not_moved_in_is_imported_once(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch, stop: str, restart: bool
) -> None:
    """A batch the job stored as taken over whose move into files/ was cut
    off (before it began, or after the files moved and before its folder
    went): it is finished before anything reads the staged files, in the
    same hub or after a restart, and imported exactly once."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _first_note())
    if stop == "before_the_move":

        def take_over(_folder: Path, _batch: Path) -> None:
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(jobs_module, "_take_over", take_over)
    else:
        original = shutil.rmtree

        def rmtree(path: Any, *args: Any, **kwargs: Any) -> None:
            if Path(path).name.isdigit() and not args and not kwargs:
                raise OSError(errno.EIO, "Input/output error", str(path))
            original(path, *args, **kwargs)

        monkeypatch.setattr(shutil, "rmtree", rmtree)
    added = await jobs.add_files(
        job.id, items_from_batch([("b.md", b"# B\n\nbee\n", None), ("a.md", b"# A2\n\nay\n", None)])
    )
    assert added.staged_files == 2
    assert (jobs.root / job.id / "incoming" / "2").is_dir()
    monkeypatch.undo()
    if restart:
        jobs = _manager(tmp_path, engine)
        await jobs.start()
        assert not (jobs.root / job.id / "incoming").exists()
    await jobs.start_apply(job.id)
    _consistent(jobs, await _finish(jobs, jobs.get(job.id)), engine, 2)
    assert not any("first" in body for body in _bodies(engine).values())


async def test_a_batch_the_job_never_took_is_removed_and_not_imported(
    tmp_path: Path, engine: VaultEngine
) -> None:
    """A batch written aside when the hub stopped before the job took it
    over (or anything else found under incoming/) goes at the next start."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _first_note())
    incoming = jobs.root / job.id / "incoming"
    (incoming / "2" / "files").mkdir(parents=True)
    (incoming / "2" / "files" / "b.md").write_bytes(b"# B\n\nrefused\n")
    (incoming / "junk").write_bytes(b"x")
    restarted = _manager(tmp_path, engine)
    await restarted.start()
    assert not incoming.exists()
    await restarted.start_apply(job.id)
    _imported_only_the_first(restarted, await _finish(restarted, restarted.get(job.id)), engine)


async def test_a_file_where_another_has_a_folder_is_refused_before_it_is_taken(
    tmp_path: Path, engine: VaultEngine
) -> None:
    """A batch that could never be moved into files/ (a file named like a
    folder of the import) is refused before the job takes it over."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, _first_note())
    with pytest.raises(ImportJobError, match="folder of the same name"):
        await jobs.add_files(job.id, items_from_batch([("a.md/b.md", b"# R\n\nrefused\n", None)]))
    assert jobs.get(job.id).staged_files == 1
    await jobs.start_apply(job.id)
    _imported_only_the_first(jobs, await _finish(jobs, job), engine)


@pytest.mark.parametrize("leftover", ["upload", "journal", "batch"])
async def test_one_jobs_leftovers_never_stop_the_hubs_start(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch, leftover: str
) -> None:
    """Extra round J6: a cancelled upload whose upload.part the hub's user
    may not delete raised at every start of the hub, so the hub never came
    up. Each job is taken up on its own: one that fails (its leftovers, its
    journal, a batch to move in) is logged and at rest, the others resume."""
    jobs = _manager(tmp_path, engine)
    if leftover == "upload":
        bad = await jobs.create(
            vault="work",
            source="markdown",
            transport="upload",
            origin="n.md",
            upload_name="n.md",
            upload_size=len(_TWO_NOTES),
        )
        await jobs.receive_chunk(bad.id, 0, _TWO_NOTES[:5])
        unlink = Path.unlink

        def refuse(self: Path, missing_ok: bool = False) -> None:
            if self.name == "upload.part":
                raise PermissionError(errno.EACCES, "Permission denied", str(self))
            unlink(self, missing_ok=missing_ok)

        monkeypatch.setattr(Path, "unlink", refuse)
        assert (await jobs.cancel(bad.id)).state == "cancelled"
        expected = "cancelled"
    else:
        bad = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
        await jobs.add_files(bad.id, items_from_batch([("x.md", b"# X\n\nex\n", None)]))
        if leftover == "journal":
            (jobs.root / bad.id / "items.jsonl").write_text("")
            _store_state(jobs, bad.id, "running")
            recorded = _Journal.recorded

            def unreadable(self: _Journal) -> Any:
                if self._items.parent.name == bad.id:
                    raise PermissionError(errno.EACCES, "Permission denied")
                return recorded(self)

            monkeypatch.setattr(_Journal, "recorded", unreadable)
            expected = "failed"
        else:
            original = jobs_module._take_over

            def take_over(folder: Path, batch: Path) -> None:
                if folder.name == bad.id:
                    raise PermissionError(errno.EACCES, "Permission denied")
                original(folder, batch)

            monkeypatch.setattr(jobs_module, "_take_over", take_over)
            await jobs.add_files(bad.id, items_from_batch([("y.md", b"# Y\n\nwhy\n", None)]))
            expected = "open"
    good = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(good.id, _two_note_session_files())
    _store_state(jobs, good.id, "queued")  # the hub stopped right after the start

    restarted = _manager(tmp_path, engine)
    await restarted.start()
    assert restarted.get(bad.id).state == expected
    if leftover == "journal":
        assert "could not take this import up again" in (restarted.get(bad.id).error or "")
        assert _stored(restarted, bad.id)["state"] == "failed"
    _consistent(restarted, await _finish(restarted, restarted.get(good.id)), engine, 2)


async def _uploaded(jobs: ImportJobManager, name: str, data: bytes, source: str) -> ImportJob:
    job = await jobs.create(
        vault="work",
        source=source,
        transport="upload",
        origin=name,
        upload_name=name,
        upload_size=len(data),
    )
    return await jobs.receive_chunk(job.id, 0, data)


async def test_the_source_of_an_upload_unpacked_for_auto_can_still_be_picked(
    tmp_path: Path, engine: VaultEngine
) -> None:
    """Issue #922: the dashboard offered the sources that fit a zip checked
    with ``auto``; the pick was refused, the upload being unpacked already."""
    jobs = _manager(tmp_path, engine)
    job = await _uploaded(jobs, "e.zip", _upload_zip(), "auto")
    await jobs.preview(job.id)
    job = await _finish(jobs, job)
    assert job.staged and job.preview_counts is not None

    await jobs.preview(job.id, source="obsidian")
    job = await _finish(jobs, job)
    assert job.error is None, job.error
    assert job.source == "obsidian" and job.detected_source == "obsidian"
    assert job.preview_counts is not None and job.preview_counts["created"] == 2

    # An upload staged for one source only (rc16) keeps it.
    job.staged_all = False
    with pytest.raises(ImportJobError, match="its source cannot change"):
        await jobs.preview(job.id, source="markdown")
    assert jobs.get(job.id).source == "obsidian"


async def test_a_start_refused_for_disk_space_keeps_the_jobs_source(
    tmp_path: Path, engine: VaultEngine
) -> None:
    """Issue #967: a start with another source that the disk check refused
    kept that source, and the next start imported the Markdown note with
    it: not assignable."""
    free = {"bytes": 1 << 40}
    jobs = _manager(tmp_path, engine, free_bytes=lambda _path: free["bytes"])
    job = await _uploaded(jobs, "notes.md", _TWO_NOTES, "markdown")
    free["bytes"] = jobs_module.DISK_MARGIN_BYTES  # full once the upload is in
    with pytest.raises(InsufficientDiskError):
        await jobs.start_apply(job.id, source="mem0")
    assert jobs.get(job.id).source == "markdown"
    assert _stored(jobs, job.id)["source"] == "markdown"

    free["bytes"] = 1 << 40
    await jobs.start_apply(job.id)
    job = await _finish(jobs, job)
    assert job.state == "done", job.error
    assert job.counts is not None and job.counts["created"] == 1


async def test_a_session_counts_a_file_sent_again_once(tmp_path: Path, engine: VaultEngine) -> None:
    """Issue #930: a file sent again replaces its copy, so the session's
    size does not grow; and the file count is checked when a batch comes,
    not only at the preview."""
    data = b"# A\n\n" + b"x" * 18  # 23 bytes
    limits = dataclasses.replace(CLI_LIMITS, max_items=1, max_total_bytes=32)
    jobs = _manager(tmp_path, engine, limits=limits)
    job = await jobs.create(vault="work", source="markdown", transport="session", origin="t")
    await jobs.add_files(job.id, items_from_batch([("a.md", data, None)]))
    job = await jobs.add_files(job.id, items_from_batch([("a.md", data, None)]))
    assert (job.staged_files, job.staged_bytes) == (1, len(data))

    with pytest.raises(ImportLimitError, match="more than 1 files"):
        await jobs.add_files(job.id, items_from_batch([("b.md", b"# B\n", None)]))
    assert jobs.get(job.id).staged_files == 1


async def test_a_batch_of_skipped_files_only_keeps_their_report(
    tmp_path: Path, engine: VaultEngine
) -> None:
    """Issue #980: a batch whose every file was skipped (attachments) ended
    in FileNotFoundError instead of storing the skips for the report."""
    jobs = _manager(tmp_path, engine)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, items_from_batch([("one.md", b"# One\n\nfirst\n", None)]))
    skipped = items_from_batch([("pic.png", b"\x89PNG\r\n\x1a\n\x00\x00", None)])
    assert not skipped.items and skipped.skipped
    job = await jobs.add_files(job.id, skipped)
    assert job.batches == 2 and job.staged_files == 1

    await jobs.preview(job.id)
    job = await _finish(jobs, job)
    report = jobs.report(job.id, "preview")
    assert report is not None
    assert [entry["source_path"] for entry in report["skipped"]] == ["pic.png"]


async def test_the_hub_records_each_upload_chunk_with_its_checksum(
    tmp_path: Path, engine: VaultEngine
) -> None:
    """Issue #921: a browser continuing a cut-off upload compares its file
    with what the hub holds, chunk by chunk."""
    jobs = _manager(tmp_path, engine)
    data = _upload_zip()
    job = await jobs.create(
        vault="work",
        source="auto",
        transport="upload",
        origin="e.zip",
        upload_name="e.zip",
        upload_size=len(data),
    )
    await jobs.receive_chunk(job.id, 0, data[:100])
    await jobs.receive_chunk(job.id, 0, data[:100])  # sent again: acknowledged
    await jobs.receive_chunk(job.id, 100, data[100:])
    assert jobs.upload_chunks(job.id) == (
        (0, 100, zlib.crc32(data[:100])),
        (100, len(data) - 100, zlib.crc32(data[100:])),
    )
    restarted = _manager(tmp_path, engine)
    await restarted.start()
    assert restarted.upload_chunks(job.id) == jobs.upload_chunks(job.id)
