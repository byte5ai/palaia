"""Consolidation's minor defects from the reviews of PR #1089 (issue #1095).

Each test drives the real service, applier and vault engine with a scripted
model and fails on the code before its fix: what a run remembers as looked
at, imports that outlast the wait, the schedule across daylight saving,
undo that keeps a note byte for byte and never half-undoes a merge, writes
journaled from their own results (also when only the commit failed), a
group rolled back whole after a stop, recovery that never adopts an edit,
line-exact automatic rewrites, the vault's own link resolution, memories
re-created under an old name, and a database from an earlier build."""

from __future__ import annotations

import asyncio
import os
import shutil
import sqlite3
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

import pytest
from consolidation_support import make_service, permalink_of
from fastapi.testclient import TestClient
from fastmcp import Client

import palaia_hub.consolidation.service as service_module
import palaia_hub.gateway.wiring as gateway_wiring
from palaia_hub.aitools.client import HelperClient
from palaia_hub.aitools.runner import ModelSelection
from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.consolidation.apply import PlanApplier, UndoRefused
from palaia_hub.consolidation.checks import CatalogName, SimNote, check_plan, resolve_link
from palaia_hub.consolidation.models import (
    ChangeRecord,
    ConsolidationPlan,
    ConsolidationSettings,
    MoveOp,
    ReplaceBodyOp,
    Schedule,
    TouchedNote,
)
from palaia_hub.consolidation.ops import PlanRejected
from palaia_hub.consolidation.service import ConsolidationService, due_slot
from palaia_hub.consolidation.store import ConsolidationStore
from palaia_hub.consolidation.wiring import build_consolidation
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.session import SessionRequest
from palaia_hub.gateway.config import GatewayConfig, VaultMountConfig
from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.gateway.memory_tools import build_vault_server
from palaia_hub.gateway.wiring import EngineVaultService
from palaia_hub.importers.jobs import ImportJobManager
from palaia_hub.vault import GitError, VaultEngine, VaultRegistry

pytestmark = pytest.mark.anyio


NOTE_A = "Alpha service.\n\n- [fact] runs on port 8080\n"
NOTE_B = "Alpha service, imported.\n\n- [fact] runs on port 8080\n- [fact] team blue\n"
PAIR = {"Alpha": "imported/alpha-copy", "Alpha copy": "notes/alpha"}


def _pairs(table: dict[str, Any]) -> Any:
    async def similar(title: str, body: str, exclude: Any) -> list[tuple[str, float]]:
        found = table.get(title, [])
        return [(permalink, 0.97) for permalink in ([found] if isinstance(found, str) else found)]

    return similar


def _make(engine: VaultEngine, store: ConsolidationStore, decide: Any, **kwargs: Any) -> Any:
    return make_service(engine, store, decide, similar_for=lambda _v: _pairs(PAIR), **kwargs)


async def _seed_pair(engine: VaultEngine) -> None:
    await engine.write_note("notes/Alpha.md", body=NOTE_A)
    await engine.write_note("imported/Alpha copy.md", body=NOTE_B)


def _texts(engine: VaultEngine) -> dict[str, str]:
    return {
        path: (engine.root / path).read_text()
        for path in sorted(engine.catalog)
        if not path.startswith(("meta/", "review/"))
    }


def _plan(*operations: dict[str, Any]) -> dict[str, Any]:
    return {"action": "plan", "operations": list(operations)}


def _append(text: str = "- [fact] team blue") -> Any:
    def decide(request: SessionRequest) -> dict[str, Any]:
        return _plan(
            {
                "op": "append",
                "target": permalink_of(request, "Alpha"),
                "text": text,
                "reason": "from the copy",
            }
        )

    return decide


def _merge(request: SessionRequest) -> dict[str, Any]:
    return _plan(
        {
            "op": "merge",
            "source": permalink_of(request, "Alpha copy"),
            "target": permalink_of(request, "Alpha"),
            "reason": "same service",
        }
    )


class _Stop(BaseException):
    """A stop in the middle of a run (the hub killed, the power gone)."""


