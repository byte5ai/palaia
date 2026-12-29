"""SPEC-702 "The user decides": asked at setup and before every import.

Table-driven over the three import transports — the dashboard's import job,
a connected agent's MCP tools, ``palaia import`` without a terminal: while a
memory has no consolidation setting, an import without an answer is refused
and writes nothing; with one, the import runs, the answer becomes the
memory's setting and the run it asks for follows. Plus the setup step, the
preview's question and the ``consolidate_run`` tool.
"""

from __future__ import annotations

import asyncio
import io
import time
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from consolidation_support import ScriptedRunner
from fastapi.testclient import TestClient
from fastmcp import Client

from palaia_hub.app import create_app
from palaia_hub.cli import main
from palaia_hub.config import HubConfig
from palaia_hub.consolidation.models import ConsolidationSettings
from palaia_hub.consolidation.service import AFTER_IMPORT_STATE, ConsolidationService
from palaia_hub.consolidation.store import ConsolidationStore
from palaia_hub.consolidation.wiring import connect_import_jobs
from palaia_hub.gateway.config import VaultMountConfig
from palaia_hub.gateway.memory_tools import build_vault_server
from palaia_hub.gateway.wiring import EngineVaultService
from palaia_hub.importers.jobs import ImportJobManager
from palaia_hub.notifications import NotificationStore
from palaia_hub.vault import VaultRegistry

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
BM_VAULT = FIXTURES / "import-basic-memory" / "source"
OCTETS = {"content-type": "application/octet-stream"}


def _leave(_request: Any) -> dict[str, str]:
    return {"action": "leave", "reason": "nothing to tidy"}


def _service(home: Path, registry: VaultRegistry, runner: ScriptedRunner) -> ConsolidationService:
    return ConsolidationService(
        ConsolidationStore(home / "consolidation.db"),
        registry.get,
        vault_names=registry.names,
        runner_for=lambda _settings: runner,
        model_info=lambda _settings: (True, "Scripted test model"),
        poll_seconds=0.01,
    )


def _user_notes(root: Path) -> set[str]:
    return {
        p.relative_to(root).as_posix()
        for p in root.rglob("*.md")
        if ".git" not in p.parts and not p.relative_to(root).as_posix().startswith("meta/")
    }


def _bm_files() -> list[dict[str, str]]:
    return [
        {"path": p.relative_to(BM_VAULT).as_posix(), "text": p.read_text(encoding="utf-8")}
        for p in sorted(BM_VAULT.rglob("*.md"))
    ]


# ------------------------------------------------------------ transports


def _dashboard(home: Path, answer: str | None) -> tuple[bool, str]:
    """Upload, preview and start an import job the way the import screen does."""
    registry = VaultRegistry(home)
    notifications = NotificationStore(home / "notifications.sqlite3")
    jobs = ImportJobManager(
        home / "import-jobs",
        registry.get,
        notify=lambda title, body, _link: notifications.create(
            title=title, body=body, source="import"
        ),
        free_bytes=lambda _path: 1 << 40,
    )
    service = _service(home, registry, ScriptedRunner(_leave))
    connect_import_jobs(service, jobs)
    app = create_app(
        HubConfig(),
        vault_registry=registry,
        notification_store=notifications,
        import_jobs=jobs,
        consolidation=service,
        home=home,
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in sorted(p for p in BM_VAULT.rglob("*") if p.is_file()):
            archive.write(path, f"export/{path.relative_to(BM_VAULT).as_posix()}")
    data = buffer.getvalue()
    with TestClient(app) as client:
        job = client.post(
            "/api/vaults/work/import/jobs", json={"filename": "export.zip", "size": len(data)}
        ).json()
        sent = client.put(
            f"/api/import/jobs/{job['id']}/upload",
            params={"offset": 0},
            content=data,
            headers=OCTETS,
        )
        assert sent.status_code == 200, sent.text
        previewed = client.post(
            f"/api/import/jobs/{job['id']}/preview", params={"source": "basic-memory"}, json={}
        )
        assert previewed.status_code == 200, previewed.text
        _until(client, job["id"], lambda j: j["state"] == "open" and j["preview_counts"])
        params = {"consolidation": answer} if answer else {}
        started = client.post(f"/api/import/jobs/{job['id']}/start", params=params, json={})
        if started.status_code != 200:
            return False, started.json()["detail"]
        _until(client, job["id"], lambda j: j["state"] == "done")
        if answer in ("suggest", "auto"):
            _until_run(client)
    service.store.close()
    return True, ""


def _until(client: TestClient, job_id: str, done: Callable[[dict[str, Any]], Any]) -> None:
    for _ in range(500):
        job: dict[str, Any] = client.get(f"/api/import/jobs/{job_id}").json()
        if done(job):
            return
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} never got there: {job}")


