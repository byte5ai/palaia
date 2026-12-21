"""The data of agent rules (SPEC-710): rules, projects, agent texts, hooks.

Everything is one document (:class:`AgentRulesDoc`) kept in one state file,
so a change is one atomic write and the ``revision`` a computer compares is
exact. Every item keeps its own versions (:class:`Version`): nothing is
rewritten, a restore makes a new version.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

#: The apps a rule can name (SPEC-710 "Words"): the ids of the dashboard's AI
#: apps catalog (``web/src/lib/clients.ts``), with Antigravity split from the
#: Gemini CLI because it reads other files and hooks. ``generic`` is every
#: app palaia does not know by name.
APP_NAMES: Final[dict[str, str]] = {
    "claude-code-cli": "Claude Code",
    "codex": "Codex",
    "gemini-cli": "Gemini CLI",
    "antigravity": "Antigravity",
    "claude-desktop": "Claude Desktop",
    "claude-ai": "Claude (web and mobile)",
    "chatgpt": "ChatGPT",
    "grok": "Grok",
    "lm-studio": "LM Studio",
    "generic": "Other apps",
}
APPS: Final[tuple[str, ...]] = tuple(APP_NAMES)

#: Apps that read instruction files on a computer and run a session-start
#: hook there (SPEC-710 "Research basis"): the briefing reaches them through
#: palaia's hook, set up with ``palaia agents setup``.
HOOK_APPS: Final[tuple[str, ...]] = ("claude-code-cli", "codex", "gemini-cli", "antigravity")

HookEvent = Literal[
    "session_start", "user_prompt", "pre_tool_use", "post_tool_use", "stop", "session_end"
]
HOOK_EVENTS: Final[tuple[str, ...]] = (
    "session_start",
    "user_prompt",
    "pre_tool_use",
    "post_tool_use",
    "stop",
    "session_end",
)

#: Each app's own name for a palaia hook event; an app missing from an
#: event's row has no such event (SPEC-710 "Hooks").
HOOK_EVENT_NAMES: Final[dict[str, dict[str, str]]] = {
    "session_start": {
        "claude-code-cli": "SessionStart",
        "codex": "SessionStart",
        "gemini-cli": "SessionStart",
        "antigravity": "SessionStart",
    },
    "user_prompt": {
        "claude-code-cli": "UserPromptSubmit",
        "codex": "UserPromptSubmit",
        "gemini-cli": "BeforeAgent",
    },
    "pre_tool_use": {
        "claude-code-cli": "PreToolUse",
        "codex": "PreToolUse",
        "gemini-cli": "BeforeTool",
        "antigravity": "PreToolUse",
    },
    "post_tool_use": {
        "claude-code-cli": "PostToolUse",
        "codex": "PostToolUse",
        "gemini-cli": "AfterTool",
        "antigravity": "PostToolUse",
    },
    "stop": {
        "claude-code-cli": "Stop",
        "codex": "Stop",
        "gemini-cli": "AfterAgent",
        "antigravity": "Stop",
    },
    "session_end": {
        "claude-code-cli": "SessionEnd",
        "codex": "SessionEnd",
        "gemini-cli": "SessionEnd",
    },
}

#: Limits (SPEC-710 "Data model"). The briefing budget's range keeps under
#: Claude Code's 10,000 characters of hook context and Codex's ~2,500 tokens.
RULE_TEXT_MAX: Final = 1000
TRIGGER_MAX: Final = 200
REASON_MAX: Final = 1000
AGENT_TEXT_MAX: Final = 8000
HOOK_COMMAND_MAX: Final = 2000
BRIEFING_MIN: Final = 1000
BRIEFING_MAX: Final = 9000
BRIEFING_DEFAULT: Final = 6000
HISTORY_MAX: Final = 100

#: The block markers in instruction files (SPEC-710 "Agent files"); the
#: ``palaia`` program writes the same lines.
BLOCK_BEGIN: Final = (
    "<!-- palaia:begin — managed by palaia (Agent rules). Edit it there; "
    "changes here are reported, not kept. -->"
)
BLOCK_END: Final = "<!-- palaia:end -->"
#: What no rule, agent text or hook may contain: the markers themselves.
MARKER_RE: Final = re.compile(r"palaia:(begin|end)", re.IGNORECASE)
#: Control characters other than tab and newline.
CONTROL_RE: Final = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

ProjectId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,47}$")]

RuleKind = Literal["always", "situational"]
ChangeKind = Literal["created", "edited", "removed", "restored"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Stamp(_Model):
    """When and by whom: ``owner`` (dashboard sign-in, the account's name),
    ``admin-tool`` (an AI app with ``hub:admin``), ``import:…``."""

    at: str
    by: str


class Version(_Model):
    """One past version of an item: what it was, and how it came to be."""

    version: int
    at: str
    by: str
    change: ChangeKind
    #: For a restore: which version it brought back.
    restored_from: int | None = None
    snapshot: dict[str, Any]


class Rule(_Model):
    id: str
    text: str
    kind: RuleKind = "always"
    when: str | None = None
    recall: str | None = None
    project: str | None = None
    apps: list[str] = Field(default_factory=list)
    overrides: list[str] = Field(default_factory=list)
    reason: str = ""
    review_by: date | None = None
    enabled: bool = True
    removed: bool = False
    order: int = 0
    version: int = 1
    created: Stamp
    updated: Stamp
    history: list[Version] = Field(default_factory=list)


#: The fields of a rule a version keeps (everything a person decides).
RULE_FIELDS: Final[tuple[str, ...]] = (
    "text",
    "kind",
    "when",
    "recall",
    "project",
    "apps",
    "overrides",
    "reason",
    "review_by",
    "enabled",
    "removed",
    "order",
)


class AgentText(_Model):
    """Free Markdown for the instruction files (#522): global or a project's."""

    body: str = ""
    version: int = 0
    updated: Stamp | None = None
    history: list[Version] = Field(default_factory=list)


class Project(_Model):
    id: str
    name: str
    remotes: list[str] = Field(default_factory=list)
    paths: list[str] = Field(default_factory=list)
    text: AgentText = Field(default_factory=AgentText)
    version: int = 1
    created: Stamp
    updated: Stamp
    history: list[Version] = Field(default_factory=list)


PROJECT_FIELDS: Final[tuple[str, ...]] = ("name", "remotes", "paths")


class Hook(_Model):
    id: str
    name: str
    event: HookEvent
    matcher: str = ""
    command: str
    timeout_s: int = 30
    apps: list[str]
    enabled: bool = True
    removed: bool = False
    version: int = 1
    #: sha256 over event, matcher, command and timeout: what a computer
    #: approves (SPEC-710 "Hooks").
    sha: str
    created: Stamp
    updated: Stamp
    history: list[Version] = Field(default_factory=list)


HOOK_FIELDS: Final[tuple[str, ...]] = (
    "name",
    "event",
    "matcher",
    "command",
    "timeout_s",
    "apps",
    "enabled",
    "removed",
)


class Settings(_Model):
    briefing_max_chars: int = BRIEFING_DEFAULT
    #: The general rules as a short digest in every connection's server
    #: instructions (SPEC-710 "Briefing").
    instructions_digest: bool = True


class DeviceEntry(_Model):
    """What a computer last reported, and whether the owner stopped it."""

    stopped: bool = False
    report: dict[str, Any] | None = None
    reported_at: str | None = None


class AgentRulesDoc(_Model):
    schema_version: Literal[1] = 1
    revision: int = 0
    settings: Settings = Field(default_factory=Settings)
    rules: list[Rule] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    global_text: AgentText = Field(default_factory=AgentText)
    hooks: list[Hook] = Field(default_factory=list)
    devices: dict[str, DeviceEntry] = Field(default_factory=dict)

    def rule(self, rule_id: str) -> Rule | None:
        return next((r for r in self.rules if r.id == rule_id), None)

    def project(self, project_id: str) -> Project | None:
        return next((p for p in self.projects if p.id == project_id), None)

    def hook(self, hook_id: str) -> Hook | None:
        return next((h for h in self.hooks if h.id == hook_id), None)

    def live_rules(self) -> list[Rule]:
        return [r for r in self.rules if r.enabled and not r.removed]


def rule_level(rule: Rule) -> int:
    """1 global for all apps, 2 global for some, 3 project for all, 4 project
    for some (SPEC-710 "Fixed design points": precedence)."""
    return 1 + (1 if rule.apps else 0) + (2 if rule.project else 0)


_SCHEME_RE: Final = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)
_SCP_RE: Final = re.compile(r"^(?:[^@/\s]+@)?([^:/\s]+):(?!//)(.+)$")


def normalize_remote(remote: str) -> str:
    """``https://user@GitHub.com:443/owner/repo.git`` → ``github.com/owner/repo``.

    Lower-case host, no scheme, user or port, no trailing ``/`` or ``.git``;
    ``git@host:owner/repo`` → ``host/owner/repo``. The ``palaia`` program
    normalises the same way. Returns ``""`` for anything without a path.
    """
    text = remote.strip()
    if not text:
        return ""
    if _SCHEME_RE.match(text):
        text = _SCHEME_RE.sub("", text, count=1)
        host, _, path = text.partition("/")
        host = host.rsplit("@", 1)[-1]
    elif (scp := _SCP_RE.match(text)) is not None:
        host, path = scp.group(1), scp.group(2)
    else:
        host, _, path = text.partition("/")
        host = host.rsplit("@", 1)[-1]
    host = host.split(":", 1)[0].lower()
    path = path.strip("/")
    if path.endswith(".git"):
        path = path[: -len(".git")]
    path = path.strip("/")
    if not host or not path:
        return ""
    return f"{host}/{path}"


__all__ = [
    "AGENT_TEXT_MAX",
    "APPS",
    "APP_NAMES",
    "BLOCK_BEGIN",
    "BLOCK_END",
    "BRIEFING_DEFAULT",
    "BRIEFING_MAX",
    "BRIEFING_MIN",
    "CONTROL_RE",
    "HISTORY_MAX",
    "HOOK_APPS",
    "HOOK_COMMAND_MAX",
    "HOOK_EVENTS",
    "HOOK_EVENT_NAMES",
    "HOOK_FIELDS",
    "MARKER_RE",
    "PROJECT_FIELDS",
    "REASON_MAX",
    "RULE_FIELDS",
    "RULE_TEXT_MAX",
    "TRIGGER_MAX",
    "AgentRulesDoc",
    "AgentText",
    "DeviceEntry",
    "Hook",
    "HookEvent",
    "Project",
    "ProjectId",
    "Rule",
    "RuleKind",
    "Settings",
    "Stamp",
    "Version",
    "normalize_remote",
    "rule_level",
]
