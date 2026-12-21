"""How messages to an agent's messenger handle reach its runs (rc19 review).

The agent service runs against the real directory and messenger (their
SQLite stores in a temporary folder); only the model is scripted. Each test
names what it holds:

* a long subject without a body reaches the model whole (#1148).
"""

from __future__ import annotations

from palaia_hub.agents.messenger import Taken
from palaia_hub.agents.models import AgentDefinition
from palaia_hub.agents.prompt import RunTrigger, build_prompt
from palaia_hub.agents.service import _messenger_input

from .conftest import spec


def test_a_long_subject_without_a_body_reaches_the_model_whole() -> None:
    subject = ("Please look at the tender list for the north region and " * 4)[:180]
    subject += " Is it open?"
    assert len(subject) <= 200  # the messenger's own cap
    item = Taken(
        id="e" * 32, sender="brave-otter-1234", type="question", subject=subject, body="", refs=()
    )
    prompt = build_prompt(
        _definition(),
        RunTrigger(kind="message", detail="messenger", inputs=[_messenger_input(item)]),
    )
    assert subject in prompt
    assert "Is it open?" in prompt
    # The source still names the envelope and its writer, for the answer.
    assert f'source="messenger message {"e" * 32} from brave-otter-1234 _question_"' in prompt


def _definition() -> AgentDefinition:
    return AgentDefinition.model_validate(
        {
            **spec(tools={"memory": "watch", "messenger": True}).model_dump(),
            "name": "watcher",
            "created_at": "2026-12-01T00:00:00Z",
            "updated_at": "2026-12-01T00:00:00Z",
        }
    )
