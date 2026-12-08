"""Issue #735: Browse lists only registry listings palaia can run.

Listings mirror the live registry's shape (``server.json`` schema
2025-12-11, camelCase keys), as fetched on 2026-12-08.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from palaia_hub.market.curated import CuratedIndexClient
from palaia_hub.market.manual import ManualEntryStore
from palaia_hub.market.reachability import ReachResult, RemoteReachability
from palaia_hub.market.registry_compat import check_listing, stdio_command
from palaia_hub.market.service import REGISTRY_TARGET, MarketService
from palaia_hub.registry.client import RegistryClient


def _item(name: str, **server: Any) -> dict[str, Any]:
    return {
        "server": {"name": name, "description": f"{name} server.", **server},
        "_meta": {"io.modelcontextprotocol.registry/official": {"isLatest": True}},
    }


def _remote(url: str, **extra: Any) -> dict[str, Any]:
    return {"type": "streamable-http", "url": url, **extra}


def _npm(identifier: str, **extra: Any) -> dict[str, Any]:
    return {
        "registryType": "npm",
        "identifier": identifier,
        "version": "1.0.0",
        "transport": {"type": "stdio"},
        **extra,
    }


_OPEN = "https://open.example.com/mcp"
_SIGN_IN = "https://signin.example.com/mcp"

_LISTINGS = [
    _item("io.ok/open", remotes=[_remote(_OPEN)]),
    _item("io.no/sign-in", remotes=[_remote(_SIGN_IN)]),
    _item(
        "io.no/key-header",
        remotes=[
            _remote(
                "https://key.example.com/mcp",
                headers=[{"name": "X-API-Key", "isRequired": True, "isSecret": True}],
            )
        ],
    ),
    _item(
        "io.ok/optional-header",
        remotes=[
            _remote(
                "https://opt.example.com/mcp",
                headers=[{"name": "X-Trace", "isRequired": False}],
            )
        ],
    ),
    _item("io.no/template", remotes=[_remote("https://{tenant}.example.com/mcp")]),
    _item("io.no/sse", remotes=[{"type": "sse", "url": "https://sse.example.com/sse"}]),
    _item("io.ok/npm", packages=[_npm("@acme/tool")]),
    _item(
        "io.no/npm-needs-key",
        packages=[
            _npm("@acme/keyed", environmentVariables=[{"name": "API_KEY", "isRequired": True}])
        ],
    ),
    _item("io.no/pypi-no-uvx", packages=[{"registryType": "pypi", "identifier": "acme-mcp"}]),
    _item("io.no/cargo", packages=[{"registryType": "cargo", "identifier": "acme"}]),
    _item("io.no/oci-no-docker", packages=[{"registryType": "oci", "identifier": "ghcr.io/a/b"}]),
    _item("io.no/nothing"),
]


class _FakeReach:
    """Answers like the probe would: the sign-in server refuses."""

    def __init__(self) -> None:
        self.checked: list[str] = []

    async def check(self, url: str) -> ReachResult:
        self.checked.append(url)
        if url == _SIGN_IN:
            return ReachResult(False, "it needs a sign-in palaia cannot do yet.")
        return ReachResult(True)


def _service(tmp_path: Path, pages: list[list[dict[str, Any]]], reach: Any) -> MarketService:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        cursor = request.url.params.get("cursor")
        index = int(cursor) if cursor else 0
        body: dict[str, Any] = {"servers": pages[index]}
        if index + 1 < len(pages):
            body["metadata"] = {"nextCursor": str(index + 1)}
        return httpx.Response(200, json=body)

    service = MarketService(
        registry_client=RegistryClient(
            client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
            cache_dir=tmp_path / "registry_cache",
        ),
        curated_client=CuratedIndexClient(last_good_path=tmp_path / "last_good.json"),
        manual_store=ManualEntryStore(tmp_path / "manual.sqlite3"),
        reachability=reach,
        # This hub has npx, but neither uvx nor docker.
        have_runner=lambda runner: runner == "npx",
    )
    service.requests = requests  # type: ignore[attr-defined]
    return service


@pytest.mark.anyio
async def test_only_runnable_listings_are_shown(tmp_path: Path) -> None:
    reach = _FakeReach()
    service = _service(tmp_path, [_LISTINGS], reach)

    result = await service.search(source="registry")

    # The sign-in server is listed: only opening it may ask it anything.
    assert {e.id for e in result.entries} == {
        "io.ok/open",
        "io.no/sign-in",
        "io.ok/optional-header",
        "io.ok/npm",
    }
    assert reach.checked == []


@pytest.mark.anyio
async def test_opening_a_registry_remote_checks_only_that_server(tmp_path: Path) -> None:
    reach = _FakeReach()
    service = _service(tmp_path, [_LISTINGS], reach)
    entries = {e.id: e for e in (await service.search(source="registry")).entries}

    locked = await service.check_remote(entries["io.no/sign-in"])
    package = await service.check_remote(entries["io.ok/npm"])

    assert locked == ReachResult(False, "it needs a sign-in palaia cannot do yet.")
    assert package.usable is True
    assert reach.checked == [_SIGN_IN]


@pytest.mark.anyio
async def test_browse_reads_further_pages_until_it_has_enough(tmp_path: Path) -> None:
    hidden = [
        _item(f"io.no/cargo-{n}", packages=[{"registryType": "cargo", "identifier": "x"}])
        for n in range(50)
    ]
    shown = [
        _item(f"io.ok/remote-{n}", remotes=[_remote(f"https://r{n}.example.com/mcp")])
        for n in range(REGISTRY_TARGET + 10)
    ]
    service = _service(tmp_path, [hidden, shown[:20], shown[20:]], _FakeReach())

    result = await service.search(source="registry")

    assert len(result.entries) == REGISTRY_TARGET
    assert [r.url.params.get("cursor") for r in service.requests] == [None, "1", "2"]  # type: ignore[attr-defined]


def test_the_live_registry_camel_case_package_resolves_its_runner() -> None:
    verdict = check_listing(_item("x", packages=[_npm("@acme/tool")]), have_runner=lambda r: False)
    assert verdict.blocker == "it needs npx, which this palaia server does not have."


# ---------------------------------------------------------------- the probe


def _probe(tmp_path: Path, handler: Any, addresses: dict[str, list[str]]) -> RemoteReachability:
    async def resolver(host: str, port: int) -> list[str]:
        return addresses[host]

    return RemoteReachability(
        cache_dir=tmp_path / "reach",
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        resolver=resolver,
    )


@pytest.mark.anyio
async def test_the_probe_sends_an_initialize_and_reads_the_status(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "locked.example.com":
            return httpx.Response(401)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {}})

    probe = _probe(
        tmp_path,
        handler,
        {"open.example.com": ["93.184.215.14"], "locked.example.com": ["93.184.215.15"]},
    )
    assert (await probe.check("https://open.example.com/mcp")).usable is True
    assert await probe.check("https://locked.example.com/mcp") == ReachResult(
        False, "it needs a sign-in palaia cannot do yet."
    )
    assert all(r.method == "POST" and b'"initialize"' in r.content for r in seen)


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.0.0.5", "192.168.1.20", "169.254.169.254", "::1", "fd00::1", "100.64.0.1"],
)
@pytest.mark.anyio
async def test_the_probe_never_contacts_a_non_public_address(tmp_path: Path, address: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover - must not run
        raise AssertionError(f"contacted {request.url}")

    probe = _probe(tmp_path, handler, {"inside.example.com": [address]})

    result = await probe.check("https://inside.example.com/mcp")

    assert result == ReachResult(False, "its address is not on the public internet.")


@pytest.mark.anyio
async def test_a_redirect_to_a_private_address_is_not_followed(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "public.example.com":
            return httpx.Response(307, headers={"location": "http://internal.example.com/mcp"})
        raise AssertionError(f"followed to {request.url}")  # pragma: no cover

    probe = _probe(
        tmp_path,
        handler,
        {"public.example.com": ["93.184.215.14"], "internal.example.com": ["10.1.2.3"]},
    )

    result = await probe.check("https://public.example.com/mcp")

    assert result.usable is False


@pytest.mark.anyio
async def test_a_result_is_cached_and_not_checked_again(tmp_path: Path) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json={})

    probe = _probe(tmp_path, handler, {"open.example.com": ["93.184.215.14"]})
    url = "https://open.example.com/mcp"

    await probe.check(url)
    again = await probe.check(url)

    assert again.usable is True
    assert calls == [url]


def test_a_camel_case_npm_listing_resolves_to_its_command() -> None:
    package = _npm("@acme/tool", packageArguments=[{"type": "positional", "value": "--quiet"}])
    assert stdio_command(package) == ("npx", ["-y", "@acme/tool@1.0.0", "--quiet"])


@pytest.mark.anyio
async def test_a_camel_case_oci_listing_is_a_container_when_docker_is_there(
    tmp_path: Path,
) -> None:
    listing = _item("io.ok/oci", packages=[{"registryType": "oci", "identifier": "ghcr.io/a/b:1"}])
    service = _service(tmp_path, [[listing]], _FakeReach())
    service.have_runner = lambda runner: runner == "docker"

    (entry,) = (await service.search(source="registry")).entries

    assert entry.kind == "container"
    assert entry.source.value == "ghcr.io/a/b:1"