def _until_run(client: TestClient) -> None:
    for _ in range(500):
        runs = client.get("/api/vaults/work/consolidation/runs").json()
        if runs and runs[0]["state"] != "running":
            return
        time.sleep(0.02)
    raise AssertionError("no consolidation run followed the import")


def _mcp(home: Path, answer: str | None) -> tuple[bool, str]:
    async def go() -> tuple[bool, str]:
        registry = VaultRegistry(home)
        engine = await registry.get("work")
        service = _service(home, registry, ScriptedRunner(_leave))
        vault = EngineVaultService(engine, consolidation=service)
        server = build_vault_server(
            VaultMountConfig(key="work", name="work", purpose="A memory."), vault
        )
        arguments: dict[str, Any] = {"source": "basic-memory", "files": _bm_files()}
        if answer:
            arguments["consolidation"] = answer
        async with Client(server) as client:
            result = await client.call_tool_mcp("import_apply", arguments)
        text = "".join(getattr(block, "text", "") for block in result.content)
        service.store.close()
        return not result.isError, text

    return asyncio.run(go())


def _cli(home: Path, answer: str | None, capsys: pytest.CaptureFixture[str]) -> tuple[bool, str]:
    argv = ["import", "basic-memory", str(BM_VAULT), "--vault", str(home / "vaults" / "work")]
    if answer:
        argv += ["--consolidate", answer]
    try:
        main(argv)
    except SystemExit as exc:
        assert exc.code == 1
        return False, capsys.readouterr().err
    return True, capsys.readouterr().out


TRANSPORTS = ["dashboard", "mcp", "cli"]


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    home = tmp_path / "home"
    monkeypatch.setenv("PALAIA_HOME", str(home))
    monkeypatch.setattr("sys.stdin", io.StringIO(""))  # no terminal: nobody to ask
    asyncio.run(VaultRegistry(home).create("work", path=home / "vaults" / "work"))
    yield home


