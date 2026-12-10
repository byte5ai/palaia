"""Issue #735: Browse lists only registry listings palaia can run.

Listings mirror the live registry's shape (``server.json`` schema
2025-12-11, camelCase keys), as fetched on 2026-12-08.
"""

from __future__ import annotations

import asyncio
import ipaddress
import zlib
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import fastmcp
import httpx
import pytest

from palaia_hub.market.curated import CuratedIndexClient
from palaia_hub.market.manual import ManualEntryStore
from palaia_hub.market.reachability import (
    DEFAULT_TIMEOUT_SECONDS,
    ReachResult,
    RemoteReachability,
)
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


@pytest.mark.parametrize(
    "name",
    [
        "NODE_OPTIONS",
        "NODE_PATH",
        "PYTHONPATH",
        "PYTHONSTARTUP",
        "LD_PRELOAD",
        "DYLD_INSERT_LIBRARIES",
        "JAVA_TOOL_OPTIONS",
        "DOTNET_STARTUP_HOOKS",
        "PATH",
        "BASH_ENV",
        "npm_config_registry",
        "UV_INDEX_URL",
        "NUGET_PACKAGES",
        "GIT_SSH_COMMAND",
    ],
)
def test_a_listing_that_sets_what_code_runs_is_not_offered(name: str) -> None:
    """rc16 review: a variable that loads or fetches code besides the package
    the consent screen names is refused, from Browse and from the install."""
    listing = _item(
        "io.no/loader",
        packages=[_npm("@acme/tool", environmentVariables=[{"name": name, "default": "x"}])],
    )

    verdict = check_listing(listing, have_runner=lambda r: True)

    assert verdict.blocker is not None
    assert name in verdict.blocker
    assert "add the server by hand" in verdict.blocker


def test_ordinary_settings_and_unset_loader_variables_are_fine() -> None:
    listing = _item(
        "io.ok/settings",
        packages=[
            _npm(
                "@acme/tool",
                environmentVariables=[
                    {"name": "NODE_ENV", "default": "production"},
                    {"name": "PYTHONUNBUFFERED", "value": "1"},
                    {"name": "UV_THREADPOOL_SIZE", "default": "8"},
                    {"name": "LOG_LEVEL", "default": "info"},
                    # Declared without a value: palaia never sets it.
                    {"name": "NODE_OPTIONS", "isRequired": False},
                ],
            )
        ],
    )

    assert check_listing(listing, have_runner=lambda r: True).blocker is None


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
        if request.headers["host"] == "locked.example.com":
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
        if request.headers["host"] == "public.example.com":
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
        calls.append(request.headers["host"] + request.url.path)
        return httpx.Response(200, json={})

    probe = _probe(tmp_path, handler, {"open.example.com": ["93.184.215.14"]})
    url = "https://open.example.com/mcp"

    await probe.check(url)
    again = await probe.check(url)

    assert again.usable is True
    assert calls == ["open.example.com/mcp"]


