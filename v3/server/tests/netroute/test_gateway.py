"""The route gateway (SPEC-709 "Route gateway"), against local fake upstreams.

Every upstream here is an asyncio server on 127.0.0.1 with an ephemeral
port: an origin, an address service, an HTTP proxy and a SOCKS5 proxy (with
and without sign-in). The fakes map every destination name to one of those
local servers and record what they were asked, so a test sees which name an
upstream was handed and whether anything was dialed directly. Name lookups,
direct dials and the gateway's own networks are injected; no test touches the
host's network, DNS or Tailscale.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import ipaddress
import json
import logging
import re
import struct
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.netroute.common import gateway_password, status_token
from palaia_hub.netroute.gateway import (
    ConfigError,
    GatewayConfig,
    RouteGateway,
    parse_config,
    read_own_networks,
    run_gateway,
)
from palaia_hub.netroute.tailscale_node import (
    TailscaleNode,
    TailscaleSettings,
    read_http_reply,
    unix_local_api,
)

KEY = "ab" * 32
OWNER_PASSWORD = "owner-proxy-secret-9f2"
AUTH_KEY = "tskey-auth-secret-77aa"
ADDRESS = "203.0.113.7"
ADDRESS_URL = "http://address.example/cdn-cgi/trace"
PUBLIC = "93.184.216.34"
OWN_NETWORKS = [ipaddress.ip_network("172.30.0.0/16"), ipaddress.ip_network("fd00:30::/64")]
DOCKERFILE = Path(__file__).resolve().parents[3] / "deploy" / "Dockerfile"

Handler = Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]


def run(coro: Awaitable[Any]) -> Any:
    return asyncio.run(asyncio.wait_for(coro, 30))  # type: ignore[arg-type]


# ------------------------------------------------------------------ fakes


class FakeServer:
    """An asyncio server on 127.0.0.1 that closes its connections on exit."""

    def __init__(self) -> None:
        self.port = 0
        self._server: asyncio.Server | None = None
        self._writers: set[asyncio.StreamWriter] = set()

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        raise NotImplementedError

    async def _wrap(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._writers.add(writer)
        try:
            await self.handle(reader, writer)
        except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass
        finally:
            writer.close()
            self._writers.discard(writer)

    async def __aenter__(self) -> FakeServer:
        self._server = await asyncio.start_server(self._wrap, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *exc: object) -> None:
        assert self._server is not None
        self._server.close()
        for writer in list(self._writers):
            writer.close()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._server.wait_closed(), 2)


async def read_head(reader: asyncio.StreamReader) -> tuple[str, dict[str, str], bytes]:
    raw = await reader.readuntil(b"\r\n\r\n")
    lines = raw.decode("latin-1").split("\r\n")[:-2]
    headers: dict[str, str] = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        headers[name.strip().lower()] = value.strip()
    return lines[0], headers, raw


async def read_body(reader: asyncio.StreamReader, headers: dict[str, str]) -> bytes:
    if "content-length" in headers:
        return await reader.readexactly(int(headers["content-length"]))
    if headers.get("transfer-encoding") == "chunked":
        body = b""
        while True:
            size = int((await reader.readline()).split(b";")[0], 16)
            if size == 0:
                await reader.readline()
                return body
            body += (await reader.readexactly(size + 2))[:-2]
    return b""


async def pipe(
    a: tuple[asyncio.StreamReader, asyncio.StreamWriter],
    b: tuple[asyncio.StreamReader, asyncio.StreamWriter],
) -> None:
    async def copy(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
        with contextlib.suppress(OSError):
            while data := await src.read(65536):
                dst.write(data)
                await dst.drain()
            if dst.can_write_eof():
                dst.write_eof()

    await asyncio.gather(copy(a[0], b[1]), copy(b[0], a[1]))
    b[1].close()


class Origin(FakeServer):
    """Answers each HTTP request with what it received."""

    def __init__(self, payload: bytes | None = None) -> None:
        super().__init__()
        self.payload = payload
        self.requests: list[tuple[str, dict[str, str], bytes]] = []

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        line, headers, _ = await read_head(reader)
        body = await read_body(reader, headers)
        self.requests.append((line, headers, body))
        payload = self.payload or (f"ORIGIN {line} ".encode() + body)
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(payload)
            + payload
        )
        await writer.drain()


class Upstream(FakeServer):
    """Base of the fake proxies: every name maps to a local server."""

    def __init__(self, targets: dict[str, int], default: int) -> None:
        super().__init__()
        self.targets = targets
        self.default = default
        #: Destinations asked for, except the probes' address service.
        self.asked: list[tuple[str, int]] = []
        self.probed: list[tuple[str, int]] = []

    def record(self, host: str, port: int) -> None:
        (self.probed if host == "address.example" else self.asked).append((host, port))

    async def open(self, host: str) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        return await asyncio.open_connection("127.0.0.1", self.targets.get(host, self.default))


class Socks(Upstream):
    """A SOCKS5 proxy (RFC 1928), with RFC 1929 sign-in when ``auth`` is set."""

    def __init__(
        self,
        targets: dict[str, int],
        default: int,
        auth: tuple[str, str] | None = None,
        reply: int = 0,
    ) -> None:
        super().__init__(targets, default)
        self.auth = auth
        self.reply = reply
        self.address_types: list[int] = []

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        ver, count = await reader.readexactly(2)
        methods = await reader.readexactly(count)
        assert ver == 5
        if self.auth:
            if 2 not in methods:
                writer.write(b"\x05\xff")
                return
            writer.write(b"\x05\x02")
            _, ulen = await reader.readexactly(2)
            user = await reader.readexactly(ulen)
            (plen,) = await reader.readexactly(1)
            password = await reader.readexactly(plen)
            ok = (user.decode(), password.decode()) == self.auth
            writer.write(b"\x01\x00" if ok else b"\x01\x01")
            if not ok:
                return
        else:
            writer.write(b"\x05\x00")
        _, cmd, _, atyp = await reader.readexactly(4)
        if atyp == 1:
            host = str(ipaddress.IPv4Address(await reader.readexactly(4)))
        elif atyp == 4:
            host = str(ipaddress.IPv6Address(await reader.readexactly(16)))
        else:
            (size,) = await reader.readexactly(1)
            host = (await reader.readexactly(size)).decode()
        (port,) = struct.unpack(">H", await reader.readexactly(2))
        self.record(host, port)
        if host != "address.example":
            self.address_types.append(atyp)
        if self.reply:
            writer.write(bytes([5, self.reply, 0, 1, 0, 0, 0, 0, 0, 0]))
            return
        target = await self.open(host)
        writer.write(b"\x05\x00\x00\x01\x7f\x00\x00\x01" + struct.pack(">H", port))
        await pipe((reader, writer), target)


class HttpProxy(Upstream):
    """An HTTP proxy: CONNECT and absolute-form requests, optional Basic auth."""

    def __init__(
        self, targets: dict[str, int], default: int, auth: tuple[str, str] | None = None
    ) -> None:
        super().__init__(targets, default)
        self.auth = auth
        self.heads: list[tuple[str, dict[str, str]]] = []

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        line, headers, raw = await read_head(reader)
        self.heads.append((line, headers))
        if self.auth:
            expected = "Basic " + base64.b64encode(":".join(self.auth).encode()).decode()
            if headers.get("proxy-authorization") != expected:
                writer.write(b"HTTP/1.1 407 Proxy Authentication Required\r\n\r\n")
                return
        method, target, _ = line.split(" ")
        if method == "CONNECT":
            host = target.rsplit(":", 1)[0].strip("[]")
            self.record(host, int(target.rsplit(":", 1)[1]))
            upstream = await self.open(host)
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await pipe((reader, writer), upstream)
            return
        match = re.match(r"http://([^/:]+)(?::(\d+))?", target)
        assert match, target
        self.record(match.group(1), int(match.group(2) or 80))
        upstream = await self.open(match.group(1))
        upstream[1].write(raw)
        await pipe((reader, writer), upstream)


class FakeNode:
    """Stands in for :class:`TailscaleNode` in the gateway."""

    def __init__(self, ok: bool = True, detail: str = "exit node home-router online") -> None:
        self.ok = ok
        self.detail = detail
        self.on_selected: Callable[[], None] | None = None

    async def check(self) -> tuple[bool, str]:
        return self.ok, self.detail


# ---------------------------------------------------------------- helpers


def make_config(**over: Any) -> GatewayConfig:
    data: dict[str, Any] = {"version": 2, "key": KEY, "proxy": None, "tailscale": None}
    data.update(over)
    return parse_config(json.dumps(data))


#: The configuration of the gateway a test runs now: what a component's
#: credential is bound to (#1269).
_RUNNING: list[GatewayConfig] = []


def password(user: str) -> str:
    """The credential the running test gateway expects for ``user``."""
    assert _RUNNING, "no test gateway runs"
    found = _RUNNING[-1].password_for(user)
    return found if found is not None else gateway_password(KEY, user, "unknown")


def basic(user: str, secret: str | None = None) -> str:
    secret = password(user) if secret is None else secret
    return "Basic " + base64.b64encode(f"{user}:{secret}".encode()).decode()


class World:
    """The fakes of one test, and what was dialed directly."""

    def __init__(self, origin: Origin, address: Origin) -> None:
        self.origin = origin
        self.address = address
        self.direct: list[tuple[str, int]] = []
        self.names: dict[str, list[str]] = {
            "example.com": [PUBLIC],
            "address.example": [PUBLIC],
            "www.cloudflare.com": [PUBLIC],
        }

    @property
    def targets(self) -> dict[str, int]:
        return {"address.example": self.address.port}

    async def resolve(self, host: str) -> list[str]:
        if host in self.names:
            return self.names[host]
        raise OSError(f"no such name {host}")

    async def dial_direct(
        self, host: str, port: int
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        self.direct.append((host, port))
        return await asyncio.open_connection("127.0.0.1", self.origin.port)


@contextlib.asynccontextmanager
async def world() -> AsyncIterator[World]:
    async with Origin() as origin, Origin(f"fl=1\nip={ADDRESS}\nts=1\n".encode()) as address:
        yield World(origin, address)  # type: ignore[arg-type]


@contextlib.asynccontextmanager
async def gateway(w: World, config: GatewayConfig, **kw: Any) -> AsyncIterator[RouteGateway]:
    kw.setdefault("own_networks", lambda: OWN_NETWORKS)
    gw = RouteGateway(
        config,
        host="127.0.0.1",
        port=0,
        address_service_url=ADDRESS_URL,
        resolver=w.resolve,
        direct_dialer=w.dial_direct,
        probe_interval=3600,
        **kw,
    )
    await gw.start()
    _RUNNING.append(config)
    try:
        yield gw
    finally:
        _RUNNING.remove(config)
        await gw.close()


async def exchange(port: int, data: bytes) -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(data)
    await writer.drain()
    try:
        return await asyncio.wait_for(reader.read(1 << 20), 10) + await asyncio.wait_for(
            reader.read(1 << 20), 10
        )
    finally:
        writer.close()


async def connect(port: int, target: str, auth: str | None) -> tuple[int, bytes]:
    """CONNECT ``target``; on 200 send a GET through the tunnel. Answers the
    CONNECT status and the rest (the reason, or the origin's answer)."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        head = f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n"
        if auth:
            head += f"Proxy-Authorization: {auth}\r\n"
        writer.write((head + "\r\n").encode())
        reply = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
        status = int(reply.split(b" ")[1])
        if status != 200:
            return status, reply + await asyncio.wait_for(reader.read(65536), 10)
        writer.write(b"GET /through HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        await writer.drain()
        chunks = []
        while data := await asyncio.wait_for(reader.read(65536), 10):
            chunks.append(data)
        return status, b"".join(chunks)
    finally:
        writer.close()


def proxy_config(upstream: Upstream, scheme: str, **over: Any) -> GatewayConfig:
    proxy: dict[str, Any] = {"url": f"{scheme}://127.0.0.1:{upstream.port}"}
    auth = getattr(upstream, "auth", None)
    if auth:
        proxy.update(username=auth[0], password=auth[1])
    proxy.update(over.pop("proxy_extra", {}))
    routes = over.pop("routes", {"hub": "proxy", "addon-browser": "proxy", "aitool-agy": "proxy"})
    return make_config(proxy=proxy, routes=routes, **over)


# ---------------------------------------------------------- configuration


def test_a_complete_config_is_read() -> None:
    config = make_config(
        proxy={"url": "socks5h://proxy.example.net:1080", "username": "u", "password": "p"},
        tailscale={"exit_node": "home-router", "auth_key": AUTH_KEY},
        default="proxy",
        routes={"aitool-agy": "tailscale", "addon-browser": "direct"},
    )
    assert config.proxy is not None and config.proxy.scheme == "socks5"
    assert config.proxy.label == "proxy socks5://proxy.example.net:1080"
    assert config.tailscale is not None and config.tailscale.hostname == "palaia-route"
    assert config.route_of("hub") == "proxy"
    assert config.route_of("aitool-agy") == "tailscale"
    assert config.route_of("addon-browser") == "direct"
    assert config.kinds_in_use == ["proxy", "tailscale"]
    assert OWNER_PASSWORD not in repr(config) and KEY not in repr(config)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"version": 1}, "version must be 2"),
        ({"key": "abc"}, "key must be 64"),
        ({"routes": {"browser": "proxy"}}, "is not a component"),
        ({"routes": {"hub.tag": "proxy"}}, "is not a component"),
        ({"routes": {"hub": "vpn"}}, "must be 'direct', 'proxy' or 'tailscale'"),
        ({"default": "vpn"}, "default must be"),
        ({"routes": {"hub": "direct"}}, "no component is on the proxy or tailscale route"),
        ({"routes": {"hub": "tailscale"}}, "tailscale is null"),
        ({"proxy": None}, "proxy is null"),
        ({"proxy": {"url": "ftp://p:21"}}, "must start with http:// or socks5://"),
        ({"proxy": {"url": "http://p.example/x:8080"}}, "only scheme, host and port"),
        ({"proxy": {"url": "http://p.example:8080/path"}}, "only scheme, host and port"),
        ({"proxy": {"url": "http://p.example"}}, "names no port"),
        ({"proxy": {"url": "http://p:1", "password": OWNER_PASSWORD}}, "username is empty"),
        ({"proxy": {"url": "http://p:1", "username": "a:b"}}, 'cannot contain ":"'),
        ({"proxy": {"url": "http://p:1", "username": "u\r\nX: y"}}, "control character"),
        ({"surprise": 1}, "unknown fields"),
    ],
)
def test_an_unusable_config_is_refused_with_a_plain_reason(
    change: dict[str, Any], message: str
) -> None:
    data: dict[str, Any] = {
        "version": 2,
        "key": KEY,
        "proxy": {"url": "http://proxy.example:3128", "username": "u", "password": OWNER_PASSWORD},
        "tailscale": None,
        "routes": {"hub": "proxy"},
    }
    data.update(change)
    with pytest.raises(ConfigError, match=re.escape(message)) as info:
        parse_config(json.dumps(data))
    assert OWNER_PASSWORD not in str(info.value)
    assert KEY not in str(info.value)


