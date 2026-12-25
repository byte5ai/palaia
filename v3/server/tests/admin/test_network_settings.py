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


async def test_the_address_changes_only_once_its_password_is_dealt_with(
    production: ProductionApp, as_caller: Callable[[AccessToken | None], None]
) -> None:
    """rc24 review B1: a tool call holds one setting, so an assistant is
    told how to say what becomes of the password."""
    toolkit = _toolkit(production)
    as_caller(_admin(production))
    store = production.secret_store
    assert store is not None
    secret = {"name": PROXY_PASSWORD_SECRET}
    first = {"key": "network_proxy_url", "value": "socks5://a.example.net:1080"}
    other = {"key": "network_proxy_url", "value": "socks5://b.example.net:1080"}

    async def seen() -> dict[str, str]:
        """The revision an assistant reads together with the address."""
        got = _value(await _run(toolkit, "palaia_settings_get", {"key": "network_proxy_url"}))
        return {"revision": got["revision"]}

    set_first = _value(await _run(toolkit, "palaia_settings_set", first))
    assert {"revision": set_first["revision"]} == await seen()
    a_password = {**secret, "value": "password-of-a", "revision": set_first["revision"]}
    await _run(toolkit, "palaia_secret_set", a_password)

    refused = await toolkit.run_tool(
        toolkit.specs["palaia_settings_set"], {**other, CONFIRM_ARG: True}
    )
    text = str(refused.content)
    assert "palaia_secret_delete" in text and PROXY_PASSWORD_SECRET in text
    assert "password-of-a" not in text
    assert store.get(PROXY_PASSWORD_SECRET) == "password-of-a"
    # One component's route is not the address.
    await _run(toolkit, "palaia_settings_set", {"key": "network_route_hub", "value": "proxy"})
    assert store.get(PROXY_PASSWORD_SECRET) == "password-of-a"

    preview = await toolkit.run_tool(toolkit.specs["palaia_secret_delete"], secret)
    now = await seen()
    assert first["value"] in str(preview.content) and now["revision"] in str(preview.content)
    await _run(toolkit, "palaia_secret_delete", {**secret, **now})
    await _run(toolkit, "palaia_settings_set", other)
    assert store.get(PROXY_PASSWORD_SECRET) is None
    b_password = {**secret, "value": "password-of-b", **await seen()}
    await _run(toolkit, "palaia_secret_set", b_password)
    assert store.get(PROXY_PASSWORD_SECRET) == "password-of-b"


async def test_a_tool_call_meant_for_another_address_changes_no_password(
    production: ProductionApp, as_caller: Callable[[AccessToken | None], None]
) -> None:
    """rc24 review 2, finding 1: an assistant read A; meanwhile the owner
    set B with its password."""
    toolkit = _toolkit(production)
    as_caller(_admin(production))
    store = production.secret_store
    assert store is not None

    async def owner_sets(host: str) -> None:
        """What the dashboard sends: the address with its password."""
        from httpx import ASGITransport, AsyncClient

        async with AsyncClient(
            transport=ASGITransport(app=production.app), base_url="http://127.0.0.1:8420"
        ) as client:
            now = (await client.get("/api/network")).json()
            saved = await client.put(
                "/api/network",
                json={
                    "route": "direct",
                    "proxy_url": f"socks5://{host}.example.net:1080",
                    "proxy_password": f"password-of-{host}",
                    "revision": now["revision"],
                },
            )
            assert saved.status_code == 200, saved.text

    await owner_sets("a")
    got = _value(await _run(toolkit, "palaia_settings_get", {"key": "network_proxy_url"}))
    await owner_sets("b")
    for named in ({}, {"revision": got.get("revision", "of-a")}):
        for tool, value in (
            ("palaia_secret_set", {"value": "new-for-a"}),
            ("palaia_secret_delete", {CONFIRM_ARG: True}),
        ):
            refused = await toolkit.run_tool(
                toolkit.specs[tool], {"name": PROXY_PASSWORD_SECRET, **value, **named}
            )
            assert store.get(PROXY_PASSWORD_SECRET) == "password-of-b"
            assert getattr(refused, "is_error", False), refused.content
            assert "new-for-a" not in str(refused.content)


