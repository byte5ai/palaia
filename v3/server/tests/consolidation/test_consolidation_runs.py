"""A consolidation run's life (SPEC-702): undo per change and its refusal
after a newer edit, the schedule and the requests ``palaia`` commands
leave, the spending limit, a mode switch mid-run, repeated failures, and
the read-only profile the model works through."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from auth._asgi_mcp_client import mcp_client_transport
from consolidation_support import make_service, permalink_of
from fastmcp import Client, FastMCP

from palaia_hub.auth.store import TokenStore
from palaia_hub.consolidation import cli as consolidation_cli
from palaia_hub.consolidation.apply import UndoRefused
from palaia_hub.consolidation.models import ConsolidationSettings, Schedule
from palaia_hub.consolidation.profile import (
    CONSOLIDATION_TOOL_ACTIONS,
    ReadOnlyProfileMiddleware,
    allowed_session_tools,
)
from palaia_hub.consolidation.service import due_slot
from palaia_hub.consolidation.store import ConsolidationStore
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.profile import curator_tool_actions, curator_tool_vaults
from palaia_hub.curator.session import SessionRequest
from palaia_hub.gateway.config import CONSOLIDATION_PROFILE_PATH, VaultMountConfig
from palaia_hub.gateway.memory_tools import build_vault_server
from palaia_hub.gateway.wiring import EngineVaultService
from palaia_hub.vault import VaultEngine

pytestmark = pytest.mark.anyio

ALPHA = "Alpha service.\n\n- [fact] runs on port 8080\n- [source] ops handbook\n"
ALPHA_COPY = "Alpha service.\n\n- [fact] runs on port 8080\n- [fact] owned by team blue\n"
BETA = "Beta service.\n\n- [fact] runs on port 9090\n"
BETA_COPY = "Beta service.\n\n- [fact] runs on port 9090\n- [fact] owned by team red\n"
PAIRS = {
    "Alpha": "imported/wiki/alpha-copy",
    "Alpha copy": "notes/alpha",
    "Beta": "imported/wiki/beta-copy",
    "Beta copy": "notes/beta",
}


async def _similar(title: str, body: str, exclude: Any) -> list[tuple[str, float]]:
    return [(PAIRS[title], 0.97)] if title in PAIRS else []


async def _seed(engine: VaultEngine, *, beta: bool = False) -> None:
    await engine.write_note("notes/Alpha.md", body=ALPHA)
    await engine.write_note("imported/wiki/Alpha copy.md", body=ALPHA_COPY)
    if beta:
        await engine.write_note("notes/Beta.md", body=BETA)
        await engine.write_note("imported/wiki/Beta copy.md", body=BETA_COPY)


def _merge(request: SessionRequest) -> dict[str, Any]:
    title = "Alpha" if "title: Alpha copy\n" in request.prompt else "Beta"
    return {
        "action": "plan",
        "operations": [
            {
                "op": "merge",
                "source": permalink_of(request, f"{title} copy"),
                "target": permalink_of(request, title),
                "reason": "imported twice",
            }
        ],
    }


def _two_changes(request: SessionRequest) -> dict[str, Any]:
    """A merge, then a retitle of the merged note: two changes, one group."""
    plan = _merge(request)
    plan["operations"].append(
        {
            "op": "retitle",
            "target": permalink_of(request, "Alpha"),
            "title": "Alpha service",
            "reason": "a clearer title",
        }
    )
    return plan


def _make(engine: VaultEngine, store: ConsolidationStore, decide: Any, **kwargs: Any) -> Any:
    return make_service(engine, store, decide, similar_for=lambda _v: _similar, **kwargs)


def _auto(**updates: Any) -> ConsolidationSettings:
    return ConsolidationSettings(mode="auto", **updates)


def _texts(engine: VaultEngine) -> dict[str, str]:
    return {path: (engine.root / path).read_text() for path in sorted(engine.catalog)}


# --------------------------------------------------------------- undo


async def test_undo_of_one_change_restores_it_and_leaves_the_others(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine)
    harness = _make(engine, store, _two_changes)
    harness.service.update_settings("work", _auto())
    run = await harness.service.run("work", "manual")
    assert [c.op for c in run.changes] == ["merge", "retitle"], run

    # The retitle is the newer change: undoing it alone works.
    after = await harness.service.undo_change(run.id, 1)
    assert after.changes[1].undone and not after.changes[0].undone
    note = await engine.read_note("notes/alpha")
    assert note.title == "Alpha"
    assert "owned by team blue" in note.body  # the merge stays


async def test_undo_after_a_newer_edit_refuses_and_changes_nothing(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine)
    harness = _make(engine, store, _merge)
    harness.service.update_settings("work", _auto())
    run = await harness.service.run("work", "manual")
    assert run.counts.merged == 1, run
    merged = await engine.read_note("notes/alpha")
    await engine.edit_note(
        "notes/alpha",
        body=merged.body + "- [fact] moved to the new cluster\n",
        expected_checksum=merged.checksum,
    )
    before = _texts(engine)
    head = engine.git.head()

    with pytest.raises(UndoRefused) as refused:
        await harness.service.undo_run(run.id)

    assert "edited after change 1" in str(refused.value)
    assert _texts(engine) == before
    assert engine.git.head() == head
    assert not any(c.undone for c in harness.service.run_record(run.id).changes)


async def test_an_older_change_refuses_while_a_newer_one_of_its_run_stands(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine)
    harness = _make(engine, store, _two_changes)
    harness.service.update_settings("work", _auto())
    run = await harness.service.run("work", "manual")
    before = _texts(engine)

    with pytest.raises(UndoRefused) as refused:
        await harness.service.undo_change(run.id, 0)

    assert "change 2" in str(refused.value)
    assert _texts(engine) == before


# ------------------------------------------------------------ schedule


def test_due_slot_daily_and_weekly() -> None:
    tz = ZoneInfo("Europe/Berlin")
    daily = ConsolidationSettings(mode="auto", schedule=Schedule(kind="daily", time="03:00"))
    weekly = ConsolidationSettings(
        mode="auto", schedule=Schedule(kind="weekly", time="03:00", weekday=2)
    )
    wednesday = datetime(2026, 12, 16, 3, 30, tzinfo=tz)

    assert due_slot(daily, wednesday - timedelta(hours=1)) is None
    assert due_slot(daily, wednesday) == "d2026-12-16"
    assert due_slot(daily, wednesday + timedelta(hours=20)) == "d2026-12-16"
    assert due_slot(daily, wednesday + timedelta(days=1)) == "d2026-12-17"
    assert due_slot(weekly, wednesday - timedelta(days=1)) is None
    assert due_slot(weekly, wednesday) == "w2026-12-16"
    assert due_slot(weekly, wednesday + timedelta(days=3)) == "w2026-12-16"


async def test_a_schedule_runs_once_per_slot(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine)
    tz = ZoneInfo("Europe/Berlin")
    now = [datetime(2026, 12, 16, 2, 30, tzinfo=tz)]
    harness = _make(engine, store, _merge, clock=lambda: now[0])
    harness.service.update_settings("work", _auto(schedule=Schedule(kind="daily", time="03:00")))
    now[0] += timedelta(hours=1)

    started = await harness.service.tick()
    assert [run.trigger for run in started] == ["schedule"]
    await harness.service.wait("work")
    assert await harness.service.tick() == []  # same slot

    now[0] += timedelta(days=1)
    again = await harness.service.tick()
    assert [run.trigger for run in again] == ["schedule"]
    await harness.service.wait("work")


async def test_a_new_time_makes_up_for_no_run(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    """Issue #1434: a time already past today started a run at once."""
    await _seed(engine)
    now = [datetime(2026, 12, 16, 12, 0, tzinfo=ZoneInfo("Europe/Berlin"))]
    harness = _make(engine, store, _merge, clock=lambda: now[0])

    async def runs() -> bool:
        started = await harness.service.tick()
        await harness.service.wait("work")
        return bool(started)

    def save(time: str, **changes: Any) -> None:
        schedule = Schedule(kind="daily", time=time)
        harness.service.update_settings("work", _auto(schedule=schedule, **changes))

    save("03:00")
    assert not await runs()
    # Corrected to a time still to come: today counts.
    save("14:00")
    assert not await runs()
    now[0] = now[0].replace(hour=14, minute=1)
    # Another setting does not swallow a run that is due.
    save("14:00", max_changes_per_run=7)
    assert await runs()
    # Off at its time and on again afterwards: not made up for.
    harness.service.update_settings("work", ConsolidationSettings(mode="off"))
    now[0] += timedelta(days=1)
    save("14:00")
    assert not await runs()
    now[0] += timedelta(days=1)
    assert await runs()