def test_a_proxy_url_with_credentials_is_refused_without_echoing_them() -> None:
    with pytest.raises(ConfigError) as info:
        make_config(
            proxy={"url": f"http://user:{OWNER_PASSWORD}@proxy.example:3128"},
            routes={"hub": "proxy"},
        )
    assert "user name or password" in str(info.value)
    assert OWNER_PASSWORD not in str(info.value)


def test_tailscale_settings_are_checked() -> None:
    for bad, message in [
        ({"exit_node": ""}, "exit_node is missing"),
        ({"exit_node": "--accept-routes"}, "exit node's name or Tailscale IP"),
        ({"exit_node": "home", "hostname": "bad host"}, "hostname must be"),
        ({"exit_node": "home", "auth_key": f"{AUTH_KEY} x"}, "auth_key contains spaces"),
    ]:
        with pytest.raises(ConfigError, match=re.escape(message)) as info:
            make_config(tailscale=bad, routes={"hub": "tailscale"})
        assert AUTH_KEY not in str(info.value)
    ok = make_config(tailscale={"exit_node": "100.101.102.103"}, routes={"hub": "tailscale"})
    assert ok.tailscale is not None and ok.tailscale.auth_key is None


def test_the_command_refuses_a_bad_config_without_printing_secrets(
    capsys: pytest.CaptureFixture[str],
) -> None:
    text = json.dumps(
        {
            "version": 2,
            "key": KEY,
            "proxy": {"url": "http://proxy.example", "username": "u", "password": OWNER_PASSWORD},
            "routes": {"hub": "proxy"},
        }
    )
    with pytest.raises(SystemExit) as info:
        run_gateway({"PALAIA_ROUTE_CONFIG": text})
    assert info.value.code == 2
    err = capsys.readouterr().err
    assert "palaia route-gateway: proxy url names no port" in err
    assert OWNER_PASSWORD not in err and KEY not in err
    with pytest.raises(SystemExit):
        run_gateway({})
    assert "PALAIA_ROUTE_CONFIG is not set" in capsys.readouterr().err


