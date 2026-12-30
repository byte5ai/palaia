"""Automation data shapes: trigger, condition, action, and the delivery log.

SPEC-307 deliverable #1/#2: an automation is a single ``trigger -> condition
-> action`` rule (one trigger, one action — MASTERPLAN's "v1: one trigger to
one action" non-goal). The three new action kinds this SPEC adds
(``memory_write``, ``stash_set``, ``notification``) share one discriminated
:class:`Action` union so the store/dispatcher/routes handle any of them
uniformly; ``webhook`` (SPEC-201) stays its own, separate configuration
surface (:mod:`palaia_hub.hooks`) — see this package's ``__init__`` docstring
for why the two are not merged into one model.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

#: Deliverable #2: field/op/value clauses, AND-combined. No general
#: expression language — a fixed, closed vocabulary (docs/events.md
#: §automations).
ConditionField = Literal["event", "origin", "vault"]
ConditionOp = Literal["equals", "contains", "prefix"]


class ConditionClause(BaseModel):
    """One ``field <op> value`` clause.

    ``field`` is either one of :data:`ConditionField` or a ``data.<key>``
    path reaching into the envelope's ``data`` object — validated as a
    string here (not a stricter ``Literal``) precisely because ``<key>`` is
    open-ended; :mod:`.conditions` is what actually enforces the grammar.
    """

    model_config = ConfigDict(extra="forbid")

    field: str
    op: ConditionOp
    value: str


class MemoryWriteAction(BaseModel):
    """Capture into a chosen vault's inbox (format spec §7), templated."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["memory_write"] = "memory_write"
    vault: str
    what_it_concerns_template: str
    why_keep_template: str
    content_template: str
    source_template: str | None = None


class StashSetAction(BaseModel):
    """Set one stash entry (namespace/key/value), templated."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["stash_set"] = "stash_set"
    namespace: str
    key_template: str
    value_template: str


class NotificationAction(BaseModel):
    """Post one entry to the dashboard notification center, templated."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["notification"] = "notification"
    title_template: str
    body_template: str = ""


#: The default content an automation hands to an agent: what happened, and
#: the event's data as JSON.
DEFAULT_FORWARD_TEMPLATE = "palaia event {{event}}\n{{data}}"

#: How many calls one automation may make to an agent target per hour,
#: unless its owner says otherwise (issue #1103's cost and loop guard).
DEFAULT_RULE_CALLS_PER_HOUR = 20


class TargetAction(BaseModel):
    """Hand the event to an agent target (issue #1103): a Claude Code
    routine, a Managed Agents session, a ChatGPT workspace agent, or any
    HTTP service, configured once under :attr:`target`'s name
    (:mod:`palaia_hub.targets`). The rendered text arrives labelled as
    untrusted content."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["target"] = "target"
    #: The target's name.
    target: str
    text_template: str = Field(DEFAULT_FORWARD_TEMPLATE, max_length=20_000)
    #: The most calls this automation makes per hour; further matches are
    #: dropped (and logged) instead of called.
    max_calls_per_hour: int = Field(DEFAULT_RULE_CALLS_PER_HOUR, ge=1, le=1000)


class AgentAction(BaseModel):
    """Start a run of a palaia agent (SPEC-704) with the event as its input
    (issue #1103). The agent reads it as untrusted input, like a Telegram
    message."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["agent"] = "agent"
    #: The palaia agent's name.
    agent: str
    text_template: str = Field(DEFAULT_FORWARD_TEMPLATE, max_length=20_000)


class MessengerAction(BaseModel):
    """Send a message through palaia's messenger as the owner (issue
    #1103): any MCP client picks it up, including claude.ai and ChatGPT
    through ``palaia_messages_list``."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["messenger"] = "messenger"
    #: An AI app (``app:claude-code``), a project (``project:<words>``), a
    #: recipient handle, or a broadcast query (``*``, ``capability:<tag>``).
    to: str
    message_type: Literal["request", "inform", "question", "handoff", "broadcast"] = "inform"
    urgency: Literal["low", "normal", "high"] = "normal"
    subject_template: str = Field("palaia event {{event}}", max_length=500)
    body_template: str = Field("{{data}}", max_length=20_000)


Action = Annotated[
    MemoryWriteAction
    | StashSetAction
    | NotificationAction
    | TargetAction
    | AgentAction
    | MessengerAction,
    Field(discriminator="kind"),
]


class AutomationRecord(BaseModel):
    """One automation as persisted in ``automations.yaml``."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    #: The single event name this automation fires on. ``"*"`` matches
    #: every event except the ``automation.*`` loop-guarded ones (see
    #: :mod:`.store`'s ``LOOP_GUARD_PREFIX``).
    trigger_event: str
    condition: list[ConditionClause] = Field(default_factory=list)
    action: Action
    enabled: bool = True
    created_at: str


class AutomationInfo(BaseModel):
    """The REST-facing view of an :class:`AutomationRecord`.

    Unlike :class:`~palaia_hub.hooks.models.HookRecord`, nothing here is a
    secret — an automation's action config never carries credentials (a
    ``target`` action names a target, whose own record names its secrets) — so
    this is a plain pass-through, kept as its own type for the same reason
    ``HookInfo`` is: a stable contract independent of internal storage
    shape.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    trigger_event: str
    condition: list[ConditionClause]
    action: Action
    enabled: bool
    created_at: str
    #: Why the last delivery did not work, ``None`` when it did (issue #1389).
    failure: str | None = None

    @classmethod
    def from_record(cls, record: AutomationRecord) -> AutomationInfo:
        return cls(
            id=record.id,
            name=record.name,
            trigger_event=record.trigger_event,
            condition=record.condition,
            action=record.action,
            enabled=record.enabled,
            created_at=record.created_at,
        )


#: ``unclear``: the hub stopped while handing the delivery to a receiver that
#: would act twice on a second attempt (a Claude routine), so it may have
#: arrived and is not sent again (issue #1153). ``not_run``: the automation
#: was removed or stayed off until the event was too old (issue #1436).
DeliveryStatus = Literal[
    "pending", "delivered", "dead", "condition_not_matched", "unclear", "not_run"
]


class DeliveryLogEntry(BaseModel):
    """One queued/delivered/dead/test delivery — the per-automation log
    (deliverable #4)."""

    model_config = ConfigDict(extra="forbid")

    id: int
    automation_id: str
    event_id: str
    event_name: str
    status: DeliveryStatus
    attempts: int
    last_error: str
    created_at: str
    test: bool


__all__ = [
    "DEFAULT_FORWARD_TEMPLATE",
    "DEFAULT_RULE_CALLS_PER_HOUR",
    "Action",
    "AgentAction",
    "MessengerAction",
    "TargetAction",
    "AutomationInfo",
    "AutomationRecord",
    "ConditionClause",
    "ConditionField",
    "ConditionOp",
    "DeliveryLogEntry",
    "DeliveryStatus",
    "MemoryWriteAction",
    "NotificationAction",
    "StashSetAction",
]
