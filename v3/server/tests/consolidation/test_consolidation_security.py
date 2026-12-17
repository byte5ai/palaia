"""The consolidation profile's boundary (SPEC-702).

A run judges notes of one memory. Its session token reads that memory and no
other, the profile serves nothing to anyone without a live run token issued
for it — on a hub with MCP auth on and off alike — no AI app can be granted a
token for it, and its internal path can never collide with a profile a user
named ``consolidation`` before the profile existed.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp import Client, FastMCP
from mcp import McpError

from palaia_hub.aitools.client import HelperClient
from palaia_hub.aitools.runner import ModelSelection
from palaia_hub.auth.store import TokenStore
from palaia_hub.config import HubConfig, load_config
from palaia_hub.consolidation.models import ConsolidationSettings
from palaia_hub.consolidation.profile import NO_RUN_TOKEN, ReadOnlyProfileMiddleware
from palaia_hub.consolidation.wiring import build_consolidation
from palaia_hub.curator.profile import curator_tool_actions, curator_tool_vaults
from palaia_hub.curator.session import SessionRequest
from palaia_hub.gateway.config import (
    CONSOLIDATION_PROFILE_PATH,
    GatewayConfig,
    ProfileConfig,
    VaultMountConfig,
)
from palaia_hub.gateway.memory_tools import build_vault_server
from palaia_hub.gateway.settings_bridge import (
    GatewaySettingsError,
    resolve_full_gateway_profiles,
)
from palaia_hub.gateway.wiring import EngineVaultService
from palaia_hub.importers.jobs import ImportJobManager
from palaia_hub.vault import VaultEngine, VaultRegistry

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "aitools"))
from _hub_app import BASE_URL, mcp_client_transport, production_hub  # noqa: E402

pytestmark = pytest.mark.anyio

_READ_ONLY = {"search", "read", "list", "build_context"}
AUTH_OFF = "mode: locked\nauth_enabled: false\n"
AUTH_ON = "mode: locked\nauth_enabled: true\n"
TTL = 120.0


async def _memory(home: Path, key: str) -> None:
    """A registered memory holding one note, ``notes/secret-<key>``."""
    registry = VaultRegistry(home)
    engine = await registry.create(key, home / "vaults" / key, purpose=f"{key} vault.")
    try:
        await engine.write_note(f"notes/Secret {key}.md", body=f"- [fact] only {key} knows this\n")
    finally:
        await engine.close()


def _tools_of(production: Any, vault: str) -> dict[str, str]:
    """``{tool name: action}`` of ``vault`` as the live gateway names them."""
    mounts = production.dynamic_gateway.config.vaults
    vaults = curator_tool_vaults(mounts)
    return {
        name: action
        for name, action in curator_tool_actions(mounts).items()
        if vaults[name] == vault
    }


def _named(tools: dict[str, str], action: str) -> str:
    return next(name for name, each in tools.items() if each == action)


async def _surface(
    app: Any, token: str | None, call: str, arguments: dict[str, Any]
) -> tuple[set[str] | None, Any]:
    """What a client with ``token`` sees on the profile and gets for ``call``.

    ``(None, None)`` when the request is turned away before MCP (a 401).
    """
    url = f"{BASE_URL}/mcp/{CONSOLIDATION_PROFILE_PATH}/"
    try:
        async with Client(mcp_client_transport(app, url, token=token)) as client:
            listed = {tool.name for tool in await client.list_tools()}
            result = await client.call_tool_mcp(call, arguments)
    except Exception:  # noqa: BLE001 - fastmcp surfaces a 401 as a transport error
        return None, None
    return listed, result


def _refused(listed: set[str] | None, result: Any) -> bool:
    """Turned away: a 401, or no tool listed and the call an error."""
    if listed is None:
        return True
    return listed == set() and bool(result.isError)


def _text(result: Any) -> str:
    return " ".join(getattr(item, "text", "") for item in result.content)


# ------------------------------------------------------- B1: one memory per run


class _RecordingTokens(TokenStore):
    """A real token store that remembers what each run token was minted for."""

    def __init__(self, home: Path) -> None:
        super().__init__(home)
        self.issued: list[tuple[str, list[str]]] = []

    def issue_ephemeral(
        self, name: str, profile: str, scopes: Sequence[str], ttl_seconds: float
    ) -> tuple[str, str]:
        self.issued.append((profile, list(scopes)))
        return super().issue_ephemeral(name, profile, scopes, ttl_seconds)


async def test_a_runs_token_reads_only_the_memory_it_consolidates(tmp_path: Path) -> None:
    tokens = _RecordingTokens(tmp_path)
    # The expert override runs a command that does nothing: what matters is
    # the token minted for the session before it starts.
    config = HubConfig.model_validate({"curator": {"runner_command": ["true"]}})

    async def engine_for(name: str) -> Any:
        raise LookupError(name)

    service = build_consolidation(
        config,
        home=tmp_path,
        engine_for=engine_for,
        vault_names=lambda: ["alpha", "beta"],
        indexes={},
        import_jobs=ImportJobManager(tmp_path / "imports", engine_for),
        selection=ModelSelection(config.model),
        client=HelperClient.from_env(),
        key_provider=None,
        ledger=None,
        tokens=tokens,
        publish=None,
    )
    runner = service._runner_for(ConsolidationSettings())
    result = await runner.run(
        SessionRequest(vault="alpha", capture_id="r1-g1", prompt="judge", endpoint="")
    )

    assert result.launched
    assert tokens.issued == [(CONSOLIDATION_PROFILE_PATH, ["vault:alpha:read"])]


@pytest.mark.parametrize("config_text", [AUTH_OFF, AUTH_ON], ids=["auth-off", "auth-on"])
async def test_a_run_token_lists_and_reads_only_its_own_memory(
    tmp_path: Path, config_text: str
) -> None:
    await _memory(tmp_path, "alpha")
    await _memory(tmp_path, "beta")
    async with production_hub(tmp_path, config_text) as production:
        alpha, beta = _tools_of(production, "alpha"), _tools_of(production, "beta")
        _id, token = production.token_store.issue_ephemeral(
            "consolidation", CONSOLIDATION_PROFILE_PATH, ["vault:alpha:read"], ttl_seconds=TTL
        )

        listed, read_beta = await _surface(
            production.app, token, _named(beta, "read"), {"permalink": "notes/secret-beta"}
        )
        _same, read_alpha = await _surface(
            production.app, token, _named(alpha, "read"), {"permalink": "notes/secret-alpha"}
        )

    assert listed == {name for name, action in alpha.items() if action in _READ_ONLY}
    assert read_beta.isError
    assert "only beta knows" not in _text(read_beta)
    assert not read_alpha.isError
    assert "only alpha knows" in _text(read_alpha)


# ---------------------------------------------- B2: nothing without a run token


@pytest.mark.parametrize("config_text", [AUTH_OFF, AUTH_ON], ids=["auth-off", "auth-on"])
async def test_the_profile_serves_nothing_without_a_live_run_token(
    tmp_path: Path, config_text: str
) -> None:
    await _memory(tmp_path, "alpha")
    async with production_hub(tmp_path, config_text) as production:
        store = production.token_store
        read = _named(_tools_of(production, "alpha"), "read")
        arguments = {"permalink": "notes/secret-alpha"}

        revoked_id, revoked = store.issue_ephemeral(
            "consolidation", CONSOLIDATION_PROFILE_PATH, ["vault:alpha:read"], ttl_seconds=TTL
        )
        store.revoke_ephemeral(revoked_id)
        _expired_id, expired = store.issue_ephemeral(
            "consolidation", CONSOLIDATION_PROFILE_PATH, ["vault:alpha:read"], ttl_seconds=0.01
        )
        client_token = store.create(
            "laptop", CONSOLIDATION_PROFILE_PATH, ["vault:alpha:read"]
        ).token
        _curator_id, curator_run = store.issue_ephemeral(
            "curator", "curator", ["vault:alpha:read"], ttl_seconds=TTL
        )

        await asyncio.sleep(0.05)
        seen = {
            label: await _surface(production.app, token, read, arguments)
            for label, token in {
                "no token": None,
                "a made-up token": "plt_nobody.secret",
                "a client token for the profile": client_token,
                "a revoked run token": revoked,
                "an expired run token": expired,
                "the curator's run token": curator_run,
            }.items()
        }

    for label, (listed, result) in seen.items():
        assert _refused(listed, result), label
        if result is not None:
            assert "only alpha knows" not in _text(result), label


@pytest.mark.parametrize("bound", [False, True], ids=["no-store", "store"])
async def test_the_guard_refuses_every_request_without_a_run_token(
    tmp_path: Path, bound: bool
) -> None:
    """Issue #1095: inside MCP too, ``initialize`` is the first request refused.

    A profile mounted without the hub's entry check (no HTTP, no token) gets
    no session at all: not the server instructions, not a resource, not the
    tool list.
    """
    engine = VaultEngine(tmp_path / "work", name="work")
    await engine.open(purpose="Work.", create=True)
    try:
        mount = VaultMountConfig(key="work", name="work", purpose="Work.")
        server = FastMCP("consolidation", instructions="IDENTITY: the work memory.")
        server.mount(
            build_vault_server(mount, EngineVaultService(engine)), namespace=mount.namespace
        )
        server.add_middleware(
            ReadOnlyProfileMiddleware(
                curator_tool_actions([mount]),
                curator_tool_vaults([mount]),
                token_store=TokenStore(tmp_path / "tokens") if bound else None,
            )
        )
        with pytest.raises(McpError) as refused:
            async with Client(server) as client:
                await client.list_resources()
    finally:
        await engine.close()
    assert refused.value.error.message == NO_RUN_TOKEN


# ------------------------- #1095: every request needs the run token at the door

_INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "probe", "version": "0"},
    },
}


@pytest.mark.parametrize("config_text", [AUTH_OFF, AUTH_ON], ids=["auth-off", "auth-on"])
async def test_the_profile_entry_admits_only_a_live_run_token(
    tmp_path: Path, config_text: str
) -> None:
    """An ``initialize`` with anything but a live run token gets a 401.

    Before issue #1095 a persisted key created for the profile's path passed
    the entry, and only the tool list and calls checked for a run token: the
    session opened, with the server instructions and every resource.
    """
    await _memory(tmp_path, "alpha")
    async with production_hub(tmp_path, config_text) as production:
        store = production.token_store
        scopes = ["vault:alpha:read"]
        _live_id, live = store.issue_ephemeral(
            "consolidation", CONSOLIDATION_PROFILE_PATH, scopes, ttl_seconds=TTL
        )
        revoked_id, revoked = store.issue_ephemeral(
            "consolidation", CONSOLIDATION_PROFILE_PATH, scopes, ttl_seconds=TTL
        )
        store.revoke_ephemeral(revoked_id)
        _expired_id, expired = store.issue_ephemeral(
            "consolidation", CONSOLIDATION_PROFILE_PATH, scopes, ttl_seconds=0.01
        )
        _curator_id, curator_run = store.issue_ephemeral(
            "curator", "curator", scopes, ttl_seconds=TTL
        )
        tokens = {
            "no token": None,
            "a made-up token": "plt_nobody.secret",
            "a client key for the profile": store.create(
                "laptop", CONSOLIDATION_PROFILE_PATH, scopes
            ).token,
            "a revoked run token": revoked,
            "an expired run token": expired,
            "the curator's run token": curator_run,
            "a live run token": live,
        }
        await asyncio.sleep(0.05)
        status: dict[str, int] = {}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=production.app), base_url=BASE_URL
        ) as http:
            for label, token in tokens.items():
                headers = {"accept": "application/json, text/event-stream"}
                if token is not None:
                    headers["authorization"] = f"Bearer {token}"
                response = await http.post(
                    f"/mcp/{CONSOLIDATION_PROFILE_PATH}/", json=_INITIALIZE, headers=headers
                )
                status[label] = response.status_code

    assert status.pop("a live run token") == 200
    assert status == dict.fromkeys(status, 401)


# ----------------------------- #1095: a run learns nothing of the other memories


@pytest.mark.parametrize("config_text", [AUTH_OFF, AUTH_ON], ids=["auth-off", "auth-on"])
async def test_a_run_session_is_told_nothing_about_the_mounted_memories(
    tmp_path: Path, config_text: str
) -> None:
    """No memory's name or purpose in the instructions, no guide to list or read.

    The profile mounts every memory; a run reads one. Before issue #1095 its
    session got an IDENTITY line per memory (name and purpose) and every
    memory's guides as resources.
    """
    await _memory(tmp_path, "alpha")
    await _memory(tmp_path, "beta")
    async with production_hub(tmp_path, config_text) as production:
        namespaces = {v.key: v.namespace for v in production.dynamic_gateway.config.vaults}
        _id, token = production.token_store.issue_ephemeral(
            "consolidation", CONSOLIDATION_PROFILE_PATH, ["vault:alpha:read"], ttl_seconds=TTL
        )
        url = f"{BASE_URL}/mcp/{CONSOLIDATION_PROFILE_PATH}/"
        async with Client(mcp_client_transport(production.app, url, token=token)) as client:
            assert client.initialize_result is not None
            instructions = client.initialize_result.instructions or ""
            resources = await client.list_resources()
            templates = await client.list_resource_templates()
            prompts = await client.list_prompts()
            reads: dict[str, str] = {}
            for key, namespace in namespaces.items():
                for guide in ("ai_assistant_guide", "migration_guide"):
                    uri = f"guide://{namespace}/{key}/{guide}"
                    try:
                        await client.read_resource(uri)
                        reads[uri] = "served"
                    except McpError:
                        reads[uri] = "refused"

    assert "beta" not in instructions
    assert "alpha" not in instructions
    assert resources == []
    assert templates == []
    assert prompts == []
    assert len(reads) == 4
    assert set(reads.values()) == {"refused"}


# --------------------------------------------------- B2: not an OAuth resource


async def test_the_profile_is_no_oauth_resource(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from palaia_hub.cli import _gateway_profiles_for_oauth, _maybe_oauth_server

    monkeypatch.setenv("PALAIA_HOME", str(tmp_path))
    await _memory(tmp_path, "alpha")
    (tmp_path / "config.yaml").write_text(
        "mode: locked\noauth:\n  enabled: true\n  issuer: https://testserver\n",
        encoding="utf-8",
    )
    config = load_config(home=tmp_path, create_if_missing=False)

    paths = {p.path for p in _gateway_profiles_for_oauth(config, ["alpha"])}
    oauth_server = _maybe_oauth_server(config)
    assert oauth_server is not None
    assert CONSOLIDATION_PROFILE_PATH not in paths
    assert CONSOLIDATION_PROFILE_PATH not in oauth_server.resources.profiles

    # A rebuild of the profile while the hub runs (a new memory) does not
    # register it either.
    oauth_server.serve_profile(CONSOLIDATION_PROFILE_PATH, ["vault:alpha:read"])
    assert CONSOLIDATION_PROFILE_PATH not in oauth_server.resources.profiles
    assert CONSOLIDATION_PROFILE_PATH not in oauth_server.grantable_scopes()


# ------------------------------------- B3: a user's profile named consolidation


def _user_consolidation_config() -> HubConfig:
    return HubConfig.model_validate(
        {
            "gateway": {
                "profiles": [
                    {"path": "default", "vaults": ["work"]},
                    {"path": "consolidation", "vaults": ["work"], "stash": True},
                ]
            }
        }
    )


def test_a_users_profile_named_consolidation_stays_and_does_not_collide() -> None:
    profiles = resolve_full_gateway_profiles(
        _user_consolidation_config(), ["work"], default_profile="default"
    )
    gateway = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work", purpose="Work.")], profiles=profiles
    )

    by_path = {p.path: p for p in gateway.profiles}
    assert by_path["consolidation"].stash is True
    assert CONSOLIDATION_PROFILE_PATH in by_path
    assert CONSOLIDATION_PROFILE_PATH != "consolidation"


async def test_a_hub_with_a_users_consolidation_profile_starts(tmp_path: Path) -> None:
    await _memory(tmp_path, "work")
    config_text = (
        "mode: locked\n"
        "gateway:\n"
        "  profiles:\n"
        "    - path: default\n"
        "      vaults: [work]\n"
        "    - path: consolidation\n"
        "      vaults: [work]\n"
    )
    async with production_hub(tmp_path, config_text) as production:
        paths = {p.path for p in production.dynamic_gateway.config.profiles}
    assert {"default", "consolidation", CONSOLIDATION_PROFILE_PATH} <= paths


def test_no_user_profile_can_take_the_internal_path() -> None:
    with pytest.raises(ValueError):
        ProfileConfig(path="palaia.other")
    config = HubConfig.model_validate(
        {"gateway": {"profiles": [{"path": CONSOLIDATION_PROFILE_PATH, "vaults": ["work"]}]}}
    )
    with pytest.raises(GatewaySettingsError):
        resolve_full_gateway_profiles(config, ["work"], default_profile="default")