async def test_the_dashboard_view_shows_only_whether_secrets_are_set(
    production: ProductionApp,
) -> None:
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(
        transport=ASGITransport(app=production.app), base_url="http://127.0.0.1:8420"
    ) as client:
        first = (await client.get("/api/network")).json()
        saved = await client.put(
            "/api/network",
            json={
                "proxy_url": "socks5://proxy.example.net:1080",
                "proxy_password": "very-secret-proxy-pw",
                "revision": first["revision"],
            },
        )
        assert saved.status_code == 200, saved.text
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
            json={
                "route": "proxy",
                "proxy_url": "http://u:leak-me@h.example:1",
                "revision": body["revision"],
            },
        )
        assert bad.status_code == 422
        assert "leak-me" not in bad.text
        unknown = await client.put(
            "/api/network",
            json={"overrides": {"addon:ghost": "direct"}, "revision": body["revision"]},
        )
        assert unknown.status_code == 422
        assert "addon:ghost" in unknown.json()["detail"]
        status = await client.get("/api/network/status")
        assert status.status_code == 200
        assert status.json()["gateway"]["state"] == "off"


async def test_a_new_credential_is_stored_only_with_settings_the_hub_accepts(
    production: ProductionApp,
) -> None:
    """Switching from proxy A to proxy B: B's password must never end up
    with A because the hub refused B's address (pre-rc23 review)."""
    store = production.secret_store
    assert store is not None
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(
        transport=ASGITransport(app=production.app), base_url="http://127.0.0.1:8420"
    ) as client:
        first = await client.put(
            "/api/network",
            json={
                "route": "proxy",
                "proxy_url": "socks5://proxy-a.example.net:1080",
                "proxy_password": "password-of-proxy-a",
                "revision": (await client.get("/api/network")).json()["revision"],
            },
        )
        assert first.status_code == 200, first.text
        revision = first.json()["revision"]

        refused = await client.put(
            "/api/network",
            json={
                "route": "proxy",
                "proxy_url": "http://u:x@proxy-b.example.net:1",
                "proxy_password": "password-of-proxy-b",
                "revision": revision,
            },
        )
        assert refused.status_code == 422
        assert "password-of-proxy-b" not in refused.text
        assert store.get(PROXY_PASSWORD_SECRET) == "password-of-proxy-a"
        assert (await client.get("/api/network")).json()["proxy_url"] == (
            "socks5://proxy-a.example.net:1080"
        )

        unknown = await client.put(
            "/api/network",
            json={
                "route": "proxy",
                "proxy_url": "socks5://proxy-b.example.net:1080",
                "proxy_password": "password-of-proxy-b",
                "revision": revision,
                "overrides": {"addon:ghost": "direct"},
            },
        )
        assert unknown.status_code == 422
        assert store.get(PROXY_PASSWORD_SECRET) == "password-of-proxy-a"

        homeless = await client.put(
            "/api/network",
            json={
                "route": "proxy",
                "proxy_url": "socks5://proxy-a.example.net:1080",
                "tailscale_auth_key": "tskey-auth-new",
                "revision": revision,
            },
        )
        assert homeless.status_code == 422
        assert "exit node" in homeless.json()["detail"]

        accepted = await client.put(
            "/api/network",
            json={
                "route": "proxy",
                "proxy_url": "socks5://proxy-b.example.net:1080",
                "proxy_password": "password-of-proxy-b",
                "revision": revision,
                "tailscale_exit_node": "home-router",
                "tailscale_auth_key": "tskey-auth-new",
            },
        )
        assert accepted.status_code == 200, accepted.text
        body = accepted.json()
        assert body["proxy_url"] == "socks5://proxy-b.example.net:1080"
        assert body["proxy_password_set"] is True
        assert body["tailscale_auth_key_set"] is True
        assert "password-of-proxy-b" not in accepted.text
        assert "tskey-auth-new" not in accepted.text
        assert store.get(PROXY_PASSWORD_SECRET) == "password-of-proxy-b"


async def test_a_failed_settings_write_puts_the_credential_back(
    production: ProductionApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = production.secret_store
    assert store is not None
    import palaia_hub.modes.patch as patch

    def broken(*_args: Any, **_kwargs: Any) -> None:
        raise OSError("disk full")

    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(
        transport=ASGITransport(app=production.app, raise_app_exceptions=False),
        base_url="http://127.0.0.1:8420",
    ) as client:
        used = await client.put(
            "/api/network",
            json={
                "proxy_url": "socks5://proxy-a.example.net:1080",
                "proxy_password": "password-in-use",
                "revision": (await client.get("/api/network")).json()["revision"],
            },
        )
        assert used.status_code == 200, used.text
        monkeypatch.setattr(patch, "replace_config_section", broken)
        response = await client.put(
            "/api/network",
            json={
                "route": "proxy",
                "proxy_url": "socks5://proxy-b.example.net:1080",
                "proxy_password": "password-not-applied",
                "revision": used.json()["revision"],
            },
        )
    assert response.status_code == 500
    assert store.get(PROXY_PASSWORD_SECRET) == "password-in-use"