def test_the_cli_has_the_route_gateway_command() -> None:
    from palaia_hub.cli import _build_parser

    assert _build_parser().parse_args(["route-gateway"]).command == "route-gateway"


# --------------------------------------------------------- authentication


def test_proxy_requests_need_the_components_credential() -> None:
    async def scenario() -> None:
        async with world() as w, Socks(w.targets, w.origin.port) as socks:
            async with gateway(w, proxy_config(socks, "socks5")) as gw:
                status, body = await connect(gw.port, "example.com:443", None)
                assert status == 407 and b'Proxy-Authenticate: Basic realm="palaia-route"' in body
                wrong = basic("hub", "0" * 40)
                assert (await connect(gw.port, "example.com:443", wrong))[0] == 407
                # Another component's password does not open this one.
                other = basic("hub", password("aitool-agy"))
                assert (await connect(gw.port, "example.com:443", other))[0] == 407
                unknown = basic("nobody", gateway_password(KEY, "nobody", "x"))
                assert (await connect(gw.port, "example.com:443", unknown))[0] == 407
                assert (await connect(gw.port, "example.com:443", "Bearer x"))[0] == 407
                assert socks.asked == []
                for user in ("hub", "addon-browser", "aitool-agy.run1"):
                    status, body = await connect(gw.port, "example.com:443", basic(user))
                    assert status == 200, (user, body)
                    assert b"ORIGIN GET /through" in body

    run(scenario())


def test_each_component_takes_its_own_route_and_direct_ones_are_refused() -> None:
    async def scenario() -> None:
        async with (
            world() as w,
            Socks(w.targets, w.origin.port) as proxy,
            Socks(w.targets, w.origin.port) as tailnet,
        ):
            config = make_config(
                proxy={"url": f"socks5://127.0.0.1:{proxy.port}"},
                tailscale={"exit_node": "home-router"},
                default="proxy",
                routes={"aitool-agy": "tailscale", "aitool-codex": "direct"},
            )
            node = FakeNode()
            async with gateway(
                w, config, tailscale=node, tailscale_socks=("127.0.0.1", tailnet.port)
            ) as gw:
                await gw.probe()
                assert (await connect(gw.port, "example.com:443", basic("hub")))[0] == 200
                assert proxy.asked[-1] == ("example.com", 443) and tailnet.asked == []
                before = len(proxy.asked)
                assert (await connect(gw.port, "example.com:443", basic("aitool-agy")))[0] == 200
                assert tailnet.asked[-1] == ("example.com", 443)
                assert len(proxy.asked) == before
                # Not listed: the default route (an add-on installed later).
                assert (await connect(gw.port, "example.com:443", basic("addon-new")))[0] == 200
                assert proxy.asked[-1] == ("example.com", 443)
                status, body = await connect(gw.port, "example.com:443", basic("aitool-codex"))
                assert status == 403 and b"this component is not on a route" in body

    run(scenario())


