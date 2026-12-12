"""Import jobs (issue #782): one import across batches, resume, report, disk.

Through :class:`~palaia_hub.importers.jobs.ImportJobManager` over a real
vault engine (git history, batches of commits), the same objects the hub
wires into the dashboard and the MCP import-session tools.
"""

from __future__ import annotations

import asyncio
import errno
import io
import json
import zipfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.importers import ImportService, items_from_batch, items_from_directory
from palaia_hub.importers import jobs as jobs_module
from palaia_hub.importers.items import CLI_LIMITS, LoadResult
from palaia_hub.importers.jobs import (
    ImportJob,
    ImportJobError,
    ImportJobManager,
    InsufficientDiskError,
    _Journal,
)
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
    jobs = _manager(tmp_path, engine, notify=lambda title, body: told.append((title, body)))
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
    jobs: ImportJobManager, name: str, data: bytes, **kwargs: Any
) -> dict[str, int] | None:
    job = await jobs.create(
        vault="work",
        source="mem0",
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
    jobs = _manager(tmp_path, engine, notify=lambda title, _body: told.append(title))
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
