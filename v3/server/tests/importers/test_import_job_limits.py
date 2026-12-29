"""Import jobs stay within the server's disk and memory (rc16 review of #782).

Disk: a zip is unpacked only when the sizes it declares fit, every piece is
checked again while it is written, concurrent jobs count each other's
claims, an apply stops between batches before the margin. Memory: a job
reads its staged files when a source reads them, so what it holds does not
grow with the export. A job the hub keeps stopping in is not started again
and again.

Through :class:`~palaia_hub.importers.jobs.ImportJobManager` over a real
vault engine; the free space comes from a model of the data volume.
"""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from peak_probe import measure_peak

from palaia_hub.i18n import Text
from palaia_hub.importers import ImportOptions, items_from_batch, items_from_directory, sources
from palaia_hub.importers import jobs as jobs_module
from palaia_hub.importers.items import CLI_LIMITS
from palaia_hub.importers.jobs import (
    MAX_CHUNK_BYTES,
    MAX_STALLED_RESTARTS,
    UPLOAD_CLAIM_SECONDS,
    ImportJob,
    ImportJobManager,
    InsufficientDiskError,
    _Journal,
)
from palaia_hub.importers.models import MappedNote
from palaia_hub.importers.registry import resolve_source
from palaia_hub.vault import VaultEngine

pytestmark = pytest.mark.anyio

_MIB = 1024 * 1024


@pytest.fixture
async def engine(tmp_path: Path) -> VaultEngine:
    vault = VaultEngine(tmp_path / "vault", "work")
    await vault.open(purpose="import job limits test vault")
    return vault


@pytest.fixture
def small_margin(monkeypatch: pytest.MonkeyPatch) -> int:
    """A margin of 1 MiB instead of 256 MiB, so a test volume stays small."""
    monkeypatch.setattr(jobs_module, "DISK_MARGIN_BYTES", _MIB)
    return _MIB


class _Volume:
    """The data volume as the jobs see it: ``capacity`` less every byte under
    the jobs folder and what other programs ``taken``; ``lowest`` is the
    least free space any check saw."""

    def __init__(self, root: Path, capacity: int) -> None:
        self.root = root
        self.capacity = capacity
        self.taken = 0
        #: Bytes other programs write between two checks.
        self.growth = 0
        self.lowest = capacity

    def __call__(self, _path: Path) -> int:
        self.taken += self.growth
        used = sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file())
        free = self.capacity - used - self.taken
        self.lowest = min(self.lowest, free)
        return free


def _engine_for(engine: VaultEngine) -> Callable[[str], Awaitable[VaultEngine]]:
    async def engine_for(name: str) -> VaultEngine:
        if name != engine.name:
            raise LookupError(name)
        return engine

    return engine_for


def _manager(
    tmp_path: Path,
    engine: VaultEngine,
    free_bytes: Callable[[Path], int],
    *,
    batch_size: int = 3,
    notify: Callable[[Text, Text, str], object] | None = None,
) -> ImportJobManager:
    return ImportJobManager(
        tmp_path / "jobs",
        _engine_for(engine),
        batch_size=batch_size,
        free_bytes=free_bytes,
        notify=notify,
    )


def _zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


async def _create(jobs: ImportJobManager, size: int, source: str = "obsidian") -> ImportJob:
    return await jobs.create(
        vault="work",
        source=source,
        transport="upload",
        origin="export.zip",
        upload_name="export.zip",
        upload_size=size,
    )


async def _upload(jobs: ImportJobManager, data: bytes, source: str = "obsidian") -> ImportJob:
    job = await _create(jobs, len(data), source)
    for offset in range(0, len(data), MAX_CHUNK_BYTES):
        job = await jobs.receive_chunk(job.id, offset, data[offset : offset + MAX_CHUNK_BYTES])
    return job


def _session_notes(count: int, prefix: str = "note") -> list[tuple[str, bytes, None]]:
    return [
        (f"{prefix} {i:03d}.md", f"# Note {i}\n\nText {i}.\n".encode(), None) for i in range(count)
    ]