def test_the_default_direct_refuses_unlisted_components() -> None:
    async def scenario() -> None:
        async with world() as w, Socks(w.targets, w.origin.port) as socks:
            config = proxy_config(socks, "socks5", routes={"hub": "proxy"})
            async with gateway(w, config) as gw:
                status, body = await connect(gw.port, "example.com:443", basic("addon-x"))
                assert status == 403 and b"not on a route" in body
                assert socks.asked == []

    run(scenario())


# --------------------------------------------------------------- upstreams


def test_an_http_proxy_gets_connect_with_the_owners_credential_only() -> None:
    async def scenario() -> None:
        async with (
            world() as w,
            HttpProxy(w.targets, w.origin.port, auth=("owner", OWNER_PASSWORD)) as proxy,
        ):
            async with gateway(w, proxy_config(proxy, "http")) as gw:
                status, body = await connect(gw.port, "example.com:443", basic("hub"))
                assert status == 200 and b"ORIGIN GET /through" in body
                line, headers = proxy.heads[-1]
                assert line == "CONNECT example.com:443 HTTP/1.1"
                expected = "Basic " + base64.b64encode(f"owner:{OWNER_PASSWORD}".encode()).decode()
                assert headers["proxy-authorization"] == expected
                assert w.direct == []

    run(scenario())


def test_plain_http_goes_to_an_http_proxy_in_absolute_form() -> None:
    async def scenario() -> None:
        async with (
            world() as w,
            HttpProxy(w.targets, w.origin.port, auth=("owner", OWNER_PASSWORD)) as proxy,
        ):
            async with gateway(w, proxy_config(proxy, "http")) as gw:
                request = (
                    "POST http://example.com/form?q=1 HTTP/1.1\r\nHost: example.com\r\n"
                    f"Proxy-Authorization: {basic('addon-browser')}\r\n"
                    "Connection: keep-alive, X-Hop\r\nX-Hop: 1\r\nKeep-Alive: 5\r\n"
                    "X-End: kept\r\nContent-Length: 5\r\n\r\nhello"
                    # Anything after the body must not reach the upstream.
                    "GET http://other.example/ HTTP/1.1\r\n\r\n"
                )
                answer = await exchange(gw.port, request.encode())
                assert answer.startswith(b"HTTP/1.1 200 OK")
                assert answer.endswith(b"ORIGIN POST http://example.com/form?q=1 HTTP/1.1 hello")
                line, headers = proxy.heads[-1]
                assert line == "POST http://example.com/form?q=1 HTTP/1.1"
                assert headers["proxy-authorization"].startswith("Basic ")
                assert base64.b64decode(headers["proxy-authorization"][6:]).decode() == (
                    f"owner:{OWNER_PASSWORD}"
                )
                assert "x-hop" not in headers and "keep-alive" not in headers
                assert headers["x-end"] == "kept" and headers["connection"] == "close"
                assert len(w.origin.requests) == 1
                assert [h for h in proxy.asked if h[0] == "other.example"] == []

    run(scenario())


def test_the_owners_wrong_proxy_password_is_a_plain_502() -> None:
    async def scenario() -> None:
        async with world() as w, HttpProxy(w.targets, w.origin.port, auth=("o", "right")) as proxy:
            config = proxy_config(
                proxy, "http", proxy_extra={"username": "o", "password": OWNER_PASSWORD}
            )
            async with gateway(w, config) as gw:
                status, body = await connect(gw.port, "example.com:443", basic("hub"))
                assert status == 502
                assert body.endswith(b"the proxy refused the user name or password\n")
                answer = await exchange(
                    gw.port,
                    f"GET http://example.com/ HTTP/1.1\r\nProxy-Authorization: {basic('hub')}"
                    "\r\n\r\n".encode(),
                )
                assert answer.startswith(b"HTTP/1.1 502")
                assert b"the proxy refused the user name or password" in answer
                assert gw.routes["proxy"].state == "unreachable"
                assert gw.users["hub"].last_error == "the proxy refused the user name or password"

    run(scenario())


def test_socks5_with_sign_in_gets_the_name_not_an_address() -> None:
    async def scenario() -> None:
        async with (
            world() as w,
            Socks(w.targets, w.origin.port, auth=("owner", OWNER_PASSWORD)) as socks,
        ):
            async with gateway(w, proxy_config(socks, "socks5")) as gw:
                status, body = await connect(gw.port, "example.com:443", basic("aitool-agy"))
                assert status == 200 and b"ORIGIN GET /through" in body
                assert socks.asked == [("example.com", 443)] and socks.address_types == [3]
                answer = await exchange(
                    gw.port,
                    "GET http://example.com:8080/page HTTP/1.1\r\nHost: example.com:8080\r\n"
                    f"Proxy-Authorization: {basic('hub')}\r\n\r\n".encode(),
                )
                assert answer.endswith(b"ORIGIN GET /page HTTP/1.1 ")
                assert w.origin.requests[-1][1]["host"] == "example.com:8080"
                assert "proxy-authorization" not in w.origin.requests[-1][1]
                assert socks.asked[-1] == ("example.com", 8080)
                # A public address literal goes as an address.
                assert (await connect(gw.port, f"{PUBLIC}:443", basic("hub")))[0] == 200
                assert socks.address_types[-1] == 1
                assert w.direct == []

    run(scenario())


