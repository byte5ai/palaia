"""The model step of an agent run, through SPEC-701's runners (SPEC-704 step 3).

Nothing new runs a model here: an agent run is a
:class:`~palaia_hub.aitools.runner.ModelSessionRunner` session, the same
one the curator uses, aimed at the agent's own profile and bounded by the
agent's limits (run time, model turns). The model is the agent's own
choice when it has one, else the one in Settings › Model.

**Cost.** An API-key run counts against the hub's monthly limit (Settings ›
Model) *and* the agent's own monthly budget: :class:`AgentLedger` records
every call in both ledgers and stops a run when either is reached.
Subscription runs (an AI tool on the server) count against the person's own
plan limits, which palaia cannot see; the agent's page says so.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from ..aitools.api_runner import ApiSessionRunner, KeyProvider
from ..aitools.client import HelperClient
from ..aitools.model_settings import ApiModelSettings, ModelSettings, ProviderName, ToolName
from ..aitools.providers import PROVIDERS, provider_info, resolve_base_url
from ..aitools.runner import HelperSessionRunner, ModelSelection, ModelSessionRunner
from ..aitools.spending import MonthUsage, SpendingLedger
from ..curator.session import SessionRunner, SubprocessSessionRunner
from .models import DEFAULT_TURNS, AgentDefinition, AgentSpec
from .profile import agent_profile_path
from .texts import T

#: Builds one run's model session for an agent and the model its run checked
#: (never what Settings › Model says by the time the steps are done).
RunnerFactory = Callable[[AgentDefinition, ModelSettings], SessionRunner]


class AgentLedger(SpendingLedger):
    """An agent's own spending, kept in step with the hub's ledger.

    ``limit_reached`` is asked with the settings the run uses, whose
    ``monthly_limit_usd`` is the agent's budget; it is reached when the
    agent's month reaches its budget or the hub's month reaches the hub's
    limit.
    """

    def __init__(
        self,
        data_dir: Path,
        hub: SpendingLedger,
        hub_settings: Callable[[], ApiModelSettings | None],
    ) -> None:
        super().__init__(data_dir)
        self._hub = hub
        self._hub_settings = hub_settings

    def limit_reached(self, settings: ApiModelSettings) -> bool:
        if super().limit_reached(settings):
            return True
        hub = self._hub_settings()
        return hub is not None and self._hub.limit_reached(hub)

    def record_run(self) -> MonthUsage:
        self._hub.record_run()
        return super().record_run()

    def record_call(
        self, settings: ApiModelSettings, input_tokens: int, output_tokens: int
    ) -> MonthUsage:
        self._hub.record_call(settings, input_tokens, output_tokens)
        return super().record_call(settings, input_tokens, output_tokens)


def effective_model(agent: AgentDefinition, hub: ModelSettings) -> ModelSettings:
    """The model ``agent`` runs with: its own, or the hub's choice."""
    return agent.model if agent.model is not None else hub


#: The AI tools on the server whose runs stop after ``max_turns`` model turns
#: (:mod:`palaia_hub.aitools.helper` passes ``--max-turns`` to these only).
TURN_LIMITED_TOOLS: frozenset[ToolName] = frozenset({"claude", "grok"})


def turns_problem(agent: AgentSpec, model: ModelSettings | None) -> str | None:
    """Why ``agent``'s ``limits.max_turns`` cannot hold on ``model``, if it cannot."""
    if agent.limits.max_turns is None or model is None or model.choice != "tool":
        return None
    if model.tool in TURN_LIMITED_TOOLS:
        return None
    return T("turns", tool=model.tool)


def bound_endpoint(provider: ProviderName, hub: ModelSettings | None) -> str:
    """The endpoint the key stored for ``provider`` belongs to: the one set in
    Settings › Model for that provider, else the provider's own API.

    The API settings stay stored while Settings › Model shows an AI tool,
    and so does the key's endpoint: what is chosen to run right now does
    not move it. Neither does choosing another API provider: the endpoint
    each provider's key was set up for is kept with the settings (#1194).
    """
    if hub is not None and hub.api is not None and hub.api.provider == provider:
        return resolve_base_url(hub.api)
    if hub is not None and provider in hub.key_endpoints:
        return hub.key_endpoints[provider].rstrip("/")
    return (PROVIDERS[provider].default_base_url or "").rstrip("/")


