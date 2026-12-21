"""SPEC-709: agents read and change the network route like any other setting."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
import yaml
from fastmcp.server.auth import AccessToken

from palaia_hub.admin import AdminToolkit
from palaia_hub.admin.tools import CONFIRM_ARG
from palaia_hub.config import config_file_path
from palaia_hub.netroute.common import PROXY_PASSWORD_SECRET
from palaia_hub.serve import ProductionApp

from .conftest import VAULT_SCOPES, access_token

pytestmark = pytest.mark.anyio


def _toolkit(production: ProductionApp) -> AdminToolkit:
    assert production.admin_toolkit is not None
    return production.admin_toolkit


def _admin(production: ProductionApp) -> AccessToken:
    created = production.token_store.create("ops", "default", [*VAULT_SCOPES, "hub:admin"])
    return access_token(created)


async def _run(toolkit: AdminToolkit, name: str, arguments: dict[str, Any]) -> Any:
    spec = toolkit.specs[name]
    extra = {CONFIRM_ARG: True} if spec.takes_confirm else {}
    result = await toolkit.run_tool(spec, {**arguments, **extra})
    assert not getattr(result, "is_error", False), result.content
    return result.structured_content or json.loads(result.content[0].text)


def _value(answer: Any) -> Any:
    return answer.get("result", answer) if isinstance(answer, dict) else answer


async def test_network_route_settings_round_trip_through_the_dashboard_route(
    production: ProductionApp,
    as_caller: Callable[[AccessToken | None], None],
    tmp_path: Any,
) -> None:
    toolkit = _toolkit(production)
    as_caller(_admin(production))

    listed = _value(await _run(toolkit, "palaia_settings_list", {}))
    keys = {row["key"] for row in listed}
    assert {
        "network_route",
        "network_proxy_url",
        "network_proxy_username",
        "network_tailscale_exit_node",
        "network_route_hub",
        "network_route_claude",
        "network_route_codex",
        "network_route_agy",
        "network_route_grok",
    } <= keys
    current = {row["key"]: row["current"] for row in listed}
    assert current["network_route"] == "direct"
    assert current["network_route_agy"] == "default"

    await _run(
        toolkit,
        "palaia_settings_set",
        {"key": "network_proxy_url", "value": "socks5://proxy.example.net:1080"},
    )
    await _run(toolkit, "palaia_settings_set", {"key": "network_route", "value": "proxy"})
    await _run(toolkit, "palaia_settings_set", {"key": "network_route_hub", "value": "direct"})
    got = _value(await _run(toolkit, "palaia_settings_get", {"key": "network_route"}))
    assert got["current"] == "proxy"

    assert production.app.state is not None
    written = yaml.safe_load(config_file_path(tmp_path).read_text(encoding="utf-8"))
    assert written["network"]["route"] == "proxy"
    assert written["network"]["proxy_url"] == "socks5://proxy.example.net:1080"
    assert written["network"]["overrides"] == {"hub": "direct"}

    await _run(toolkit, "palaia_settings_set", {"key": "network_route_hub", "value": "default"})
    written = yaml.safe_load(config_file_path(tmp_path).read_text(encoding="utf-8"))
    assert "overrides" not in written["network"]


async def test_bad_values_are_refused_without_echoing_them(
    production: ProductionApp, as_caller: Callable[[AccessToken | None], None]
) -> None:
    toolkit = _toolkit(production)
    as_caller(_admin(production))
    result = await toolkit.run_tool(
        toolkit.specs["palaia_settings_set"],
        {
            "key": "network_proxy_url",
            "value": "http://alice:hunter2-secret@proxy.example.net:3128",
            CONFIRM_ARG: True,
        },
    )
    text = str(result.content)
    assert "hunter2-secret" not in text
    assert "user name and password fields" in text
    result = await toolkit.run_tool(
        toolkit.specs["palaia_settings_set"],
        {"key": "network_route", "value": "tailscale", CONFIRM_ARG: True},
    )
    assert "no exit node" in str(result.content)


async def test_addon_override_keys_and_unknown_addons(
    production: ProductionApp, as_caller: Callable[[AccessToken | None], None]
) -> None:
    toolkit = _toolkit(production)
    as_caller(_admin(production))
    result = await toolkit.run_tool(
        toolkit.specs["palaia_settings_get"], {"key": "network_route_addon_nothere"}
    )
    assert "not a component" in str(result.content)
    result = await toolkit.run_tool(
        toolkit.specs["palaia_settings_get"], {"key": "network_route_addon_BAD"}
    )
    assert "There is no setting" in str(result.content)


async def test_the_dashboard_view_shows_only_whether_secrets_are_set(
    production: ProductionApp,
) -> None:
    assert production.secret_store is not None
    production.secret_store.put(PROXY_PASSWORD_SECRET, "very-secret-proxy-pw")
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(
        transport=ASGITransport(app=production.app), base_url="http://127.0.0.1:8420"
    ) as client:
        response = await client.get("/api/network")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["proxy_password_set"] is True
        assert body["tailscale_auth_key_set"] is False
        assert "very-secret-proxy-pw" not in response.text
        ids = [c["id"] for c in body["components"]]
        assert ids[:5] == ["hub", "aitool:claude", "aitool:codex", "aitool:agy", "aitool:grok"]
        bad = await client.put(
            "/api/network",
            json={"route": "proxy", "proxy_url": "http://u:leak-me@h.example:1"},
        )
        assert bad.status_code == 422
        assert "leak-me" not in bad.text
        unknown = await client.put("/api/network", json={"overrides": {"addon:ghost": "direct"}})
        assert unknown.status_code == 422
        assert "addon:ghost" in unknown.json()["detail"]
        status = await client.get("/api/network/status")
        assert status.status_code == 200
        assert status.json()["gateway"]["state"] == "off"
