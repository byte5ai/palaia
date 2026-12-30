"""Importing directly from a running service (issue #1301).

A stand-in answers the way running basic-memory servers were observed to, in
its three generations: ``bm_...`` tools (1.1), ``list_directory`` with JSON
pages (0.24) and ``list_directory`` as text without pages (before). The
import jobs are the real ones over a real vault. One test goes through a
real MCP server over HTTP that demands an access key.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import socket
import threading
import time
import zipfile
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fastmcp import Client, FastMCP
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier

from palaia_hub.config import load_config
from palaia_hub.importers import live as live_module
from palaia_hub.importers.basic_memory_live import (
    FAILED_REASON,
    MAX_FAILED_IN_A_ROW,
    NOT_MARKDOWN_REASON,
    NOT_RETURNED_REASON,
)
from palaia_hub.importers.connect import upstream_connector
from palaia_hub.importers.jobs import ImportJob, ImportJobError, ImportJobManager
from palaia_hub.importers.live import LiveServer, ToolAnswerError, plain_result
from palaia_hub.serve import build_production_app
from palaia_hub.upstream.models import UpstreamConfig
from palaia_hub.upstream.secrets import SecretStore
from palaia_hub.upstream.service import UpstreamService
from palaia_hub.vault import VaultEngine, VaultRegistry

pytestmark = pytest.mark.anyio

GENERATIONS = ("current", "paged", "text")
READ_ONLY = {
    "current": {"bm_project_list", "bm_list", "bm_read"},
    "paged": {"list_memory_projects", "list_directory", "read_note"},
    "text": {"list_memory_projects", "list_directory", "read_note"},
}


def _note(title: str, body: str = "Text.") -> str:
    slug = title.lower().replace(" ", "-")
    return f"---\ntitle: {title}\ntype: note\npermalink: {slug}\n---\n\n# {title}\n\n{body}\n"


NOTES = {
    "top.md": _note("Top"),
    "projects/deep er/ümlaut — note.md": _note("Umlaut note", "Grüße ✓"),
    "projects/deep er/second.md": _note("Second"),
    **{f"many/n{i:03}.md": _note(f"Many {i}") for i in range(120)},
}


class FakeBasicMemory:
    """Answers like a running basic-memory of one ``generation``."""

    def __init__(self, generation: str, files: dict[str, str] | None = None) -> None:
        self.generation = generation
        self.projects: dict[str, dict[str, str]] = {"main": dict(NOTES if files is None else files)}
        self.calls: list[str] = []
        #: Files listed but not handed out.
        self.withheld: set[str] = set()
        #: Files their own path does not find, only their permalink.
        self.by_permalink: dict[str, str] = {}
        #: Added to every total, for a listing that does not add up.
        self.off_by = 0
        self.on_read: Callable[[str], None] = lambda _path: None

    def offered(self) -> dict[str, frozenset[str]]:
        fmt = {"output_format"}
        listing = {"dir_name", "depth", "project"}
        names: dict[str, set[str]] = {
            "current": {
                "bm_project_list": fmt,
                "bm_list": {"path", "page", "page_size", "project"} | fmt,
                "bm_read": {"identifier", "include_frontmatter", "project"} | fmt,
                "bm_write": {"title", "content"},
            },
            "paged": {
                "list_memory_projects": fmt,
                "list_directory": listing | {"page", "page_size"} | fmt,
                "read_note": {"identifier", "include_frontmatter", "project"} | fmt,
                "write_note": {"title", "content"},
            },
            "text": {
                "list_memory_projects": fmt,
                "list_directory": listing,
                "read_note": {"identifier", "include_frontmatter", "project"} | fmt,
                "write_note": {"title", "content"},
            },
        }[self.generation]
        return {name: frozenset(arguments) for name, arguments in names.items()}

    async def call(self, tool: str, arguments: dict[str, Any]) -> Any:
        self.calls.append(tool)
        if tool in ("bm_project_list", "list_memory_projects"):
            return {
                "projects": [{"name": n, "external_id": f"id-{n}"} for n in self.projects],
                "constrained_project": None,
            }
        project = arguments["project"].removeprefix("id-")
        files = self.projects[project]
        if tool in ("bm_list", "list_directory"):
            folder = (arguments.get("path") or arguments.get("dir_name") or "/").strip("/")
            if self.generation == "text":
                return self._text(files, folder)
            return self._page(files, folder, arguments["page"], arguments["page_size"])
        assert tool in ("bm_read", "read_note")
        return self._read(files, arguments["identifier"])

    @staticmethod
    def _entries(files: dict[str, str], folder: str) -> tuple[list[str], list[str]]:
        prefix = f"{folder}/" if folder else ""
        inside = [path for path in files if path.startswith(prefix)]
        folders = {
            prefix + path[len(prefix) :].split("/")[0]
            for path in inside
            if "/" in path[len(prefix) :]
        }
        return sorted(folders), sorted(p for p in inside if "/" not in p[len(prefix) :])

    def _page(self, files: dict[str, str], folder: str, page: int, size: int) -> dict[str, Any]:
        folders, names = self._entries(files, folder)
        nodes: list[dict[str, Any]] = [
            {"type": "directory", "directory_path": f"/{name}", "file_path": None}
            for name in folders
        ] + [{"type": "file", "file_path": path, "external_id": f"note:{path}"} for path in names]
        start = (page - 1) * size
        return {
            "nodes": nodes[start : start + size],
            "total": len(nodes) + self.off_by,
            "has_more": start + size < len(nodes),
        }

    def _text(self, files: dict[str, str], folder: str) -> str:
        folders, names = self._entries(files, folder)
        if not folders and not names:
            return f"No files found in directory '/{folder}'"
        lines = [f"Contents of '/{folder}' (depth 1):", ""]
        lines += [f"📁 {name.rsplit('/', 1)[-1]:<30} /{name}" for name in folders]
        lines += [
            f"📄 {path.rsplit('/', 1)[-1]:<30} {path} | A | title | 2026-12-27" for path in names
        ]
        lines += ["", f"Total: {len(folders) + len(names) + self.off_by} items (x)"]
        return "\n".join(lines)

    def _read(self, files: dict[str, str], identifier: str) -> dict[str, Any]:
        path = identifier.removeprefix("note:")
        found = next((p for p, link in self.by_permalink.items() if link == identifier), None)
        if found is None and path in self.by_permalink:
            related = [
                {"file_path": "another.md", "permalink": "another"},
                {"file_path": path, "permalink": self.by_permalink[path]},
            ]
            return {"file_path": None, "content": None, "related_results": related}
        path = found or path
        if path in self.withheld or path not in files:
            return {"file_path": None, "content": None}
        self.on_read(path)
        return {"file_path": path, "content": files[path]}


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live_module, "RETRY_DELAYS", (0.0, 0.0))


@pytest.fixture
async def engine(tmp_path: Path) -> VaultEngine:
    vault = VaultEngine(tmp_path / "vault", "work")
    await vault.open(purpose="live import test vault")
    return vault


def _jobs(tmp_path: Path, engine: VaultEngine, service: FakeBasicMemory | None) -> ImportJobManager:
    async def engine_for(_name: str) -> VaultEngine:
        return engine

    jobs = ImportJobManager(tmp_path / "jobs", engine_for, free_bytes=lambda _path: 1 << 40)
    if service is not None:

        @contextlib.asynccontextmanager
        async def connect(_key: str) -> AsyncIterator[LiveServer]:
            yield LiveServer("My notes", service.call, service.offered())

        jobs.connect = connect
    return jobs


async def _preview(jobs: ImportJobManager, job: ImportJob | None = None) -> ImportJob:
    job = job or await jobs.create(
        vault="work", source="basic-memory", transport="live", origin="My notes", server="bm"
    )
    await jobs.preview(job.id)
    return await jobs.wait(job.id, 60)


async def _apply(jobs: ImportJobManager, job: ImportJob) -> dict[str, int]:
    await jobs.start_apply(job.id)
    job = await jobs.wait(job.id, 60)
    assert job.state == "done", job.error
    assert job.counts is not None
    return job.counts


def _staged(jobs: ImportJobManager, job: ImportJob) -> dict[str, str]:
    root = jobs.root / job.id / "files"
    return {
        path.relative_to(root).as_posix(): path.read_bytes().decode()
        for path in root.rglob("*")
        if path.is_file()
    }


@pytest.mark.parametrize("generation", GENERATIONS)
async def test_reads_every_note_unchanged_and_a_zip_of_the_folder_adds_nothing(
    tmp_path: Path, engine: VaultEngine, generation: str
) -> None:
    service = FakeBasicMemory(generation)
    jobs = _jobs(tmp_path, engine, service)
    job = await _preview(jobs)
    assert job.error is None
    assert _staged(jobs, job) == NOTES
    assert (await _apply(jobs, job))["created"] == len(NOTES)
    # Only the tools that read were called, though one that writes is there.
    assert set(service.calls) <= READ_ONLY[generation]

    again = await _apply(jobs, await _preview(jobs))
    assert (again["created"], again["already_imported"]) == (0, len(NOTES))

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path, text in NOTES.items():
            archive.writestr(path, text)
    data = buffer.getvalue()
    upload = await jobs.create(
        vault="work",
        source="basic-memory",
        transport="upload",
        origin="export.zip",
        upload_name="export.zip",
        upload_size=len(data),
    )
    await jobs.receive_chunk(upload.id, 0, data)
    counts = await _apply(jobs, await _preview(jobs, upload))
    assert (counts["created"], counts["already_imported"]) == (0, len(NOTES))


@pytest.mark.parametrize("generation", GENERATIONS)
async def test_a_listing_that_does_not_add_up_imports_nothing(
    tmp_path: Path, engine: VaultEngine, generation: str
) -> None:
    service = FakeBasicMemory(generation)
    service.off_by = 1
    jobs = _jobs(tmp_path, engine, service)
    job = await _preview(jobs)
    assert (job.state, job.staged) == ("open", False)
    assert job.error is not None and "completely" in job.error
    with pytest.raises(ImportJobError):
        await jobs.start_apply(job.id)


@pytest.mark.parametrize("generation", GENERATIONS)
async def test_what_cannot_be_read_is_reported_with_its_reason(
    tmp_path: Path, engine: VaultEngine, generation: str
) -> None:
    service = FakeBasicMemory(generation, {"a.md": _note("A"), "b.md": _note("B"), "pic.png": "x"})
    service.withheld = {"b.md"}
    jobs = _jobs(tmp_path, engine, service)
    job = await _preview(jobs)
    assert set(_staged(jobs, job)) == {"a.md"}
    report = jobs.report(job.id, "preview")
    assert report is not None
    reasons = {entry["source_path"]: entry["reason"] for entry in report["skipped"]}
    assert reasons == {"b.md": NOT_RETURNED_REASON, "pic.png": NOT_MARKDOWN_REASON}


@pytest.mark.parametrize("generation", GENERATIONS)
async def test_answers_a_server_in_front_passes_on_as_wrapped_text_are_read(
    tmp_path: Path, engine: VaultEngine, generation: str
) -> None:
    """A gateway may hand on only the text of ``{"result": ...}``, without a
    structured answer: the first import from a real server met this."""
    service = FakeBasicMemory(generation)

    async def as_text(tool: str, arguments: dict[str, Any]) -> Any:
        answer = await service.call(tool, arguments)
        return plain_result(None, json.dumps({"result": answer}, indent=2))

    jobs = _jobs(tmp_path, engine, service)

    @contextlib.asynccontextmanager
    async def connect(_key: str) -> AsyncIterator[LiveServer]:
        yield LiveServer("My notes", as_text, service.offered())

    jobs.connect = connect
    job = await _preview(jobs)
    assert job.error is None
    assert _staged(jobs, job) == NOTES


async def test_a_note_only_its_permalink_finds_is_read(tmp_path: Path, engine: VaultEngine) -> None:
    service = FakeBasicMemory("text", {"p/a | b.md": _note("A B"), "p/c.md": _note("C")})
    service.by_permalink = {"p/a | b.md": "main/p/a-b"}
    jobs = _jobs(tmp_path, engine, service)
    job = await _preview(jobs)
    assert set(_staged(jobs, job)) == {"p/a | b.md", "p/c.md"}


async def test_notes_added_while_reading_are_read_too(tmp_path: Path, engine: VaultEngine) -> None:
    service = FakeBasicMemory("current", {"a.md": _note("A")})
    service.on_read = lambda _path: service.projects["main"].setdefault("late.md", _note("Late"))
    jobs = _jobs(tmp_path, engine, service)
    assert set(_staged(jobs, await _preview(jobs))) == {"a.md", "late.md"}


async def test_a_folder_that_gives_the_same_page_for_ever_ends_the_reading(
    tmp_path: Path, engine: VaultEngine
) -> None:
    service = FakeBasicMemory("current", {"a.md": _note("A"), "b.md": _note("B")})
    ordinary = service._page

    def page(files: dict[str, str], folder: str, number: int, size: int) -> dict[str, Any]:
        assert number < 5
        return {**ordinary(files, folder, 1, size), "has_more": True}

    service._page = page  # type: ignore[method-assign]
    job = await _preview(_jobs(tmp_path, engine, service))
    assert not job.staged
    assert job.error is not None and "rather than a part" in job.error


async def test_several_projects_become_folders(tmp_path: Path, engine: VaultEngine) -> None:
    service = FakeBasicMemory("paged", {"a.md": _note("A")})
    service.projects["side/work"] = {"a.md": _note("Other A")}
    jobs = _jobs(tmp_path, engine, service)
    assert set(_staged(jobs, await _preview(jobs))) == {"main/a.md", "side-work/a.md"}


async def test_a_path_out_of_the_folder_is_never_written(
    tmp_path: Path, engine: VaultEngine
) -> None:
    service = FakeBasicMemory("current", {"a.md": _note("A")})
    ordinary = service._page

    def page(files: dict[str, str], folder: str, number: int, size: int) -> dict[str, Any]:
        answer = ordinary(files, folder, number, size)
        answer["nodes"].append({"type": "file", "file_path": "../../out.md", "external_id": "x"})
        answer["total"] += 1
        return answer

    service._page = page  # type: ignore[method-assign]
    service._read = lambda _files, ident: {  # type: ignore[method-assign]
        "file_path": "../../out.md" if ident == "x" else "a.md",
        "content": _note("A"),
    }
    jobs = _jobs(tmp_path, engine, service)
    assert set(_staged(jobs, await _preview(jobs))) == {"a.md"}
    assert not list(tmp_path.rglob("out.md"))


async def test_a_short_failure_is_tried_again_and_a_lasting_one_can_be_resumed(
    tmp_path: Path, engine: VaultEngine
) -> None:
    service = FakeBasicMemory("current", {"a.md": _note("A"), "b.md": _note("B")})
    failures = iter([True])
    lasting = False

    def fail(path: str) -> None:
        if lasting or next(failures, False):
            raise ConnectionError(path)

    service.on_read = fail
    jobs = _jobs(tmp_path, engine, service)
    assert (await _preview(jobs)).staged

    lasting = True
    job = await _preview(jobs)
    assert (job.state, job.staged) == ("open", False)
    assert job.error is not None and "Nothing was imported" in job.error

    lasting = False
    job = await _preview(jobs, job)
    assert (job.error, len(_staged(jobs, job))) == (None, 2)


@pytest.mark.parametrize("said", ["Rate limit exceeded", "Session not found", "token expired"])
async def test_an_error_answer_is_tried_again_and_never_passes_for_a_missing_note(
    tmp_path: Path, engine: VaultEngine, said: str
) -> None:
    service = FakeBasicMemory("current")
    reads, failing = 0, range(30, 32)

    def fail(_path: str) -> None:
        nonlocal reads
        reads += 1
        if reads in failing:
            raise ToolAnswerError(said)

    service.on_read = fail
    jobs = _jobs(tmp_path, engine, service)
    job = await _preview(jobs)
    assert (job.error, _staged(jobs, job)) == (None, NOTES)

    reads, failing = 0, range(30, 1000)
    job = await _preview(jobs)
    assert (job.state, job.staged) == ("open", False)
    assert job.error is not None and said in job.error and "Nothing was imported" in job.error


async def test_a_note_that_always_fails_is_listed_and_the_others_are_read(
    tmp_path: Path, engine: VaultEngine
) -> None:
    service = FakeBasicMemory("current")
    bad = "many/n050.md"

    def fail(path: str) -> None:
        if path == bad:
            raise ToolAnswerError("Internal error: locked")

    service.on_read = fail
    jobs = _jobs(tmp_path, engine, service)
    job = await _preview(jobs)
    assert job.error is None
    assert _staged(jobs, job) == {path: text for path, text in NOTES.items() if path != bad}
    report = jobs.report(job.id, "preview")
    assert report is not None
    [entry] = report["skipped"]
    assert entry["source_path"] == bad
    assert entry["reason"].startswith(FAILED_REASON) and "Internal error" in entry["reason"]


async def test_a_note_that_recovers_by_the_end_is_read(tmp_path: Path, engine: VaultEngine) -> None:
    """As many as are read at once may fail together: a short outage."""
    service = FakeBasicMemory("current")
    bad = {f"many/n{i:03}.md" for i in range(50, 50 + MAX_FAILED_IN_A_ROW - 1)}
    read: set[str] = set()

    def fail(path: str) -> None:
        read.add(path)
        if path in bad and len(read) < len(NOTES):
            raise ToolAnswerError("Internal error")

    service.on_read = fail
    jobs = _jobs(tmp_path, engine, service)
    job = await _preview(jobs)
    assert (job.error, _staged(jobs, job)) == (None, NOTES)
    report = jobs.report(job.id, "preview")
    assert report is not None and report["skipped"] == []


@pytest.mark.parametrize("left", [100, 2])
@pytest.mark.parametrize("error", [ToolAnswerError("token expired"), OSError("connection lost")])
async def test_a_service_that_goes_down_while_reading_imports_nothing(
    tmp_path: Path, engine: VaultEngine, left: int, error: Exception
) -> None:
    """Also when so few notes are left that they could pass for bad ones."""
    service = FakeBasicMemory("current")
    read: set[str] = set()

    def fail(path: str) -> None:
        if len(read) >= len(NOTES) - left:
            raise error
        read.add(path)

    service.on_read = fail
    jobs = _jobs(tmp_path, engine, service)
    job = await _preview(jobs)
    assert (job.state, job.staged) == ("open", False)
    assert job.error is not None and "Nothing was imported" in job.error


async def test_a_reading_that_was_cut_off_goes_on_where_it_stopped(
    tmp_path: Path, engine: VaultEngine
) -> None:
    """Issue #1340: also after a restart of the hub in between."""
    service = FakeBasicMemory("current")
    read: list[str] = []

    def fail(path: str) -> None:
        if len(read) == 4:
            raise OSError("signed out")
        read.append(path)

    service.on_read = fail
    jobs = _jobs(tmp_path, engine, service)
    job = await _preview(jobs)
    assert (job.staged, len(read)) == (False, 4)

    first = list(read)
    read.clear()
    service.on_read = read.append
    restarted = _jobs(tmp_path, engine, service)
    await restarted.start()
    job = await _preview(restarted, restarted.get(job.id))
    assert job.staged, job.error
    assert _staged(restarted, job) == NOTES
    assert sorted(first + read) == sorted(NOTES)


