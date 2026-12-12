"""Import jobs: large imports that finish (issue #782, #760).

An import job is the hub's own piece of work, independent of the browser
or the AI chat that started it. Its files are staged first in a folder on
the hub's data volume — by a chunked, resumable dashboard upload, or by an
agent's import session that sends any number of batches — and every
preview and apply runs on the whole staged set, so the job is ONE import:
links between notes in different batches resolve, a Notion database meets
its row pages, a Logseq or Letta export is read across its files.

Layout under the jobs root (``<hub home>/import-jobs/<id>/``):

- ``job.json`` — the job's state, choices and progress (:class:`ImportJob`),
  rewritten atomically after each change;
- ``upload.part`` — a dashboard upload as it arrives, chunk by chunk;
- ``files/`` — the staged files, as the import source names them;
- ``staged-skipped.json`` — entries of an uploaded zip that were not
  unpacked, with the reason, for the report;
- ``staged-untimed.json`` — the staged files whose source gave no time of
  their own (a file on disk always has one: the time it was staged, which
  must not pass for the export's, rc15 review);
- ``items.jsonl`` and ``pending.json`` — the apply's journal
  (:class:`~.runner.ImportJournal`): the outcomes of the batches written so
  far and the permalinks of the batch being written;
- ``preview.json`` / ``report.json`` — the last preview's and the apply's
  full report;
- ``work/`` — the mapped notes of a running import, spilled to disk.

**Resume.** A job that was running when the hub stopped (a restart, an
update) is started again when the hub starts and continues after the last
batch it recorded; imports are idempotent by permalink, and the batch that
was being written is counted as this job's, so nothing is duplicated and
the final counts equal those of a run that never stopped. The journal
records outcomes by their position among the mapped notes, so once an
apply has written notes the job's files and source stay as they are
(rc15 review: a file added after a failed apply took the place of one
already written); more files go into a new import.

**Staging is stored before the upload goes** (rc15 review): an uploaded
zip is removed only after the job records its staged files, and a single
file is moved into ``files/`` after its records are written, so a stop or
a full disk anywhere in between leaves either the upload or complete
staged files, and the job starts again from them. A job ends ``done`` only
once its report is stored, and its staged files go after that; a failure
on the way leaves it ``failed``, and starting it again finishes it from
its journal without writing anything twice.

A job that keeps the hub from running (it stopped while the job ran, again
and again, without the job getting further: the server running out of
memory, say) is not started again by itself: after
:data:`MAX_STALLED_RESTARTS` such restarts it ends as failed, with a
message, and the user starts it again when the cause is gone.

**One change at a time** (rc16 review): everything that changes a job
from outside — a chunk of its upload, a batch of its files, its source, a
preview, a start, a cancel — runs under the job's own lock and to its end,
even when the caller goes away in between. So the files and the source a
start reads are the whole set the job took before it, a file sent while
it starts is either in that set or refused (the job is no longer open),
and a cancel never meets a staging still writing.

**A state is shown only once it is stored** (rc16 review): every change
of a job is written to ``job.json`` first; when that write fails (a full
disk), the job is put back to what is stored and the caller gets the
error, so a start that could not store "queued" leaves the job as it was,
to be started again once there is room. A worker that ends always leaves
its job at rest (open, failed, done); if even that cannot be stored, the
stored state still says the import is under way, and the hub's next start
continues it.

**One bad item never stops the job.** The import core reports an item it
cannot map or write as skipped, with its reason, and goes on; the job
report lists them.

**Disk space** (rc16 review): every write a job makes is budgeted against
the free space of the data volume minus :data:`DISK_MARGIN_BYTES` and the
space other jobs have claimed for writes they are making (an upload under
way, a zip being unpacked, a preview or an apply). Before a zip is
unpacked, the sizes its entries declare (bounded by the import's size cap)
are checked; while it is unpacked, every piece is checked again, so a zip
whose headers understate it, or a disk that fills from elsewhere, stops
the job before the margin is reached. An upload is checked chunk by
chunk, an apply between its batches. A refusal says how much is needed
and what to do; nothing half-written stays behind.

**Memory**: the staged files stay on disk and are read when a source reads
them (``items_from_directory(..., lazy=True)``), so the job holds no file's
content, whatever the size of the export.

**Consolidation** (issue #782 item 5, SPEC-702): asking the user whether
and when consolidation runs on the imported notes is part of the job
(:attr:`ImportJob.consolidation`), but SPEC-702 is not implemented yet; the
field is carried and reported and nothing acts on it. When consolidation
ships, it reads the answer from here.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import dataclasses
import json
import logging
import os
import secrets
import shutil
import threading
import time
import zipfile
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from .items import (
    JOB_LIMITS,
    ImportLimitError,
    ImportLimits,
    LoadResult,
    UnsafePathError,
    extract_zip,
    items_from_directory,
    normalize_item_path,
)
from .models import Destination, ImportedItem, ImportOptions, ImportReport, SkippedItem
from .registry import AUTO, AmbiguousSourceError, LoaderFilter, get_source
from .runner import BATCH_SIZE, DISK_CHECK_BYTES
from .service import EngineFor, ImportService

logger = logging.getLogger("palaia_hub.importers.jobs")

JobState = Literal["open", "previewing", "queued", "running", "done", "failed", "cancelled"]
Transport = Literal["upload", "session"]

#: States in which a job takes files and can be previewed or started.
OPEN_STATES: frozenset[str] = frozenset({"open", "failed"})
#: States that end a job.
FINAL_STATES: frozenset[str] = frozenset({"done", "cancelled"})

#: The jobs' folder under the hub's home (its data volume).
IMPORT_JOBS_RELATIVE_PATH = "import-jobs"

#: Disk space kept free beyond what an import needs.
DISK_MARGIN_BYTES = 256 * 1024 * 1024
#: An apply writes the notes and git stores them again: about twice what
#: is staged (Markdown is a little larger than the source text, git packs).
APPLY_SPACE_FACTOR = 2
#: A preview and an apply first spill the mapped notes to the job's
#: ``work/`` folder: about as much as is staged.
SPILL_SPACE_FACTOR = 1
#: What a run of the staged files writes, per staged byte (spill and apply).
_RUN_FACTOR = SPILL_SPACE_FACTOR + APPLY_SPACE_FACTOR
#: An upload claims the space for its rest while chunks arrive; the claim
#: lapses when none arrived for this long (the page was closed), so an
#: upload nobody continues holds no space (the next chunk claims it again).
UPLOAD_CLAIM_SECONDS = 15 * 60
#: Hub stops during a job's apply, in a row at the same point of the job
#: (no batch recorded in between), after which the job is not resumed.
MAX_STALLED_RESTARTS = 2
#: Dashboard chunks are at most this large (below the packaged nginx's
#: ``client_max_body_size`` of 16 MB).
MAX_CHUNK_BYTES = 8 * 1024 * 1024

_UPLOAD = "upload.part"
_FILES = "files"
_STAGED_SKIPPED = "staged-skipped.json"
_UNTIMED = "staged-untimed.json"
_ITEMS = "items.jsonl"
_PENDING = "pending.json"
_PREVIEW = "preview.json"
_REPORT = "report.json"
_WORK = "work"
_JOB = "job.json"


class ImportJobError(ValueError):
    """A request a job cannot take in its state, or input it refuses; the
    message says what to do."""


class UnknownImportJobError(LookupError):
    """No import job has this id."""


class InsufficientDiskError(ImportJobError):
    """The data volume has too little free space for the import."""


#: Reports the end of a job to the user: ``(title, body)``.
Notify = Callable[[str, str], object]


async def _to_end[T](work: Awaitable[T]) -> T:
    """Await ``work`` to its end even when the caller is cancelled (the
    cancellation is raised once it ended): a change of a job or a write to
    its folder never stops half-way, and a thread is never left writing
    after its lock was released."""
    task = asyncio.ensure_future(work)
    cancelled = False
    while not task.done():
        try:
            await asyncio.wait({task})
        except asyncio.CancelledError:
            cancelled = True
    if cancelled:
        raise asyncio.CancelledError
    return task.result()


@dataclass
class ImportJob:
    """One import job, as stored in ``job.json`` and shown to the user."""

    id: str
    vault: str
    source: str
    transport: Transport
    origin: str
    state: JobState = "open"
    exported_at: str | None = None
    destination: Destination | None = None
    options: dict[str, str] = field(default_factory=dict)
    #: The user's answer to "should consolidation run on these notes, and
    #: when" (issue #782 item 5). SPEC-702 is not implemented yet: carried,
    #: never acted on.
    consolidation: str | None = None
    created_at: str = ""
    updated_at: str = ""
    #: A dashboard upload: its file name and size, and how much arrived.
    upload_name: str = ""
    upload_size: int = 0
    upload_received: int = 0
    #: When the uploaded file last changed, in seconds since the epoch, as
    #: the browser knows it (``File.lastModified``); ``None`` when unknown.
    #: A single uploaded file has this time as its own; a zip's entries
    #: carry theirs.
    upload_modified: float | None = None
    #: Files staged (unpacked upload, or session batches) and their bytes.
    staged: bool = False
    staged_files: int = 0
    staged_bytes: int = 0
    #: Progress of the running preview or apply: items decided / total.
    done: int = 0
    total: int = 0
    #: The source that was used (``source`` may be ``auto``).
    detected_source: str | None = None
    #: Counts of the last preview and of the apply.
    preview_counts: dict[str, int] | None = None
    counts: dict[str, int] | None = None
    error: str | None = None
    #: When the files match several sources equally well: ``{name, label}``
    #: of each, for the user to pick one (then preview again with it).
    candidates: list[dict[str, str]] | None = None
    #: How often the apply was resumed after the hub stopped.
    resumed: int = 0
    #: Journal entries when the apply was last resumed after the hub
    #: stopped, and how many such resumes in a row found no new entry.
    resume_mark: int | None = None
    stalled_restarts: int = 0
    #: The share of the apply's notes already decided (0 to 1), so an apply
    #: started again budgets the disk space of what is left only.
    applied: float = 0.0
    started_at: str | None = None
    finished_at: str | None = None

    def to_json(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> ImportJob:
        names = {item.name for item in dataclasses.fields(cls)}
        return cls(**{key: value for key, value in data.items() if key in names})


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _counts(report: ImportReport) -> dict[str, int]:
    return {
        "created": report.created_count,
        "already_imported": report.already_imported_count,
        "not_written": sum(1 for item in report.items if item.outcome == "skipped"),
        "unmappable": report.unmappable_count,
        "total": report.total_count,
    }


def _size(count: int) -> str:
    gib = 1024 * 1024 * 1024
    if count >= gib:
        return f"{count / gib:.1f} GB"
    return f"{count / (1024 * 1024):.0f} MB"


class _Journal:
    """The apply's :class:`~.runner.ImportJournal`, in the job's folder."""

    def __init__(self, folder: Path) -> None:
        self._items = folder / _ITEMS
        self._pending = folder / _PENDING

    def recorded(self) -> list[ImportedItem]:
        if not self._items.exists():
            return []
        items: list[ImportedItem] = []
        with self._items.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    items.append(ImportedItem(**json.loads(line)))
                except (ValueError, TypeError):
                    # A line cut by a power loss: everything after it is
                    # decided again (idempotently).
                    break
        return items

    def pending(self) -> frozenset[str]:
        try:
            return frozenset(json.loads(self._pending.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return frozenset()

    async def begin(self, permalinks: Sequence[str]) -> None:
        await asyncio.to_thread(_write_json, self._pending, list(permalinks))

    async def commit(self, items: Sequence[ImportedItem]) -> None:
        def run() -> None:
            with self._items.open("a", encoding="utf-8") as handle:
                for item in items:
                    handle.write(json.dumps(dataclasses.asdict(item)) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            self._pending.unlink(missing_ok=True)

        await asyncio.to_thread(run)


def _write_json(path: Path, payload: Any) -> None:
    """Write ``payload`` to ``path`` atomically and durably."""
    temp = path.with_name(f".{path.name}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle)
        handle.flush()
        os.fsync(handle.fileno())
    temp.replace(path)


class ImportJobManager:
    """Every import job of one hub: create, stage, preview, apply, resume.

    ``engine_for`` opens a memory by name (an unknown one raises a
    ``LookupError``); ``notify`` reports a job's end to the user (the
    dashboard's notification center). One apply runs at a time; previews
    run next to it (they write nothing).
    """

    def __init__(
        self,
        root: Path,
        engine_for: EngineFor,
        *,
        notify: Notify | None = None,
        limits: ImportLimits = JOB_LIMITS,
        batch_size: int = BATCH_SIZE,
        free_bytes: Callable[[Path], int] | None = None,
    ) -> None:
        self.root = Path(root)
        self._engine_for = engine_for
        self._notify = notify
        self.limits = limits
        self.batch_size = batch_size
        self._free_bytes = free_bytes or (lambda path: shutil.disk_usage(path).free)
        self._jobs: dict[str, ImportJob] = {}
        #: Each job as ``job.json`` holds it (see :meth:`_save`).
        self._stored: dict[str, ImportJob] = {}
        #: One lock per job: changes from outside run one at a time.
        self._locks: dict[str, asyncio.Lock] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._apply_lock = asyncio.Lock()
        self._loaded = False
        #: Job id -> (disk bytes it is still about to write, when the claim
        #: lapses or ``None``), see the module doc; staging runs in worker
        #: threads, hence the lock.
        self._claims: dict[str, tuple[int, float | None]] = {}
        self._claims_lock = threading.Lock()

    # ------------------------------------------------------------ lifecycle

    async def start(self) -> None:
        """Load the stored jobs and resume the ones the hub stopped in."""
        self._load()
        for job in list(self._jobs.values()):
            if job.state == "previewing":
                # A preview writes nothing: it is simply asked for again.
                job.state = "open"
                self._rest(job)
            elif job.state in ("queued", "running"):
                if job.state == "running" and self._stalled(job):
                    continue
                job.state = "queued"
                # Not stored (a full disk): the job still resumes, and its
                # worker ends it as failed if the disk is still full.
                self._rest(job)
                logger.info("resuming import job %s into %r", job.id, job.vault)
                self._spawn(job, dry_run=False)
            elif job.state in FINAL_STATES:
                # The hub stopped between storing the end and removing the
                # staged files: they only take room.
                await asyncio.to_thread(_drop_staging, self._folder(job))

    def _stalled(self, job: ImportJob) -> bool:
        """Count a restart of the hub during ``job``'s apply; end the job as
        failed when the hub stopped in it :data:`MAX_STALLED_RESTARTS` times
        in a row without a batch recorded in between (it would be started
        into the same stop again and again)."""
        job.resumed += 1
        recorded = len(_Journal(self._folder(job)).recorded())
        job.stalled_restarts = job.stalled_restarts + 1 if job.resume_mark == recorded else 0
        job.resume_mark = recorded
        if job.stalled_restarts < MAX_STALLED_RESTARTS:
            return False
        logger.warning(
            "import job %s into %r stopped the hub %d times without progress; not resumed",
            job.id,
            job.vault,
            job.stalled_restarts + 1,
        )
        job.state = "failed"
        job.error = (
            f"palaia stopped {job.stalled_restarts + 1} times in a row at the same point of "
            f"this import (for example because the server ran out of memory), so it did not "
            f"start the import again by itself."
        )
        job.finished_at = _now()
        self._rest(job)
        self._tell(
            "Import stopped",
            f"The import of {job.origin} into the memory {job.vault!r} stopped: {job.error} "
            f"Start it again in Memories › Import: it continues where it stopped.",
        )
        return True

    async def aclose(self) -> None:
        """Stop running work; a stopped apply stays ``queued`` and resumes."""
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks.clear()

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        self.root.mkdir(parents=True, exist_ok=True)
        for folder in sorted(self.root.iterdir()):
            path = folder / _JOB
            if not path.is_file():
                continue
            try:
                job = ImportJob.from_json(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError):
                logger.warning("ignoring unreadable import job %s", folder.name)
                continue
            self._jobs[job.id] = job
            self._stored[job.id] = copy.deepcopy(job)

    # ------------------------------------------------------------- queries

    def get(self, job_id: str) -> ImportJob:
        self._load()
        job = self._jobs.get(job_id)
        if job is None:
            raise UnknownImportJobError(
                f"there is no import job {job_id!r}. Fix: list the jobs of the memory and "
                f"use one of their ids."
            )
        return job

    def list(self, vault: str | None = None) -> list[ImportJob]:
        """The jobs, newest first; only those of ``vault`` when given."""
        self._load()
        jobs = [job for job in self._jobs.values() if vault is None or job.vault == vault]
        return sorted(jobs, key=lambda job: job.created_at, reverse=True)

    def report(self, job_id: str, kind: Literal["preview", "apply"]) -> dict[str, Any] | None:
        """The full report of the job's last preview or its apply."""
        path = self._folder(self.get(job_id)) / (_PREVIEW if kind == "preview" else _REPORT)
        try:
            data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data

    async def wait(self, job_id: str, timeout: float) -> ImportJob:
        """The job once its running preview or apply ends, or after ``timeout``."""
        task = self._tasks.get(job_id)
        if task is not None:
            with contextlib.suppress(TimeoutError, asyncio.CancelledError):
                await asyncio.wait_for(asyncio.shield(task), timeout)
        return self.get(job_id)

    # ------------------------------------------------------------- creation

    async def create(
        self,
        *,
        vault: str,
        source: str,
        transport: Transport,
        origin: str,
        exported_at: str | None = None,
        destination: Destination | None = None,
        options: dict[str, str] | None = None,
        consolidation: str | None = None,
        upload_name: str = "",
        upload_size: int = 0,
        upload_modified: float | None = None,
    ) -> ImportJob:
        """A new open job; for an upload, after checking its size against
        the caps and the free disk space."""
        self._load()
        await self._engine_for(vault)  # an unknown memory fails here
        if source != AUTO:
            get_source(source)  # an unknown source fails here
        if transport == "upload":
            if upload_size <= 0:
                raise ImportJobError("the upload is empty. Fix: choose the export file again.")
            if upload_size > self.limits.max_total_bytes:
                raise ImportLimitError(
                    f"the file is {_size(upload_size)}, over the limit of "
                    f"{_size(self.limits.max_total_bytes)} for one import. Fix: split the "
                    f"export into several files and import them one after another; files "
                    f"imported before are skipped."
                )
            # The upload, its unpacked files and what a run writes (the zip's
            # real size inside is checked again before it is unpacked).
            self._check_disk(upload_size * (2 + SPILL_SPACE_FACTOR + APPLY_SPACE_FACTOR))
        job = ImportJob(
            id=secrets.token_hex(8),
            vault=vault,
            source=source,
            transport=transport,
            origin=origin,
            exported_at=exported_at,
            destination=destination,
            options=dict(options or {}),
            consolidation=consolidation,
            created_at=_now(),
            upload_name=upload_name,
            upload_size=upload_size,
            upload_modified=upload_modified,
        )
        folder = self._folder(job)
        (folder / _FILES).mkdir(parents=True)
        try:
            self._save(job)
        except BaseException:
            # Never stored, so never shown: nothing of it stays.
            shutil.rmtree(folder, ignore_errors=True)
            raise
        self._jobs[job.id] = job
        if transport == "upload":
            self._claim(job.id, upload_size, lapses=True)
        return job

    # -------------------------------------------------------------- staging

    async def receive_chunk(self, job_id: str, offset: int, data: bytes) -> ImportJob:
        """Append one chunk of a dashboard upload at ``offset``.

        A chunk that starts anywhere but where the upload stands is refused
        (the answer names where it stands, so the browser resumes there); a
        chunk sent again that is already in is acknowledged.
        """
        return await _to_end(self._locked(job_id, self._receive_chunk, offset, data))

    async def _receive_chunk(self, job_id: str, offset: int, data: bytes) -> ImportJob:
        job = self.get(job_id)
        if job.transport != "upload" or job.state not in OPEN_STATES or job.staged:
            raise ImportJobError(f"import job {job_id} takes no more upload data")
        if len(data) > MAX_CHUNK_BYTES:
            raise ImportJobError(f"a chunk may hold at most {MAX_CHUNK_BYTES // (1024 * 1024)} MB")
        if offset + len(data) <= job.upload_received:
            return job
        if offset != job.upload_received:
            raise ImportJobError(
                f"the upload stands at byte {job.upload_received}, not {offset}. Fix: send "
                f"the next chunk from byte {job.upload_received}."
            )
        if offset + len(data) > job.upload_size:
            raise ImportJobError(
                f"the chunk goes past the announced size of {job.upload_size} bytes"
            )
        # The rest of the upload must still fit (the disk may have filled
        # from elsewhere since the job was created).
        self._check_disk(job.upload_size - offset, job)
        path = self._folder(job) / _UPLOAD

        def append() -> None:
            with path.open("ab") as handle:
                handle.truncate(offset)
                handle.seek(offset)
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())

        await asyncio.to_thread(append)
        job.upload_received = offset + len(data)
        self._save(job)
        self._claim(job.id, job.upload_size - job.upload_received, lapses=True)
        return job

    async def add_files(self, job_id: str, load: LoadResult) -> ImportJob:
        """Stage one batch of an import session (files already checked by
        the batch loader). A file sent again replaces its earlier copy.

        A start that comes while the batch is staged waits for it; a batch
        that comes once the job started is refused."""
        return await _to_end(self._locked(job_id, self._add_files, load))

    async def _add_files(self, job_id: str, load: LoadResult) -> ImportJob:
        job = self.get(job_id)
        if job.transport != "session" or job.state not in OPEN_STATES:
            raise ImportJobError(
                f"import job {job_id} takes no more files (it is {job.state}). Fix: open a "
                f"new import session for more files."
            )
        if self._has_written(job):
            raise ImportJobError(
                f"import job {job_id} has written notes into the memory already, so its files "
                f"cannot change any more. Fix: start it again to finish it (it continues where "
                f"it stopped), then open a new import session for the other files."
            )
        incoming = sum(item.size for item in load.items)
        if job.staged_bytes + incoming > self.limits.max_total_bytes:
            raise ImportLimitError(
                f"this import session would hold more than {_size(self.limits.max_total_bytes)}. "
                f"Fix: apply this session, then open a new one for the rest."
            )
        # The batch itself, and what a run of the whole session will write.
        self._check_disk(incoming + (job.staged_bytes + incoming) * _RUN_FACTOR, job)
        folder = self._folder(job)

        def stage() -> tuple[int, int]:
            files = folder / _FILES
            # A file without a time of its own is recorded as such before it
            # is staged (its staging time is never taken for its own); one
            # that has a time is taken off the record once it is staged.
            untimed = _read_untimed(folder)
            timed = {item.path for item in load.items if item.mtime is not None}
            added = {item.path for item in load.items if item.mtime is None} - untimed
            if added:
                untimed |= added
                _write_json(folder / _UNTIMED, sorted(untimed))
            for item in load.items:
                target = files / item.path
                target.parent.mkdir(parents=True, exist_ok=True)
                temp = target.with_name(f".{target.name}.part")
                with item.open() as source, temp.open("wb") as out:
                    shutil.copyfileobj(source, out)
                if item.mtime is not None:
                    stamp = item.mtime.timestamp()
                    os.utime(temp, (stamp, stamp))
                temp.replace(target)
            if untimed & timed:
                _write_json(folder / _UNTIMED, sorted(untimed - timed))
            if load.skipped:
                skipped = _read_skipped(folder)
                known = {entry.source_path for entry in skipped}
                skipped.extend(entry for entry in load.skipped if entry.source_path not in known)
                _write_json(folder / _STAGED_SKIPPED, [dataclasses.asdict(s) for s in skipped])
            count = 0
            size = 0
            for path in files.rglob("*"):
                if path.is_file():
                    count += 1
                    size += path.stat().st_size
            return count, size

        job.staged_files, job.staged_bytes = await asyncio.to_thread(stage)
        job.staged = True
        job.preview_counts = None
        self._save(job)
        return job

    def _stage_upload(self, job: ImportJob) -> None:
        """Unpack a complete upload into ``files/`` (once).

        A zip is unpacked only when the sizes its entries declare fit on
        the disk, and every piece is checked again as it is written; a zip
        that does not fit leaves nothing unpacked behind (the upload stays,
        so the job can be started again once there is room).

        The staging's records are written first, then the job records the
        staged files, and only then does the upload go (a single file is
        moved into ``files/`` before the job records it: the move is
        atomic, and a job that finds no upload but staged files takes them
        as staged). A stop or a failed write anywhere in between therefore
        leaves the upload or complete staged files, never neither.
        """
        if job.staged or job.transport != "upload":
            return
        if job.upload_received < job.upload_size:
            raise ImportJobError(
                f"the upload is not complete ({job.upload_received} of {job.upload_size} "
                f"bytes). Fix: send the rest first."
            )
        folder = self._folder(job)
        upload = folder / _UPLOAD
        files = folder / _FILES
        if upload.exists():
            self._unpack_upload(job, upload, files)
        elif not any(path.is_file() for path in files.rglob("*")):
            raise ImportJobError(
                "the uploaded file is no longer on the palaia server. Fix: start a new import "
                "and upload the file again."
            )
        count = 0
        size = 0
        for path in files.rglob("*"):
            if path.is_file():
                count += 1
                size += path.stat().st_size
        job.staged, job.staged_files, job.staged_bytes = True, count, size
        self._save(job)
        upload.unlink(missing_ok=True)

    def _unpack_upload(self, job: ImportJob, upload: Path, files: Path) -> None:
        """Stage the upload's files and their records (see :meth:`_stage_upload`)."""
        folder = self._folder(job)
        wants = None if job.source == AUTO else LoaderFilter(get_source(job.source))
        skipped: list[SkippedItem] = []
        untimed: list[str] = []
        name = Path(job.upload_name or "upload").name or "upload"
        is_zip = zipfile.is_zipfile(upload)
        if is_zip:

            def budget(declared: int) -> None:
                self._check_disk(declared, job)
                self._claim(job.id, declared)

            def guard(remaining: int) -> None:
                self._check_disk(remaining, job)
                self._claim(job.id, remaining)

            # What an earlier attempt unpacked before it stopped goes first.
            shutil.rmtree(files, ignore_errors=True)
            files.mkdir(parents=True, exist_ok=True)
            try:
                skipped = extract_zip(
                    upload,
                    files,
                    limits=self.limits,
                    wants=wants,
                    budget=budget,
                    guard=guard,
                    untimed=untimed,
                )
            except BaseException:
                # Nothing half-unpacked stays: it would only take room.
                shutil.rmtree(files, ignore_errors=True)
                files.mkdir(parents=True, exist_ok=True)
                raise
            finally:
                self._claim(job.id, 0)
        elif job.upload_modified is None:
            untimed.append(name)
        if wants is not None:
            skipped.extend(wants.add_left_out(LoadResult()).skipped)
        _write_json(folder / _STAGED_SKIPPED, [dataclasses.asdict(s) for s in skipped])
        _write_json(folder / _UNTIMED, sorted(untimed))
        if not is_zip:
            if job.upload_modified is not None:
                os.utime(upload, (job.upload_modified, job.upload_modified))
            upload.replace(files / name)

    # ---------------------------------------------------------- run control

    async def preview(self, job_id: str, *, source: str | None = None) -> ImportJob:
        """Start a dry run of the whole staged set (in the background);
        ``source`` replaces the job's source first."""
        return await _to_end(self._locked(job_id, self._preview, source))

    async def _preview(self, job_id: str, source: str | None) -> ImportJob:
        job = self.get(job_id)
        self._require_open(job)
        self._set_source(job, source)
        self._require_files(job)
        job.state = "previewing"
        job.error = None
        job.candidates = None
        job.done = job.total = 0
        self._save(job)
        self._spawn(job, dry_run=True)
        return job

    async def start_apply(
        self, job_id: str, *, source: str | None = None, consolidation: str | None = None
    ) -> ImportJob:
        """Queue the job's apply; it runs in the background and survives a
        hub restart. The job's files and source are frozen from here on."""
        return await _to_end(self._locked(job_id, self._start_apply, source, consolidation))

    async def _start_apply(
        self, job_id: str, source: str | None, consolidation: str | None
    ) -> ImportJob:
        job = self.get(job_id)
        self._require_open(job)
        self._set_source(job, source)
        self._require_files(job)
        if job.transport == "upload":
            await asyncio.to_thread(self._stage_upload, job)
        need = self._run_need(job, dry_run=False)
        self._check_disk(need, job)
        if consolidation is not None:
            job.consolidation = consolidation
        job.state = "queued"
        job.error = None
        self._save(job)
        self._claim(job.id, need)
        self._spawn(job, dry_run=False)
        return job

    async def cancel(self, job_id: str) -> ImportJob:
        """Cancel a job that is not running and drop its staged files.

        Notes an apply wrote stay in the memory (they are ordinary notes,
        and deleting is the user's call)."""
        return await _to_end(self._locked(job_id, self._cancel))

    async def _cancel(self, job_id: str) -> ImportJob:
        job = self.get(job_id)
        if job.state == "previewing":
            # Its worker reads the files and writes its spill in threads
            # that a cancel cannot stop: they would meet the removal.
            raise ImportJobError(
                "a preview of this import is running. Fix: cancel the import once the "
                "preview is done."
            )
        if job.state in ("queued", "running"):
            raise ImportJobError(
                "an import that is running cannot be cancelled; it stops by itself when it "
                "is done, and what it wrote can be deleted afterwards."
            )
        if job.state not in FINAL_STATES:
            # Stored before the files go: a failed write leaves the job as
            # it was, with its files.
            job.state = "cancelled"
            job.finished_at = _now()
            self._save(job)
        self._claim(job.id, 0)
        await asyncio.to_thread(_drop_staging, self._folder(job))
        return job

    async def _locked[T](self, job_id: str, change: Callable[..., Awaitable[T]], *args: Any) -> T:
        """Run ``change(job_id, *args)`` under the job's lock."""
        self.get(job_id)  # an unknown job fails here, before a lock is made
        lock = self._locks.setdefault(job_id, asyncio.Lock())
        async with lock:
            return await change(job_id, *args)

    def _set_source(self, job: ImportJob, source: str | None) -> None:
        if source is None or source == job.source:
            return
        if source != AUTO:
            get_source(source)  # an unknown source fails here
        if job.transport == "upload" and job.staged:
            raise ImportJobError(
                "the upload is unpacked already, so its source cannot change. Fix: start a "
                "new import with the source chosen."
            )
        if self._has_written(job):
            raise ImportJobError(
                "this import has written notes into the memory already, so its source cannot "
                "change. Fix: start it again with its source to finish it, then open a new "
                "import for the other source."
            )
        job.source = source
        job.preview_counts = None

    def _has_written(self, job: ImportJob) -> bool:
        """Whether an apply of ``job`` recorded or began a batch: from then
        on its resume relies on the same files and source (see the module
        doc)."""
        folder = self._folder(job)
        return (folder / _ITEMS).exists() or (folder / _PENDING).exists()

    def _require_files(self, job: ImportJob) -> None:
        if job.transport == "upload" and job.upload_received < job.upload_size:
            raise ImportJobError(
                f"the upload is not complete ({job.upload_received} of {job.upload_size} "
                f"bytes). Fix: send the rest first; it continues where it stopped."
            )
        if job.transport == "session" and not job.staged_files:
            raise ImportJobError(
                "this import session has no files yet. Fix: send the export's files first."
            )

    def _require_open(self, job: ImportJob) -> None:
        if job.state not in OPEN_STATES:
            raise ImportJobError(
                f"import job {job.id} is {job.state}; it can be previewed or started only "
                f"while it is open."
            )

    def _spawn(self, job: ImportJob, *, dry_run: bool) -> None:
        task = asyncio.create_task(self._run(job, dry_run=dry_run))
        self._tasks[job.id] = task
        task.add_done_callback(lambda done: self._forget(job.id, done))

    def _forget(self, job_id: str, task: asyncio.Task[None]) -> None:
        if self._tasks.get(job_id) is task:
            del self._tasks[job_id]

    async def _run(self, job: ImportJob, *, dry_run: bool) -> None:
        if dry_run:
            await self._run_once(job, dry_run=True)
            return
        async with self._apply_lock:
            await self._run_once(job, dry_run=False)

    async def _run_once(self, job: ImportJob, *, dry_run: bool) -> None:
        folder = self._folder(job)
        try:
            if job.transport == "upload":
                # To its end even when the run is cancelled (the hub
                # stopping): the staging thread goes on regardless, and the
                # run's state is stored only once it ended.
                await _to_end(asyncio.to_thread(self._stage_upload, job))
            # Checked again when the run really starts: an apply may have
            # waited for another one, a resumed one was checked by nobody.
            need = self._run_need(job, dry_run=dry_run)
            self._check_disk(need, job)
            self._claim(job.id, need)
            if not dry_run:
                job.state = "running"
                job.started_at = job.started_at or _now()
            job.done = 0
            self._save(job)
            load = await asyncio.to_thread(self._load_staged, job, folder)

            async def progress(done: int, total: int) -> None:
                job.done, job.total = done, total
                if not dry_run:
                    job.applied = done / total if total else 0.0
                self._save(job)
                if not dry_run and done < total:
                    # Between two batches: the next one must still fit.
                    left = self._run_need(job, dry_run=False, spilled=True)
                    self._claim(job.id, left)
                    self._check_disk(min(DISK_CHECK_BYTES, left), job)

            def guard(spilled: int) -> None:
                # While the mapped notes are spilled: the next piece must fit.
                left = max(job.staged_bytes * SPILL_SPACE_FACTOR - spilled, 0)
                self._check_disk(min(DISK_CHECK_BYTES, left), job)

            work = folder / _WORK
            work.mkdir(exist_ok=True)
            report = await ImportService(self._engine_for, limits=self.limits).run(
                load,
                source=job.source,
                vault=job.vault,
                options=ImportOptions(
                    exported_at=job.exported_at,
                    destination=job.destination,
                    extra=dict(job.options),
                ),
                origin=job.origin,
                dry_run=dry_run,
                progress=progress,
                batch_size=self.batch_size,
                workdir=work,
                journal=None if dry_run else _Journal(folder),
                disk_guard=guard,
            )
            job.detected_source = report.source
            if dry_run:
                await asyncio.to_thread(_write_json, folder / _PREVIEW, report.to_json())
                job.preview_counts = _counts(report)
                job.done = job.total
                job.state = "open"
                self._rest(job)
                return
            # The report, then "done", then the staged files go: a failed
            # write before "done" is stored leaves a failed job, and starting
            # it again finishes it from its journal (rc15 review).
            await asyncio.to_thread(_write_json, folder / _REPORT, report.to_json())
            job.counts = _counts(report)
            job.done = job.total
            job.state = "done"
            job.finished_at = _now()
            self._save(job)
        except asyncio.CancelledError:
            # The hub is stopping: an apply resumes at the next start, a
            # preview is asked for again.
            job.state = "open" if dry_run else "queued"
            self._rest(job)
            raise
        except Exception as exc:  # noqa: BLE001 - every failure ends up in the job
            logger.exception("import job %s into %r failed", job.id, job.vault)
            job.state = "open" if dry_run else "failed"
            job.error = str(exc) or type(exc).__name__
            if isinstance(exc, AmbiguousSourceError):
                job.candidates = [
                    {"name": candidate.name, "label": candidate.label}
                    for candidate in exc.candidates
                ]
            if not dry_run:
                job.finished_at = _now()
            # No worker runs any more, whether this is stored or not (when
            # not, the stored state resumes the import at the next start).
            self._rest(job)
            if not dry_run:
                self._tell(
                    "Import stopped",
                    f"The import of {job.origin} into the memory {job.vault!r} stopped: "
                    f"{job.error} Start it again in Memories › Import: it continues where it "
                    f"stopped.",
                )
            return
        finally:
            self._claim(job.id, 0)
        if dry_run:
            return
        try:
            await asyncio.to_thread(_drop_staging, folder)
        except OSError:
            # The import is done; what is left only takes room.
            logger.exception("could not remove the staged files of import job %s", job.id)
        counts = job.counts
        assert counts is not None
        self._tell(
            "Import finished",
            f"{job.origin} into the memory {job.vault!r}: {counts['created']} new, "
            f"{counts['already_imported']} already there, "
            f"{counts['unmappable'] + counts['not_written']} not imported (the report in "
            f"Memories › Import says why).",
        )

    def _load_staged(self, job: ImportJob, folder: Path) -> LoadResult:
        wants = None if job.source == AUTO else LoaderFilter(get_source(job.source))
        load = items_from_directory(folder / _FILES, limits=self.limits, wants=wants, lazy=True)
        if wants is not None:
            wants.add_left_out(load)
        load.skipped[:0] = _read_skipped(folder)
        untimed = _read_untimed(folder)
        if untimed:
            # Its staging time is no time of the file's own.
            load.items = [
                dataclasses.replace(item, mtime=None) if item.path in untimed else item
                for item in load.items
            ]
        return load

    # --------------------------------------------------------------- helpers

    def _run_need(self, job: ImportJob, *, dry_run: bool, spilled: bool = False) -> int:
        """The disk space a preview or an apply of ``job`` still writes: the
        spill of its mapped notes (unless ``spilled``), and for an apply the
        notes and their git objects of the part not written yet."""
        spill = 0 if spilled else job.staged_bytes * SPILL_SPACE_FACTOR
        if dry_run:
            return spill
        return spill + int(job.staged_bytes * APPLY_SPACE_FACTOR * (1.0 - job.applied))

    def _claim(self, job_id: str, nbytes: int, *, lapses: bool = False) -> None:
        """Record what ``job_id`` is still about to write (0: nothing); an
        upload's claim ``lapses`` after :data:`UPLOAD_CLAIM_SECONDS`."""
        until = time.monotonic() + UPLOAD_CLAIM_SECONDS if lapses else None
        with self._claims_lock:
            if nbytes > 0:
                self._claims[job_id] = (nbytes, until)
            else:
                self._claims.pop(job_id, None)

    def _claimed_by_others(self, job: ImportJob | None) -> int:
        now = time.monotonic()
        with self._claims_lock:
            return sum(
                nbytes
                for job_id, (nbytes, until) in self._claims.items()
                if (job is None or job_id != job.id) and (until is None or until > now)
            )

    def _check_disk(self, needed: int, job: ImportJob | None = None) -> None:
        """Refuse when ``needed`` more bytes would leave less than the margin
        free, counting what other jobs are still about to write."""
        self.root.mkdir(parents=True, exist_ok=True)
        free = self._free_bytes(self.root)
        others = self._claimed_by_others(job)
        if free - others >= needed + DISK_MARGIN_BYTES:
            return
        held = f" ({_size(others)} of them are kept for other imports under way)" if others else ""
        raise InsufficientDiskError(
            f"there is not enough free disk space on the palaia server for this import: "
            f"it needs about {_size(needed + DISK_MARGIN_BYTES)}, {_size(free)} are "
            f"free{held}. Fix: free disk space on the server (or give it a larger disk), "
            f"then try again."
        )

    def _folder(self, job: ImportJob) -> Path:
        return self.root / job.id

    def _save(self, job: ImportJob) -> None:
        """Store ``job``; when that fails, put it back to what is stored and
        raise: a change is shown only once it is stored (see the module doc)."""
        before = job.updated_at
        job.updated_at = _now()
        try:
            _write_json(self._folder(job) / _JOB, job.to_json())
        except BaseException:
            stored = self._stored.get(job.id)
            if stored is None:
                job.updated_at = before
            else:
                for item in dataclasses.fields(ImportJob):
                    setattr(job, item.name, copy.deepcopy(getattr(stored, item.name)))
            raise
        self._stored[job.id] = copy.deepcopy(job)

    def _rest(self, job: ImportJob) -> None:
        """Store ``job`` at rest, as a worker leaves it or the hub's start
        finds it: when that fails, the job still is at rest in this hub (no
        worker runs for it), and the error is logged."""
        wanted = copy.copy(job)
        try:
            self._save(job)
        except Exception:  # noqa: BLE001 - the stored state stays as it was
            logger.exception("could not store the state of import job %s", job.id)
            for item in dataclasses.fields(ImportJob):
                setattr(job, item.name, getattr(wanted, item.name))

    def _tell(self, title: str, body: str) -> None:
        if self._notify is None:
            return
        try:
            self._notify(title, body)
        except Exception:  # noqa: BLE001 - a notification never fails a job
            logger.exception("could not record the import notification")