class _Network:
    """The internet as the probe's requests meet it.

    ``dns`` gives each name its answers in turn, one address list per
    lookup (the last one repeats). The probe's own check and the connection
    both look a name up here: a request addressed to a name is resolved
    again when it connects, as a real transport does, while one addressed to
    an address goes straight there. ``reached`` records each request with
    the address it reached; ``answer`` replies, or raises to refuse the
    connection.
    """

    def __init__(
        self,
        dns: dict[str, list[list[str]]],
        answer: Callable[[httpx.Request, str], httpx.Response],
    ) -> None:
        self._dns = {name: list(answers) for name, answers in dns.items()}
        self._answer = answer
        self.reached: list[tuple[str, httpx.Request]] = []

    async def resolve(self, host: str, port: int) -> list[str]:
        answers = self._dns[host]
        return answers.pop(0) if len(answers) > 1 else answers[0]

    async def _connect(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        try:
            address = str(ipaddress.ip_address(host))
        except ValueError:
            address = (await self.resolve(host, request.url.port or 443))[0]
        self.reached.append((address, request))
        return self._answer(request, address)

    def probe(self, tmp_path: Path) -> RemoteReachability:
        return RemoteReachability(
            cache_dir=tmp_path / "reach",
            client=httpx.AsyncClient(transport=httpx.MockTransport(self._connect)),
            resolver=self.resolve,
        )


@pytest.mark.anyio
async def test_a_name_that_turns_internal_after_the_check_is_not_contacted(
    tmp_path: Path,
) -> None:
    """DNS rebinding: a listed server redirects to a name that answers a
    public address for the check and an internal one a moment later. Every
    request, the session's closing one included, goes to an address that was
    checked; the name travels in the Host header and in TLS."""

    def answer(request: httpx.Request, address: str) -> httpx.Response:
        if request.headers["host"] == "public.example.com":
            return httpx.Response(307, headers={"location": "http://rebind.example.com/mcp"})
        return httpx.Response(200, headers={"mcp-session-id": "s-1"}, json={})

    net = _Network(
        {
            "public.example.com": [["93.184.215.14"]],
            "rebind.example.com": [["93.184.215.20"], ["10.0.0.5"]],
        },
        answer,
    )

    result = await net.probe(tmp_path).check("https://public.example.com/mcp")

    assert [(address, r.method) for address, r in net.reached] == [
        ("93.184.215.14", "POST"),
        ("93.184.215.20", "POST"),
        ("93.184.215.20", "DELETE"),
    ]
    assert result.usable is True
    first, hop, end = (request for _, request in net.reached)
    assert first.extensions.get("sni_hostname") == "public.example.com"
    assert [hop.headers["host"], end.headers["host"]] == ["rebind.example.com"] * 2
    assert end.headers["mcp-session-id"] == "s-1"


@pytest.mark.anyio
async def test_the_next_checked_address_is_tried_when_one_does_not_connect(
    tmp_path: Path,
) -> None:
    """A name with an IPv6 and an IPv4 address still answers from a hub
    without IPv6: the probe moves on to the next checked address."""

    def answer(request: httpx.Request, address: str) -> httpx.Response:
        if address == "2606:2800:220:1::1":
            raise httpx.ConnectError("network is unreachable")
        return httpx.Response(200, json={})

    net = _Network({"open.example.com": [["2606:2800:220:1::1", "93.184.215.14"]]}, answer)

    result = await net.probe(tmp_path).check("https://open.example.com/mcp")

    assert result.usable is True
    assert [address for address, _ in net.reached] == ["2606:2800:220:1::1", "93.184.215.14"]


@pytest.mark.anyio
async def test_addresses_that_time_out_leave_time_for_the_one_that_answers(
    tmp_path: Path,
) -> None:
    """#772: two addresses that never connect must not use up the whole time
    before the third, reachable one is tried."""
    waits: list[tuple[str, float]] = []

    def answer(request: httpx.Request, address: str) -> httpx.Response:
        waits.append((address, request.extensions["timeout"]["connect"]))
        if address != "93.184.215.14":
            raise httpx.ConnectTimeout("no answer")
        return httpx.Response(200, json={})

    net = _Network(
        {"open.example.com": [["2606:2800:220:1::1", "2606:2800:220:1::2", "93.184.215.14"]]},
        answer,
    )

    result = await net.probe(tmp_path).check("https://open.example.com/mcp")

    assert result.usable is True
    timeout = DEFAULT_TIMEOUT_SECONDS
    # The ones that do not connect take at most one timeout between them.
    assert sum(wait for _, wait in waits[:-1]) <= timeout
    assert [address for address, _ in waits][-1] == "93.184.215.14"


@pytest.mark.parametrize("encoding", ["identity", "gzip"])
@pytest.mark.anyio
async def test_ending_the_session_does_not_read_its_answer(tmp_path: Path, encoding: str) -> None:
    """A listed server answers the closing DELETE with 64 MiB, plain or
    as a small gzip stream. The probe reads at most one 1 MiB piece of it."""
    pulled = 0

    async def huge() -> AsyncIterator[bytes]:
        nonlocal pulled
        packer = zlib.compressobj(wbits=31)  # gzip framing
        for _ in range(64):
            pulled += 1
            piece = bytes(1 << 20)
            if encoding == "gzip":
                piece = packer.compress(piece) + packer.flush(zlib.Z_SYNC_FLUSH)
            yield piece

    def answer(request: httpx.Request, address: str) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, headers={"mcp-session-id": "s-1"}, json={})
        return httpx.Response(200, headers={"content-encoding": encoding}, content=huge())

    net = _Network({"open.example.com": [["93.184.215.14"]]}, answer)

    result = await net.probe(tmp_path).check("https://open.example.com/mcp")

    assert result.usable is True
    assert [r.method for _, r in net.reached] == ["POST", "DELETE"]
    assert pulled <= 1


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


# ---------------------------------------------------- behind an egress proxy


class _ConnectProxy:
    """A local proxy that records what a client asks it to CONNECT to, and
    refuses: enough to see whether the name or an address was sent."""

    def __init__(self) -> None:
        self.requests: list[str] = []
        self.port = 0
        self._server: asyncio.Server | None = None

    async def __aenter__(self) -> _ConnectProxy:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *exc: object) -> None:
        assert self._server is not None
        self._server.close()
        await self._server.wait_closed()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = await reader.readuntil(b"\r\n\r\n")
        self.requests.append(head.split(b"\r\n", 1)[0].decode("ascii"))
        writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
        await writer.drain()
        writer.close()


def _no_dns(host: str, port: int) -> Any:
    raise AssertionError("the proxy resolves names; the hub must not")


@pytest.mark.anyio
async def test_behind_a_trusted_proxy_the_name_goes_to_the_proxy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#772: with FASTMCP_SSRF_TRUST_PROXY the probe asks the proxy for the
    server's name, as fastmcp does, instead of pinning a resolved address
    (which the proxy tunnel then checked the certificate against)."""
    async with _ConnectProxy() as proxy:
        monkeypatch.setattr(fastmcp.settings, "ssrf_trust_proxy", True)
        monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{proxy.port}")

        async def resolver(host: str, port: int) -> list[str]:
            _no_dns(host, port)
            return []

        probe = RemoteReachability(
            cache_dir=tmp_path / "reach", resolver=resolver, timeout_seconds=3.0
        )
        try:
            result = await probe.check("https://registry-server.example.com/mcp")
        finally:
            await probe.aclose()

    assert proxy.requests == ["CONNECT registry-server.example.com:443 HTTP/1.1"]
    assert result.usable is False  # this proxy refuses; what matters is what it was asked


@pytest.mark.anyio
async def test_a_trusted_proxy_with_none_configured_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fastmcp.settings, "ssrf_trust_proxy", True)
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    probe = RemoteReachability(cache_dir=tmp_path / "reach", resolver=_no_dns)  # type: ignore[arg-type]
    try:
        result = await probe.check("https://registry-server.example.com/mcp")
    finally:
        await probe.aclose()
    assert result.usable is False
    assert "no proxy address is configured" in result.reason
