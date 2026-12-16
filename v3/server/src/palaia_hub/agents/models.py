"""What a palaia agent is (SPEC-704 "What an agent is").

An agent is a named definition in ``agents.yaml`` in the hub's home: its
instructions and model, the palaia tools it may use (turned into its own
gateway profile, :mod:`palaia_hub.agents.profile`), its triggers, optional
script steps, where it may speak up, and its limits. Runs are journaled
(:class:`RunRecord`), never kept in this file.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..aitools.model_settings import ModelSettings
from ..automations.models import ConditionClause
from ..telegram.models import normalise_chat_ref
from .cron import CronError, CronSchedule, parse_timezone

#: An agent's name: what its profile, its journal, a Telegram ``@name`` and
#: every tool call refer to it by.
NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")

#: Events an agent never triggers on: its own (a run's outcome starting the
#: next run is a loop), and the dashboard heartbeat.
LOOP_GUARD_PREFIX = "agent."
NEVER_TRIGGERS = frozenset({"health"})

#: Model turns per run when ``limits.max_turns`` is not set.
DEFAULT_TURNS = 30

#: Script steps: how much source, how many steps, how long each may run.
MAX_SCRIPT_CHARS = 8000
MAX_STEPS = 3


def check_name(name: str) -> str:
    if not NAME_PATTERN.match(name or ""):
        raise ValueError(
            f"{name!r} cannot be an agent's name: use 1-32 lowercase letters, digits or "
            "'-', starting with a letter or digit (for example 'tender-watch')."
        )
    return name


class TelegramChat(BaseModel):
    """One Telegram chat, reached through one of the hub's bots."""

    model_config = ConfigDict(extra="forbid")

    bot: str
    chat: str

    @field_validator("chat")
    @classmethod
    def _chat(cls, value: str) -> str:
        normalised = normalise_chat_ref(value)
        if normalised == "*":
            raise ValueError("name one chat (its numeric id or @name), not every chat.")
        return normalised


class AgentTools(BaseModel):
    """The palaia tools an agent may use. Narrow by default (Safety 3)."""

    model_config = ConfigDict(extra="forbid")

    #: The memory it keeps its notes and state in, by key. All of that
    #: memory is its to read and change; give it a memory of its own.
    memory: str | None = None
    stash: bool = False
    #: ``telegram_send``/``telegram_reply``, limited to ``reports_to`` and
    #: the chat that wrote to it.
    telegram: bool = False
    # No messenger: an agent has no messenger handle of its own yet (a
    # run-bound identity), so it could not send there (issue #1086).
    #: Installed add-ons and connected servers (e.g. the managed browser), by key.
    addons: list[str] = Field(default_factory=list)


