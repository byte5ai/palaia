"""Issue #1103: what a target record accepts, and what it refuses."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from palaia_hub.targets.store import TargetStore, parse_target


def test_a_credential_header_takes_its_value_from_the_secret_store_only() -> None:
    with pytest.raises(ValidationError, match="must come from the secret store"):
        parse_target(
            {
                "kind": "http",
                "name": "n8n",
                "url": "https://n8n.example.com/webhook/x",
                "headers": [{"name": "Authorization", "value": "Bearer abc"}],
            }
        )
    target = parse_target(
        {
            "kind": "http",
            "name": "n8n",
            "url": "https://n8n.example.com/webhook/x",
            "headers": [{"name": "Authorization", "secret": "n8n-token", "prefix": "Bearer "}],
        }
    )
    assert target.secret_names() == {"n8n-token"}


@pytest.mark.parametrize("header", ["Idempotency-Key", "Host", "Content-Type"])
def test_headers_palaia_sets_itself_are_refused(header: str) -> None:
    with pytest.raises(ValidationError, match="sets the header"):
        parse_target(
            {
                "kind": "http",
                "name": "x",
                "url": "https://example.com/",
                "headers": [{"name": header, "value": "v"}],
            }
        )


def test_an_http_target_names_an_address_or_its_secret_exactly_once() -> None:
    with pytest.raises(ValidationError, match="either an address"):
        parse_target({"kind": "http", "name": "x"})
    with pytest.raises(ValidationError, match="either an address"):
        parse_target(
            {"kind": "http", "name": "x", "url": "https://example.com/", "url_secret": "hook"}
        )
    with pytest.raises(ValidationError, match="address is not usable"):
        parse_target({"kind": "http", "name": "x", "url": "ftp://example.com/"})
    hook = parse_target({"kind": "http", "name": "zap", "url_secret": "zapier-hook"})
    assert hook.secret_names() == {"zapier-hook"}


def test_a_pasted_routine_fire_address_is_reduced_to_its_id() -> None:
    target = parse_target(
        {
            "kind": "claude_routine",
            "name": "triage",
            "routine_id": "https://api.anthropic.com/v1/claude_code/routines/trig_01ABC/fire",
            "token_secret": "triage-token",
        }
    )
    assert target.routine_id == "trig_01ABC"  # type: ignore[union-attr]
    with pytest.raises(ValidationError, match="not a routine id"):
        parse_target(
            {"kind": "claude_routine", "name": "t", "routine_id": "abc", "token_secret": "s"}
        )


def test_a_fixed_managed_agents_session_needs_its_id_and_only_then() -> None:
    base = {
        "kind": "claude_managed_agent",
        "name": "ops",
        "api_key_secret": "anthropic",
        "agent_id": "agent_011abc",
        "environment_id": "env_011abc",
    }
    with pytest.raises(ValidationError, match="needs the session id"):
        parse_target({**base, "session": "fixed"})
    with pytest.raises(ValidationError, match="only used with"):
        parse_target({**base, "session": "new", "session_id": "sesn_01x"})
    fixed = parse_target({**base, "session": "fixed", "session_id": "sesn_01x"})
    assert fixed.session_id == "sesn_01x"  # type: ignore[union-attr]
    with pytest.raises(ValidationError, match="not a Managed Agents agent id"):
        parse_target({**base, "agent_id": "nope"})


def test_a_pasted_workspace_agent_trigger_address_is_reduced_to_its_id() -> None:
    target = parse_target(
        {
            "kind": "chatgpt_workspace_agent",
            "name": "gpt",
            "trigger_id": "https://api.chatgpt.com/v1/workspace_agents/agtch_123/trigger",
            "token_secret": "chatgpt",
        }
    )
    assert target.trigger_id == "agtch_123"  # type: ignore[union-attr]


def test_the_store_keeps_secret_names_only_and_survives_a_restart(tmp_path) -> None:  # type: ignore[no-untyped-def]
    store = TargetStore(tmp_path)
    store.create(
        parse_target(
            {
                "kind": "claude_routine",
                "name": "triage",
                "routine_id": "trig_01ABC",
                "token_secret": "triage-token",
            }
        )
    )
    text = (tmp_path / "targets.yaml").read_text(encoding="utf-8")
    assert "triage-token" in text and "sk-ant" not in text
    again = TargetStore(tmp_path)
    assert again.require("triage").kind == "claude_routine"
    assert again.secret_names() == {"triage-token"}
    assert (tmp_path / "targets.yaml").stat().st_mode & 0o077 == 0
