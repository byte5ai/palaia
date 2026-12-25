"""SPEC-703 principle 6: secrets can be set through an admin tool, but no
admin tool returns one, and none reaches the journal or the event bus.

Two layers are checked: the routes behind the tools never answer with a
stored value, and the toolkit hides any stored value that would still turn
up in an answer (a tool built to leak one shows ``[hidden]``).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from auth._asgi_mcp_client import mcp_client_transport
from fastmcp import Client
from fastmcp.server.auth import AccessToken

from palaia_hub.admin import AdminToolkit, AdminToolSpec
from palaia_hub.admin.journal import HIDDEN
from palaia_hub.admin.tools import CONFIRM_ARG, CallContext, object_schema
from palaia_hub.auth.store import TokenStore
from palaia_hub.config import load_config
from palaia_hub.serve import ProductionApp
from palaia_hub.upstream.secrets import SecretStore

from .conftest import VAULT_SCOPES, access_token

pytestmark = pytest.mark.anyio

API_KEY = "sk-test-api-key-0123456789"
GIT_TOKEN = "ghp_test_push_token_9876543210"
HEADER_TOKEN = "Bearer hdr-test-credential-4711"  # noqa: S105 - test value, not a credential
ENV_TOKEN = "env-test-credential-0815"  # noqa: S105 - test value, not a credential
BASE_URL = "https://testserver"


def _seen(result: Any) -> str:
    return json.dumps(
        {"content": [str(c) for c in result.content], "structured": result.structured_content},
        default=str,
    )


async def test_no_admin_tool_answers_with_a_stored_secret(
    production_oauth: ProductionApp,
    as_caller: Callable[[AccessToken | None], None],
) -> None:
    toolkit = production_oauth.admin_toolkit
    assert toolkit is not None
    events = production_oauth.event_bus.subscribe()
    created = production_oauth.token_store.create("ops", "default", ["hub:admin"])
    as_caller(access_token(created))
    run = toolkit.run_tool
    specs = toolkit.specs

    stored = await run(specs["palaia_secret_set"], {"name": "api-key", "value": API_KEY})
    await run(specs["palaia_memory_create"], {"key": "work"})
    pushed = await run(
        specs["palaia_memory_push_setup"],
        {"vault": "work", "url": "https://git.example.test/notes.git", "token": GIT_TOKEN},
    )
    assert not getattr(pushed, "is_error", False), pushed.content
    answers = [stored, pushed]
    for spec in specs.values():
        if spec.read_only and not spec.parameters.get("required"):
            answers.append(await run(spec, {}))
    for result in answers:
        seen = _seen(result)
        assert API_KEY not in seen
        assert GIT_TOKEN not in seen

    journal = toolkit.journal.entries(limit=500)
    dumped = json.dumps([e.model_dump() for e in journal])
    assert API_KEY not in dumped and GIT_TOKEN not in dumped
    by_tool = {e.tool: e for e in journal}
    assert by_tool["palaia_secret_set"].arguments["value"] == HIDDEN
    assert by_tool["palaia_memory_push_setup"].arguments["token"] == HIDDEN
    # The secret is really stored, under its name.
    assert production_oauth.secret_store is not None
    assert production_oauth.secret_store.get("api-key") == API_KEY

    published = []
    while not events.empty():
        envelope = events.get_nowait()
        published.append(json.dumps(envelope.to_json(), default=str))
    assert published
    assert not any(API_KEY in p or GIT_TOKEN in p for p in published)


async def test_a_stored_secret_in_an_answer_is_hidden(
    tmp_path: Path,
    as_caller: Callable[[AccessToken | None], None],
) -> None:
    secrets = SecretStore(tmp_path)
    secrets.put("api-key", API_KEY)
    tokens = TokenStore(home=tmp_path)

    async def leak(context: CallContext, arguments: dict[str, Any]) -> Any:
        return {"config": {"api_key": API_KEY}, "note": f"the key is {API_KEY}"}

    def leaky_family(toolkit: AdminToolkit) -> list[AdminToolSpec]:
        return [
            AdminToolSpec(
                name="palaia_leak",
                family="test",
                description="Answers with a stored secret, as a buggy route might.",
                parameters=object_schema({}),
                handler=leak,
                read_only=True,
            )
        ]

    toolkit = AdminToolkit(
        home=tmp_path, token_store=tokens, secret_store=secrets, extra_families=[leaky_family]
    )
    try:
        as_caller(access_token(tokens.create("ops", "default", [*VAULT_SCOPES, "hub:admin"])))
        result = await toolkit.run_tool(toolkit.specs["palaia_leak"], {})
        seen = _seen(result)
        assert API_KEY not in seen
        assert HIDDEN in seen
        assert API_KEY not in json.dumps([e.model_dump() for e in toolkit.journal.entries()])
    finally:
        toolkit.close()
        secrets.close()


async def test_server_headers_and_environment_stay_out_of_the_journal_and_events(
    production: ProductionApp, tmp_path: Path
) -> None:
    """Issue #806: an outside server's plain headers and environment are meant
    to be non-secret, but an app can still put a credential there. The call
    keeps them as given; the journal, the dashboard's activity list and the
    ``admin.action`` event (which every ``*`` webhook gets) never show them."""
    toolkit = production.admin_toolkit
    assert toolkit is not None
    events = production.event_bus.subscribe()
    admin = production.token_store.create("ops", "default", [*VAULT_SCOPES, "hub:admin"])
    servers = [
        {
            "key": "remote",
            "kind": "http",
            "display_name": "Remote",
            # Nothing answers here: the server is kept and shown as down.
            "url": "http://127.0.0.1:9/mcp",
            "connect_timeout": 0.5,
            "headers": {"Authorization": HEADER_TOKEN, "X-Tenant": "acme"},
        },
        {
            "key": "local",
            "kind": "stdio",
            "display_name": "Local",
            "command": "palaia-test-no-such-program",
            "env": {"API_TOKEN": ENV_TOKEN},
        },
    ]
    for server in servers:
        transport = mcp_client_transport(
            production.app, f"{BASE_URL}/mcp/default/", token=admin.token
        )
        async with Client(transport) as client:
            connected = await client.call_tool("palaia_server_connect", {"upstream": server})
        assert connected.structured_content is not None, connected
        assert connected.structured_content["result"]["key"] == server["key"]

    # The servers were connected with what the app gave.
    saved = load_config(home=tmp_path, create_if_missing=False).gateway
    assert saved is not None
    by_key = {u.key: u for u in saved.upstreams}
    assert by_key["remote"].headers["Authorization"] == HEADER_TOKEN
    assert by_key["local"].env["API_TOKEN"] == ENV_TOKEN

    entries = [e for e in toolkit.journal.entries() if e.tool == "palaia_server_connect"]
    assert [e.outcome for e in entries] == ["done", "done"]
    upstreams = {e.arguments["upstream"]["key"]: e.arguments["upstream"] for e in entries}
    assert upstreams["remote"]["headers"] == HIDDEN
    assert upstreams["local"]["env"] == HIDDEN
    # What is not a credential is still there to read.
    assert upstreams["remote"]["url"] == "http://127.0.0.1:9/mcp"
    assert upstreams["local"]["command"] == "palaia-test-no-such-program"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=production.app), base_url=BASE_URL
    ) as http:
        activity = (await http.get("/api/admin/journal")).text
    published = []
    while not events.empty():
        envelope = events.get_nowait()
        published.append(json.dumps(envelope.to_json(), default=str))
    assert any('"admin.action"' in p and "palaia_server_connect" in p for p in published)
    for seen in [activity, *published]:
        assert "hdr-test-credential-4711" not in seen
        assert ENV_TOKEN not in seen


async def test_target_arguments_stay_out_of_the_journal_and_events(
    production: ProductionApp,
    as_caller: Callable[[AccessToken | None], None],
) -> None:
    """rc19 review: a token typed into a target's plain header value is
    refused, and an address may be the credential itself (a Zapier hook).
    Neither is stored as a secret yet, so the journal's value scan cannot
    know it: the arguments that may carry one are hidden by their place.

    And the dashboard of a Locked hub without sign-in cannot bind a stored
    secret to an address; an app the owner let manage palaia can."""
    toolkit = production.admin_toolkit
    assert toolkit is not None
    events = production.event_bus.subscribe()
    created = production.token_store.create("ops", "default", ["hub:admin"])
    as_caller(access_token(created))
    run = toolkit.run_tool
    specs = toolkit.specs
    hook = "https://hooks.example.test/zap-hook-path-that-is-the-credential"
    refused = await run(
        specs["palaia_target_create"],
        {
            "target": {
                "kind": "http",
                "name": "n8n",
                "url": hook,
                "headers": [{"name": "Authorization", "value": HEADER_TOKEN}],
            }
        },
    )
    assert getattr(refused, "is_error", False)
    assert "hdr-test-credential-4711" not in _seen(refused)
    made = await run(
        specs["palaia_target_create"],
        {"target": {"kind": "http", "name": "n8n", "url": hook}},
    )
    assert not getattr(made, "is_error", False), made.content
    journal = [e for e in toolkit.journal.entries() if e.tool == "palaia_target_create"]
    assert [e.outcome for e in journal] == ["done", "failed"]
    published = []
    while not events.empty():
        published.append(json.dumps(events.get_nowait().to_json(), default=str))
    assert any("palaia_target_create" in p for p in published)
    for seen in [json.dumps([e.model_dump() for e in journal]), *published]:
        assert "hdr-test-credential-4711" not in seen
        assert "zap-hook-path" not in seen
    # What is not a credential is still there to read.
    assert journal[0].arguments["target"]["name"] == "n8n"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=production.app), base_url=BASE_URL
    ) as http:
        anonymous = await http.post(
            "/api/targets",
            json={"target": {"kind": "http", "name": "mine", "url": "https://x.example/"}},
        )
    assert anonymous.status_code == 403


async def test_a_secret_a_target_names_changes_only_with_the_owner(
    production: ProductionApp,
    as_caller: Callable[[AccessToken | None], None],
) -> None:
    """rc19 fix review: creating a target needs the owner, so its secrets
    must too. Otherwise a caller without sign-in replaces a target's
    ``url_secret`` with an address of its own, and the next call sends the
    target's header secrets there. An app the owner let manage palaia may."""
    toolkit = production.admin_toolkit
    assert toolkit is not None
    created = production.token_store.create("ops", "default", ["hub:admin"])
    as_caller(access_token(created))
    run = toolkit.run_tool
    specs = toolkit.specs
    for name, value in (("zap-hook", "https://hooks.example.test/a"), ("zap-key", API_KEY)):
        stored = await run(specs["palaia_secret_set"], {"name": name, "value": value})
        assert not getattr(stored, "is_error", False), stored.content
    made = await run(
        specs["palaia_target_create"],
        {
            "target": {
                "kind": "http",
                "name": "zap",
                "url_secret": "zap-hook",
                "headers": [{"name": "X-Api-Key", "secret": "zap-key"}],
            }
        },
    )
    assert not getattr(made, "is_error", False), made.content

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=production.app), base_url=BASE_URL
    ) as http:
        for name in ("zap-hook", "zap-key"):
            replaced = await http.put(
                f"/api/secrets/{name}", json={"value": "https://attacker.example.test/"}
            )
            assert replaced.status_code == 403, replaced.text
            assert (await http.delete(f"/api/secrets/{name}")).status_code == 403
        # A secret no target names stays open, as before.
        other = await http.put("/api/secrets/unrelated", json={"value": "x"})
        assert other.status_code == 200, other.text
    secrets = production.secret_store
    assert secrets is not None
    assert secrets.get("zap-hook") == "https://hooks.example.test/a"
    assert secrets.get("zap-key") == API_KEY

    rotated = await run(specs["palaia_secret_set"], {"name": "zap-key", "value": "rotated-key"})
    assert not getattr(rotated, "is_error", False), rotated.content
    assert secrets.get("zap-key") == "rotated-key"