def _read_skipped(folder: Path) -> list[SkippedItem]:
    try:
        raw = json.loads((folder / _STAGED_SKIPPED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [SkippedItem(**entry) for entry in raw]


def _read_untimed(folder: Path) -> set[str]:
    """The staged files recorded without a time of their own, as item paths."""
    try:
        raw = json.loads((folder / _UNTIMED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    paths: set[str] = set()
    for path in raw:
        with contextlib.suppress(UnsafePathError):
            paths.add(normalize_item_path(str(path)))
    return paths


def _drop_staging(folder: Path) -> None:
    """Remove what only the run needed; the job, journal and reports stay."""
    for name in (_FILES, _WORK):
        shutil.rmtree(folder / name, ignore_errors=True)
    (folder / _UPLOAD).unlink(missing_ok=True)


__all__ = [
    "APPLY_SPACE_FACTOR",
    "DISK_MARGIN_BYTES",
    "FINAL_STATES",
    "IMPORT_JOBS_RELATIVE_PATH",
    "MAX_CHUNK_BYTES",
    "MAX_STALLED_RESTARTS",
    "OPEN_STATES",
    "SPILL_SPACE_FACTOR",
    "UPLOAD_CLAIM_SECONDS",
    "ImportJob",
    "ImportJobError",
    "ImportJobManager",
    "InsufficientDiskError",
    "JobState",
    "Notify",
    "UnknownImportJobError",
]
