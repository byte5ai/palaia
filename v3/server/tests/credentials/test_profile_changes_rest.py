"""SPEC-707 through the dashboard's routes: #991, #1002, #1003.

* two creations of one path while a third change holds the gateway: one
  succeeds and keeps its generation, sign-in and mount; the other is told
  the path exists (#991);
* an edit that cannot be saved changes neither the mount nor the sign-in
  server's rights (#1002);
* a first memory whose mount fails leaves nothing registered, and one a
  process end interrupted is undone at the next start (#1003);
* the crash and race windows of a memory creation (#1091): two creations
  at once, a restore on another host, an undo the disk refuses, a folder
  something else made, a relative folder.
"""

from __future__ import annotations

import asyncio
import errno
import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.index import VaultIndex
from palaia_hub.state import Transaction, fs
from palaia_hub.state.startup import recover_home
from palaia_hub.state.txn import JOURNAL_DIR
from palaia_hub.vault import VaultConfigError, VaultEngine, VaultRegistry
from palaia_hub.vault.registry import (
    CREATION_MARK,
    UNDO_CREATE,
    _new_folder,
    creation_intent,
    mark_creation,
)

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


async def _cut_off_creation(home: Path, key: str, path: Path, *, rc18: bool = False) -> Transaction:
    """The steps the dashboard takes, up to a process end before the commit.

    ``rc18``: the registration does not record the creation's id, as rc18
    wrote it."""
    registry = VaultRegistry(home)
    tx = Transaction(home, f"create the memory {key!r}")
    if not rc18:
        registry.reserve(key, path, tx.id)
    intent = creation_intent(home, key, path, tx.id)
    tx.intent(UNDO_CREATE, intent)
    mark_creation(home, intent)
    await registry.create(key, path, purpose="More.", creation=None if rc18 else tx.id)
    return tx


async def test_a_memory_creation_cut_off_by_a_process_end_is_undone_at_the_start(
    tmp_path: Path,
) -> None:
    path = tmp_path / "vaults" / "more"
    await _cut_off_creation(tmp_path, "more", path)
    # The process ends here: registered, never mounted, never committed.
    assert recover_home(tmp_path) == ["create the memory 'more'"]
    assert "more" not in VaultRegistry(tmp_path)
    assert not path.exists()
    # Repeating the undo (a power cut during it) is harmless.
    assert recover_home(tmp_path) == []


async def test_an_rc17_creation_journal_is_still_undone_at_the_start(tmp_path: Path) -> None:
    """A journal written before the creation mark (no operation id)."""
    path = tmp_path / "vaults" / "more"
    tx = Transaction(tmp_path, "create the memory 'more'")
    tx.intent(UNDO_CREATE, {"key": "more", "path": str(path), "created": True})
    await VaultRegistry(tmp_path).create("more", path, purpose="More.")
    assert recover_home(tmp_path) == ["create the memory 'more'"]
    assert "more" not in VaultRegistry(tmp_path)
    assert not path.exists()


@pytest.mark.parametrize("rc18", [False, True], ids=["now", "rc18-registration"])
@pytest.mark.parametrize("source", ["kept", "gone"])
@pytest.mark.parametrize("inside", [True, False], ids=["folder-in-home", "folder-outside"])
async def test_a_cut_off_creation_restored_into_a_second_home_spares_the_first(
    tmp_path: Path, inside: bool, source: str, rc18: bool
) -> None:
    """#1046: the backup holds the journal; the second home undoes its own copy.

    #1091: also on a replacement host, where the first home's path is gone:
    the registration still names it, and must go all the same."""
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    path = first / "vaults" / "more" if inside else tmp_path / "elsewhere" / "more"
    tx = await _cut_off_creation(first, "more", path, rc18=rc18)
    shutil.copytree(first, second, symlinks=True)  # the backup, restored
    tx.commit()  # the first home's creation completes
    if source == "gone":
        shutil.rmtree(first)

    assert recover_home(second) == ["create the memory 'more'"]
    assert "more" not in VaultRegistry(second)
    assert not (second / "vaults" / "more").exists()
    if source == "kept" or not inside:
        assert (path / "meta").is_dir(), "the first home's memory was removed"
    if source == "kept":
        assert "more" in VaultRegistry(first)
        assert recover_home(first) == []
    # The second home starts: nothing it holds names a missing memory.
    assert recover_home(second) == []