# --------------------------------------------------------------------- disk


async def test_a_zip_that_unpacks_past_the_free_space_is_refused_before_unpacking(
    tmp_path: Path, engine: VaultEngine, small_margin: int
) -> None:
    """The review's case, scaled down: a zip of a few KB that unpacks to
    4 MiB passes the job's creation (which can only budget the upload) and
    must be refused before it is unpacked, not fill the disk during the
    preview."""
    volume = _Volume(tmp_path / "jobs", capacity=2 * _MIB)
    jobs = _manager(tmp_path, engine, volume)
    data = _zip({f"export/note {i}.md": b"# Note\n\n" + b"a" * _MIB for i in range(4)})
    job = await _upload(jobs, data)

    await jobs.preview(job.id)
    job = await jobs.wait(job.id, 60)

    assert job.state == "open" and job.preview_counts is None
    assert job.error is not None and "not enough free disk space" in job.error
    folder = jobs.root / job.id
    assert not any((folder / "files").iterdir()), "nothing is unpacked"
    assert (folder / "upload.part").is_file(), "the upload stays for another try"
    assert volume.lowest >= small_margin

    # With room on the disk, the same job goes on.
    volume.capacity = 64 * _MIB
    await jobs.preview(job.id)
    job = await jobs.wait(job.id, 60)
    assert job.error is None and job.preview_counts is not None
    assert job.preview_counts["created"] == 4


async def test_unpacking_stops_before_the_margin_when_the_disk_fills_meanwhile(
    tmp_path: Path, engine: VaultEngine, small_margin: int
) -> None:
    """The declared sizes fit when the unpacking starts, but another program
    fills the disk while it runs: each piece is checked again, so the job
    stops and leaves nothing half-unpacked behind."""
    volume = _Volume(tmp_path / "jobs", capacity=12 * _MIB)
    jobs = _manager(tmp_path, engine, volume)
    data = _zip({f"export/note {i}.md": b"# Note\n\n" + b"a" * _MIB for i in range(4)})
    job = await _upload(jobs, data)
    volume.growth = 2 * _MIB

    await jobs.preview(job.id)
    job = await jobs.wait(job.id, 60)

    assert job.error is not None and "not enough free disk space" in job.error
    assert not any((jobs.root / job.id / "files").iterdir())
    assert volume.lowest >= small_margin