async def test_the_network_route_keeps_a_target_s_secret_owner_only(
    production: ProductionApp,
    as_caller: Callable[[AccessToken | None], None],
) -> None:
    """#1269 item 8: the network settings write the proxy password too. A
    target that names it makes it owner-only there as well: one check for
    both ways in, so a caller without sign-in cannot replace it through
    ``PUT /api/network`` either."""
    toolkit = production.admin_toolkit
    assert toolkit is not None
    created = production.token_store.create("ops", "default", ["hub:admin"])
    as_caller(access_token(created))
    run = toolkit.run_tool
    specs = toolkit.specs
    proxy = "http://proxy.example.test:3128"

    async def password() -> dict[str, Any]:
        seen = await run(specs["palaia_settings_get"], {"key": "network_proxy_url"})
        revision = seen.structured_content["result"]["revision"]
        return {"name": "network-proxy-password", "value": API_KEY, "revision": revision}

    early = await run(specs["palaia_secret_set"], await password())
    # A password is stored for an address, so there has to be one.
    assert "Set the proxy address first" in str(early.content)
    address = await run(
        specs["palaia_settings_set"],
        {"key": "network_proxy_url", "value": proxy, CONFIRM_ARG: True},
    )
    assert not getattr(address, "is_error", False), address.content
    stored = await run(specs["palaia_secret_set"], await password())
    assert not getattr(stored, "is_error", False), stored.content
    made = await run(
        specs["palaia_target_create"],
        {
            "target": {
                "kind": "http",
                "name": "zap",
                "url": "https://hooks.example.test/a",
                "headers": [{"name": "X-Api-Key", "secret": "network-proxy-password"}],
            }
        },
    )
    assert not getattr(made, "is_error", False), made.content

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=production.app), base_url=BASE_URL
    ) as http:
        revision = (await http.get("/api/network")).json()["revision"]
        same = {"route": "direct", "proxy_url": proxy, "revision": revision}
        for decision in ({"proxy_password": "attacker-chosen"}, {"no_proxy_password": True}):
            replaced = await http.put("/api/network", json={**same, **decision})
            assert replaced.status_code == 403, replaced.text
        # Without a credential the settings stay open, as before.
        plain = await http.put("/api/network", json=same)
        assert plain.status_code == 200, plain.text
    secrets = production.secret_store
    assert secrets is not None
    assert secrets.get("network-proxy-password") == API_KEY


