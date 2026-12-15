"""palaia agents (SPEC-704): scheduled, Telegram-addressable agents on the
palaia server, set up over MCP.

An agent is a definition (:mod:`.models`, stored by :mod:`.store`) whose
runs the :class:`~.service.AgentService` starts from its triggers and runs
through SPEC-701's model runners on a gateway profile of its own
(:mod:`.profile`), guarded per run (:mod:`.runtime`). An agent never
manages palaia: its profile carries no admin tool and its token no
``hub:admin``.
"""

from __future__ import annotations

from .api import build_agents_router
from .models import AgentDefinition, AgentSpec, RunRecord
from .service import AgentService
from .store import AgentError, AgentJournal, AgentStore

__all__ = [
    "AgentDefinition",
    "AgentError",
    "AgentJournal",
    "AgentService",
    "AgentSpec",
    "AgentStore",
    "RunRecord",
    "build_agents_router",
]