async def test_concurrent_uploads_count_each_others_space(
    tmp_path: Path,
    engine: VaultEngine,
    small_margin: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two uploads created at once cannot both be promised the same free
    space; an upload that has arrived, or that nobody continues, holds none."""
    upload = 2 * _MIB
    # Room for one upload's estimate (upload, unpacked files, a run), not two.
    free = small_margin + 5 * upload + upload // 2
    jobs = _manager(tmp_path, engine, lambda _path: free)
    now = [1000.0]
    monkeypatch.setattr(jobs_module.time, "monotonic", lambda: now[0])

    first = await _create(jobs, upload)
    with pytest.raises(InsufficientDiskError, match="kept for other imports under way"):
        await _create(jobs, upload)
    data = b"x" * upload
    for offset in range(0, upload, MAX_CHUNK_BYTES):
        await jobs.receive_chunk(first.id, offset, data[offset : offset + MAX_CHUNK_BYTES])

    # The first upload is in: it holds nothing more.
    await _create(jobs, upload)
    with pytest.raises(InsufficientDiskError, match="kept for other imports under way"):
        await _create(jobs, upload)
    # The second one stalls (its page was closed): its claim lapses.
    now[0] += UPLOAD_CLAIM_SECONDS + 1
    await _create(jobs, upload)


async def test_a_running_import_keeps_its_space_from_another_one(
    tmp_path: Path,
    engine: VaultEngine,
    small_margin: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    free = [1 << 40]
    jobs = _manager(tmp_path, engine, lambda _path: free[0])
    first = await jobs.create(vault="work", source="obsidian", transport="session", origin="a")
    await jobs.add_files(first.id, items_from_batch(_session_notes(6, "first")))
    second = await jobs.create(vault="work", source="obsidian", transport="session", origin="b")
    await jobs.add_files(second.id, items_from_batch(_session_notes(6, "second")))
    staged = jobs.get(first.id).staged_bytes
    assert jobs.get(second.id).staged_bytes == staged
    run = jobs_module.SPILL_SPACE_FACTOR + jobs_module.APPLY_SPACE_FACTOR
    # Room for one run of either job, not for both.
    free[0] = small_margin + 2 * run * staged - 1

    release = asyncio.Event()
    original = _Journal.begin

    async def begin(self: _Journal, permalinks: Sequence[str]) -> None:
        await release.wait()
        await original(self, permalinks)

    monkeypatch.setattr(_Journal, "begin", begin)
    await jobs.start_apply(first.id)
    for _ in range(200):
        if jobs.get(first.id).state == "running":
            break
        await asyncio.sleep(0.01)
    with pytest.raises(InsufficientDiskError, match="kept for other imports under way"):
        await jobs.start_apply(second.id)

    release.set()
    assert (await jobs.wait(first.id, 60)).state == "done"
    await jobs.start_apply(second.id)
    assert (await jobs.wait(second.id, 60)).state == "done"


async def test_an_apply_stops_between_batches_when_the_disk_fills_and_continues_later(
    tmp_path: Path,
    engine: VaultEngine,
    small_margin: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    free = [1 << 40]
    told: list[str] = []
    jobs = _manager(
        tmp_path,
        engine,
        lambda _path: free[0],
        notify=lambda title, _body, _link: told.append(str(title)),
    )
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, items_from_batch(_session_notes(10)))
    original = _Journal.commit
    commits = 0

    async def commit(self: _Journal, items: Sequence[Any]) -> None:
        nonlocal commits
        await original(self, items)
        commits += 1
        if commits == 2:
            free[0] = small_margin  # another program filled the disk

    monkeypatch.setattr(_Journal, "commit", commit)

    await jobs.start_apply(job.id)
    job = await jobs.wait(job.id, 60)
    assert job.state == "failed"
    assert job.error is not None and "not enough free disk space" in job.error
    assert told == ["Import stopped"]
    written = len(_Journal(jobs.root / job.id).recorded())
    assert written == 6

    free[0] = 1 << 40
    await jobs.start_apply(job.id)
    job = await jobs.wait(job.id, 60)
    assert job.state == "done", job.error
    assert job.counts is not None and job.counts["created"] == 10
    notes = [path for path in engine.catalog if path.startswith("imported/")]
    assert len(notes) == 10


# ------------------------------------------------------------------- restart


async def test_a_job_the_hub_keeps_stopping_in_is_not_started_again_and_again(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A job whose run takes the hub down (it runs out of memory, say) is
    resumed when the hub comes back; when the hub stops in it again and
    again at the same point, it ends as failed instead of looping, and the
    user can continue it later."""
    jobs = _manager(tmp_path, engine, lambda _path: 1 << 40)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, items_from_batch(_session_notes(5)))
    path = jobs.root / job.id / "job.json"
    stored = json.loads(path.read_text())
    stored["state"] = "running"  # the hub died while the apply ran
    path.write_text(json.dumps(stored))

    started: list[str] = []

    def dies(self: ImportJobManager, job: ImportJob, *, dry_run: bool) -> None:
        # The resumed apply takes the hub down again before any batch.
        started.append(job.id)
        job.state = "running"
        self._save(job)

    monkeypatch.setattr(ImportJobManager, "_spawn", dies)
    for _ in range(MAX_STALLED_RESTARTS + 1):
        await _manager(tmp_path, engine, lambda _path: 1 << 40).start()

    assert len(started) == MAX_STALLED_RESTARTS
    stopped = json.loads(path.read_text())
    assert stopped["state"] == "failed"
    assert f"stopped {MAX_STALLED_RESTARTS + 1} times in a row" in stopped["error"]

    # A restart now leaves it alone; the user continues it.
    monkeypatch.undo()
    later = _manager(tmp_path, engine, lambda _path: 1 << 40)
    await later.start()
    assert later.get(job.id).state == "failed"
    await later.start_apply(job.id)
    finished = await later.wait(job.id, 60)
    assert finished.state == "done", finished.error
    assert finished.counts is not None and finished.counts["created"] == 5