async def test_a_note_the_service_says_is_not_there_is_reported(
    tmp_path: Path, engine: VaultEngine
) -> None:
    service = FakeBasicMemory("current", {"a.md": _note("A"), "b.md": _note("B")})

    def gone(path: str) -> None:
        if path == "b.md":
            raise ToolAnswerError("Error calling tool 'bm_read': Entity not found: b.md")

    service.on_read = gone
    jobs = _jobs(tmp_path, engine, service)
    job = await _preview(jobs)
    assert set(_staged(jobs, job)) == {"a.md"}
    report = jobs.report(job.id, "preview")
    assert report is not None
    assert [entry["reason"] for entry in report["skipped"]] == [NOT_RETURNED_REASON]
    assert service.calls.count("bm_read") == 2


@pytest.mark.parametrize(
    "wrap",
    [
        lambda text: {"content": [{"type": "text", "text": text}], "isError": False},
        lambda text: {"data": json.loads(text), "status": "ok"},
        lambda text: {"result": {"content": [{"type": "text", "text": text}]}},
    ],
)
def test_other_wrappings_of_an_answer_are_taken_off(wrap: Callable[[str], Any]) -> None:
    answer = {"file_path": "a.md", "content": "text"}
    assert plain_result(wrap(json.dumps(answer)), "") == answer
    assert plain_result(None, json.dumps(wrap(json.dumps(answer)))) == answer