def test_socks5_wrong_sign_in_and_a_target_it_cannot_reach() -> None:
    async def scenario() -> None:
        async with world() as w, Socks(w.targets, w.origin.port, auth=("o", "right")) as socks:
            config = proxy_config(
                socks, "socks5", proxy_extra={"username": "o", "password": OWNER_PASSWORD}
            )
            async with gateway(w, config) as gw:
                status, body = await connect(gw.port, "example.com:443", basic("hub"))
                assert status == 502 and b"the proxy refused the user name or password" in body
        async with world() as w, Socks(w.targets, w.origin.port, reply=4) as socks:
            async with gateway(w, proxy_config(socks, "socks5")) as gw:
                status, body = await connect(gw.port, "example.com:443", basic("hub"))
                assert status == 502
                assert b"the proxy could not reach example.com:443 (host unreachable)" in body
        async with world() as w, Socks(w.targets, w.origin.port, auth=("o", "p")) as socks:
            config = proxy_config(socks, "socks5", proxy_extra={"username": None, "password": None})
            async with gateway(w, config) as gw:
                status, body = await connect(gw.port, "example.com:443", basic("hub"))
                assert status == 502 and b"the proxy wants a user name and password" in body

    run(scenario())


def test_an_upstream_that_is_down_gives_502_and_nothing_goes_direct() -> None:
    async def scenario() -> None:
        async with world() as w:
            closed = Socks(w.targets, w.origin.port)
            async with closed:
                port = closed.port
            config = make_config(
                proxy={"url": f"socks5://127.0.0.1:{port}"}, routes={"addon-browser": "proxy"}
            )
            async with gateway(w, config) as gw:
                status, body = await connect(gw.port, "example.com:443", basic("addon-browser"))
                assert status == 502
                assert b"cannot connect to the proxy socks5://127.0.0.1:" in body
                assert b"connection refused" in body
                answer = await exchange(
                    gw.port,
                    "GET http://example.com/ HTTP/1.1\r\n"
                    f"Proxy-Authorization: {basic('addon-browser')}\r\n\r\n".encode(),
                )
                assert answer.startswith(b"HTTP/1.1 502")
                assert w.direct == [] and w.origin.requests == []
                assert gw.routes["proxy"].state == "unreachable"

    run(scenario())


def test_the_exit_node_route_passes_nothing_until_the_exit_node_is_up() -> None:
    async def scenario() -> None:
        async with world() as w, Socks(w.targets, w.origin.port) as tailnet:
            config = make_config(
                tailscale={"exit_node": "home-router", "auth_key": AUTH_KEY},
                routes={"addon-browser": "tailscale"},
            )
            node = FakeNode(ok=False, detail="the exit node home-router is offline")
            async with gateway(
                w, config, tailscale=node, tailscale_socks=("127.0.0.1", tailnet.port)
            ) as gw:
                await gw.probe()
                status, body = await connect(gw.port, "example.com:443", basic("addon-browser"))
                assert status == 502 and b"the exit node home-router is offline" in body
                assert tailnet.asked == [] and w.direct == []
                node.ok, node.detail = True, "exit node home-router online"
                await gw.probe()
                assert gw.routes["tailscale"].state == "reachable"
                assert gw.routes["tailscale"].address == ADDRESS
                status, _ = await connect(gw.port, "example.com:443", basic("addon-browser"))
                assert status == 200 and tailnet.asked[-1] == ("example.com", 443)

    run(scenario())


# ------------------------------------------------------------ destinations


def test_local_destinations_go_direct_for_add_ons_only() -> None:
    async def scenario() -> None:
        async with world() as w, Socks(w.targets, w.origin.port) as socks:
            w.names["nas.lan"] = ["10.20.0.5"]
            w.names["intranet.example.com"] = ["192.168.7.9"]
            async with gateway(w, proxy_config(socks, "socks5")) as gw:
                for target, dialed in [
                    ("nas.lan:8080", ("10.20.0.5", 8080)),
                    ("intranet.example.com:443", ("192.168.7.9", 443)),
                    ("192.168.1.10:80", ("192.168.1.10", 80)),
                    ("[fd7a:115c:a1e0::5]:443", ("fd7a:115c:a1e0::5", 443)),
                ]:
                    status, body = await connect(gw.port, target, basic("addon-browser"))
                    assert status == 200 and b"ORIGIN GET /through" in body, target
                    assert w.direct[-1] == dialed
                answer = await exchange(
                    gw.port,
                    "GET http://nas.lan:8080/x HTTP/1.1\r\n"
                    f"Proxy-Authorization: {basic('addon-browser')}\r\n\r\n".encode(),
                )
                assert answer.endswith(b"ORIGIN GET /x HTTP/1.1 ")
                assert socks.asked == []
                dialed_before = len(w.direct)
                for user in ("hub", "hub.check1", "aitool-agy"):
                    for target in ("nas.lan:8080", "intranet.example.com:443", "10.0.0.1:80"):
                        status, body = await connect(gw.port, target, basic(user))
                        assert status == 403, (user, target)
                        assert (
                            b"local addresses are reached directly, not through the route" in body
                        )
                assert len(w.direct) == dialed_before and socks.asked == []
                # A local name that resolves to a public address is neither
                # dialed directly nor sent through the route.
                w.names["odd.internal"] = [PUBLIC]
                status, body = await connect(gw.port, "odd.internal:443", basic("addon-browser"))
                assert status == 403 and b"local name but resolves to a public address" in body
                assert len(w.direct) == dialed_before and socks.asked == []

    run(scenario())


@pytest.mark.parametrize(
    "target",
    [
        "127.0.0.1:80",
        "[::1]:80",
        "localhost:80",
        "0.0.0.0:80",
        "224.0.0.1:80",
        "255.255.255.255:80",
        "[::ffff:127.0.0.1]:80",
        "172.30.0.9:80",
        "[fd00:30::9]:80",
        "rebind.example.com:80",
        "own.example.com:80",
        "mixed.example.com:80",
    ],
)
def test_loopback_and_the_gateways_own_networks_are_refused(target: str) -> None:
    async def scenario() -> None:
        async with world() as w, Socks(w.targets, w.origin.port) as socks:
            w.names.update(
                {
                    "localhost": ["127.0.0.1"],
                    "rebind.example.com": ["127.0.0.1"],
                    "own.example.com": ["172.30.1.1"],
                    "mixed.example.com": [PUBLIC, "172.30.1.2"],
                }
            )
            async with gateway(w, proxy_config(socks, "socks5")) as gw:
                for user in ("addon-browser", "hub"):
                    status, body = await connect(gw.port, target, basic(user))
                    assert status == 403, (user, target, body)
                assert w.direct == [] and socks.asked == []

    run(scenario())


def test_local_addresses_are_refused_when_the_own_networks_are_unknown() -> None:
    async def scenario() -> None:
        async with world() as w, Socks(w.targets, w.origin.port) as socks:
            async with gateway(w, proxy_config(socks, "socks5"), own_networks=lambda: None) as gw:
                status, body = await connect(gw.port, "10.1.2.3:80", basic("addon-browser"))
                assert status == 403 and b"cannot read its own networks" in body
                assert (await connect(gw.port, "example.com:443", basic("addon-browser")))[0] == 200

    run(scenario())


