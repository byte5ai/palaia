"""Short-lived session tokens (SPEC-701: "the token expires after the run")."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from _hub_app import BASE_URL, mcp_client_transport, production_hub, registered_vault
from fastmcp import Client

from palaia_hub.aitools.model_settings import ModelSettings
from palaia_hub.aitools.runner import ModelSelection, ModelSessionRunner
from palaia_hub.auth.store import TOKENS_FILE, TokenStore
from palaia_hub.auth.verifier import HubTokenVerifier, PalaiaTokenVerifier
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.session import SessionRequest
from palaia_hub.serve import ProductionApp

pytestmark = pytest.mark.anyio

SCOPES = ["vault:work:read", "vault:work:write"]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _can_list(app: object, profile: str, token: str | None) -> bool:
    transport = mcp_client_transport(app, f"{BASE_URL}/mcp/{profile}/", token=token)  # type: ignore[arg-type]
    try:
        async with Client(transport) as client:
            await client.list_tools()
    except Exception:  # noqa: BLE001 - fastmcp surfaces a 401 as a transport error
        return False
    return True


@dataclass
class _Probe:
    """A session that checks, while it runs, where its token opens doors."""

    app: object
    seen: dict[str, bool] = field(default_factory=dict)
    token: str | None = None
    endpoint: str = ""

    async def run(self, request: SessionRequest) -> SessionResult:
        self.token = request.token
        self.endpoint = request.endpoint
        self.seen["curator"] = await _can_list(self.app, "curator", request.token)
        self.seen["default"] = await _can_list(self.app, "default", request.token)
        self.seen["stash"] = await _can_list(self.app, "stash", request.token)
        return SessionResult(exit_code=0)


def _runner(production: ProductionApp, probe: _Probe) -> ModelSessionRunner:
    return ModelSessionRunner(
        selection=ModelSelection(ModelSettings()),
        profile="curator",
        local_base_url=BASE_URL,
        helper_base_url=BASE_URL,
        helper=probe,
        api=None,
        command=probe,
        override=False,
        default_enabled=True,
        tokens=production.token_store,
        scopes=lambda: SCOPES,
        timeout=60,
    )


async def test_a_session_token_opens_only_the_curator_profile_and_only_during_the_run(
    tmp_path: Path,
) -> None:
    await registered_vault(tmp_path)
    connected: list[str] = []
    async with production_hub(tmp_path) as production:
        production.event_bus.on(
            lambda envelope: (
                connected.append(envelope.event) if envelope.event == "client.connected" else None
            )
        )
        probe = _Probe(production.app)
        request = SessionRequest(
            vault="work", capture_id="c1", prompt="p", endpoint="http://x/mcp/curator"
        )
        result = await _runner(production, probe).run(request)

        assert result.exit_code == 0
        assert probe.endpoint == f"{BASE_URL}/mcp/curator"
        assert probe.token is not None and probe.token.startswith("plt_")
        assert probe.seen == {"curator": True, "default": False, "stash": False}
        # Revoked the moment the session ended.
        assert not await _can_list(production.app, "curator", probe.token)
        assert await production.token_store.averify(probe.token) is None
        # A background session is not a client connecting.
        await asyncio.sleep(0)
        assert connected == []
        assert production.token_store.list_tokens() == []

    tokens_file = tmp_path / TOKENS_FILE
    assert not tokens_file.exists() or "curator" not in tokens_file.read_text()
    assert not (tmp_path / "tokens_last_used.json").exists()


async def test_a_session_token_expires_on_its_own(tmp_path: Path) -> None:
    store = TokenStore(tmp_path)
    token_id, token = store.issue_ephemeral("curator", "curator", SCOPES, ttl_seconds=0.2)
    verifier = PalaiaTokenVerifier(store, "curator")

    assert (await verifier.verify_token(token)) is not None
    assert store.verify(token) is not None
    await asyncio.sleep(0.3)
    assert (await verifier.verify_token(token)) is None
    assert store.verify(token) is None
    assert not store.is_ephemeral(token_id)


async def test_a_session_token_is_bound_to_its_profile_and_secret(tmp_path: Path) -> None:
    store = TokenStore(tmp_path)
    token_id, token = store.issue_ephemeral("curator", "curator", SCOPES, ttl_seconds=60)

    assert await PalaiaTokenVerifier(store, "default").verify_token(token) is None
    assert await HubTokenVerifier(store).verify_token(token) is None
    forged = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    assert await PalaiaTokenVerifier(store, "curator").verify_token(forged) is None
    accepted = await PalaiaTokenVerifier(store, "curator").verify_token(token)
    assert accepted is not None and accepted.scopes == SCOPES

    store.revoke_ephemeral(token_id)
    assert await PalaiaTokenVerifier(store, "curator").verify_token(token) is None


async def test_session_tokens_never_reach_tokens_yaml(tmp_path: Path) -> None:
    store = TokenStore(tmp_path)
    persisted = store.create("laptop", "default", ["vault:work:read"])
    _, token = store.issue_ephemeral("curator", "curator", SCOPES, ttl_seconds=60)
    # A later write of the file (another token) must not carry it either.
    store.create("phone", "default", ["vault:work:read"])

    text = (tmp_path / TOKENS_FILE).read_text()
    assert "curator" not in text
    assert token.split(".")[0].removeprefix("plt_") not in text
    assert [info.name for info in store.list_tokens()] == ["laptop", "phone"]
    assert persisted.info.name == "laptop"
    # Another process reading the file knows nothing of it.
    assert TokenStore(tmp_path).verify(token) is None