class EventTrigger(BaseModel):
    """Run when a hub event happens (SPEC-201) and its condition holds (SPEC-307)."""

    model_config = ConfigDict(extra="forbid")

    event: str
    condition: list[ConditionClause] = Field(default_factory=list)

    @field_validator("event")
    @classmethod
    def _event(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("an event trigger needs an event name.")
        if value.startswith(LOOP_GUARD_PREFIX) or value in NEVER_TRIGGERS:
            raise ValueError(
                f"an agent cannot run on {value!r}: agents never run on agent.* events "
                "(that would chain runs) or on the dashboard heartbeat."
            )
        return value


class AgentTriggers(BaseModel):
    """When it runs. A Telegram chat routed to the agent (``kind: agent``)
    and a click or MCP call (manual) start runs too."""

    model_config = ConfigDict(extra="forbid")

    #: Cron-style schedules, in :attr:`AgentDefinition.timezone`.
    schedule: list[str] = Field(default_factory=list)
    events: list[EventTrigger] = Field(default_factory=list)

    @field_validator("schedule")
    @classmethod
    def _schedule(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for expression in value:
            try:
                cleaned.append(CronSchedule.parse(expression).expression)
            except CronError as exc:
                raise ValueError(str(exc)) from exc
        return cleaned


class ScriptStep(BaseModel):
    """Deterministic work before the model step, in a sandboxed container."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=40)
    #: Python 3 source. Its standard output is handed to the model step.
    script: str = Field(min_length=1, max_length=MAX_SCRIPT_CHARS)
    #: The container image; pinned to a digest when the agent is saved.
    #: Empty means palaia's default Python image.
    image: str | None = None
    #: Internet access for the step (fetching a page needs it).
    network: bool = False
    timeout_seconds: int = Field(default=60, ge=5, le=600)


class ReportsTo(BaseModel):
    """Where the agent may speak up on its own (Safety 4)."""

    model_config = ConfigDict(extra="forbid")

    telegram: list[TelegramChat] = Field(default_factory=list)
    #: The dashboard's notification centre.
    dashboard: bool = True


class AgentLimits(BaseModel):
    """Cost is bounded (Safety 5): always run time, runs and turns."""

    model_config = ConfigDict(extra="forbid")

    max_run_seconds: int = Field(default=300, ge=30, le=3600)
    max_runs_per_day: int = Field(default=24, ge=1, le=1000)
    #: Model turns per run. Only AI tools that enforce such a limit (Claude
    #: Code, Grok) and API keys accept it; ``None``: their default
    #: (:data:`DEFAULT_TURNS`), and for the others only the run time bounds a run.
    max_turns: int | None = Field(default=None, ge=1, le=200)
    #: For API-key models: this agent's own monthly budget, in US dollars.
    monthly_budget_usd: float = Field(default=5.0, ge=0.0, le=10000.0)
    #: Messages it may send per day on its own (answers to a chat that
    #: wrote to it do not count).
    max_proactive_messages_per_day: int = Field(default=5, ge=0, le=100)


class AgentSpec(BaseModel):
    """Everything a person sets about an agent (create and full update)."""

    model_config = ConfigDict(extra="forbid")

    purpose: str = Field(min_length=1, max_length=300)
    instructions: str = Field(min_length=1, max_length=20000)
    #: ``None``: the model chosen in Settings › Model.
    model: ModelSettings | None = None
    tools: AgentTools = Field(default_factory=AgentTools)
    triggers: AgentTriggers = Field(default_factory=AgentTriggers)
    steps: list[ScriptStep] = Field(default_factory=list, max_length=MAX_STEPS)
    reports_to: ReportsTo = Field(default_factory=ReportsTo)
    limits: AgentLimits = Field(default_factory=AgentLimits)
    #: IANA time zone for schedules; empty: the server's own.
    timezone: str | None = None
    enabled: bool = True

    @field_validator("model")
    @classmethod
    def _model(cls, value: ModelSettings | None) -> ModelSettings | None:
        if value is not None and value.choice == "none":
            raise ValueError(
                "an agent's model is an AI tool or an API provider; leave it empty to use "
                "the model chosen in Settings › Model."
            )
        return value

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str | None) -> str | None:
        try:
            parse_timezone(value)
        except CronError as exc:
            raise ValueError(str(exc)) from exc
        return value or None

    @model_validator(mode="after")
    def _telegram_needs_the_tool(self) -> AgentSpec:
        if self.reports_to.telegram and not self.tools.telegram:
            raise ValueError(
                "reports_to names Telegram chats, but the agent has no Telegram tools. "
                "Fix: set tools.telegram to true, or remove the chats."
            )
        names = [step.name for step in self.steps]
        if len(set(names)) != len(names):
            raise ValueError("script steps need different names.")
        return self


class AgentDefinition(AgentSpec):
    """One agent as stored in ``agents.yaml``."""

    name: str
    created_at: str
    updated_at: str

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return check_name(value)


RunOutcome = Literal["ok", "failed", "timeout", "limit", "skipped", "running"]
TriggerKind = Literal["schedule", "event", "message", "manual", "test"]


class RunRecord(BaseModel):
    """One run in the journal (Agents › <name> › Runs)."""

    model_config = ConfigDict(extra="forbid")

    id: int
    agent: str
    trigger: TriggerKind
    #: What started it, in plain words (``schedule 0 7 * * *``, the event,
    #: the chat). Never a message's text.
    trigger_detail: str = ""
    started_at: str
    finished_at: str | None = None
    duration_seconds: float = 0.0
    outcome: RunOutcome = "running"
    #: Why it failed or was skipped; the model's last words when it ran.
    detail: str = ""
    tools_called: list[str] = Field(default_factory=list)
    messages_sent: int = 0
    proactive_messages: int = 0
    #: For API-key models, what the run cost (US dollars).
    cost_usd: float = 0.0
    #: A dry run: its messages went only to the caller.
    test: bool = False


__all__ = [
    "DEFAULT_TURNS",
    "LOOP_GUARD_PREFIX",
    "MAX_SCRIPT_CHARS",
    "MAX_STEPS",
    "NAME_PATTERN",
    "NEVER_TRIGGERS",
    "AgentDefinition",
    "AgentLimits",
    "AgentSpec",
    "AgentTools",
    "AgentTriggers",
    "EventTrigger",
    "ReportsTo",
    "RunOutcome",
    "RunRecord",
    "ScriptStep",
    "TelegramChat",
    "TriggerKind",
    "check_name",
]