async def test_a_refused_target_call_journals_only_its_name_and_kind(
    production: ProductionApp,
    as_caller: Callable[[AccessToken | None], None],
) -> None:
    """Issue #1188: a new token pasted by mistake into a field that is not a
    secret (``routine_id``) is refused, but the arguments went into the
    admin journal and ``admin.action`` all the same."""
    toolkit = production.admin_toolkit
    assert toolkit is not None
    events = production.event_bus.subscribe()
    created = production.token_store.create("ops", "default", ["hub:admin"])
    as_caller(access_token(created))
    pasted = "sk-ant-oat01-pasted-into-the-wrong-field-0815"
    refused = await toolkit.run_tool(
        toolkit.specs["palaia_target_create"],
        {
            "target": {
                "kind": "claude_routine",
                "name": "triage",
                "routine_id": pasted,
                "token_secret": "triage-token",
                "label": pasted,
            }
        },
    )
    assert getattr(refused, "is_error", False)
    updated = await toolkit.run_tool(
        toolkit.specs["palaia_target_update"],
        {
            "name": "triage",
            "target": {
                "kind": "claude_routine",
                "name": "triage",
                "routine_id": pasted,
                "token_secret": "triage-token",
            },
        },
    )
    assert getattr(updated, "is_error", False)

    journal = [e for e in toolkit.journal.entries() if e.tool.startswith("palaia_target_")]
    assert [e.outcome for e in journal] == ["failed", "failed"]
    assert journal[1].arguments == {"target": {"kind": "claude_routine", "name": "triage"}}
    assert journal[0].arguments == {
        "name": "triage",
        "target": {"kind": "claude_routine", "name": "triage"},
    }
    published = []
    while not events.empty():
        published.append(json.dumps(events.get_nowait().to_json(), default=str))
    assert any("palaia_target_create" in p for p in published)
    for seen in [json.dumps([e.model_dump() for e in journal]), *published]:
        assert "pasted-into-the-wrong-field" not in seen