def _import(
    transport: str, home: Path, answer: str | None, capsys: pytest.CaptureFixture[str]
) -> tuple[bool, str]:
    if transport == "dashboard":
        return _dashboard(home, answer)
    if transport == "mcp":
        return _mcp(home, answer)
    return _cli(home, answer, capsys)


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_an_unset_memory_refuses_an_import_without_an_answer(
    transport: str, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _user_notes(home / "vaults" / "work")

    ok, message = _import(transport, home, None, capsys)

    assert not ok
    assert "no consolidation setting" in message and "Never answer for the user" in message
    assert _user_notes(home / "vaults" / "work") == before
    store = ConsolidationStore(home / "consolidation.db")
    assert store.settings("work").mode == "unset"
    assert store.runs("work") == []
    store.close()


@pytest.mark.parametrize("transport", TRANSPORTS)
@pytest.mark.parametrize("answer", ["off", "suggest"])
def test_an_answer_imports_and_becomes_the_memorys_setting(
    transport: str, answer: str, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ok, message = _import(transport, home, answer, capsys)

    assert ok, message
    assert any(
        p.startswith("imported/basic-memory/") for p in _user_notes(home / "vaults" / "work")
    )
    store = ConsolidationStore(home / "consolidation.db")
    settings = store.settings("work")
    assert settings.mode == answer
    assert settings.after_import == (answer != "off")
    if transport == "dashboard":
        # The job's end started the run the answer asked for.
        assert [run.trigger for run in store.runs("work")] == (
            ["import"] if answer != "off" else []
        )
    elif transport == "cli":
        # The command leaves the request; the hub's next tick runs it.
        expected = answer if answer != "off" else None
        assert store.get_state("work", AFTER_IMPORT_STATE) == expected
    store.close()


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_an_answered_memory_imports_without_asking(
    transport: str, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = ConsolidationStore(home / "consolidation.db")
    store.save_settings("work", ConsolidationSettings(mode="off"))
    store.close()

    ok, message = _import(transport, home, None, capsys)

    assert ok, message


# ------------------------------------------------------- the preview


def test_the_preview_asks_the_question_and_says_not_to_answer_it(home: Path) -> None:
    async def go() -> tuple[str, Any]:
        registry = VaultRegistry(home)
        vault = EngineVaultService(
            await registry.get("work"),
            consolidation=_service(home, registry, ScriptedRunner(_leave)),
        )
        server = build_vault_server(
            VaultMountConfig(key="work", name="work", purpose="A memory."), vault
        )
        async with Client(server) as client:
            result = await client.call_tool_mcp(
                "import_preview", {"source": "basic-memory", "files": _bm_files()}
            )
        text = "".join(getattr(block, "text", "") for block in result.content)
        return text, result.structuredContent

    text, report = asyncio.run(go())
    assert "ask the user, in their language" in text and "Never answer for the user" in text
    assert report["consolidation"]["required"] is True
    assert set(report["consolidation"]["options"]) == {"off", "suggest", "auto"}


# ------------------------------------------------------- consolidate_run


def test_the_consolidate_run_tool_honours_the_setting(home: Path) -> None:
    async def go() -> list[tuple[bool, str]]:
        registry = VaultRegistry(home)
        service = _service(home, registry, ScriptedRunner(_leave))
        vault = EngineVaultService(await registry.get("work"), consolidation=service)
        server = build_vault_server(
            VaultMountConfig(key="work", name="work", purpose="A memory."), vault
        )
        answers = []
        async with Client(server) as client:
            for mode in ("unset", "off", "suggest"):
                if mode != "unset":
                    service.update_settings("work", ConsolidationSettings(mode=mode))  # type: ignore[arg-type]
                result = await client.call_tool_mcp("consolidate_run", {})
                text = "".join(getattr(block, "text", "") for block in result.content)
                answers.append((bool(result.isError), text))
        await service.wait("work")
        service.store.close()
        return answers

    unset, off, suggest = asyncio.run(go())
    assert unset[0] and "not set" in unset[1]
    assert off[0] and "off" in off[1]
    assert not suggest[0] and "review queue" in suggest[1]


# ------------------------------------------------------------- setup


def test_setup_cannot_be_finished_without_an_answer(home: Path) -> None:
    registry = VaultRegistry(home)
    service = _service(home, registry, ScriptedRunner(_leave))
    app = create_app(HubConfig(), home=home, vault_registry=registry, consolidation=service)
    with TestClient(app) as client:
        assert client.get("/api/setup").json()["consolidation_unanswered"] == ["work"]
        refused = client.put("/api/setup", json={"completed": True})
        assert refused.status_code == 409, refused.text
        assert "work" in refused.json()["detail"]

        answered = client.put("/api/vaults/work/consolidation", json={"mode": "off"})
        assert answered.status_code == 200, answered.text
        assert client.get("/api/setup").json()["consolidation_unanswered"] == []
        assert client.put("/api/setup", json={"completed": True}).status_code == 200
    service.store.close()


def test_dashboard_refusals_follow_the_requests_language(home: Path) -> None:
    """Issue 718: what the dashboard shows of a refusal is in its language;
    the MCP tools keep English (asserted above)."""
    registry = VaultRegistry(home)
    service = _service(home, registry, ScriptedRunner(_leave))
    app = create_app(HubConfig(), home=home, vault_registry=registry, consolidation=service)
    with TestClient(app) as client:

        def detail(method: str, url: str, language: str, **kw: Any) -> str:
            response = client.request(method, url, headers={"Accept-Language": language}, **kw)
            assert response.status_code >= 400, response.text
            return str(response.json()["detail"])

        setup = detail("PUT", "/api/setup", "de", json={"completed": True})
        assert "Die Einrichtung ist nicht fertig" in setup and "'work'" in setup
        run = detail("POST", "/api/vaults/work/consolidation/run", "fr", json={})
        assert "la consolidation n'est pas définie pour la mémoire 'work'" in run
        assert "nessun consolidamento 'nope'" in detail("GET", "/api/consolidation/runs/nope", "it")
        assert "no hay ninguna memoria llamada 'nope'" in detail(
            "GET", "/api/vaults/nope/consolidation", "es"
        )
        unset = detail("PUT", "/api/vaults/work/consolidation", "en", json={"mode": "unset"})
        assert "mode 'unset' cannot be chosen" in unset
    service.store.close()