def endpoint_problem(model: ModelSettings | None, hub: ModelSettings | None) -> str | None:
    """Why ``model`` (an agent's own) may not use the stored key, if it may not.

    A provider's key is stored once and belongs to the endpoint it was set
    up for; an agent definition cannot send it anywhere else.
    """
    if model is None or model.choice != "api" or model.api is None:
        return None
    api = model.api
    actual = resolve_base_url(api)
    expected = bound_endpoint(api.provider, hub)
    if expected and actual == expected:
        return None
    return T(
        "endpoint",
        label=provider_info(api.provider).label,
        actual=actual or T("no_address"),
        expected=expected or T("endpoint_unset"),
    )


def build_runner_factory(
    *,
    selection: ModelSelection,
    client: HelperClient,
    key_provider: KeyProvider | None,
    hub_ledger: SpendingLedger | None,
    agents_home: Path,
    local_base_url: str,
    helper_base_url: str,
) -> RunnerFactory:
    """Production: one :class:`ModelSessionRunner` per run, for the agent's
    profile, the model its run checked and its limits. The run's token is
    the agent service's (``tokens=None`` keeps it)."""

    def factory(agent: AgentDefinition, model: ModelSettings) -> SessionRunner:
        limits = agent.limits

        def tool() -> ToolName | None:
            return model.tool if model.choice == "tool" else None

        def api_settings() -> ApiModelSettings | None:
            if model.choice != "api" or model.api is None:
                return None
            return model.api.model_copy(update={"monthly_limit_usd": limits.monthly_budget_usd})

        def hub_api() -> ApiModelSettings | None:
            # The hub's monthly limit holds whenever API settings are
            # stored, also while Settings › Model shows an AI tool (#1090).
            return selection.current.api

        def endpoint_check(settings: ApiModelSettings) -> str | None:
            # The endpoint the run checked and the stored key are checked
            # as a pair right at the call, against Settings › Model as it
            # is then: a key changed there meanwhile never goes to the old
            # address (#1090).
            return endpoint_problem(ModelSettings(choice="api", api=settings), selection.current)

        api: SessionRunner | None = None
        if key_provider is not None and hub_ledger is not None:
            ledger = AgentLedger(agents_home / agent.name, hub_ledger, hub_api)
            api = ApiSessionRunner(
                api_settings,
                key_provider,
                ledger,
                timeout=float(limits.max_run_seconds),
                max_turns=limits.max_turns or DEFAULT_TURNS,
                endpoint_check=endpoint_check,
            )
        return ModelSessionRunner(
            selection=ModelSelection(model),
            profile=agent_profile_path(agent.name),
            local_base_url=local_base_url,
            helper_base_url=helper_base_url,
            helper=HelperSessionRunner(
                client,
                tool,
                timeout=float(limits.max_run_seconds),
                max_turns=limits.max_turns or DEFAULT_TURNS,
            ),
            api=api,
            # Never used: an agent has no "old default" command and no
            # expert override; with no model chosen it does not run.
            command=SubprocessSessionRunner(command=("false",), timeout=1.0),
            override=False,
            default_enabled=False,
            tokens=None,
            scopes=list,
            timeout=float(limits.max_run_seconds),
            token_name=f"agent {agent.name}",
        )

    return factory


def agent_ledger_usage(agents_home: Path, name: str) -> MonthUsage:
    """This month's API-key spending of agent ``name``."""
    return SpendingLedger(agents_home / name).usage()


__all__ = [
    "AgentLedger",
    "RunnerFactory",
    "agent_ledger_usage",
    "TURN_LIMITED_TOOLS",
    "bound_endpoint",
    "build_runner_factory",
    "effective_model",
    "endpoint_problem",
    "turns_problem",
]