@pytest.mark.parametrize(
    "answer",
    [
        {"content": [{"type": "text", "text": "[]"}], "isError": True},
        {"data": [], "status": "error"},
        {"data": [], "total": 5},
        {"content": "a note's text"},
        {"content": [{"type": "image", "data": "x"}]},
    ],
)
def test_an_error_or_a_plain_answer_is_no_wrapping(answer: dict[str, Any]) -> None:
    assert plain_result(answer, "") == answer


async def test_a_reading_that_is_cancelled_stops_and_leaves_nothing(
    tmp_path: Path, engine: VaultEngine
) -> None:
    service = FakeBasicMemory("current", {"a.md": _note("A"), "b.md": _note("B")})
    jobs = _jobs(tmp_path, engine, service)
    reading = asyncio.Event()
    ordinary = service.call

    async def call(tool: str, arguments: dict[str, Any]) -> Any:
        if tool == "bm_read" and "b.md" in arguments["identifier"]:
            reading.set()
            await asyncio.Event().wait()  # for ever
        return await ordinary(tool, arguments)

    service.call = call  # type: ignore[method-assign]
    job = await jobs.create(
        vault="work", source="basic-memory", transport="live", origin="My notes", server="bm"
    )
    await jobs.preview(job.id)
    await asyncio.wait_for(reading.wait(), 10)
    job = await asyncio.wait_for(jobs.cancel(job.id), 10)
    assert (job.state, job.staged, job.error) == ("cancelled", False, None)
    assert jobs._tasks == {}
    assert _staged(jobs, job) == {}
    # Also as stored: a restart does not take it up again.
    again = _jobs(tmp_path, engine, service)
    await again.start()
    assert again.get(job.id).state == "cancelled"


