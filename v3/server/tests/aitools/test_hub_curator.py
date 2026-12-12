"""The curator under SPEC-701: usage limits, the no-model gate, the runner order."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from _hub_app import production_hub, registered_vault
from _hub_fakes import FakeHelper

from palaia_hub.aitools.api import render_model_section
from palaia_hub.aitools.client import NO_HELPER_REASON, HelperClient
from palaia_hub.aitools.model_settings import ModelSettings
from palaia_hub.aitools.runner import (
    HelperSessionRunner,
    ModelSelection,
    ModelSessionRunner,
    runner_override,
)
from palaia_hub.config import HubConfig
from palaia_hub.curator.audit import CuratorAudit
from palaia_hub.curator.models import CuratorRunReport, SessionResult
from palaia_hub.curator.runner import FAILURE_PREFIX, CuratorRunner
from palaia_hub.curator.service import CuratorScheduler
from palaia_hub.curator.session import DEFAULT_RUNNER_COMMAND, SessionRequest
from palaia_hub.gateway.wiring import EngineVaultService
from palaia_hub.vault import VaultEngine

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[VaultEngine]:
    engine = VaultEngine(tmp_path / "work", name="work")
    await engine.open(purpose="Work vault.", create=True)
    try:
        yield engine
    finally:
        await engine.close()


@dataclass
class _Scripted:
    results: list[SessionResult]
    requests: list[SessionRequest] = field(default_factory=list)

    async def run(self, request: SessionRequest) -> SessionResult:
        self.requests.append(request)
        return self.results.pop(0)


async def _capture(engine: VaultEngine, what: str) -> str:
    result = await EngineVaultService(engine).capture(
        what_it_concerns=what, why_keep="it matters", content=f"{what} happened."
    )
    return result.capture_id


async def _bodies(engine: VaultEngine) -> list[str]:
    await engine.refresh()
    return [
        (await engine.read_note(entry.path)).body
        for entry in engine.catalog.values()
        if entry.path.startswith("inbox/")
    ]


# --------------------------------------------------------------- usage limit


async def test_a_usage_limit_stops_the_pass_without_blaming_the_capture(
    engine: VaultEngine,
) -> None:
    await _capture(engine, "first thing")
    await _capture(engine, "second thing")
    events: list[tuple[str, dict[str, Any]]] = []
    session = _Scripted(
        [
            SessionResult(
                exit_code=1,
                stderr="the monthly spending limit of $5.00 is reached",
                limit_hit=True,
            ),
            SessionResult(exit_code=0),
        ]
    )
    runner = CuratorRunner(
        engine,
        session_runner=session,
        audit=CuratorAudit(publish=lambda event, data: events.append((event, data))),
    )

    report = await runner.run_once()

    assert report.limit_hit is True
    assert len(session.requests) == 1  # the second capture got no session
    assert report.records == []
    bodies = await _bodies(engine)
    assert len(bodies) == 2
    assert not any(FAILURE_PREFIX in body for body in bodies)
    findings = [data for name, data in events if name == "doctor.finding"]
    assert [f["code"] for f in findings] == ["model-limit-reached"]
    assert "next scheduled pass" in findings[0]["detail"]
    assert "$5.00" in findings[0]["detail"]
    assert "usage limit" in report.summary()


@pytest.mark.parametrize(
    "refused",
    [
        SessionResult(exit_code=1, stderr="Not logged in", not_signed_in=True),
        SessionResult(
            exit_code=1,
            stderr="the Anthropic API rejected the API key (HTTP 401).",
            not_signed_in=True,
        ),
    ],
)
async def test_an_expired_sign_in_or_a_rejected_key_retires_nothing(
    engine: VaultEngine, refused: SessionResult
) -> None:
    """The session ran but the model refused the sign-in: not the captures'
    fault, so after more passes than the retry cap they are still pending."""
    await _capture(engine, "first thing")
    await _capture(engine, "second thing")
    events: list[tuple[str, dict[str, Any]]] = []
    session = _Scripted([refused for _ in range(5)])
    runner = CuratorRunner(
        engine,
        session_runner=session,
        audit=CuratorAudit(publish=lambda event, data: events.append((event, data))),
        max_attempts=3,
    )

    for _ in range(4):
        report = await runner.run_once()
        assert report.not_started is True
        assert report.records == []

    assert len(session.requests) == 4  # one try per pass, then the pass stops
    assert len(await runner.pending_captures()) == 2
    bodies = await _bodies(engine)
    assert not any(FAILURE_PREFIX in body for body in bodies)
    assert not any("curation-failed" in body for body in bodies)
    findings = [data for name, data in events if name == "doctor.finding"]
    assert {f["code"] for f in findings} == {"model-session-not-started"}
    assert refused.stderr in findings[0]["detail"]


@pytest.mark.parametrize(
    "reason",
    [
        "the helper on the server is not reachable",
        "This tool is not installed on the server.",
        "the tool is not signed in on the server",
    ],
)
async def test_a_session_that_never_started_retires_nothing(
    engine: VaultEngine, reason: str
) -> None:
    """A helper outage must not count as failed attempts: after more passes
    than the retry cap, the captures are still pending and unmarked."""
    await _capture(engine, "first thing")
    await _capture(engine, "second thing")
    events: list[tuple[str, dict[str, Any]]] = []
    session = _Scripted(
        [SessionResult(exit_code=127, stderr=reason, launched=False) for _ in range(5)]
    )
    runner = CuratorRunner(
        engine,
        session_runner=session,
        audit=CuratorAudit(publish=lambda event, data: events.append((event, data))),
        max_attempts=3,
    )

    for _ in range(4):
        report = await runner.run_once()
        assert report.not_started is True
        assert report.records == []

    assert len(session.requests) == 4  # one try per pass, then the pass stops
    assert len(await runner.pending_captures()) == 2
    bodies = await _bodies(engine)
    assert not any(FAILURE_PREFIX in body for body in bodies)
    findings = [data for name, data in events if name == "doctor.finding"]
    assert {f["code"] for f in findings} == {"model-session-not-started"}
    assert reason in findings[0]["detail"]
    assert "no session could be started" in report.summary()


async def test_tool_output_in_a_failure_line_is_cleaned(engine: VaultEngine) -> None:
    """A tool's error text is untrusted: secrets redacted, escapes and control
    characters stripped, length capped, before it is written into the capture."""
    await _capture(engine, "thing")
    secret = "sk-ant-api03-" + "A" * 40
    hostile = "first line\n\x1b[31mboom\x1b[0m key=" + secret + " \x07\x00" + "x" * 500
    session = _Scripted([SessionResult(exit_code=2, stderr=hostile)])
    runner = CuratorRunner(engine, session_runner=session)

    report = await runner.run_once()

    (record,) = report.records
    bodies = await _bodies(engine)
    (line,) = [ln for ln in bodies[0].splitlines() if ln.startswith(FAILURE_PREFIX)]
    for text in (record.reason, line):
        assert secret not in text
        assert "\x1b" not in text and "\x07" not in text and "\x00" not in text
        assert "boom" in text
    assert len(record.reason) < 260


async def test_a_limit_in_one_vault_ends_the_curation_half_of_the_pass() -> None:
    calls: list[str] = []

    @dataclass
    class _Vault:
        name: str
        limit: bool

        async def run_once(self) -> CuratorRunReport:
            calls.append(self.name)
            return CuratorRunReport(vault=self.name, pending=1, limit_hit=self.limit)

    scheduler = CuratorScheduler(
        {"a": _Vault("a", True), "b": _Vault("b", False)}  # type: ignore[dict-item]
    )
    runs, _ = await scheduler.run_all()

    assert calls == ["a"]
    assert [run.vault for run in runs] == ["a"]


# --------------------------------------------------------------- the gate


async def test_no_pass_runs_while_no_model_is_chosen() -> None:
    called: list[str] = []

    class _Vault:
        async def run_once(self) -> CuratorRunReport:
            called.append("run")
            return CuratorRunReport(vault="work")

    choice = {"active": False}
    scheduler = CuratorScheduler(
        {"work": _Vault()},  # type: ignore[dict-item]
        active=lambda: choice["active"],
    )
    assert await scheduler.run_all() == ([], [])
    assert called == []
    choice["active"] = True
    runs, _ = await scheduler.run_all()
    assert called == ["run"] and len(runs) == 1


async def test_the_hub_builds_an_idle_curator_and_a_choice_wakes_it(tmp_path: Path) -> None:
    await registered_vault(tmp_path)
    async with production_hub(tmp_path) as production:
        curator = production.curator
        assert curator is not None and "work" in curator.runners
        engine = await production.registry.get("work")
        await _capture(engine, "a pending capture")

        assert curator.active() is False
        runs, applies = await curator.scheduler.run_all()
        assert runs == [] and applies == []
        assert not any(FAILURE_PREFIX in body for body in await _bodies(engine))

        assert production.model_selection is not None
        production.model_selection.update(ModelSettings(choice="tool", tool="codex"))
        assert curator.active() is True


async def test_a_saved_no_model_keeps_an_enabled_curator_idle(tmp_path: Path) -> None:
    """``curator.enabled: true`` runs the old default only while no model was
    ever chosen; "No model", saved the way ``PUT /api/model`` writes it,
    switches the curator off (issue #808)."""
    enabled = "curator:\n  enabled: true\n"
    never_chosen = tmp_path / "never-chosen"
    never_chosen.mkdir()
    async with production_hub(never_chosen, enabled) as production:
        assert production.curator is not None and production.curator.active() is True

    saved_none = tmp_path / "saved-none"
    saved_none.mkdir()
    section = render_model_section(ModelSettings.model_validate({"choice": "none"}))
    async with production_hub(saved_none, f"{enabled}model:\n{section}") as production:
        assert production.model_selection is not None
        assert production.model_selection.current.declined is True
        assert production.curator is not None and production.curator.active() is False


async def test_the_hub_builds_the_curator_with_no_vault_yet(tmp_path: Path) -> None:
    async with production_hub(tmp_path) as production:
        assert production.curator is not None
        assert production.curator.runners == {}


# ------------------------------------------------------------ runner order


@dataclass
class _Named:
    name: str
    calls: list[str]

    async def run(self, request: SessionRequest) -> SessionResult:
        self.calls.append(self.name)
        return SessionResult(exit_code=0)


def _model_runner(
    selection: ModelSelection, calls: list[str], *, override: bool, default: bool
) -> ModelSessionRunner:
    return ModelSessionRunner(
        selection=selection,
        profile="curator",
        local_base_url="http://127.0.0.1:8421",
        helper_base_url="http://127.0.0.1:8420",
        helper=_Named("tool", calls),
        api=_Named("api", calls),
        command=_Named("command", calls),
        override=override,
        default_enabled=default,
        tokens=None,
        scopes=list,
        timeout=60,
    )


_REQUEST = SessionRequest(vault="work", capture_id="c", prompt="p", endpoint="", token="t")


@pytest.mark.parametrize(
    ("choice", "override", "default", "expected"),
    [
        (ModelSettings(choice="tool", tool="claude"), True, True, "command"),
        (ModelSettings(choice="tool", tool="claude"), False, True, "tool"),
        (ModelSettings(choice="api", api={"provider": "xai"}), False, True, "api"),
        (ModelSettings(), False, True, "command"),
        (ModelSettings(choice="none"), False, True, None),
        (ModelSettings(), False, False, None),
    ],
    ids=["override-wins", "tool", "api", "old-default", "no-model-beats-old-default", "idle"],
)
async def test_the_runner_resolves_in_the_contract_order(
    choice: ModelSettings, override: bool, default: bool, expected: str | None
) -> None:
    calls: list[str] = []
    runner = _model_runner(ModelSelection(choice), calls, override=override, default=default)

    result = await runner.run(_REQUEST)

    assert runner.active() is (expected is not None)
    assert calls == ([expected] if expected else [])
    if expected is None:
        assert result.failed and not result.launched


def test_only_a_non_default_runner_command_is_the_expert_override() -> None:
    assert runner_override(HubConfig()) is False
    # The default config template spells the default command out.
    assert (
        runner_override(HubConfig(curator={"runner_command": list(DEFAULT_RUNNER_COMMAND)}))
        is False
    )
    assert runner_override(HubConfig(curator={"runner_command": ["my-llm", "{mcp_config}"]}))


# ------------------------------------------------------------ helper runner


@pytest.fixture
def fake() -> Iterator[FakeHelper]:
    helper = FakeHelper().start()
    try:
        yield helper
    finally:
        helper.stop()


def _helper_runner(client: HelperClient) -> HelperSessionRunner:
    return HelperSessionRunner(client, lambda: "claude", timeout=10)


async def test_a_helper_run_maps_onto_the_session_result(fake: FakeHelper) -> None:
    fake.run_handler = lambda request: {
        "exit_code": 1,
        "timed_out": False,
        "limit_hit": True,
        "text": "partial",
        "usage": {"input_tokens": 1, "output_tokens": 1},
        "duration_seconds": 2.5,
        "error": "Claude AI usage limit reached",
    }
    result = await _helper_runner(HelperClient(fake.path)).run(_REQUEST)

    assert result.limit_hit and result.exit_code == 1
    assert result.stdout == "partial" and result.stderr == "Claude AI usage limit reached"
    assert result.duration_seconds == 2.5
    assert fake.requests[0]["timeout"] == 30  # clamped to the helper's minimum


async def test_a_signed_out_tool_maps_onto_a_session_that_was_refused(fake: FakeHelper) -> None:
    fake.run_handler = lambda request: {
        "exit_code": 1,
        "timed_out": False,
        "limit_hit": False,
        "signed_out": True,
        "text": "",
        "usage": {"input_tokens": 0, "output_tokens": 0},
        "duration_seconds": 0.4,
        "error": "Not logged in",
    }
    result = await _helper_runner(HelperClient(fake.path)).run(_REQUEST)

    assert result.not_signed_in and result.failed and not result.limit_hit


async def test_a_tool_that_cannot_be_confined_is_a_failed_session(fake: FakeHelper) -> None:
    fake.errors["run"] = ("not_confined", "canary wrote a file")
    result = await _helper_runner(HelperClient(fake.path)).run(_REQUEST)

    assert result.failed and not result.launched and not result.limit_hit
    assert "cannot be confined" in result.stderr


async def test_no_helper_is_a_failed_session_with_the_plain_reason() -> None:
    result = await _helper_runner(HelperClient(None)).run(_REQUEST)

    assert result.failed and not result.launched
    assert result.stderr == NO_HELPER_REASON