async def test_a_cut_off_creation_under_a_taken_name_keeps_the_existing_memory(
    tmp_path: Path,
) -> None:
    """#1046: an undo removes only a registration its own creation made."""
    existing = tmp_path / "vaults" / "work"
    await VaultRegistry(tmp_path).create("work", existing, purpose="Work.")
    tx = Transaction(tmp_path, "create the memory 'work'")
    # Journaled while another creation of the name was still under way.
    tx.intent(UNDO_CREATE, creation_intent(tmp_path, "work", existing, tx.id))

    assert recover_home(tmp_path) == ["create the memory 'work'"]
    assert "work" in VaultRegistry(tmp_path)
    assert (existing / "meta").is_dir()


async def test_an_rc17_journal_for_an_existing_memory_keeps_its_registration(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """#1091: rc17 journaled before its duplicate check, so a second request
    for a memory that already existed left a journal naming it. Its
    registration is healthy: kept, and the unclear case reported."""
    existing = tmp_path / "vaults" / "work"
    await VaultRegistry(tmp_path).create("work", existing, purpose="Work.")
    tx = Transaction(tmp_path, "create the memory 'work'")
    tx.intent(UNDO_CREATE, {"key": "work", "path": str(existing), "created": False})

    assert recover_home(tmp_path) == ["create the memory 'work'"]
    assert "work" in VaultRegistry(tmp_path)
    assert (existing / "meta").is_dir()
    assert "cannot tell whether it registered the memory" in caplog.text


async def test_a_folder_something_else_made_after_the_journal_is_kept(tmp_path: Path) -> None:
    """#1091: cut off after the journal, before the folder was made, while
    another process made it: unmarked, it stays, even empty."""
    path = tmp_path / "elsewhere" / "more"
    tx = Transaction(tmp_path, "create the memory 'more'")
    tx.intent(UNDO_CREATE, creation_intent(tmp_path, "more", path, tx.id))
    path.mkdir(parents=True)  # someone else's, empty

    assert recover_home(tmp_path) == ["create the memory 'more'"]
    assert path.is_dir()


async def test_a_creation_cut_off_while_it_makes_its_folder_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1091: the folder is built under the creation's own name and marked
    there; cut off before it gets its name, that folder goes at the start."""
    path = tmp_path / "vaults" / "more"
    tx = Transaction(tmp_path, "create the memory 'more'")
    intent = creation_intent(tmp_path, "more", path, tx.id)
    tx.intent(UNDO_CREATE, intent)

    class Gone(BaseException):
        pass

    def cut_off(source: Path, target: Path) -> None:
        raise Gone

    import palaia_hub.vault.registry as registry_module

    monkeypatch.setattr(registry_module, "_rename_no_replace", cut_off)
    monkeypatch.setattr(registry_module.faults, "quietly", lambda *_a: None)  # no clean-up
    with pytest.raises(Gone):
        mark_creation(tmp_path, intent)
    monkeypatch.undo()
    built = _new_folder(path, tx.id)
    assert (built / CREATION_MARK).is_file()
    assert not path.exists()

    assert recover_home(tmp_path) == ["create the memory 'more'"]
    assert not built.exists()
    assert not path.exists()


async def test_a_new_memory_folder_and_its_parents_are_synced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1091: a confirmed creation survives a power cut: every new folder's
    entry is synced in its parent."""
    synced: list[Path] = []
    real = fs.fsync_dir

    def record(path: Path) -> None:
        synced.append(Path(path))
        real(path)

    monkeypatch.setattr(fs, "fsync_dir", record)
    path = tmp_path / "vaults" / "more"
    intent = creation_intent(tmp_path, "more", path, "abc123")
    mark_creation(tmp_path, intent)
    assert (path / CREATION_MARK).is_file()
    # vaults/ was missing: its entry in the home, then more/ in vaults/.
    assert tmp_path in synced
    assert path.parent in synced
    assert synced.index(path.parent) > synced.index(tmp_path)


async def test_a_running_creations_mark_is_never_overwritten(tmp_path: Path) -> None:
    """#1091: an existing folder whose mark names a creation still journaled."""
    path = tmp_path / "elsewhere" / "work"
    path.mkdir(parents=True)
    running = Transaction(tmp_path, "create the memory 'work'")
    first = creation_intent(tmp_path, "work", path, running.id)
    running.intent(UNDO_CREATE, first)
    mark_creation(tmp_path, first)
    mark = (path / CREATION_MARK).read_bytes()

    second = creation_intent(tmp_path, "work", path, "fedcba98")
    with pytest.raises(VaultConfigError, match="being created right now"):
        mark_creation(tmp_path, second)
    assert (path / CREATION_MARK).read_bytes() == mark


async def test_two_creations_of_one_memory_at_once_keep_the_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1091: both used to pass the name check while the first engine
    opened; the second overwrote the mark, and its rollback took back the
    first one's registration. Now the second is refused at once."""
    async with _hub(tmp_path, ["default"]) as (built, _server):
        real = VaultEngine.open
        opening = asyncio.Event()
        release = asyncio.Event()

        async def slow_first(self: VaultEngine, *args: Any, **kwargs: Any) -> Any:
            if self.name == "more" and not opening.is_set():
                opening.set()
                await release.wait()
            return await real(self, *args, **kwargs)

        monkeypatch.setattr(VaultEngine, "open", slow_first)
        async with _rest(built) as rest:
            first = asyncio.create_task(
                rest.post("/api/vaults", json={"key": "more", "purpose": "First."})
            )
            await opening.wait()
            second = await rest.post("/api/vaults", json={"key": "more", "purpose": "Second."})
            release.set()
            made = await first
            assert made.status_code in (200, 201), made.text
            assert second.status_code == 400, second.text
            assert "being created right now" in second.text
            listed = await rest.get("/api/vaults")
            assert "more" in [v["key"] for v in listed.json()]
        assert "more" in [v.key for v in built.dynamic_gateway.config.vaults]
    rows = yaml.safe_load((tmp_path / "vaults.yaml").read_text(encoding="utf-8"))["vaults"]
    row = next(r for r in rows if r["name"] == "more")
    mark = json.loads((tmp_path / "vaults" / "more" / CREATION_MARK).read_text(encoding="utf-8"))
    assert row["creation"] == mark["op"]
    assert not list((tmp_path / JOURNAL_DIR).glob("*.json"))


async def test_an_undo_the_disk_refuses_is_finished_at_the_next_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1091: the index build fails, then taking back the registration
    cannot be saved either: the journal stays, and the next start finishes
    the undo instead of keeping a memory that blocks a retry."""
    async with _hub(tmp_path, ["default"]) as (built, _server):
        replace = os.replace
        full = [False]

        def registry_full(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
            if full[0] and Path(dst).name == "vaults.yaml":
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(dst))
            replace(src, dst, *args, **kwargs)

        async def index_full(self: VaultIndex) -> None:
            full[0] = True
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), "index")

        monkeypatch.setattr(os, "replace", registry_full)
        monkeypatch.setattr(VaultIndex, "open", index_full)
        async with _rest(built) as rest:
            refused = await rest.post("/api/vaults", json={"key": "more", "purpose": "More."})
        monkeypatch.undo()
        assert refused.status_code == 507, refused.text
        assert "restart palaia" in refused.text
        assert list((tmp_path / JOURNAL_DIR).glob("*.json")), "the journal was removed"
    # The next start.
    assert recover_home(tmp_path) == ["create the memory 'more'"]
    assert "more" not in VaultRegistry(tmp_path)
    assert not (tmp_path / "vaults" / "more").exists()


def _fail_creation_commit(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """The commit of a memory creation cannot write its journal (a full disk)."""
    write = Transaction._write_journal
    failed = [False]

    def full_at_commit(self: Transaction, state: str, parts: list[Any]) -> None:
        if state == "committed" and self.label.startswith("create the memory"):
            failed[0] = True
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), "journal")
        write(self, state, parts)

    monkeypatch.setattr(Transaction, "_write_journal", full_at_commit)
    return failed


async def test_a_creation_whose_commit_fails_is_taken_back_and_frees_the_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1170: the commit fails after the memory was mounted: the mount, the
    registration and the journal go, and the name is free for a retry."""
    async with _hub(tmp_path, ["default"]) as (built, _server):
        failed = _fail_creation_commit(monkeypatch)
        async with _rest(built) as rest:
            refused = await rest.post("/api/vaults", json={"key": "more", "purpose": "More."})
            assert failed[0]
            assert refused.status_code == 507, refused.text
            monkeypatch.undo()
            assert "more" not in [v.key for v in built.dynamic_gateway.config.vaults]
            assert "more" not in built.registry
            assert not (tmp_path / "vaults" / "more").exists()
            assert not list((tmp_path / JOURNAL_DIR).glob("*.json"))
            made = await rest.post("/api/vaults", json={"key": "more", "purpose": "More."})
            assert made.status_code in (200, 201), made.text
        assert "more" in VaultRegistry(tmp_path)


async def test_a_failed_commit_whose_undo_fails_keeps_the_journal_for_the_next_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1170: the commit fails, then taking back the registration cannot be
    saved either: the journal stays, and the next start finishes the undo."""
    async with _hub(tmp_path, ["default"]) as (built, _server):
        failed = _fail_creation_commit(monkeypatch)
        replace = os.replace

        def registry_full(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
            if failed[0] and Path(dst).name == "vaults.yaml":
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(dst))
            replace(src, dst, *args, **kwargs)

        monkeypatch.setattr(os, "replace", registry_full)
        async with _rest(built) as rest:
            refused = await rest.post("/api/vaults", json={"key": "more", "purpose": "More."})
        monkeypatch.undo()
        assert failed[0]
        assert refused.status_code == 507, refused.text
        assert "restart palaia" in refused.text
        assert "more" not in [v.key for v in built.dynamic_gateway.config.vaults]
        assert list((tmp_path / JOURNAL_DIR).glob("*.json")), "the journal was removed"
    # The next start.
    assert recover_home(tmp_path) == ["create the memory 'more'"]
    assert "more" not in VaultRegistry(tmp_path)
    assert not (tmp_path / "vaults" / "more").exists()


async def test_a_relative_memory_folder_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1091: ``notes`` would be marked under the home while the engine
    works under the current directory."""
    elsewhere = tmp_path / "cwd"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    async with _hub(tmp_path, ["default"]) as (built, _server), _rest(built) as rest:
        refused = await rest.post(
            "/api/vaults", json={"key": "notes", "purpose": "Notes.", "path": "notes"}
        )
        assert refused.status_code == 400, refused.text
        assert "not a full path" in refused.text
        assert not list((tmp_path / JOURNAL_DIR).glob("*.json"))
    assert not (tmp_path / "notes").exists()
    assert not (elsewhere / "notes").exists()
    assert "notes" not in VaultRegistry(tmp_path)


async def test_a_taken_name_is_refused_before_anything_is_journaled(tmp_path: Path) -> None:
    async with _hub(tmp_path, ["default"]) as (built, _server), _rest(built) as rest:
        refused = await rest.post("/api/vaults", json={"key": "work", "purpose": "Again."})
        assert refused.status_code == 400, refused.text
        assert not list((tmp_path / JOURNAL_DIR).glob("*.json"))
    assert "work" in VaultRegistry(tmp_path)


async def test_a_memory_whose_registry_cannot_be_saved_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#1046: vaults.yaml not saved: no folder, no live registration, the retry works."""
    async with _hub(tmp_path, ["default"]) as (built, _server):
        replace = os.replace
        failed = [False]

        def full_once(src: Any, dst: Any, *args: Any, **kwargs: Any) -> None:
            if Path(dst).name == "vaults.yaml" and not failed[0]:
                failed[0] = True
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(dst))
            replace(src, dst, *args, **kwargs)

        monkeypatch.setattr(os, "replace", full_once)
        async with _rest(built) as rest:
            refused = await rest.post("/api/vaults", json={"key": "more", "purpose": "More."})
            assert refused.status_code == 507, refused.text
            assert failed[0]
            assert not (tmp_path / "vaults" / "more").exists()
            assert "more" not in built.registry
            assert not list((tmp_path / JOURNAL_DIR).glob("*.json"))
            made = await rest.post("/api/vaults", json={"key": "more", "purpose": "More."})
            assert made.status_code in (200, 201), made.text
        assert "more" in VaultRegistry(tmp_path)
