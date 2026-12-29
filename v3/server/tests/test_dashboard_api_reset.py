"""Emptying a memory, and deleting or moving notes: the search index and its
vectors follow every one of these changes."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.gateway.config import GatewayConfig
from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.index import VaultIndex
from palaia_hub.vault import EventBus, VaultRegistry
from palaia_hub.vault.watcher import VaultWatcher

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class _Hub:
    def __init__(self, tmp_path: Path) -> None:
        self.registry = VaultRegistry(tmp_path / "home", bus=EventBus())
        self.indexes: dict[str, VaultIndex] = {}
        self.watchers: dict[str, VaultWatcher] = {}
        self.gateway = DynamicGateway(GatewayConfig(), {})
        self.client = TestClient(
            create_app(
                HubConfig(),
                vault_registry=self.registry,
                indexes=self.indexes,
                vault_watchers=self.watchers,
                dynamic_gateway=self.gateway,
            )
        )

    def rows(self, table: str) -> int:
        conn = self.indexes["work"].db.conn
        return int(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])  # noqa: S608

    def found(self, query: str) -> list[str]:
        hits = self.client.get("/api/vaults/work/search", params={"q": query}).json()
        return [hit["permalink"] for hit in hits]


@pytest.fixture
def hub(tmp_path: Path) -> _Hub:
    return _Hub(tmp_path)


async def test_a_reset_memory_is_empty_and_goes_on_working(hub: _Hub) -> None:
    with hub.client as client:
        client.post(
            "/api/vaults", json={"key": "work", "purpose": "Team knowledge.", "template": True}
        )
        root = Path(client.get("/api/vaults").json()[0]["path"])
        (root / "attachment.png").write_bytes(b"x")
        assert hub.rows("chunks") > 0
        profiles = [(p.path, p.vaults) for p in hub.gateway.config.profiles]

        answer = client.post("/api/vaults/work/reset", json={"confirm": "work"})

        assert answer.status_code == 200, answer.text
        assert answer.json()["note_count"] == 0
        assert answer.json()["purpose"] == "Team knowledge."
        assert client.get("/api/vaults/work/notes").json() == []
        assert not (root / "attachment.png").exists()
        # The manifest is all the new index knows; no old text or vector is left.
        assert hub.rows("notes") == 1
        assert hub.found("starter note") == []
        assert not (root / ".palaia" / "fresh").exists()
        assert not (root / ".palaia" / "old-git").exists()
        log = subprocess.run(
            ["git", "log", "--all", "--name-only", "--format="],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        assert "welcome" not in log
        assert [(p.path, p.vaults) for p in hub.gateway.config.profiles] == profiles
        assert "work" in hub.watchers

        # A note saved after it is found, and is the only one.
        engine = await hub.registry.get("work")
        await engine.write_note("welcome", title="Welcome", body="A fresh start.")
        assert hub.found("fresh start") == ["welcome"]

        async with Client(hub.gateway.profile_servers["default"]) as mcp:
            assert any(tool.name.startswith("work_") for tool in await mcp.list_tools())


async def test_a_reset_memory_opens_after_a_restart(hub: _Hub) -> None:
    with hub.client as client:
        client.post("/api/vaults", json={"key": "work", "template": True})
        client.post("/api/vaults/work/reset", json={"confirm": "work"})
    again = VaultRegistry(hub.registry.home)
    assert (await again.get("work")).info().note_count == 0


def test_a_reset_needs_the_name_and_palaias_own_folder(hub: _Hub, tmp_path: Path) -> None:
    with hub.client as client:
        client.post("/api/vaults", json={"key": "work", "template": True})
        client.post(
            "/api/vaults",
            json={"key": "mine", "path": str(tmp_path / "documents"), "template": True},
        )
        # Also a chosen folder inside palaia's data folder keeps its files.
        chosen = hub.registry.home / "memories" / "near"
        client.post("/api/vaults", json={"key": "near", "path": str(chosen), "template": True})
        (chosen / "thesis.pdf").write_bytes(b"%PDF")
        assert client.post("/api/vaults/near/reset", json={"confirm": "near"}).status_code == 409
        assert (chosen / "thesis.pdf").exists()
        assert client.post("/api/vaults/work/reset", json={"confirm": "x"}).status_code == 400
        assert client.post("/api/vaults/mine/reset", json={"confirm": "mine"}).status_code == 409
        assert client.post("/api/vaults/nope/reset", json={"confirm": "nope"}).status_code == 404
        assert len(client.get("/api/vaults/work/notes").json()) == 2
        assert len(client.get("/api/vaults/mine/notes").json()) == 2


def test_a_failed_reset_leaves_a_memory_that_works(
    hub: _Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(root: Path) -> None:
        raise OSError(28, "No space left on device")

    with hub.client as client:
        client.post("/api/vaults", json={"key": "work", "template": True})
        with monkeypatch.context() as patch:
            patch.setattr("palaia_hub.vault.registry._empty_vault", full)
            failed = client.post("/api/vaults/work/reset", json={"confirm": "work"})
        assert failed.status_code == 500
        assert hub.found("starter note")
        assert client.post("/api/vaults/work/reset", json={"confirm": "work"}).status_code == 200


def test_the_search_index_follows_a_deletion_and_a_move(hub: _Hub) -> None:
    with hub.client as client:
        client.post("/api/vaults", json={"key": "work", "template": True})
        notes, chunks = hub.rows("notes"), hub.rows("chunks")
        found = hub.found("starter note")
        assert found

        client.post(
            "/api/vaults/work/notes/move", json={"permalinks": found[:1], "folder": "archive"}
        )
        row = (
            hub.indexes["work"]
            .db.conn.execute("SELECT folder FROM notes WHERE permalink = ?", (found[0],))
            .fetchone()
        )
        assert row["folder"] == "archive"
        assert hub.rows("chunks") == chunks

        client.post("/api/vaults/work/notes/delete", json={"permalinks": found[:1]})
        assert hub.rows("notes") == notes - 1
        assert hub.rows("chunks") < chunks
        assert found[0] not in hub.found("starter note")