async def test_another_time_zone_starts_no_run_at_once(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    """Issue #1365: 03:00 in the new zone passed before anybody chose it."""
    await _seed(engine)
    moment = [datetime(2026, 7, 1, 1, 30, tzinfo=ZoneInfo("UTC"))]
    zone = [ZoneInfo("UTC")]
    harness = _make(engine, store, _merge, clock=lambda: moment[0].astimezone(zone[0]))
    harness.service.update_settings("work", _auto(schedule=Schedule(kind="daily", time="03:00")))
    zone[0] = ZoneInfo("Europe/Berlin")
    harness.service.zone_changed()
    assert await harness.service.tick() == []
    moment[0] += timedelta(days=1)
    assert [run.trigger for run in await harness.service.tick()] == ["schedule"]
    await harness.service.wait("work")


async def test_the_commands_requests_are_picked_up_by_the_next_tick(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine)
    harness = _make(engine, store, _merge)
    harness.service.update_settings("work", _auto())

    consolidation_cli.request_run(store, "work")
    started = await harness.service.tick()
    assert [run.trigger for run in started] == ["manual"]
    await harness.service.wait("work")

    await engine.write_note("notes/Beta.md", body=BETA)
    await engine.write_note("imported/wiki/Beta copy.md", body=BETA_COPY)
    assert consolidation_cli.record_import(store, "work", "suggest")
    started = await harness.service.tick()
    assert [(run.trigger, run.mode) for run in started] == [("import", "suggest")]
    await harness.service.wait("work")
    assert await harness.service.tick() == []


def test_a_command_refuses_to_request_a_run_while_unset(store: ConsolidationStore) -> None:
    with pytest.raises(consolidation_cli.ConsolidationCliError, match="not set"):
        consolidation_cli.request_run(store, "work")
    assert store.get_state("work", "run_requested") is None


# ----------------------------------------------------- limits, failures


async def test_the_spending_limit_pauses_and_says_so(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine)

    def limit(_request: SessionRequest) -> SessionResult:
        return SessionResult(exit_code=1, limit_hit=True, stderr="monthly limit of $10 reached")

    harness = _make(engine, store, limit)
    harness.service.update_settings("work", _auto())
    before = _texts(engine)
    run = await harness.service.run("work", "manual")

    assert run.state == "stopped"
    assert "limit" in (run.error or "")
    assert "limit" in (harness.service.status("work")["paused"] or "")
    assert _texts(engine) == before
    # Not looked at, so not marked as seen: the next run judges the group.
    harness.runner.decide = _merge
    again = await harness.service.run("work", "manual")
    assert again.counts.merged == 1
    assert harness.service.status("work")["paused"] is None


async def test_switching_off_stops_the_run_at_the_next_group(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine, beta=True)
    service_box: list[Any] = []

    def merge_then_switch_off(request: SessionRequest) -> dict[str, Any]:
        service_box[0].service.update_settings("work", ConsolidationSettings(mode="off"))
        return _merge(request)

    harness = _make(engine, store, merge_then_switch_off)
    service_box.append(harness)
    harness.service.update_settings("work", _auto())
    run = await harness.service.run("work", "manual")

    assert len(harness.runner.requests) == 1
    assert run.state == "stopped"
    assert "switched to off" in (run.error or "")


async def test_runs_that_keep_failing_raise_a_doctor_finding(
    engine: VaultEngine, store: ConsolidationStore
) -> None:
    await _seed(engine)

    def not_signed_in(_request: SessionRequest) -> SessionResult:
        return SessionResult(exit_code=1, not_signed_in=True, stderr="sign in to Claude")

    harness = _make(engine, store, not_signed_in)
    harness.service.update_settings("work", _auto())
    for _ in range(3):
        run = await harness.service.run("work", "manual")
        assert run.state == "failed"
    names = [name for name, _data in harness.events]
    assert names.count("consolidation.run.failed") == 3
    findings = [data for name, data in harness.events if name == "doctor.finding"]
    assert findings and findings[-1]["code"] == "consolidation-failing"
    # Issue #1287: an automation's text can only insert what every finding has.
    # `message` is what release candidates called it; their automations keep working.
    assert findings[-1]["detail"] and findings[-1]["message"] == findings[-1]["detail"]


# ------------------------------------------------------------- profile


async def test_the_models_profile_has_no_write_tool(engine: VaultEngine, tmp_path: Path) -> None:
    # Mounted the way the gateway mounts a vault: under its namespace, and
    # reached the way a run reaches it: over HTTP with its run token.
    mount = VaultMountConfig(key="work", name="work", purpose="A palaia memory vault.")
    server = FastMCP("consolidation")
    server.mount(build_vault_server(mount, EngineVaultService(engine)), namespace=mount.namespace)
    actions = curator_tool_actions([mount])
    tokens = TokenStore(tmp_path)
    server.add_middleware(
        ReadOnlyProfileMiddleware(actions, curator_tool_vaults([mount]), token_store=tokens)
    )
    _id, token = tokens.issue_ephemeral(
        "consolidation", CONSOLIDATION_PROFILE_PATH, ["vault:work:read"], ttl_seconds=60
    )
    app = server.http_app(path="/mcp")

    async with app.router.lifespan_context(app):
        transport = mcp_client_transport(app, "http://testserver/mcp", token=token)
        async with Client(transport) as client:
            listed = {tool.name for tool in await client.list_tools()}
            refused = await client.call_tool_mcp(
                f"{mount.namespace}_write", {"title": "x", "folder": "notes", "content": "y"}
            )
    assert {actions[name] for name in listed} == set(CONSOLIDATION_TOOL_ACTIONS)
    assert refused.isError
    assert "notes/x.md" not in engine.catalog
    allowed = allowed_session_tools(actions, server_name="palaia")
    assert sorted(allowed) == sorted(
        f"mcp__palaia__{mount.namespace}_{action}" for action in CONSOLIDATION_TOOL_ACTIONS
    )