async def test_a_hub_stop_after_progress_resumes_as_before(
    tmp_path: Path, engine: VaultEngine
) -> None:
    """Restarts with progress in between are no loop: the job resumes."""
    jobs = _manager(tmp_path, engine, lambda _path: 1 << 40)
    job = await jobs.create(vault="work", source="obsidian", transport="session", origin="t")
    await jobs.add_files(job.id, items_from_batch(_session_notes(5)))
    path = jobs.root / job.id / "job.json"
    journal = jobs.root / job.id / "items.jsonl"
    for written in range(MAX_STALLED_RESTARTS + 1):
        stored = json.loads(path.read_text())
        stored["state"] = "running"
        path.write_text(json.dumps(stored))
        entry = {"source_path": f"x{written}", "permalink": f"p{written}", "outcome": "created"}
        with journal.open("a") as handle:
            handle.write(json.dumps(entry) + "\n")
        restarted = _manager(tmp_path, engine, lambda _path: 1 << 40)
        restarted._spawn = lambda job, *, dry_run: None  # type: ignore[method-assign]
        await restarted.start()
        assert restarted.get(job.id).state == "queued"


# ------------------------------------------------------------------- memory


def _filler(size: int) -> str:
    line = ("word " * 819).strip() + "\n"
    return line * (size // len(line))


def _export(source: str, notes: int, size: int) -> dict[str, bytes]:
    """A generated export of ``notes`` notes of about ``size`` bytes each."""
    text = _filler(size)
    files: dict[str, str] = {}
    for i in range(notes):
        j = (i + 1) % notes
        if source == "auto":
            files[f"Note {i}.md"] = f"# Note {i}\n\nSee [[Note {j}]].\n\n{text}"
        elif source == "notion":
            files[f"Page {i} {i:032x}.md"] = (
                f"# Page {i}\n\nSee [Page {j}](Page%20{j}%20{j:032x}.md).\n\n{text}"
            )
        elif source == "joplin-jex":
            files[f"{i + 1:032x}.md"] = (
                f"Note {i}\n\nSee [Note {j}](:/{j + 1:032x}).\n\n{text}\n"
                f"id: {i + 1:032x}\nparent_id: \nmarkup_language: 1\ntype_: 1"
            )
        elif source == "v2":
            files[f"hot/00000000-0000-4000-8000-{i:012x}.md"] = (
                f"---\nid: 00000000-0000-4000-8000-{i:012x}\ntype: memory\nscope: team\n"
                f"title: Entry {i}\n---\n\n{text}"
            )
        elif source == "basic-memory":
            files[f"notes/note-{i}.md"] = (
                f"---\ntitle: Note {i}\ntype: note\npermalink: notes/note-{i}\n---\n\n"
                f"See [[Note {j}]].\n\n{text}"
            )
        elif source == "openviking":
            files[f"files/entities/notes/note_{i}.md"] = (
                f"Note {i}, see [Note {j}](note_{j}.md).\n\n{text}\n\n<!-- MEMORY_FIELDS\n"
                f'{{"category": "notes", "name": "Note {i}", "memory_type": "entities"}}\n-->\n'
            )
        elif source == "logseq":
            # one long block with an id per page, each referenced by the next
            # page: the link index keeps what a reference shows, not the block
            files[f"pages/note_{i}.md"] = (
                f"- Note {i} {text.replace(chr(10), ' ')}\n"
                f"  id:: 00000000-0000-4000-8000-{i:012x}\n"
                f"- See ((00000000-0000-4000-8000-{j:012x}))\n"
            )
        else:
            raise AssertionError(source)
    if source == "logseq":
        files["logseq/config.edn"] = "{}"
    if source == "openviking":
        root = {"uri": "viking://user/alex/memories"}
        files["_ovpack/manifest.json"] = json.dumps(
            {"kind": "openviking.ovpack", "format_version": 3, "root": root}
        )
    return {f"export/{name}": data.encode() for name, data in files.items()}


async def _apply_probe(home: str, archive: str) -> Callable[[], Awaitable[dict[str, Any]]]:
    """Runs in the measuring process (see ``peak_probe``): upload the staged
    export, then hand back the apply as the part to measure."""
    engine = VaultEngine(Path(home) / "vault", "work")
    await engine.open(purpose="memory test vault")
    jobs = _manager(Path(home), engine, lambda _path: 1 << 40, batch_size=8)
    job = await _upload(jobs, Path(archive).read_bytes(), "auto")

    async def apply() -> dict[str, Any]:
        await jobs.start_apply(job.id)
        done = await jobs.wait(job.id, 600)
        return {"state": done.state, "error": done.error, "counts": done.counts}

    return apply


def _apply_peak(home: Path, notes: int) -> tuple[int, int]:
    """Apply a generated Markdown export of ``notes`` notes of 64 KiB (the
    source detected), uploaded to a job: its size and the peak memory of the
    apply, measured in a process of its own."""
    files = _export("auto", notes, 64 * 1024)
    total = sum(len(data) for data in files.values())
    home.mkdir(parents=True)
    archive = home / "export.zip"
    archive.write_bytes(_zip(files))
    del files
    peak, outcome = measure_peak(_apply_probe, str(home), str(archive))
    assert outcome["state"] == "done", outcome["error"]
    assert outcome["counts"] is not None and outcome["counts"]["created"] == notes, outcome
    return total, peak


def test_an_import_job_holds_no_more_memory_for_a_larger_export(tmp_path: Path) -> None:
    """The review's case: an accepted export must not sit in memory whole
    (it may be gigabytes, and an apply is resumed after a restart). Staged,
    detected, mapped and written, five times the export takes about the
    same memory (a batch is held whole by design, hence small batches).
    Each apply is measured in its own process, so nothing else running in
    the test process counts toward the peak."""
    small_total, small_peak = _apply_peak(tmp_path / "small", 24)
    large_total, large_peak = _apply_peak(tmp_path / "large", 120)
    grown = large_peak - small_peak
    assert grown < (large_total - small_total) / 8, (
        f"peak {small_peak} -> {large_peak} bytes for {small_total} -> {large_total} bytes"
    )


def _map_probe(staged: str, source: str) -> Callable[[], int]:
    """Runs in the measuring process (see ``peak_probe``): the mapping of a
    staged export, notes counted and none kept."""
    sources()  # every source module loaded before the measurement

    def run() -> int:
        load = items_from_directory(Path(staged) / "export", limits=CLI_LIMITS, lazy=True)
        chosen, _ = resolve_source(source, load.items)
        return sum(
            1 for entry in chosen.map(load.items, ImportOptions()) if isinstance(entry, MappedNote)
        )

    return run


@pytest.mark.parametrize(
    "source", ["auto", "notion", "joplin-jex", "v2", "basic-memory", "openviking", "logseq"]
)
def test_every_kind_of_export_is_read_and_mapped_one_note_at_a_time(
    tmp_path: Path, source: str
) -> None:
    """Detection and mapping read a staged file when they need it and keep
    no note's text: the generic Markdown mapping and the sources that see
    the whole export first (Notion, Joplin, v2, Basic Memory, OpenViking,
    whose links between memories are planned before the first is written:
    rc16 review, #914) and Logseq, whose block references are indexed
    before the first page is written (#913). Measured in a process of its
    own, so no other thread of the test process counts toward the peak."""
    root = tmp_path / "staged"
    files = _export(source, 128, 64 * 1024)
    total = sum(len(data) for data in files.values())
    for name, data in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    del files

    peak, mapped = measure_peak(_map_probe, str(root), source)

    assert mapped == 128
    assert peak < total / 5, f"peak {peak} bytes for a {total}-byte export"
