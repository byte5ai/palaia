"""The registry of target kinds: ``kind`` -> adapter (issue #1103).

Adding a way to reach an agent is one model in
:mod:`palaia_hub.targets.models` and one entry here.
"""

from __future__ import annotations

from .anthropic import ClaudeManagedAgentAdapter, ClaudeRoutineAdapter
from .base import Adapter, CallContext, CallFailed, CallOutcome
from .http import HttpAdapter
from .openai import ChatGptWorkspaceAgentAdapter

ADAPTERS: dict[str, Adapter] = {
    "http": HttpAdapter(),
    "claude_routine": ClaudeRoutineAdapter(),
    "claude_managed_agent": ClaudeManagedAgentAdapter(),
    "chatgpt_workspace_agent": ChatGptWorkspaceAgentAdapter(),
}

__all__ = ["ADAPTERS", "Adapter", "CallContext", "CallFailed", "CallOutcome"]