def test_the_own_networks_are_read_from_proc(tmp_path: Path) -> None:
    route = tmp_path / "route"
    route.write_text(
        "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
        "eth0\t00000000\t010012AC\t0003\t0\t0\t0\t00000000\t0\t0\t0\n"
        "eth0\t000012AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n"
        "eth1\t00001EAC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n"
        "eth1\t0000000A\t010012AC\t0003\t0\t0\t0\t000000FF\t0\t0\t0\n"
    )
    inet6 = tmp_path / "if_inet6"
    inet6.write_text(
        "00000000000000000000000000000001 01 80 10 80       lo\n"
        "fd000030000000000000000000000002 02 40 00 00     eth0\n"
        "fe800000000000000000000000000002 02 40 20 80     eth0\n"
    )
    nets = read_own_networks(str(route), str(inet6))
    assert nets == [
        ipaddress.ip_network("172.18.0.0/16"),
        ipaddress.ip_network("172.30.0.0/16"),
        ipaddress.ip_network("fd00:30::/64"),
        ipaddress.ip_network("fe80::/64"),
    ]
    assert read_own_networks(str(tmp_path / "missing"), str(inet6)) is None
    assert read_own_networks(str(route), str(tmp_path / "missing")) is not None


# ----------------------------------------------------- status, probe, logs


