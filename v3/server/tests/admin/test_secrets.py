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

import pytest
from fastmcp.server.auth import AccessToken

from palaia_hub.admin import AdminToolkit, AdminToolSpec
from palaia_hub.admin.journal import HIDDEN
from palaia_hub.admin.tools import CallContext, object_schema
from palaia_hub.auth.store import TokenStore
from palaia_hub.serve import ProductionApp
from palaia_hub.upstream.secrets import SecretStore

from .conftest import VAULT_SCOPES, access_token

pytestmark = pytest.mark.anyio

API_KEY = "sk-test-api-key-0123456789"
GIT_TOKEN = "ghp_test_push_token_9876543210"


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
