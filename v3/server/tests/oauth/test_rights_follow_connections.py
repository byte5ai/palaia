"""Rights follow the connection as it is now (#1001, #988, #989, #970, #964).

* switched off, the stash cannot be granted any more, a refresh drops it,
  and an access token issued before stops writing on the hub-wide mount
  (#1001);
* a token or key from before generations counts only while its profile's
  legacy generation is current, on the hub-wide mounts too; a key made for
  no profile is marked stand-alone and keeps working there (#988);
* a machine client belongs to the generation it was set up for: deleted
  with its connection, refused for a connection created anew under the
  same path (#989, #970);
* a credential grant saved before generations is taken over for a profile
  that provably still exists, and reported for one that does not (#964).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from auth._asgi_mcp_client import mcp_client_transport
from fastmcp import Client

from palaia_hub.oauth.clients import provision_machine_client
from palaia_hub.oauth.errors import OAuthError
from palaia_hub.startup import PROBLEM_PAGES, PROBLEMS

from .test_registry_follows_profiles import ISSUER, _hub, _rest, _sign_in, _tools

pytestmark = pytest.mark.anyio

STASH = ["stash:read", "stash:write"]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _stash_set(built: Any, token: str) -> str:
    """What ``stash_set`` answers on the hub-wide stash mount."""
    transport = mcp_client_transport(built.app, f"{ISSUER}/mcp/stash/", token=token)
    async with Client(transport) as client:
        result = await client.call_tool(
            "stash_set", {"namespace": "t", "key": "k", "value": "v"}, raise_on_error=False
        )
    return " ".join(getattr(c, "text", "") for c in result.content)


async def test_a_stash_switched_off_is_no_longer_granted_refreshed_or_written(
    tmp_path: Path,
) -> None:
    async with _hub(tmp_path, ["default"]) as (built, server):
        async with _rest(built) as rest:
            on = await rest.patch("/api/gateway/profiles/default", json={"stash": True})
            assert on.status_code == 200, on.text
        issued = _sign_in(built, server, "default")
        assert set(STASH) <= set(issued.scopes)
        written = await _stash_set(built, issued.access_token)
        assert "missing scope" not in written and "error" not in written.lower(), written
        async with _rest(built) as rest:
            off = await rest.patch("/api/gateway/profiles/default", json={"stash": False})
            assert off.status_code == 200, off.text
        assert "stash:write" not in server.grantable_scopes()["default"]
        assert "stash:write" not in _sign_in(built, server, "default").scopes
        refreshed = server.token(
            {
                "grant_type": "refresh_token",
                "refresh_token": issued.refresh_token,
                "client_id": issued_client(server),
            }
        )
        assert "stash:write" not in refreshed.scopes
        assert "missing scope" in await _stash_set(built, issued.access_token)


def issued_client(server: Any) -> str:
    from .test_registry_follows_profiles import CLIENT_ID

    assert server.store.get_client(CLIENT_ID) is not None
    return CLIENT_ID


async def test_tokens_from_before_generations_count_only_for_the_legacy_connection(
    tmp_path: Path,
) -> None:
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        legacy = built.dynamic_gateway.generation("other")
        assert legacy is not None and legacy.legacy
        # An rc15 OAuth token and an rc15 access key: no generation id.
        audience = server.resources.audience("other")
        jwt = server._mint_access_token(
            subject="owner",
            client_id="app",
            audience=audience,
            scopes=["vault:work:read", *STASH],
            now=server.now(),
            generation=None,
        )
        key = built.token_store.create("rc15", "other", ["vault:work:read", *STASH])
        record = built.token_store._records[key.info.id]
        built.token_store._records[key.info.id] = record.model_copy(update={"generation": None})
        assert await _tools(built, "stash", jwt) is not None
        assert await _tools(built, "stash", key.token) is not None
        # A key made for no tool set at all is stand-alone, and says so.
        hub_key = built.token_store.create("script", "scripts", STASH)
        assert built.token_store._records[hub_key.info.id].standalone
        async with _rest(built) as rest:
            assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
            made = await rest.post(
                "/api/gateway/profiles", json={"path": "other", "vaults": ["work"]}
            )
            assert made.status_code == 200, made.text
        assert await _tools(built, "stash", jwt) is None
        assert await _tools(built, "stash", key.token) is None
        assert await _tools(built, "stash", hub_key.token) is not None


async def test_old_keys_open_nothing_hub_wide_while_the_history_is_locked(
    tmp_path: Path,
) -> None:
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        key = built.token_store.create("rc15", "other", STASH)
        record = built.token_store._records[key.info.id]
        built.token_store._records[key.info.id] = record.model_copy(update={"generation": None})
        built.token_store._save()  # as rc15 stored it: no generation id
        assert await _tools(built, "stash", key.token) is not None
    (tmp_path / "profile-generations.json").write_text("{not json", encoding="utf-8")
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        assert built.dynamic_gateway.generations_problem is not None
        assert await _tools(built, "stash", key.token) is None


async def test_a_machine_client_belongs_to_the_connection_it_was_set_up_for(
    tmp_path: Path,
) -> None:
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        generation = built.dynamic_gateway.generation("other")
        assert generation is not None
        machine = provision_machine_client(
            server.store,
            client_name="job",
            audience=server.resources.audience("other"),
            scopes=["vault:work:read"],
            now=server.now(),
            generation=generation.id,
        )

        def mint() -> Any:
            return server.token(
                {
                    "grant_type": "client_credentials",
                    "client_id": machine.client.client_id,
                    "client_secret": machine.client_secret,
                }
            )

        assert mint().access_token
        async with _rest(built) as rest:
            assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
            # Deleted with its connection.
            assert server.store.get_client(machine.client.client_id) is None
            made = await rest.post(
                "/api/gateway/profiles", json={"path": "other", "vaults": ["work"]}
            )
            assert made.status_code == 200, made.text
        server.store.put_client(machine.client)  # as if a revocation had been missed
        with pytest.raises(OAuthError):
            mint()


async def test_a_machine_client_from_before_generations_counts_for_the_legacy_connection(
    tmp_path: Path,
) -> None:
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        machine = provision_machine_client(
            server.store,
            client_name="job",
            audience=server.resources.audience("other"),
            scopes=["vault:work:read"],
            now=server.now(),
        )
        form = {
            "grant_type": "client_credentials",
            "client_id": machine.client.client_id,
            "client_secret": machine.client_secret,
        }
        assert server.token(form).access_token
        async with _rest(built) as rest:
            assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
            assert (
                await rest.post("/api/gateway/profiles", json={"path": "other", "vaults": ["work"]})
            ).status_code == 200
        server.store.put_client(machine.client)
        with pytest.raises(OAuthError):
            server.token(form)


def _credential(name: str, profile: str) -> Any:
    """A credential granted to ``profile`` as saved before generations."""
    from palaia_hub.credentials.models import Binding, Credential, Grant, HeaderForm, ValueField

    return Credential(
        name=name,
        fields=[ValueField(key="key", label="Key")],
        binding=Binding(
            hosts=["api.example.com"],
            headers=[HeaderForm(name="Authorization", template="Bearer {key}")],
        ),
        grants=[Grant(kind="profile", id=profile, generation=None)],
    )


async def test_grants_from_before_generations_are_taken_over_when_provable(
    tmp_path: Path,
) -> None:
    """#964: the legacy connection keeps its grant; a re-created one does not
    get it, and the dashboard says it must be granted again."""
    async with _hub(tmp_path, ["default", "other"]) as (built, server):
        async with _rest(built) as rest:
            assert (await rest.delete("/api/gateway/profiles/other")).status_code == 204
            assert (
                await rest.post("/api/gateway/profiles", json={"path": "other", "vaults": ["work"]})
            ).status_code == 200
        store = built.credential_service.store
        store.create(_credential("kept", "default"))
        store.create(_credential("lost", "other"))
    PROBLEMS.clear()
    async with _hub(tmp_path, None) as (built, server):
        legacy = built.dynamic_gateway.generation("default")
        assert legacy is not None and legacy.legacy
        store = built.credential_service.store
        kept = store.require("kept")
        assert [g.generation for g in kept.grants] == [legacy.id]
        assert kept.granted_to("profile", "default", legacy.id)
        lost = store.require("lost")
        assert [g.generation for g in lost.grants] == [None]
        (problem,) = [p for p in PROBLEMS if "lost → other" in str(p)]
        assert "Fix:" in str(problem)
        # Issue #1058: the dashboard links it to the page that fixes it.
        assert PROBLEM_PAGES[problem] == "/settings/credentials"
    PROBLEMS.clear()