def test_status_and_probe_report_routes_and_users_without_secrets(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    passwords: list[str] = []

    async def scenario() -> dict[str, Any]:
        async with (
            world() as w,
            Socks(w.targets, w.origin.port, auth=("owner", OWNER_PASSWORD)) as socks,
        ):
            async with gateway(w, proxy_config(socks, "socks5")) as gw:
                passwords.extend([password("hub"), password("aitool-agy.run7")])
                token = status_token(KEY)
                answer = await exchange(gw.port, b"GET /status HTTP/1.1\r\n\r\n")
                assert answer.startswith(b"HTTP/1.1 401")
                answer = await exchange(
                    gw.port, b"GET /status HTTP/1.1\r\nAuthorization: Bearer nope\r\n\r\n"
                )
                assert answer.startswith(b"HTTP/1.1 401")
                answer = await exchange(
                    gw.port,
                    f"GET /probe HTTP/1.1\r\nAuthorization: Bearer {token}\r\n\r\n".encode(),
                )
                assert answer.startswith(b"HTTP/1.1 405")
                await connect(gw.port, "example.com:443", basic("hub"))
                await connect(gw.port, "example.com:443", basic("aitool-agy.run7"))
                await connect(gw.port, "127.0.0.1:22", basic("aitool-agy.run7"))
                await connect(gw.port, "example.com:443", basic("hub", "f" * 40))
                answer = await exchange(
                    gw.port,
                    f"POST /probe HTTP/1.1\r\nAuthorization: Bearer {token}\r\n"
                    "Content-Length: 0\r\n\r\n".encode(),
                )
                assert answer.startswith(b"HTTP/1.1 200")
                assert b"Content-Type: application/json" in answer
                probed = json.loads(answer.split(b"\r\n\r\n", 1)[1])
                assert ("address.example", 80) in socks.probed
                answer = await exchange(
                    gw.port,
                    f"GET /status HTTP/1.1\r\nAuthorization: Bearer {token}\r\n\r\n".encode(),
                )
                assert json.loads(answer.split(b"\r\n\r\n", 1)[1])["routes"] == probed["routes"]
                return probed  # type: ignore[no-any-return]

    status = run(scenario())
    assert set(status) == {"version", "started_at", "routes", "users"}
    route = status["routes"]["proxy"]
    assert set(route) == {
        "state",
        "target",
        "detail",
        "address",
        "checked_at",
        "last_ok_at",
        "last_error_at",
    }
    assert route["state"] == "reachable" and route["address"] == ADDRESS
    assert route["target"].startswith("proxy socks5://127.0.0.1:")
    assert route["checked_at"] and route["last_ok_at"]
    assert status["users"]["hub"]["connections"] == 1
    assert status["users"]["hub"]["last_error"] is None
    agy = status["users"]["aitool-agy.run7"]
    assert agy["connections"] == 2 and agy["last_error"] == "loopback addresses are refused"
    everything = json.dumps(status) + caplog.text
    for secret in (
        OWNER_PASSWORD,
        KEY,
        status_token(KEY),
        *passwords,
        "f" * 40,
        base64.b64encode(f"owner:{OWNER_PASSWORD}".encode()).decode(),
    ):
        assert secret not in everything
    assert "refused aitool-agy.run7 → 127.0.0.1:22: loopback addresses are refused" in caplog.text


def test_a_failed_probe_says_why_and_logs_no_query_strings(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)

    async def scenario() -> None:
        async with world() as w, Socks(w.targets, w.origin.port, reply=5) as socks:
            async with gateway(w, proxy_config(socks, "socks5")) as gw:
                await gw.probe()
                state = gw.routes["proxy"]
                assert state.state == "unreachable" and state.address is None
                assert "address service is not reachable" in state.detail
                assert state.last_error_at and not state.last_ok_at
                await exchange(
                    gw.port,
                    "GET http://example.com/x?token=s3cr3t HTTP/1.1\r\n"
                    f"Proxy-Authorization: {basic('hub')}\r\n\r\n".encode(),
                )

    run(scenario())
    assert "example.com:80" in caplog.text and "s3cr3t" not in caplog.text


def test_the_user_counters_are_bounded() -> None:
    async def scenario() -> None:
        async with world() as w, Socks(w.targets, w.origin.port) as socks:
            async with gateway(w, proxy_config(socks, "socks5")) as gw:
                for i in range(510):
                    gw._count(f"hub.t{i}", None)
                assert len(gw.users) == 500
                assert "hub.t0" not in gw.users and "hub.t509" in gw.users

    run(scenario())


# ------------------------------------------------------------------ limits


def test_limits_on_headers_connections_and_idle_tunnels() -> None:
    async def scenario() -> None:
        async with world() as w, Socks(w.targets, w.origin.port) as socks:
            async with gateway(w, proxy_config(socks, "socks5")) as gw:
                big = b"GET http://example.com/ HTTP/1.1\r\nX: " + b"a" * 20000 + b"\r\n\r\n"
                assert (await exchange(gw.port, big)).startswith(b"HTTP/1.1 431")
                assert (await exchange(gw.port, b"BREW /pot HTCPCP\r\n\r\n")).startswith(
                    b"HTTP/1.1 400"
                )
                smuggled = (
                    f"GET http://example.com/ HTTP/1.1\r\nProxy-Authorization: {basic('hub')}"
                    "\r\nX-A: 1\nGET http://10.0.0.1/ HTTP/1.1\r\n\r\n"
                ).encode()
                answer = await exchange(gw.port, smuggled)
                assert answer.startswith(b"HTTP/1.1 400") and socks.asked == []
            async with gateway(w, proxy_config(socks, "socks5"), max_connections=1) as gw:
                reader, writer = await asyncio.open_connection("127.0.0.1", gw.port)
                await asyncio.sleep(0.1)
                answer = await exchange(gw.port, b"GET /status HTTP/1.1\r\n\r\n")
                assert answer.startswith(b"HTTP/1.1 503")
                writer.close()
            async with gateway(w, proxy_config(socks, "socks5"), idle_timeout=0.4) as gw:
                reader, writer = await asyncio.open_connection("127.0.0.1", gw.port)
                writer.write(
                    f"CONNECT example.com:443 HTTP/1.1\r\nProxy-Authorization: {basic('hub')}"
                    "\r\n\r\n".encode()
                )
                assert (await reader.readuntil(b"\r\n\r\n")).startswith(b"HTTP/1.1 200")
                # Nothing sent either way: the gateway closes the tunnel.
                assert await asyncio.wait_for(reader.read(), 5) == b""
                writer.close()

    run(scenario())


# --------------------------------------------------------------- tailscale


class FakeTailscale:
    """Stands in for the tailscale CLI, tailscaled and its LocalAPI."""

    def __init__(self, state: str, runtime: Path) -> None:
        self.state = state
        self.runtime = runtime
        self.commands: list[list[str]] = []
        self.spawned: list[list[str]] = []
        self.key_seen: str | None = None
        self.fail_set = 0
        self.status: dict[str, Any] = {"BackendState": state}
        self.pong: dict[str, Any] = {}

    async def run(self, args: Sequence[str]) -> tuple[int, str]:
        self.commands.append(list(args))
        if "up" in args:
            key_arg = next(a for a in args if a.startswith("--auth-key=file:"))
            path = Path(key_arg.removeprefix("--auth-key=file:"))
            assert path.parent == self.runtime
            assert path.stat().st_mode & 0o777 == 0o600
            self.key_seen = path.read_text()
            self.status["BackendState"] = "Running"
            return 0, ""
        if "set" in args and self.fail_set:
            self.fail_set -= 1
            return 1, f"invalid value for --exit-node: no node found for {AUTH_KEY}"
        return 0, ""

    async def spawn(self, args: Sequence[str]) -> Any:
        self.spawned.append(list(args))

        class Daemon:
            returncode: int | None = None

            def __init__(self) -> None:
                self.stopped = asyncio.Event()

            async def wait(self) -> int:
                await self.stopped.wait()
                return 0

            def terminate(self) -> None:
                self.returncode = 0
                self.stopped.set()

        return Daemon()

    async def api(self, method: str, path: str, timeout: float) -> Any:
        if path.startswith("/localapi/v0/status"):
            assert method == "GET"
            return self.status
        if path.startswith("/localapi/v0/ping"):
            assert method == "POST" and "type=disco" in path
            return self.pong
        raise AssertionError(path)


def make_node(
    fake: FakeTailscale, state_dir: Path, auth_key: str | None = AUTH_KEY
) -> TailscaleNode:
    return TailscaleNode(
        TailscaleSettings(exit_node="home-router", auth_key=auth_key, hostname="palaia-route"),
        state_dir=state_dir,
        runtime_dir=fake.runtime,
        runner=fake.run,
        spawner=fake.spawn,
        local_api=fake.api,
        retry_delay=0.01,
        poll_delay=0.01,
    )


async def settle(node: TailscaleNode) -> None:
    assert node._setup_task is not None
    await asyncio.wait_for(asyncio.shield(node._setup_task), 5)


def test_tailscale_first_sign_in_then_exit_node(tmp_path: Path) -> None:
    runtime = tmp_path / "run"
    runtime.mkdir(mode=0o700)
    fake = FakeTailscale("NeedsLogin", runtime)
    state = tmp_path / "state"

    async def scenario() -> None:
        node = make_node(fake, state)
        await node.start()
        await settle(node)
        assert node.exit_node_selected
        await node.stop()

    run(scenario())
    (daemon,) = fake.spawned
    assert daemon[0] == "tailscaled"
    assert "--tun=userspace-networking" in daemon
    assert "--socks5-server=127.0.0.1:1055" in daemon
    assert f"--statedir={state}" in daemon and f"--socket={runtime}/tailscaled.sock" in daemon
    assert "--port=0" in daemon and "--no-logs-no-support" in daemon
    up, set_cmd = fake.commands
    assert up[:2] == ["tailscale", f"--socket={runtime}/tailscaled.sock"]
    assert up[2:5] == ["up", "--reset", "--hostname=palaia-route"]
    assert "--timeout=60s" in up and "--force-reauth" not in up
    assert set_cmd[2:] == ["set", "--exit-node=home-router", "--exit-node-allow-lan-access=false"]
    assert fake.key_seen == AUTH_KEY
    assert not (runtime / "tailscale-auth-key").exists()
    assert all(AUTH_KEY not in " ".join(c) for c in fake.commands + fake.spawned)
    stored = (state / "auth-key.sha256").read_text().strip()
    assert stored == hashlib.sha256(AUTH_KEY.encode()).hexdigest()
    assert state.stat().st_mode & 0o777 == 0o700


def test_tailscale_signs_in_again_only_when_needed(tmp_path: Path) -> None:
    runtime = tmp_path / "run"
    runtime.mkdir()
    state = tmp_path / "state"
    state.mkdir()
    (state / "auth-key.sha256").write_text(hashlib.sha256(AUTH_KEY.encode()).hexdigest())

    async def once(state_name: str, key: str | None) -> FakeTailscale:
        fake = FakeTailscale(state_name, runtime)
        node = make_node(fake, state, auth_key=key)
        await node.start()
        await settle(node)
        await node.stop()
        return fake

    # Signed in, same key: no `up`, only the exit node.
    fake = run(once("Running", AUTH_KEY))
    assert [c[2] for c in fake.commands] == ["set"]
    # Signed in, no key given (the state on the volume suffices).
    fake = run(once("Running", None))
    assert [c[2] for c in fake.commands] == ["set"]
    # The owner replaced the key: sign in again, forcing reauthentication.
    fake = run(once("Running", "tskey-auth-new-key"))
    assert fake.commands[0][2] == "up" and "--force-reauth" in fake.commands[0]
    assert fake.key_seen == "tskey-auth-new-key"


def test_tailscale_signed_out_without_a_key_says_so(tmp_path: Path) -> None:
    runtime = tmp_path / "run"
    runtime.mkdir()
    fake = FakeTailscale("NeedsLogin", runtime)

    async def scenario() -> tuple[bool, str]:
        node = make_node(fake, tmp_path / "state", auth_key=None)
        await node.start()
        await settle(node)
        result = await node.check()
        await node.stop()
        return result

    ok, detail = run(scenario())
    assert not ok and "signed out of the tailnet" in detail
    assert fake.commands == []


def test_tailscale_retries_the_exit_node_and_reports_its_health(tmp_path: Path) -> None:
    runtime = tmp_path / "run"
    runtime.mkdir()
    fake = FakeTailscale("Running", runtime)
    fake.fail_set = 2

    async def scenario() -> list[tuple[bool, str]]:
        node = make_node(fake, tmp_path / "state", auth_key=None)
        selected: list[bool] = []
        node.on_selected = lambda: selected.append(True)
        await node.start()
        await settle(node)
        assert selected == [True]
        results = []
        results.append(await node.check())  # no exit node in the status yet
        fake.status["ExitNodeStatus"] = {
            "ID": "nXYZ",
            "Online": False,
            "TailscaleIPs": ["100.101.102.103/32"],
        }
        results.append(await node.check())
        fake.status["ExitNodeStatus"]["Online"] = True
        fake.pong = {"Err": "timeout"}
        results.append(await node.check())
        fake.pong = {}
        results.append(await node.check())
        fake.status["BackendState"] = "NeedsMachineAuth"
        results.append(await node.check())
        await node.stop()
        return results

    results = run(scenario())
    assert [c[2] for c in fake.commands] == ["set", "set", "set"]
    assert results == [
        (False, "no exit node in use: home-router was not found or not offered to this device"),
        (False, "the exit node home-router is offline"),
        (False, "the exit node home-router does not answer (timeout)"),
        (True, "exit node home-router online"),
        (False, "the device waits for approval in the Tailscale admin console"),
    ]


def test_tailscale_errors_never_carry_the_auth_key(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    runtime = tmp_path / "run"
    runtime.mkdir()
    fake = FakeTailscale("Running", runtime)
    fake.fail_set = 10_000

    async def scenario() -> str:
        node = make_node(fake, tmp_path / "state")
        (tmp_path / "state").mkdir(exist_ok=True)
        (tmp_path / "state" / "auth-key.sha256").write_text(
            hashlib.sha256(AUTH_KEY.encode()).hexdigest()
        )
        await node.start()
        await asyncio.sleep(0.1)
        detail = node.setup_detail
        await node.stop()
        return detail

    detail = run(scenario())
    assert detail.startswith("cannot use the exit node home-router:")
    assert AUTH_KEY not in detail and AUTH_KEY not in caplog.text
    # The same failure is logged once, not on every retry.
    assert caplog.text.count("cannot use the exit node") == 1


# ------------------------------------------------------------------ image


def test_the_hub_image_carries_pinned_tailscale_binaries() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    stage = text[text.index(" AS tailscale") :]
    assert "ARG TAILSCALE_VERSION=1.106.6" in stage
    assert "c5913f5e0ffe507759df6bdc318c6668b808dd798dd48ccdb085403c3b702eb7" in stage
    assert "76acc25127c51ea02241030e996e986144d8b9e1097140bba84bd37853ed0c28" in stage
    assert "sha256sum -c -" in stage
    runtime = text[text.index("AS runtime") :]
    assert "COPY --from=tailscale /out/tailscale /out/tailscaled /usr/local/bin/" in runtime


# ------------------------------------------------- tailscaled's LocalAPI reply


async def _reply_in(*parts: bytes, end: bool = True) -> tuple[bytes, bytes]:
    """The reply read while ``parts`` arrive one after another."""
    reader = asyncio.StreamReader(limit=1 << 20)
    task = asyncio.create_task(read_http_reply(reader))
    for part in parts:
        reader.feed_data(part)
        for _ in range(3):
            await asyncio.sleep(0)
    if end:
        reader.feed_eof()
    return await asyncio.wait_for(task, 5)


def test_a_local_api_reply_is_read_whole_however_it_arrives() -> None:
    """#1259: the head and the JSON body came in separate reads, and only the
    head was read."""
    head = b"HTTP/1.0 200 OK\r\nContent-Type: application/json"
    body = b'{"BackendState": "Running"}'
    assert asyncio.run(_reply_in(head + b"\r\n\r\n", body[:9], body[9:])) == (head, body)
    assert asyncio.run(_reply_in(head[:5], head[5:] + b"\r\n", b"\r\n" + body)) == (head, body)
    # A named length ends the body without waiting for the connection's end.
    sized = head + b"\r\ncontent-length: %d" % len(body)
    assert asyncio.run(_reply_in(sized + b"\r\n\r\n", body, end=False)) == (sized, body)


@pytest.mark.parametrize(
    "parts",
    [
        (b"HTTP/1.0 200 OK\r\n",),
        (b"HTTP/1.0 200 OK\r\nContent-Length: 10\r\n\r\n", b"{}"),
        (b"HTTP/1.0 200 OK\r\nContent-Length: 9999999\r\n\r\n",),
        (b"HTTP/1.0 200 OK\r\nContent-Length: x\r\n\r\n",),
        (b"HTTP/1.0 200 OK\r\n\r\n", b"x" * (1 << 19), b"x" * (1 << 19)),
    ],
)
def test_a_local_api_reply_cut_short_or_too_large_is_refused(
    parts: tuple[bytes, ...],
) -> None:
    with pytest.raises(OSError):
        asyncio.run(_reply_in(*parts))


def test_the_local_api_answers_over_a_socket_that_sends_head_and_body_apart(
    tmp_path: Path,
) -> None:
    async def tailscaled(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n")
        await writer.drain()
        await asyncio.sleep(0.05)
        writer.write(b'{"BackendState": "Running"}')
        writer.close()

    async def ask() -> Any:
        path = str(tmp_path / "tailscaled.sock")
        async with await asyncio.start_unix_server(tailscaled, path):
            return await unix_local_api(path)("GET", "/localapi/v0/status", 5)

    assert asyncio.run(ask()) == {"BackendState": "Running"}
