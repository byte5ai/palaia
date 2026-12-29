"""The MCP import session (issue #782) through the real tool surface: an
agent opens a session, sends an export in several batches, previews and
applies it as ONE import, and follows the job with ``import_status``.

The Notion fixture is the case the session exists for: its links and its
database with row pages resolve only when every file is in one import.
"""

from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client, FastMCP

from palaia_hub.gateway.config import VaultMountConfig
from palaia_hub.gateway.memory_tools import build_vault_server
from palaia_hub.gateway.wiring import EngineVaultService
from palaia_hub.importers import items_from_batch
from palaia_hub.importers.jobs import ImportJobManager
from palaia_hub.vault import VaultEngine

pytestmark = pytest.mark.anyio

NOTION = Path(__file__).parent.parent / "fixtures" / "import-notion" / "source"


def _files(root: Path) -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        relative = path.relative_to(root).as_posix()
        data = path.read_bytes()
        try:
            files.append({"path": relative, "text": data.decode("utf-8")})
        except UnicodeDecodeError:
            files.append({"path": relative, "base64": base64.b64encode(data).decode("ascii")})
    return files


async def _engine(root: Path) -> VaultEngine:
    engine = VaultEngine(root, "work")
    await engine.open(purpose="import session test vault")
    return engine


def _server(engine: VaultEngine, jobs: ImportJobManager | None) -> FastMCP:
    config = VaultMountConfig(key="work", name="work", purpose="A palaia memory vault.")
    return build_vault_server(config, EngineVaultService(engine, import_jobs=jobs))


def _manager(tmp_path: Path, engine: VaultEngine, notes: list[tuple[str, str]]) -> ImportJobManager:
    async def engine_for(name: str) -> VaultEngine:
        if name != engine.name:
            raise LookupError(name)
        return engine

    return ImportJobManager(
        tmp_path / "jobs",
        engine_for,
        notify=lambda title, body, _link: notes.append((str(title), str(body))),
        free_bytes=lambda _path: 1 << 40,
    )


async def _call(client: Client, tool: str, arguments: dict[str, Any]) -> tuple[bool, str, Any]:
    result = await client.call_tool_mcp(tool, arguments)
    text = "".join(getattr(block, "text", "") for block in result.content)
    return bool(result.isError), text, result.structuredContent


#: A file sent without a time is dated when it is written: the two runs differ there.
_WRITE_TIME = re.compile(r"^(created|modified): '[^']*'$", re.MULTILINE)


def _notes(engine: VaultEngine) -> dict[str, str]:
    """Every imported note's text, by vault path, without its write time."""
    return {
        path: _WRITE_TIME.sub(r"\1: <time>", (engine.root / path).read_text(encoding="utf-8"))
        for path in engine.catalog
        if path.startswith("imported/")
    }


async def test_a_session_in_batches_imports_like_one_call(tmp_path: Path) -> None:
    files = _files(NOTION)
    whole = await _engine(tmp_path / "whole")
    async with Client(_server(whole, None)) as client:
        error, text, _ = await _call(client, "import_apply", {"source": "notion", "files": files})
    assert not error, text

    engine = await _engine(tmp_path / "vault")
    notes: list[tuple[str, str]] = []
    jobs = _manager(tmp_path, engine, notes)
    await jobs.start()
    try:
        async with Client(_server(engine, jobs)) as client:
            error, text, opened = await _call(client, "import_session_open", {"source": "auto"})
            assert not error, text
            session = opened["job"]["id"]
            assert "work_memory_import_session_add" in text

            for start in range(0, len(files), 3):
                error, text, added = await _call(
                    client,
                    "import_session_add",
                    {"session": session, "files": files[start : start + 3]},
                )
                assert not error, text
            # The binary attachment is reported, not staged.
            texts = [f for f in files if "text" in f]
            assert added["job"]["staged_files"] == len(texts) < len(files)

            head = engine.git.head()
            error, text, preview = await _call(
                client, "import_session_preview", {"session": session}
            )
            assert not error, text
            assert preview["job"]["detected_source"] == "notion"
            assert preview["job"]["preview_counts"]["created"] > 0
            assert engine.git.head() == head  # a preview writes nothing

            error, text, _ = await _call(client, "import_session_apply", {"session": session})
            assert not error, text
            await jobs.wait(session, timeout=60)

            error, text, status = await _call(client, "import_status", {"job": session})
            assert not error, text
            [job] = status["jobs"]
            assert job["state"] == "done"
            assert job["counts"]["created"] == preview["job"]["preview_counts"]["created"]
    finally:
        await jobs.aclose()

    # Links and the database's row pages resolved as in the one-call import.
    assert _notes(engine) == _notes(whole)
    assert [title for title, _ in notes] == ["Import finished"]


