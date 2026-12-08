"""Marketplace MCP App acceptance tests (SPEC-304 deliverable #5).

Same in-memory :class:`fastmcp.Client` pattern as
``test_apps_hub_status.py`` (see that file's own docstring for why no test
here drives a real HTTP streamable session) — plus the one thing unique to
this app: proving "install itself always deep-links to the dashboard...
the app never performs the install" by inspecting the page's own script
rather than a browser.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.gateway.apps.market_app import (
    _SCRIPT_JS,
    MarketAppDeps,
    build_market_server,
    collect_market_browse,
    render_marketplace_html,
)
from palaia_hub.market.curated import CuratedIndexClient
from palaia_hub.market.manual import ManualEntryStore
from palaia_hub.market.models import ManualEntryCreate, SourceLocator
from palaia_hub.market.reachability import RemoteReachability
from palaia_hub.market.service import MarketService
from palaia_hub.registry.client import RegistryClient


def _empty_registry_handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"servers": []})


def _offline_curated_handler(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("offline in this test")


def _market_service(tmp_path: Path) -> MarketService:
    registry_client = RegistryClient(
        client=httpx.AsyncClient(transport=httpx.MockTransport(_empty_registry_handler)),
        cache_dir=tmp_path / "registry_cache",
    )
    curated_client = CuratedIndexClient(
        client=httpx.AsyncClient(transport=httpx.MockTransport(_offline_curated_handler)),
        last_good_path=tmp_path / "last_good.json",
    )
    manual_store = ManualEntryStore(tmp_path / "manual.sqlite3")
    # The bundled starter index ships empty (issue #409), so the entries the
    # app browses and searches come from the manual source.
    for entry_id, name, one_liner in (
        ("example.fetch", "Fetch", "Fetch web pages as markdown."),
        ("example.filesystem", "Filesystem", "Read and write files in one folder."),
    ):
        manual_store.add(
            ManualEntryCreate(
                id=entry_id,
                name=name,
                one_liner=one_liner,
                kind="container",
                source=SourceLocator(type="image", value=f"ghcr.io/example/{entry_id}:1"),
                maintainer="example",
            )
        )
    return MarketService(
        registry_client=registry_client,
        curated_client=curated_client,
        manual_store=manual_store,
        # The registry here is empty, so no address is ever checked.
        reachability=RemoteReachability(cache_dir=tmp_path / "reachability"),
    )


@pytest.mark.anyio
async def test_collect_market_browse_lists_the_market_entries(tmp_path: Path) -> None:
    deps = MarketAppDeps(market_service=_market_service(tmp_path), dashboard_url=None)

    result = await collect_market_browse(deps)

    assert {e.id for e in result.entries} >= {"example.fetch", "example.filesystem"}
    assert result.dashboard_url is None


@pytest.mark.anyio
async def test_market_tool_is_reachable_and_carries_the_ui_resource(tmp_path: Path) -> None:
    deps = MarketAppDeps(
        market_service=_market_service(tmp_path), dashboard_url="https://hub.example.com"
    )
    server = build_market_server(deps)

    async with Client(server) as client:
        tools = await client.list_tools()
        (browse_tool,) = [t for t in tools if t.name == "browse_marketplace"]
        assert browse_tool.meta is not None
        assert browse_tool.meta["ui"]["resourceUri"] == "ui://palaia/marketplace.html"

        result = await client.call_tool("browse_marketplace", {})
        resources = await client.list_resources()

    assert {str(r.uri) for r in resources} == {"ui://palaia/marketplace.html"}
    payload = result.structured_content
    assert payload["dashboard_url"] == "https://hub.example.com"
    # Plain-text fallback (SPEC-304 deliverable #5: "plain-text fallback
    # lists top results") — a usable summary with no app host at all.
    assert "Browse results" in result.content[0].text


@pytest.mark.anyio
async def test_a_search_query_narrows_the_plain_text_summary(tmp_path: Path) -> None:
    deps = MarketAppDeps(market_service=_market_service(tmp_path), dashboard_url=None)
    server = build_market_server(deps)

    async with Client(server) as client:
        result = await client.call_tool("browse_marketplace", {"query": "filesystem"})

    assert result.structured_content["query"] == "filesystem"
    assert [e["id"] for e in result.structured_content["entries"]] == ["example.filesystem"]


def test_the_page_never_calls_a_server_tool_to_install() -> None:
    """SPEC-304 deliverable #5: "install itself always deep-links to the
    dashboard consent screen — the app never performs the install".
    Asserted against the page's own script, since no browser drives it
    here (see the module docstring)."""
    # The vendored bridge SDK (embedded in every app's page) defines
    # `callServerTool` as a method every app *could* use — checking the
    # whole rendered page would always find that definition. What matters
    # is that *this app's own* script (`_SCRIPT_JS`, this page's only
    # page-specific logic) never invokes it at all.
    assert "callServerTool" not in _SCRIPT_JS
    # The deep link is a plain anchor, opened in a new tab/window — never a
    # fetch/XHR (which the app's strict CSP would refuse anyway).
    assert 'target="_blank"' in _SCRIPT_JS
    assert "installHref" in _SCRIPT_JS
    assert render_marketplace_html()  # still renders as one full page


def test_market_mount_present_only_with_a_market_service(tmp_path: Path) -> None:
    without_service = create_app(HubConfig())
    with TestClient(without_service) as rest:
        assert rest.get("/mcp/market").status_code == 404

    with_service = create_app(HubConfig(), market_service=_market_service(tmp_path))
    with TestClient(with_service) as rest:
        # 406, not 404 — same "the mount exists" proof
        # test_apps_hub_status.py's own mount test uses (see that file's
        # docstring for why no full JSON-RPC round trip is attempted here).
        assert rest.get("/mcp/market").status_code == 406


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        # The public address is the cloud entry, which refuses the dashboard.
        ("cloud", None),
        ("locked", None),
        # The whole hub is public: the address leads to the dashboard.
        ("open", "https://hub.example.com"),
    ],
)
def test_the_apps_link_the_dashboard_only_where_the_public_address_serves_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, expected: str | None
) -> None:
    from palaia_hub import app as app_module
    from palaia_hub.auth.store import TokenStore
    from palaia_hub.directory.service import DirectoryService
    from palaia_hub.directory.store import DirectoryStore
    from palaia_hub.messenger.service import MessengerService
    from palaia_hub.messenger.store import MessengerStore
    from palaia_hub.oauth.verifier import build_hub_auth

    links: dict[str, str | None] = {}

    def recording(name: str, deps_class: type) -> type:
        class Recording(deps_class):  # type: ignore[misc, valid-type]
            def __init__(self, **kwargs: object) -> None:
                links[name] = kwargs["dashboard_url"]  # type: ignore[assignment]
                super().__init__(**kwargs)

        return Recording

    monkeypatch.setattr(app_module, "MarketAppDeps", recording("market", MarketAppDeps))
    monkeypatch.setattr(app_module, "TeamAppDeps", recording("team", app_module.TeamAppDeps))
    config = HubConfig(
        mode=mode,  # type: ignore[arg-type]
        host="127.0.0.1",
        exposure={"public_url": "https://hub.example.com/"},  # type: ignore[arg-type]
    )
    directory = DirectoryService(DirectoryStore(":memory:"))
    create_app(
        config,
        home=tmp_path,
        market_service=_market_service(tmp_path),
        directory_service=directory,
        messenger_service=MessengerService(MessengerStore(":memory:"), directory),
        hub_auth=build_hub_auth(token_store=TokenStore(home=tmp_path)),
    )

    assert links == {"market": expected, "team": expected}