async def test_a_preview_that_has_read_everything_is_still_not_cancelled(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """From there on its threads read the staged files."""
    jobs = _jobs(tmp_path, engine, FakeBasicMemory("current", {"a.md": _note("A")}))
    mapping, hold = threading.Event(), threading.Event()
    ordinary = jobs._load_staged

    def load(job: ImportJob, folder: Path) -> Any:
        mapping.set()
        hold.wait(10)
        return ordinary(job, folder)

    monkeypatch.setattr(jobs, "_load_staged", load)
    job = await jobs.create(
        vault="work", source="basic-memory", transport="live", origin="My notes", server="bm"
    )
    await jobs.preview(job.id)
    await asyncio.to_thread(mapping.wait, 10)
    try:
        with pytest.raises(ImportJobError, match="a preview of this import is running"):
            await jobs.cancel(job.id)
    finally:
        hold.set()
    assert (await jobs.wait(job.id, 60)).preview_counts is not None


async def test_a_restart_while_reading_leaves_a_job_that_reads_again(
    tmp_path: Path, engine: VaultEngine
) -> None:
    service = FakeBasicMemory("current", {"a.md": _note("A"), "b.md": _note("B")})
    jobs = _jobs(tmp_path, engine, service)
    reading, hold = asyncio.Event(), asyncio.Event()
    ordinary = service.call

    async def call(tool: str, arguments: dict[str, Any]) -> Any:
        if tool == "bm_read":
            reading.set()
            await hold.wait()
        return await ordinary(tool, arguments)

    service.call = call  # type: ignore[method-assign]
    job = await jobs.create(
        vault="work", source="basic-memory", transport="live", origin="My notes", server="bm"
    )
    await jobs.preview(job.id)
    await asyncio.wait_for(reading.wait(), 10)
    await jobs.aclose()
    hold.set()

    restarted = _jobs(tmp_path, engine, service)
    await restarted.start()
    found = await restarted.wait(job.id, 60)
    assert found.state == "open"
    done = await _preview(restarted, found)
    assert (done.error, len(_staged(restarted, done))) == (None, 2)


async def test_another_kind_of_server_is_named_as_such(tmp_path: Path, engine: VaultEngine) -> None:
    service = FakeBasicMemory("current")
    service.offered = lambda: {"search": frozenset()}  # type: ignore[method-assign]
    job = await _preview(_jobs(tmp_path, engine, service))
    assert job.error is not None and "does not offer what palaia needs" in job.error


async def test_a_reader_cannot_call_a_tool_that_writes() -> None:
    service = FakeBasicMemory("current")
    server = LiveServer("x", service.call, service.offered())
    live_module.open_reader("basic-memory", server)
    with pytest.raises(AssertionError):
        await server.call("bm_write", {"title": "x", "content": "y"})
    assert service.calls == []


ACCESS_KEY = "fixture-live-import-key"


@pytest.fixture
def http_service() -> Iterator[str]:
    """A basic-memory look-alike over HTTP that demands ``ACCESS_KEY``."""
    fake = FakeBasicMemory("current", {"a.md": _note("A"), "folder/b.md": _note("B")})
    mcp: FastMCP = FastMCP(
        "basic-memory",
        auth=StaticTokenVerifier(tokens={ACCESS_KEY: {"client_id": "x", "scopes": []}}),
    )

    @mcp.tool
    async def bm_project_list(output_format: str = "text") -> dict[str, Any]:
        return await fake.call("bm_project_list", {})  # type: ignore[no-any-return]

    @mcp.tool
    async def bm_list(
        path: str, project: str, page: int, page_size: int, output_format: str
    ) -> dict[str, Any]:
        return await fake.call(  # type: ignore[no-any-return]
            "bm_list", {"path": path, "project": project, "page": page, "page_size": page_size}
        )

    @mcp.tool
    async def bm_read(
        identifier: str, project: str, include_frontmatter: bool, output_format: str
    ) -> str:
        if identifier.endswith("b.md"):
            raise ToolAnswerError("Entity not found: folder/b.md")
        return json.dumps(
            await fake.call("bm_read", {"identifier": identifier, "project": project})
        )

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(mcp.http_app(), host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(10)


async def _over_http(
    tmp_path: Path, engine: VaultEngine, url: str, access_key: str
) -> tuple[ImportJobManager, ImportJob]:
    secrets = SecretStore(tmp_path / "home")
    secrets.put("bm", access_key)
    upstreams = UpstreamService(
        [
            UpstreamConfig(
                key="bm",
                kind="http",
                display_name="My notes",
                url=url,
                auth={"secret_name": "bm"},  # type: ignore[arg-type]
            )
        ],
        secret_store=secrets,
    )
    jobs = _jobs(tmp_path, engine, None)
    jobs.connect = upstream_connector(upstreams)
    try:
        return jobs, await _preview(jobs)
    finally:
        await upstreams.aclose()


async def test_over_http_with_an_access_key_that_stays_in_the_secret_store(
    tmp_path: Path, engine: VaultEngine, http_service: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    jobs, job = await _over_http(tmp_path, engine, http_service, ACCESS_KEY)
    assert job.error is None
    assert set(_staged(jobs, job)) == {"a.md"}
    report = jobs.report(job.id, "preview")
    assert report is not None
    (skipped,) = report["skipped"]
    assert (skipped["source_path"], skipped["reason"]) == ("folder/b.md", NOT_RETURNED_REASON)
    for path in (p for p in jobs.root.rglob("*") if p.is_file()):
        assert ACCESS_KEY.encode() not in path.read_bytes()
    assert ACCESS_KEY not in caplog.text


async def test_a_refused_access_key_says_so(
    tmp_path: Path, engine: VaultEngine, http_service: str
) -> None:
    _, job = await _over_http(tmp_path, engine, http_service, "wrong")
    assert job.error is not None and "sign in" in job.error


async def test_a_server_that_is_not_running_says_so(tmp_path: Path, engine: VaultEngine) -> None:
    _, job = await _over_http(tmp_path, engine, "http://127.0.0.1:1/mcp", ACCESS_KEY)
    assert job.error is not None and "could not reach My notes" in job.error


async def test_the_dashboard_connects_reads_and_imports(tmp_path: Path, http_service: str) -> None:
    """What the import page calls, through the app ``palaia serve`` runs."""
    home = tmp_path / "home"
    registry = VaultRegistry(home)
    await registry.create("work", home / "vaults" / "work", purpose="Work vault.")
    production = await build_production_app(load_config(home=home), home=home)
    server = {"key": "import-bm", "kind": "http", "display_name": "My notes", "url": http_service}
    try:
        async with (
            production.app.router.lifespan_context(production.app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=production.app), base_url="https://testserver"
            ) as http,
        ):
            sources = (await http.get("/api/vaults/import-sources")).json()["sources"]
            live = {source["name"] for source in sources if source["live"]}
            assert "basic-memory" in live and "chatgpt" not in live

            # Without the key it refuses, which the page tells from "not there".
            refused = (await http.post("/api/gateway/upstreams", json={"upstream": server})).json()
            assert (refused["up"], refused["sign_in_refused"]) == (False, True)
            assert (await http.delete("/api/gateway/upstreams/import-bm")).status_code < 300

            await http.put("/api/secrets/import-bm", json={"value": ACCESS_KEY})
            keyed = {**server, "auth": {"secret_name": "import-bm"}}
            connected = await http.post("/api/gateway/upstreams", json={"upstream": keyed})
            assert connected.json()["up"] is True
            # No AI app gets its tools.
            async with Client(production.dynamic_gateway.profile_servers["default"]) as client:
                assert not any("bm_read" in tool.name for tool in await client.list_tools())

            listed = await http.get("/api/import/live-servers", params={"source": "basic-memory"})
            assert listed.json() == [
                {"key": "import-bm", "name": "My notes", "sign_in_needed": False}
            ]
            body = {"source": "basic-memory", "server": "import-bm"}
            for wrong, status in (({"server": "gone"}, 404), ({"source": "chatgpt"}, 400)):
                answer = await http.post("/api/vaults/work/import/live", json={**body, **wrong})
                assert answer.status_code == status, answer.text
            job = (await http.post("/api/vaults/work/import/live", json=body)).json()
            assert (job["transport"], job["server"]) == ("live", "import-bm")

            async def until(state: str) -> dict[str, Any]:
                for _ in range(500):
                    found: dict[str, Any] = (await http.get(f"/api/import/jobs/{job['id']}")).json()
                    if found["state"] == state:
                        return found
                    await asyncio.sleep(0.02)
                raise AssertionError(found)

            await http.post(f"/api/import/jobs/{job['id']}/preview", json={})
            assert (await until("open"))["preview_counts"]["created"] == 1
            start = f"/api/import/jobs/{job['id']}/start"
            started = await http.post(start, params={"consolidation": "off"}, json={})
            assert started.status_code < 300, started.text
            assert (await until("done"))["counts"]["created"] == 1
    finally:
        await production.dynamic_gateway.aclose()
        if production.stash_store is not None:
            production.stash_store.close()
        for index in production.indexes.values():
            await index.close()


async def test_notes_named_after_a_version_or_a_date_keep_their_name_and_folder(
    tmp_path: Path, engine: VaultEngine
) -> None:
    files = {
        "releases/nexgen.md": "---\ntitle: NexGenVideo 1.4.0 Release\n---\n\nShipped.\n",
        "people/roster.md": "---\ntitle: Team roster (December 2026)\n---\n\nFive people.\n",
        **{
            f"many/issue-{n}.md": f"---\ntitle: Fix issue {n}\n---\n\nBody {n}.\n"
            for n in range(1290, 1330)
        },
    }
    jobs = _jobs(tmp_path, engine, FakeBasicMemory("current", files))
    job = await _preview(jobs)
    counts = await _apply(jobs, job)
    # An address palaia makes itself is never one palaia refuses.
    assert (counts["created"], counts["not_written"]) == (len(files), 0)
    report = jobs.report(job.id, "apply")
    assert report is not None
    by_path = {item["source_path"]: item["permalink"] for item in report["items"]}
    assert by_path["releases/nexgen.md"].startswith("imported/basic-memory/releases/nexgenvideo-")
    assert by_path["people/roster.md"].startswith("imported/basic-memory/people/team-roster")
    note = await engine.read_note(by_path["releases/nexgen.md"])
    assert note.title == "NexGenVideo 1.4.0 Release"


async def test_an_open_import_moves_to_another_memory(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = VaultEngine(tmp_path / "other", "private")
    await other.open(purpose="the other memory")
    service = FakeBasicMemory("current", {"a.md": _note("Alpha")})
    jobs = _jobs(tmp_path, engine, service)
    engines = {"work": engine, "private": other}

    async def engine_for(name: str) -> VaultEngine:
        return engines[name]

    monkeypatch.setattr(jobs, "_engine_for", engine_for)
    job = await _preview(jobs)
    reads = len(service.calls)
    with pytest.raises(KeyError):
        await jobs.preview(job.id, vault="nowhere")
    await jobs.preview(job.id, vault="private")
    job = await jobs.wait(job.id, 60)
    assert (job.state, job.vault) == ("open", "private")
    assert len(service.calls) == reads  # not read a second time
    created = await _apply(jobs, job)
    assert created["created"] == 1
    assert [n for n in (tmp_path / "other").rglob("alpha*.md")]
    assert not [n for n in (tmp_path / "vault").rglob("alpha*.md")]


async def test_says_what_is_read_and_tells_when_it_is_ready(
    tmp_path: Path, engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = FakeBasicMemory("current", {f"n{i:02}.md": _note(f"Note {i}") for i in range(40)})
    jobs = _jobs(tmp_path, engine, service)
    told: list[str] = []
    monkeypatch.setattr(jobs, "_notify", lambda title, _body, _link: told.append(str(title)))
    job = await jobs.create(
        vault="work", source="basic-memory", transport="live", origin="My notes", server="bm"
    )
    seen: list[str] = []
    service.on_read = lambda _path: seen.append(jobs.get(job.id).reading)
    await jobs.preview(job.id)
    job = await jobs.wait(job.id, 60)
    assert seen[-1] in {f"n{i:02}" for i in range(40)}
    assert (job.reading, told) == ("", ["Import ready to check"])
    await jobs.preview(job.id)
    await jobs.wait(job.id, 60)
    assert told == ["Import ready to check"]  # a second look reads nothing