async def test_a_session_of_another_memory_or_unknown_is_refused(tmp_path: Path) -> None:
    engine = await _engine(tmp_path / "vault")
    jobs = _manager(tmp_path, engine, [])
    other = await jobs.create(vault="work", source="auto", transport="session", origin="x")
    other.vault = "other"  # as if opened through the memory 'other'
    try:
        async with Client(_server(engine, jobs)) as client:
            error, text, _ = await _call(client, "import_session_preview", {"session": other.id})
            assert error and "belongs to the memory 'other'" in text
            error, text, _ = await _call(client, "import_session_apply", {"session": "nope"})
            assert error
    finally:
        await jobs.aclose()


async def test_without_a_job_manager_the_session_points_to_the_one_call_tools(
    tmp_path: Path,
) -> None:
    engine = await _engine(tmp_path / "vault")
    async with Client(_server(engine, None)) as client:
        error, text, _ = await _call(client, "import_session_open", {"source": "auto"})
    assert error and "import_preview and import_apply" in text


async def test_a_repeated_preview_answers_with_the_finished_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = await _engine(tmp_path / "vault")
    jobs = _manager(tmp_path, engine, [])
    service = EngineVaultService(engine, import_jobs=jobs)
    begun = 0
    preview = jobs.preview

    async def counting(job_id: str) -> Any:
        nonlocal begun
        begun += 1
        return await preview(job_id)

    monkeypatch.setattr(jobs, "preview", counting)
    try:
        job = await jobs.create(vault="work", source="markdown", transport="session", origin="x")
        await jobs.add_files(job.id, items_from_batch([("a.md", b"# A\n\nText.\n", None)]))
        # As a preview longer than the call waits for it.
        first = await service.import_session_preview(job.id, wait_seconds=0)
        assert first.report is None
        await jobs.wait(job.id, 60)
        # Something else changed the memory meanwhile: the report is still the answer.
        await engine.write_note("other.md", body="x")
        for _ in range(2):
            again = await service.import_session_preview(job.id, wait_seconds=50)
            assert again.report is not None and again.job.state == "open"
        # Asked once more after the change: previewed again, exactly once.
        assert begun == 2
        await jobs.add_files(job.id, items_from_batch([("b.md", b"# B\n\nText.\n", None)]))
        more = await service.import_session_preview(job.id, wait_seconds=50)
        assert begun == 3 and more.report is not None
    finally:
        await jobs.aclose()


async def test_a_session_is_cancelled_with_its_files(tmp_path: Path) -> None:
    engine = await _engine(tmp_path / "vault")
    jobs = _manager(tmp_path, engine, [])
    try:
        job = await jobs.create(vault="work", source="markdown", transport="session", origin="x")
        await jobs.add_files(job.id, items_from_batch([("a.md", b"# A\n\nText.\n", None)]))
        mine = await jobs.create(
            vault="work", source="auto", transport="upload", origin="a.zip", upload_size=3
        )
        async with Client(_server(engine, jobs)) as client:
            error, text, result = await _call(client, "import_session_cancel", {"session": job.id})
            assert not error, text
            assert result["job"]["state"] == "cancelled"
            assert not (jobs.root / job.id / "files").exists()
            # What the user prepared in the dashboard is theirs to cancel.
            error, text, _ = await _call(client, "import_session_cancel", {"session": mine.id})
            assert error and "dashboard" in text
            assert jobs.get(mine.id).state == "open"
    finally:
        await jobs.aclose()