def _is_consolidation(kwargs: dict[str, Any]) -> bool:
    who = kwargs.get("attribution")
    return who is not None and getattr(who, "agent", "") == "palaia-consolidation"


# ------------------------------------------- what a run remembers as seen


async def test_a_note_created_while_the_model_judges_is_looked_at_next_run(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed_pair(engine)
    created: list[bool] = []

    def decide(request: SessionRequest) -> dict[str, str]:
        if not created:
            # Someone files a copy of Alpha while the model is judging.
            (engine.root / "notes/Gamma.md").write_text(
                f"---\ntitle: Gamma\npermalink: notes/gamma\n---\n{NOTE_A}"
            )
            created.append(True)
        return {"action": "leave", "reason": "fine"}

    harness = _make(engine, store, decide)
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", include_human_notes=True)
    )
    await harness.service.run("work", "manual")

    assert "notes/Gamma.md" not in store.seen("work")
    await harness.service.run("work", "manual")
    assert len(harness.runner.requests) == 2
    assert "title: Gamma" in harness.runner.requests[1].prompt


async def test_what_a_run_wrote_is_remembered_as_its_write_left_it(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed_pair(engine)
    harness = _make(engine, store, _append())
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")
    assert run.counts.appended == 1, run

    alpha = engine.catalog["notes/Alpha.md"]
    assert store.seen("work")["notes/Alpha.md"][0] == alpha.checksum


# ------------------------------------------------------ an import that lasts


async def test_a_run_stops_visibly_when_an_import_outlasts_the_wait(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_pair(engine)
    before = _texts(engine)
    monkeypatch.setattr(service_module, "IMPORT_WAIT_SECONDS", 0.05)
    harness = _make(engine, store, _append())
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    harness.busy["work"] = True  # the import never ends within the wait

    run = await harness.service.run("work", "schedule")

    assert run.state == "stopped", run
    assert run.error and "import" in run.error
    assert harness.runner.requests == []
    assert _texts(engine) == before


# ------------------------------------------------ the schedule and the clock


@pytest.fixture
def berlin(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The hub's local time zone is Europe/Berlin for one test."""
    if not hasattr(time, "tzset"):  # pragma: no cover - Windows
        pytest.skip("needs time.tzset")
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _frozen(instant: datetime) -> type[datetime]:
    class Frozen(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> Any:
            return instant.astimezone(tz) if tz is not None else instant.astimezone()

    return Frozen


async def test_the_schedule_follows_daylight_saving_without_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, berlin: None
) -> None:
    # The hub starts in winter (+01:00) ...
    monkeypatch.setattr(service_module, "datetime", _frozen(datetime(2026, 1, 15, 12, tzinfo=UTC)))
    config = HubConfig.model_validate({"curator": {"runner_command": ["true"]}})

    async def engine_for(name: str) -> Any:
        raise LookupError(name)

    service = build_consolidation(
        config,
        home=tmp_path,
        engine_for=engine_for,
        vault_names=lambda: ["work"],
        indexes={},
        import_jobs=ImportJobManager(tmp_path / "imports", engine_for),
        selection=ModelSelection(config.model),
        client=HelperClient.from_env(),
        key_provider=None,
        ledger=None,
        tokens=None,
        publish=None,
    )
    settings = ConsolidationSettings(mode="auto", schedule=Schedule(kind="daily", time="07:00"))
    # ... and in summer 05:00 UTC is 07:00 in Berlin: the 07:00 run is due.
    monkeypatch.setattr(service_module, "datetime", _frozen(datetime(2026, 7, 1, 5, tzinfo=UTC)))
    now = service._clock()

    assert (now.hour, now.utcoffset()) == (7, timedelta(hours=2))
    assert due_slot(settings, now) == "d2026-07-01"
    service.store.close()


# --------------------------------------------- undo keeps a note byte for byte


async def test_undo_brings_back_frontmatter_comments_exactly(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await engine.write_note("imported/Alpha copy.md", body=NOTE_B)
    original = (
        "---\n"
        "title: Alpha\n"
        "permalink: notes/alpha\n"
        "# owned by the platform team, ask before renaming\n"
        "tags: ['infra',   'ports']\n"
        "---\n"
        f"{NOTE_A}"
    )
    (engine.root / "notes").mkdir(exist_ok=True)
    (engine.root / "notes/Alpha.md").write_text(original)
    await engine.commit_external_changes()
    await engine.refresh()

    harness = _make(engine, store, _append())
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", include_human_notes=True)
    )
    run = await harness.service.run("work", "manual")
    assert run.counts.appended == 1, run

    await harness.service.undo_run(run.id)

    assert (engine.root / "notes/Alpha.md").read_text() == original


# ------------------------------- a merge is never left half undone


async def test_a_merge_undo_that_meets_an_edit_puts_back_what_it_restored(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_pair(engine)
    harness = _make(engine, store, _merge)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")
    assert run.counts.merged == 1, run
    merged = _texts(engine)
    assert "archive/imported/Alpha copy.md" in merged

    real_restore = PlanApplier._restore
    calls: list[str] = []

    async def edit_target_on_its_turn(self: PlanApplier, touched: Any, *rest: Any) -> Any:
        if touched.permalink == "notes/alpha" and not calls:
            calls.append(touched.permalink)
            note = await engine.read_note("notes/alpha")
            await engine.edit_note(
                "notes/alpha",
                body=note.body + "- [fact] edited during undo\n",
                expected_checksum=note.checksum,
            )
        return await real_restore(self, touched, *rest)

    monkeypatch.setattr(PlanApplier, "_restore", edit_target_on_its_turn)
    with pytest.raises(UndoRefused):
        await harness.service.undo_run(run.id)

    after = _texts(engine)
    assert "edited during undo" in after["notes/Alpha.md"]
    # The source stays merged away: archived and superseded, as before.
    assert "imported/Alpha copy.md" not in after
    assert after["archive/imported/Alpha copy.md"] == merged["archive/imported/Alpha copy.md"]
    assert all(not change.undone for change in store.changes(run.id))


# --------------------------- each step's own result, never a later read


async def test_a_note_moved_unchanged_after_it_was_judged_is_not_written(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed_pair(engine)
    harness = _make(engine, store, _append())
    scripted = harness.runner.run

    async def move_while_judging(request: SessionRequest) -> SessionResult:
        result = await scripted(request)
        # Someone files the note elsewhere, unchanged, before the plan lands.
        await engine.move_note("notes/alpha", "people/Alpha.md")
        return result

    harness.runner.run = move_while_judging
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")

    assert run.changes == [], run
    assert "team blue" not in (await engine.read_note("notes/alpha")).body


async def test_an_edit_right_after_a_write_is_never_taken_for_it(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_pair(engine)
    real_edit = engine.edit_note
    edited: list[bool] = []

    async def write_then_someone_edits(*args: Any, **kwargs: Any) -> Any:
        result = await real_edit(*args, **kwargs)
        if _is_consolidation(kwargs) and not edited:
            edited.append(True)
            await real_edit(
                "notes/alpha",
                body=result.note.body + "- [fact] typed right after\n",
                expected_checksum=result.note.checksum,
            )
        return result

    monkeypatch.setattr(engine, "edit_note", write_then_someone_edits)
    harness = _make(engine, store, _append())
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")
    assert edited and run.counts.appended == 1, run
    monkeypatch.setattr(engine, "edit_note", real_edit)

    with pytest.raises(UndoRefused):
        await harness.service.undo_run(run.id)

    assert "typed right after" in (await engine.read_note("notes/alpha")).body


async def test_a_failed_commit_after_the_write_is_rolled_back(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_pair(engine)
    before = _texts(engine)
    real_commit = engine.git.commit_paths
    failed: list[bool] = []

    def fail_first_consolidation_commit(paths: Any, message: str, who: Any) -> Any:
        if not failed and getattr(who, "agent", "") == "palaia-consolidation":
            failed.append(True)
            raise GitError("index.lock is held by another git process")
        return real_commit(paths, message, who)

    monkeypatch.setattr(engine.git, "commit_paths", fail_first_consolidation_commit)
    harness = _make(engine, store, _merge)
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")

    assert failed
    assert run.counts.merged == 0, run
    assert _texts(engine) == before
    assert store.pending_changes() == []


# ----------------------------------- a stop rolls back the whole group


async def test_a_stop_mid_group_rolls_back_every_step_of_the_group(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_pair(engine)
    before = _texts(engine)

    def decide(request: SessionRequest) -> dict[str, Any]:
        return _plan(
            {
                "op": "append",
                "target": permalink_of(request, "Alpha"),
                "text": "- [fact] team blue",
                "reason": "from the copy",
            },
            {
                "op": "retitle",
                "target": permalink_of(request, "Alpha"),
                "title": "Alpha service",
                "reason": "clearer",
            },
        )

    real_edit = engine.edit_note
    writes: list[bool] = []

    async def stop_at_the_second_step(*args: Any, **kwargs: Any) -> Any:
        if _is_consolidation(kwargs):
            writes.append(True)
            if len(writes) == 2:
                raise _Stop()
        return await real_edit(*args, **kwargs)

    monkeypatch.setattr(engine, "edit_note", stop_at_the_second_step)
    harness = _make(engine, store, decide)
    harness.service.update_settings(
        "work", ConsolidationSettings(mode="auto", include_human_notes=True)
    )
    with pytest.raises(_Stop):
        await harness.service.run("work", "manual")
    monkeypatch.setattr(engine, "edit_note", real_edit)
    assert _texts(engine) != before  # the first step was written

    problems = await harness.service.recover_interrupted()

    assert problems == []
    assert _texts(engine) == before


async def test_recovery_never_adopts_an_edit_made_while_the_hub_was_stopped(
    engine: VaultEngine, store: ConsolidationStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_pair(engine)
    real_edit = engine.edit_note

    async def stop_after_the_commit(*args: Any, **kwargs: Any) -> Any:
        result = await real_edit(*args, **kwargs)
        if _is_consolidation(kwargs):
            raise _Stop()  # written and committed; the journal never heard of it
        return result

    monkeypatch.setattr(engine, "edit_note", stop_after_the_commit)
    harness = _make(engine, store, _append())
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    with pytest.raises(_Stop):
        await harness.service.run("work", "manual")
    monkeypatch.setattr(engine, "edit_note", real_edit)

    # While the hub is stopped, the person types in an editor.
    path = engine.root / "notes/Alpha.md"
    path.write_text(path.read_text() + "- [fact] typed while palaia was stopped\n")
    await engine.refresh()

    problems = await harness.service.recover_interrupted()

    assert problems, "an edit after the interruption must be reported, not undone"
    assert "typed while palaia was stopped" in path.read_text()


# ------------------------------------- automatic rewrites keep every line


def _rewrite(before: str, after: str) -> None:
    notes = {
        "imported/plain": SimNote(
            permalink="imported/plain",
            path="imported/plain.md",
            title="Plain",
            aliases=[],
            frontmatter={},
            body=before,
        )
    }
    plan = ConsolidationPlan(
        action="plan",
        operations=[
            ReplaceBodyOp(op="replace_body", target="imported/plain", body=after, reason="")
        ],
    )
    check_plan(plan, notes, protected={}, other_names=(), budget=5)


def test_an_automatic_rewrite_keeps_the_case_of_every_line() -> None:
    with pytest.raises(PlanRejected, match="drop"):
        _rewrite("Start it with /srv/App/start.sh\n", "start it with /srv/app/start.sh\n")


def test_an_automatic_rewrite_keeps_a_line_written_twice() -> None:
    steps = "1. Stop the service\n- restart the worker\n2. Wait\n- restart the worker\n"
    with pytest.raises(PlanRejected, match="drop"):
        _rewrite(steps, "1. Stop the service\n- restart the worker\n2. Wait\n")
    # Reindenting and regrouping still passes.
    _rewrite(steps, "- restart the worker\n  - restart the worker\n1. Stop the service\n2. Wait\n")


# ------------------------------------------- links resolve like the vault


def test_a_link_to_an_exact_path_belongs_to_that_note() -> None:
    catalog = [
        CatalogName("imported/team/a.md", "imported/team/a", "Team A"),
        CatalogName("other/imported/team/a.md", "other/imported/team/a", "Other team A"),
    ]
    assert resolve_link("imported/team/a.md", catalog) == "imported/team/a"

    notes = {
        "imported/team/a": SimNote(
            permalink="imported/team/a",
            path="imported/team/a.md",
            title="Team A",
            aliases=[],
            frontmatter={},
            body="- [fact] a\n",
        )
    }
    plan = ConsolidationPlan(
        action="plan",
        operations=[MoveOp(op="move", target="imported/team/a", folder="people", reason="")],
    )
    # After the move, the vault would lead [[imported/team/a.md]] to the
    # other note by its path suffix.
    with pytest.raises(PlanRejected, match="link"):
        check_plan(
            plan,
            notes,
            protected={},
            other_names=[("other/imported/team/a", "other/imported/team/a")],
            budget=5,
            links=["imported/team/a.md"],
            catalog=catalog,
        )


# ------------------------------------- a memory created anew, same name


async def _reborn(old: VaultEngine, root: Path) -> VaultEngine:
    """``old``'s notes, copied into a new memory of the same name."""
    shutil.copytree(old.root, root, ignore=shutil.ignore_patterns(".git", ".palaia"))
    engine = VaultEngine(root, name=old.name)
    await engine.open(create=True)
    await engine.commit_external_changes()
    await engine.refresh()
    return engine


def _swappable(engine: VaultEngine, store: ConsolidationStore, decide: Any) -> Any:
    harness = _make(engine, store, decide)
    current = {"work": engine}

    async def engine_for(name: str) -> VaultEngine:
        if name not in current:
            raise LookupError(name)
        return current[name]

    harness.service._engine_for = engine_for
    return harness, current


async def test_a_run_asked_for_an_earlier_memory_never_runs_on_a_new_one(
    engine: VaultEngine, store: ConsolidationStore, tmp_path: Path
) -> None:
    await _seed_pair(engine)
    harness, current = _swappable(engine, store, _append())
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    harness.busy["work"] = True
    await harness.service.start("work", "schedule")
    reborn = await _reborn(engine, tmp_path / "reborn")
    before = _texts(reborn)
    try:
        current["work"] = reborn
        harness.busy["work"] = False
        done = await harness.service.wait("work")

        assert done is not None and done.state == "stopped", done
        assert harness.runner.requests == []
        assert _texts(reborn) == before
    finally:
        await reborn.close()


async def test_undo_never_touches_a_new_memory_of_the_same_name(
    engine: VaultEngine, store: ConsolidationStore, tmp_path: Path
) -> None:
    await _seed_pair(engine)
    harness, current = _swappable(engine, store, _append())
    harness.service.update_settings("work", ConsolidationSettings(mode="auto"))
    run = await harness.service.run("work", "manual")
    assert run.counts.appended == 1, run
    reborn = await _reborn(engine, tmp_path / "reborn")
    before = _texts(reborn)
    try:
        current["work"] = reborn
        with pytest.raises(UndoRefused):
            await harness.service.undo_run(run.id)
        assert _texts(reborn) == before
    finally:
        await reborn.close()


async def test_an_mcp_imports_answer_never_reaches_a_new_memory_of_the_same_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gateway_wiring, "AFTER_IMPORT_QUIET_SECONDS", 0.3)
    registry = VaultRegistry(tmp_path / "home")
    await registry.create("work", path=tmp_path / "old")
    old = await registry.get("work")
    # The memory that will take the name over, made ready beforehand.
    reborn = await _reborn(old, tmp_path / "new")
    store = ConsolidationStore(tmp_path / "consolidation.db")
    harness = make_service(old, store, lambda _r: {"action": "leave"})
    current = {"work": old}

    async def engine_for(name: str) -> VaultEngine:
        return current[name]

    harness.service._engine_for = engine_for
    server = build_vault_server(
        VaultMountConfig(key="work", name="work", purpose="A memory."),
        EngineVaultService(old, consolidation=harness.service),
    )
    files = [{"path": "Alpha.md", "text": NOTE_A}, {"path": "Alpha copy.md", "text": NOTE_A}]
    try:
        async with Client(server) as client:
            result = await client.call_tool_mcp(
                "import_apply", {"source": "basic-memory", "files": files, "consolidation": "auto"}
            )
        assert not result.isError, result
        # Within the quiet time, the memory is closed and created anew.
        current["work"] = reborn
        harness.service.forget("work")
        await asyncio.sleep(0.6)

        assert harness.service.runs("work") == []
        assert harness.service.settings("work").mode == "unset"
    finally:
        await reborn.close()
        store.close()


# --------------------------- a failed close gives the memory back whole


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores directory permissions"
)
def test_a_failed_close_gives_the_memory_back_with_consolidation(tmp_path: Path) -> None:
    registry = VaultRegistry(tmp_path / "home")
    gateway = DynamicGateway(GatewayConfig(), {})
    store = ConsolidationStore(tmp_path / "consolidation.db")
    consolidation = ConsolidationService(
        store,
        registry.get,
        vault_names=registry.names,
        runner_for=lambda _settings: None,  # type: ignore[arg-type,return-value]
        model_info=lambda _settings: (True, "Scripted test model"),
    )
    app = create_app(
        HubConfig(), vault_registry=registry, dynamic_gateway=gateway, consolidation=consolidation
    )
    with TestClient(app) as client:
        created = client.post("/api/vaults", json={"key": "trip", "ephemeral": True})
        assert created.status_code == 200, created.text
        assert gateway._vault_services["trip"].consolidation is consolidation  # type: ignore[attr-defined]
        registry.archive_dir.mkdir(parents=True)
        registry.archive_dir.chmod(0o500)
        try:
            closed = client.post("/api/vaults/trip/close", json={"confirm": "trip"})
        finally:
            registry.archive_dir.chmod(0o700)
        assert closed.status_code == 500, closed.text

        assert gateway._vault_services["trip"].consolidation is consolidation  # type: ignore[attr-defined]
    store.close()


# ------------------------------------------ a database from an earlier build


def test_a_database_from_an_earlier_build_is_migrated_on_open(tmp_path: Path) -> None:
    path = tmp_path / "consolidation.db"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE runs (
            id TEXT PRIMARY KEY, vault TEXT NOT NULL, trigger TEXT NOT NULL,
            mode TEXT NOT NULL, state TEXT NOT NULL, started_at TEXT NOT NULL,
            finished_at TEXT, model TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '', counts TEXT NOT NULL DEFAULT '{}', error TEXT
        );
        CREATE TABLE changes (
            run_id TEXT NOT NULL, idx INTEGER NOT NULL, data TEXT NOT NULL,
            undone_at TEXT, PRIMARY KEY (run_id, idx)
        );
        INSERT INTO runs (id, vault, trigger, mode, state, started_at)
        VALUES ('cons-old', 'work', 'manual', 'auto', 'finished', '2026-12-01T00:00:00Z');
        """
    )
    connection.commit()
    connection.close()

    store = ConsolidationStore(path)
    try:
        change = ChangeRecord(
            run_id="cons-old",
            index=0,
            op="append",
            touched=[
                TouchedNote(
                    permalink="notes/a",
                    path_before="notes/a.md",
                    text_before="x",
                    path_after="notes/a.md",
                    checksum_after="y",
                )
            ],
            created_at="2026-12-01T00:00:01Z",
            pending=True,
        )
        store.add_change("work", change)

        assert [c.index for _vault, c in store.pending_changes()] == [0]
        assert [run.id for run in store.runs("work")] == ["cons-old"]
    finally:
        store.close()
