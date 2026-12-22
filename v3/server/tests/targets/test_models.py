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


def test_a_header_name_with_a_trailing_newline_is_refused() -> None:
    """Issue #1161: ``re.match`` with ``$`` accepted ``"Authorization\\n"``,
    which also slipped past the credential-header check."""
    for header in (
        {"name": "Authorization\n", "value": "Bearer abc"},
        {"name": "X-Trace\n", "value": "1"},
    ):
        with pytest.raises(ValidationError, match="header name is not valid"):
            parse_target(
                {"kind": "http", "name": "x", "url": "https://example.com/", "headers": [header]}
            )


@pytest.mark.parametrize(
    "header",
    [
        {"name": "X-Trace", "value": "1\r\nX-Injected: yes"},
        {"name": "X-Trace", "value": "a\x00b"},
        {"name": "Authorization", "secret": "tok", "prefix": "Bearer\n"},
    ],
)
def test_control_characters_in_a_header_are_refused_when_saved(header: dict[str, str]) -> None:
    """Issue #1161: they were only refused when the request was sent."""
    with pytest.raises(ValidationError, match="control character"):
        parse_target(
            {"kind": "http", "name": "x", "url": "https://example.com/", "headers": [header]}
        )


def test_control_characters_in_the_content_type_are_refused_when_saved() -> None:
    with pytest.raises(ValidationError, match="control character"):
        parse_target(
            {
                "kind": "http",
                "name": "x",
                "url": "https://example.com/",
                "content_type": "application/json\r\nX-Injected: yes",
            }
        )
    # A tab is allowed in a field value.
    target = parse_target(
        {
            "kind": "http",
            "name": "x",
            "url": "https://example.com/",
            "headers": [{"name": "X-Trace", "value": "a\tb"}],
        }
    )
    assert target.headers[0].value == "a\tb"


@pytest.mark.parametrize(
    "url",
    [
        "https://user:pass@hooks.example.com/hook",
        "https://token@hooks.example.com/hook",
        "https://hooks.example.com/hook?token=abc",
        "https://hooks.example.com/hook?a=1&API_KEY=abc",
        "https://hooks.example.com/hook?access_token=abc",
    ],
)
def test_a_plain_address_carrying_a_credential_is_refused(url: str) -> None:
    """Issue #1157: the plain ``url`` is written to ``targets.yaml`` and
    shown in the target list; a credential belongs in ``url_secret``."""
    with pytest.raises(ValidationError, match="url_secret"):
        parse_target({"kind": "http", "name": "x", "url": url})


@pytest.mark.parametrize(
    "url",
    [
        "https://[::1/hook?token=abc",
        "https://hooks.example.com]/hook?token=abc",
        "https://hooks.example.com:99999/hook",
        "https://hooks.example.com:port/hook",
        "https://hooks.example.com\\@evil.example/hook",
        "https://hooks.example.com/ho ok",
    ],
)
def test_an_address_that_does_not_parse_cleanly_is_refused(url: str) -> None:
    """Issue #1269 item 6: an address the parser raised on counted as one
    without a credential, so ``https://[::1/hook?token=abc`` was saved and
    shown with its token. An address that does not parse cleanly is refused,
    as one carrying a credential where its text shows one."""
    with pytest.raises(ValidationError, match="not usable|url_secret"):
        parse_target({"kind": "http", "name": "x", "url": url})


def test_a_plain_address_without_a_credential_is_kept() -> None:
    target = parse_target(
        {"kind": "http", "name": "x", "url": "https://hooks.example.com/hook?team=ops&id=7"}
    )
    assert target.url == "https://hooks.example.com/hook?team=ops&id=7"


def test_a_change_whose_file_write_fails_does_not_apply(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Issue #1162: the in-memory records changed before ``targets.yaml``
    was written, so a failed write still applied in the running hub."""
    import palaia_hub.targets.store as store_module

    store = TargetStore(tmp_path)
    store.create(parse_target({"kind": "http", "name": "hook", "url": "https://old.example/"}))

    def broken(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise OSError("disk full")

    monkeypatch.setattr(store_module, "atomic_write_text", broken)
    with pytest.raises(OSError):
        store.replace(
            "hook", parse_target({"kind": "http", "name": "hook", "url": "https://new.example/"})
        )
    with pytest.raises(OSError):
        store.set_enabled("hook", False)
    with pytest.raises(OSError):
        store.delete("hook")
    with pytest.raises(OSError):
        store.create(parse_target({"kind": "http", "name": "two", "url": "https://two.example/"}))

    current = store.require("hook")
    assert current.url == "https://old.example/"  # type: ignore[union-attr]
    assert current.enabled
    assert store.get("two") is None
    assert [r.name for r in TargetStore(tmp_path).records()] == ["hook"]
