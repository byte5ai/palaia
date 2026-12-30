"""ChatGPT workspace agents (issue #1103).

As OpenAI documents it (developers.openai.com/workspace-agents/trigger-runs
and .../authentication, read 2026-12-17): ``POST https://api.chatgpt.com/v1/
workspace_agents/{agtch_id}/trigger`` with ``Authorization: Bearer`` and a
workspace agent access token (ChatGPT Admin, Access tokens, scope
"Workspace Agents"), body ``{"input": ..., "conversation_key": ...}``; the
same ``conversation_key`` continues the same agent conversation. An
``Idempotency-Key`` header makes a retry return the original outcome
without queueing twice, so palaia retries freely. ``OpenAI-Beta:
workspace_agent_runs=v1`` adds the run id to the ``202`` answer. The API
returns no answer of the agent ("The agent's response cannot currently be
retrieved through the API"). Business and Enterprise workspaces; an admin
enables workspace agents and personal access tokens. No rate limit and no
length limit for ``input`` are documented.
"""

from __future__ import annotations

import re

from ..framing import Forward, frame
from ..models import ChatGptWorkspaceAgentTarget, KindInfo
from ..texts import T
from .base import CallContext, CallOutcome, check_status, json_body, send

CHATGPT_BASE = "https://api.chatgpt.com"
RUNS_BETA = "workspace_agent_runs=v1"
_TIMEOUT = 30.0
_UNSAFE = re.compile(r"[^A-Za-z0-9._:/@-]")


def conversation_key(target: ChatGptWorkspaceAgentTarget, forward: Forward) -> str | None:
    """The ``conversation_key`` for this call, or ``None`` for a new one."""
    if target.conversation == "fixed":
        return target.conversation_key
    if target.conversation == "new":
        return None
    return ("palaia:" + _UNSAFE.sub("_", forward.conversation))[:200]


class ChatGptWorkspaceAgentAdapter:
    info = KindInfo(
        kind="chatgpt_workspace_agent",
        can_reply=False,
        retry="safe",
        new_run_per_call=False,
    )

    async def call(self, forward: Forward, context: CallContext) -> CallOutcome:
        target = context.target
        assert isinstance(target, ChatGptWorkspaceAgentTarget)
        base = context.base_urls.get("chatgpt_workspace_agent", CHATGPT_BASE).rstrip("/")
        host = "api.chatgpt.com"
        body: dict[str, str] = {"input": frame(forward)}
        key = conversation_key(target, forward)
        if key is not None:
            body["conversation_key"] = key
        response = await send(
            context.client(False),
            "POST",
            f"{base}/v1/workspace_agents/{target.trigger_id}/trigger",
            host=host,
            timeout=_TIMEOUT,
            headers={
                "Authorization": f"Bearer {context.secret(target.token_secret)}",
                "Idempotency-Key": forward.call_id,
                "OpenAI-Beta": RUNS_BETA,
                "Content-Type": "application/json",
            },
            json=body,
        )
        check_status(response, host=host)
        data = json_body(response)
        run = data.get("agent_trigger_run_id")
        url = data.get("conversation_url")
        return CallOutcome(
            detail=T.later("chatgpt_queued", run=f" ({run})" if isinstance(run, str) else ""),
            link=url if isinstance(url, str) else None,
        )


__all__ = ["CHATGPT_BASE", "RUNS_BETA", "ChatGptWorkspaceAgentAdapter", "conversation_key"]
