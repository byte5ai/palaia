"""How the hub assembles consolidation (SPEC-702) from what it already has.

:func:`palaia_hub.serve.build_production_app` calls
:func:`build_consolidation` once: the store under the hub's home, one model
runner per choice (the hub's own choice from Settings > Model, or the AI
tool or API a memory names), the read-only consolidation gateway profile
(a run's token reads the one memory it consolidates), the vault indexes
for similar notes, and the import jobs, whose end starts a run when the
memory asks for one.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ..aitools.client import HelperClient
from ..aitools.model_settings import TOOL_NAMES, ModelSettings
from ..aitools.runner import ModelSelection, ModelSessionRunner, build_curator_model_runner
from ..aitools.spending import SpendingLedger
from ..auth import TokenStore
from ..auth.scopes import vault_scope
from ..config import HubConfig
from ..curator.profile import curator_tool_actions
from ..curator.session import MCP_SERVER_NAME, SessionRequest, SessionRunner
from ..gateway.config import CONSOLIDATION_PROFILE_PATH, VaultMountConfig
from ..gateway.settings_bridge import apply_vault_overrides
from ..importers.jobs import ImportJob, ImportJobManager
from ..index import VaultIndex
from .candidates import Similar
from .models import ConsolidationSettings
from .profile import allowed_session_tools
from .service import ConsolidationService, EngineFor, Publish
from .store import FILENAME as CONSOLIDATION_DB
from .store import ConsolidationStore

logger = logging.getLogger(__name__)

#: How a tool is named in the dashboard.
TOOL_LABELS: Mapping[str, str] = {
    "claude": "Claude",
    "codex": "Codex",
    "agy": "Antigravity",
    "grok": "Grok",
}
PROVIDER_LABELS: Mapping[str, str] = {
    "anthropic": "Anthropic",
    "openai": "OpenAI",
    "gemini": "Gemini",
    "xai": "xAI",
    "openai_compatible": "OpenAI-compatible",
}
HUB_CHOICE_LABEL = "The model from Settings > Model"


def model_label(runner: ModelSessionRunner) -> str:
    """What a runner would use right now, in words."""
    resolution = runner.resolve()
    current = runner.selection.current
    if resolution == "tool" and current.tool is not None:
        return f"{TOOL_LABELS.get(current.tool, current.tool)} (AI tool on the palaia server)"
    if resolution == "api" and current.api is not None:
        return f"{PROVIDER_LABELS.get(current.api.provider, current.api.provider)} API"
    if resolution in ("override", "default"):
        return "The command configured for the curator"
    return "No model chosen"


def runner_settings(hub: ModelSettings, runner: str | None) -> ModelSettings:
    """The model settings a memory's ``runner`` means.

    ``None`` is the hub's own choice. A tool name runs that AI tool on the
    palaia server; ``"api"`` runs the API that Settings > Model configures
    (its key and monthly limit), even while the hub's choice is a tool.
    """
    if runner is None:
        return hub
    if runner == "api":
        if hub.api is None:
            return ModelSettings(choice="none")
        return ModelSettings(choice="api", api=hub.api)
    if runner in TOOL_NAMES:
        return ModelSettings.model_validate({"choice": "tool", "tool": runner})
    return ModelSettings(choice="none")


class _DerivedSelection(ModelSelection):
    """A memory's own runner choice, read live over the hub's selection."""

    def __init__(self, base: ModelSelection, runner: str | None) -> None:
        super().__init__(base.current)
        self._base = base
        self._runner = runner

    @property
    def current(self) -> ModelSettings:
        return runner_settings(self._base.current, self._runner)


def run_scopes(request: SessionRequest) -> list[str]:
    """The scopes of a run's token: read, and only the memory it consolidates.

    The model judges, plain code writes (SPEC-702); and a group never needs
    another memory's notes, so the session cannot carry them into a plan.
    The consolidation profile serves a run nothing beyond these scopes.
    """
    return [vault_scope(request.vault, "read")]


def build_consolidation(
    config: HubConfig,
    *,
    home: Path,
    engine_for: EngineFor,
    vault_names: Callable[[], Sequence[str]],
    indexes: Mapping[str, VaultIndex],
    import_jobs: ImportJobManager,
    selection: ModelSelection,
    client: HelperClient,
    key_provider: Callable[[str], str | None] | None,
    ledger: SpendingLedger | None,
    tokens: TokenStore | None,
    publish: Publish | None,
    purpose_for: Callable[[str], str] = lambda _vault: "",
) -> ConsolidationService:
    """The hub's :class:`ConsolidationService` (module docstring)."""

    def scopes() -> list[str]:
        # Never asked: every run token is scoped by `run_scopes` below.
        return []

    runners: dict[str | None, ModelSessionRunner] = {}

    def runner_named(runner: str | None) -> ModelSessionRunner:
        if runner not in runners:
            runners[runner] = build_curator_model_runner(
                config,
                selection=selection if runner is None else _DerivedSelection(selection, runner),
                client=client,
                key_provider=key_provider,
                ledger=ledger,
                tokens=tokens,
                scopes=scopes,
                request_scopes=run_scopes,
                profile=CONSOLIDATION_PROFILE_PATH,
                token_name="consolidation",
            )
        return runners[runner]

    def runner_for(settings: ConsolidationSettings) -> SessionRunner:
        return runner_named(settings.runner)

    def model_info(settings: ConsolidationSettings) -> tuple[bool, str]:
        runner = runner_named(settings.runner)
        return runner.active(), model_label(runner)

    def runner_options() -> list[tuple[str | None, str]]:
        options: list[tuple[str | None, str]] = [(None, HUB_CHOICE_LABEL)]
        options += [
            (name, f"{TOOL_LABELS[name]} (AI tool on the palaia server)") for name in TOOL_NAMES
        ]
        api = selection.current.api
        if api is not None:
            options.append(("api", f"{PROVIDER_LABELS.get(api.provider, api.provider)} API"))
        return options

    def allowed_tools(vault: str) -> Sequence[str]:
        mount = apply_vault_overrides(
            [VaultMountConfig(key=vault, name=vault, purpose=purpose_for(vault) or vault)],
            config.gateway,
        )[0]
        return allowed_session_tools(curator_tool_actions([mount]), server_name=MCP_SERVER_NAME)

    def similar_for(vault: str) -> Similar | None:
        index = indexes.get(vault)
        if index is None:
            return None

        async def similar(title: str, body: str, exclude: Any) -> list[tuple[str, float]]:
            found = await index.similar_notes(title, body, limit=5, exclude=exclude)
            return [(item.permalink, item.similarity) for item in found]

        return similar

    def import_busy(vault: str) -> bool:
        return any(job.state in ("queued", "running") for job in import_jobs.list(vault))

    service = ConsolidationService(
        ConsolidationStore(home / CONSOLIDATION_DB),
        engine_for,
        vault_names=vault_names,
        runner_for=runner_for,
        model_info=model_info,
        allowed_tools=allowed_tools,
        runner_options=runner_options,
        similar_for=similar_for,
        import_busy=import_busy,
        purpose_for=purpose_for,
        publish=publish,
        # No fixed time zone: the schedule reads the hub's local time with
        # its rules at every tick, so daylight saving moves no run.
        timezone=None,
    )
    connect_import_jobs(service, import_jobs)
    return service


def connect_import_jobs(service: ConsolidationService, jobs: ImportJobManager) -> None:
    """A finished import job starts the run its memory asks for, and the
    schedule's tick cleans up imports nobody finished."""
    tasks: set[asyncio.Task[Any]] = set()

    def on_done(job: ImportJob) -> None:
        answer = job.consolidation or None
        # Synchronously, in the same step the job became "done": a run that
        # waits for this import takes the answer before it can go on.
        if service.import_answered(job.vault, answer):
            return
        task = asyncio.get_running_loop().create_task(service.after_import(job.vault, answer))
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    jobs.on_done = on_done
    service.on_tick = jobs.clean_up


__all__ = [
    "HUB_CHOICE_LABEL",
    "build_consolidation",
    "connect_import_jobs",
    "model_label",
    "run_scopes",
    "runner_settings",
]
