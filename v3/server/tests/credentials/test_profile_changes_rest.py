"""SPEC-707 through the dashboard's routes: #991, #1002, #1003.

* two creations of one path while a third change holds the gateway: one
  succeeds and keeps its generation, sign-in and mount; the other is told
  the path exists (#991);
* an edit that cannot be saved changes neither the mount nor the sign-in
  server's rights (#1002);
* a first memory whose mount fails leaves nothing registered, and one a
  process end interrupted is undone at the next start (#1003).
"""

from __future__ import annotations

import asyncio
import errno
import os
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.state import Transaction
from palaia_hub.state.startup import recover_home
from palaia_hub.state.txn import JOURNAL_DIR
from palaia_hub.vault import VaultRegistry
from palaia_hub.vault.registry import UNDO_CREATE

from .test_generation_transactions import SCOPES, _current, _fail_writes, _hub, _rest, _tools

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_parallel_creations_of_one_path_keep_the_one_that_succeeded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _hub(tmp_path, ["default"]) as (built, server):
        gateway = built.dynamic_gateway
        real = DynamicGateway._upstream_mounts_for
        held = asyncio.Event()
        release = asyncio.Event()

        async def slow_first(self: DynamicGateway, profile: Any) -> Any:
            if not held.is_set():
                held.set()
                await release.wait()
            return await real(self, profile)

        monkeypatch.setattr(DynamicGateway, "_upstream_mounts_for", slow_first)
        # The third save of config.yaml fails: the holder's, the first
        # creation's, then whatever the second creation would write.
        replace = os.replace
        saves = [0]

        def third_fails(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
            if Path(dst).name == "config.yaml":
                saves[0] += 1
                if saves[0] == 3:
                    raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(dst))
            replace(src, dst, *args, **kwargs)

        monkeypatch.setattr(os, "replace", third_fails)
        async with _rest(built) as rest:
            holder = asyncio.create_task(
                rest.patch("/api/gateway/profiles/default", json={"label": "Default"})
            )
            await held.wait()
            first = asyncio.create_task(
                rest.post("/api/gateway/profiles", json={"path": "spare", "vaults": ["work"]})
            )
            second = asyncio.create_task(
                rest.post("/api/gateway/profiles", json={"path": "spare", "vaults": ["work"]})
            )
            await asyncio.sleep(0.1)
            release.set()
            answers = await asyncio.gather(holder, first, second)
        monkeypatch.undo()
        assert answers[0].status_code == 200, answers[0].text
        assert sorted(a.status_code for a in answers[1:]) == [200, 400], [a.text for a in answers]
        assert "already exists" in next(a for a in answers[1:] if a.status_code == 400).text
        # The one that succeeded is whole: live, on disk, signed in, mounted.
        assert [p.path for p in gateway.config.profiles].count("spare") == 1
        assert "spare" in gateway.profile_servers
        assert "spare" in (tmp_path / "config.yaml").read_text(encoding="utf-8")
        generation = gateway.generation("spare")
        assert generation is not None
        assert _current(tmp_path, "spare")["id"] == generation.id
        assert "spare" in server.resources.profiles
        key = built.token_store.create("app", "spare", SCOPES)
        assert await _tools(built, "spare", key.token)


async def test_an_edit_that_cannot_be_saved_changes_neither_mount_nor_rights(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1002: the stash switched on, config.yaml cannot be written."""
    async with _hub(tmp_path, ["default"]) as (built, server):
        key = built.token_store.create("app", "default", [*SCOPES, "stash:read", "stash:write"])
        before = await _tools(built, "default", key.token)
        assert before is not None and not any(t.startswith("stash") for t in before)
        assert "stash:write" not in server.grantable_scopes()["default"]
        async with _rest(built) as rest:
            free = _fail_writes(monkeypatch, "config.yaml")
            refused = await rest.patch("/api/gateway/profiles/default", json={"stash": True})
            assert refused.status_code == 507, refused.text
            free()
            assert await _tools(built, "default", key.token) == before
            assert "stash:write" not in server.grantable_scopes()["default"]
            assert "stash: true" not in (tmp_path / "config.yaml").read_text(encoding="utf-8")
            done = await rest.patch("/api/gateway/profiles/default", json={"stash": True})
            assert done.status_code == 200, done.text
        after = await _tools(built, "default", key.token)
        assert after is not None and any(t.startswith("stash") for t in after)
        assert "stash:write" in server.grantable_scopes()["default"]


async def test_a_first_memory_whose_mount_fails_leaves_nothing_registered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1003: HTTP 500, then the retry works, and nothing waits for a restart."""
    async with _hub(tmp_path, ["default"]) as (built, server):

        async def broken(self: DynamicGateway, profile: Any) -> Any:
            raise RuntimeError("no mount")

        real = DynamicGateway._upstream_mounts_for
        monkeypatch.setattr(DynamicGateway, "_upstream_mounts_for", broken)
        async with _rest(built) as rest:
            failed = await rest.post("/api/vaults", json={"key": "more", "purpose": "More."})
            assert failed.status_code == 500
            monkeypatch.setattr(DynamicGateway, "_upstream_mounts_for", real)
            assert "more" not in VaultRegistry(tmp_path)
            assert not (tmp_path / "vaults" / "more").exists()
            assert "more" not in [v.key for v in built.dynamic_gateway.config.vaults]
            assert not list((tmp_path / JOURNAL_DIR).glob("*.json"))
            made = await rest.post("/api/vaults", json={"key": "more", "purpose": "More."})
            assert made.status_code in (200, 201), made.text
        assert "more" in VaultRegistry(tmp_path)


async def test_a_memory_creation_cut_off_by_a_process_end_is_undone_at_the_start(
    tmp_path: Path,
) -> None:
    path = tmp_path / "vaults" / "more"
    tx = Transaction(tmp_path, "create the memory 'more'")
    tx.intent(UNDO_CREATE, {"key": "more", "path": str(path), "created": True})
    await VaultRegistry(tmp_path).create("more", path, purpose="More.")
    # The process ends here: registered, never mounted, never committed.
    assert recover_home(tmp_path) == ["create the memory 'more'"]
    assert "more" not in VaultRegistry(tmp_path)
    assert not path.exists()
    # Repeating the undo (a power cut during it) is harmless.
    assert recover_home(tmp_path) == []
