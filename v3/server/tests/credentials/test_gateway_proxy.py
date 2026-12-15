"""Issue #1045: behind an outbound proxy the private-network boundary still holds.

The hub resolves and checks a bound name itself and asks the proxy for a
tunnel to exactly the address it checked, never to the name, which the
proxy would resolve on its own. A name on a private network is refused
before the proxy hears of it. Only a credential the owner allowed on the
private network asks for its tunnel by name.

The proxy here is a small ``CONNECT`` proxy that records what it was asked
for and tunnels the allowed targets to the fake API.
"""

from __future__ import annotations

import contextlib
import select
import socket
import socketserver
import threading
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import httpcore
import httpx
import pytest

from palaia_hub.credentials import TestSeam as Seam
from palaia_hub.credentials.addresses import CheckedBackend, CheckedTransport
from palaia_hub.credentials.addresses import environment_proxy_mounts as proxy_mounts

from .conftest import API_HOST, CANARY_SECRET, FakeApi, Hub, TlsFiles, make_hub

pytestmark = pytest.mark.anyio

URL = f"https://{API_HOST}"
PUBLIC = "93.184.215.14"


@dataclass
class FakeProxy:
    """A ``CONNECT`` proxy: ``routes`` maps an asked-for target to a local port."""

    port: int = 0
    routes: dict[str, int] = field(default_factory=dict)
    asked: list[str] = field(default_factory=list)
    auth: list[str] = field(default_factory=list)


def _pipe(a: socket.socket, b: socket.socket) -> None:
    sockets = [a, b]
    while True:
        ready, _, _ = select.select(sockets, [], [], 10)
        if not ready:
            return
        for sock in ready:
            data = sock.recv(65536)
            if not data:
                return
            (b if sock is a else a).sendall(data)


@pytest.fixture
def proxy() -> Iterator[FakeProxy]:
    made = FakeProxy()

    class Handler(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            head = b""
            while b"\r\n\r\n" not in head:
                piece = self.request.recv(4096)
                if not piece:
                    return
                head += piece
            lines = head.split(b"\r\n\r\n", 1)[0].decode("latin-1").split("\r\n")
            method, target, _ = lines[0].split(" ", 2)
            made.asked.append(target)
            made.auth.extend(
                line.split(":", 1)[1].strip()
                for line in lines[1:]
                if line.lower().startswith("proxy-authorization:")
            )
            port = made.routes.get(target)
            if method != "CONNECT" or port is None:
                self.request.sendall(b"HTTP/1.1 403 Forbidden\r\ncontent-length: 0\r\n\r\n")
                return
            with socket.create_connection(("127.0.0.1", port)) as upstream:
                self.request.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                _pipe(self.request, upstream)

    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    made.port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield made
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def answers() -> dict[str, list[tuple[str, int]]]:
    return {}


@pytest.fixture
async def proxied_hub(
    tmp_path: Path,
    fake_api: FakeApi,
    test_ca: TlsFiles,
    proxy: FakeProxy,
    answers: dict[str, list[tuple[str, int]]],
) -> AsyncIterator[Hub]:
    seam = Seam(
        resolve=answers,
        extra_ca_file=test_ca.ca_file,
        proxy=f"http://user:secret@127.0.0.1:{proxy.port}",
    )
    async with make_hub(tmp_path / "home", fake_api, seam) as made:
        yield made


def _refused(response: httpx.Response, code: str) -> dict[str, str]:
    assert response.status_code >= 400, response.text
    body: dict[str, str] = response.json()
    assert body["error"] == code, response.text
    return body


async def test_the_tunnel_goes_to_the_checked_address(
    proxied_hub: Hub, proxy: FakeProxy, answers: dict[str, list[tuple[str, int]]]
) -> None:
    answers[API_HOST] = [(PUBLIC, 443)]
    proxy.routes[f"{PUBLIC}:443"] = proxied_hub.api.port
    await proxied_hub.higgsfield()
    response = await proxied_hub.forward(f"{URL}/echo")
    assert response.status_code == 200, response.text
    assert proxy.asked == [f"{PUBLIC}:443"], "the proxy was asked for the name"
    # TLS and the request still name the service.
    assert proxied_hub.api.last().host == API_HOST
    assert CANARY_SECRET in proxied_hub.api.last().headers["authorization"]
    assert proxy.auth and proxy.auth[0].startswith("Basic ")


async def test_a_private_name_never_reaches_the_proxy(
    proxied_hub: Hub, proxy: FakeProxy, answers: dict[str, list[tuple[str, int]]]
) -> None:
    """The proxy would resolve the name itself and could reach the private service."""
    answers[API_HOST] = [("10.0.0.5", 443)]
    proxy.routes[f"{API_HOST}:443"] = proxied_hub.api.port
    await proxied_hub.higgsfield()
    body = _refused(await proxied_hub.forward(f"{URL}/echo"), "no_binding")
    assert "private network" in body["message"]
    assert proxy.asked == []
    assert proxied_hub.api.seen == []


async def test_the_owners_own_service_is_reached_by_name(
    proxied_hub: Hub, proxy: FakeProxy, answers: dict[str, list[tuple[str, int]]]
) -> None:
    answers[API_HOST] = [("10.0.0.5", 443)]
    proxy.routes[f"{API_HOST}:443"] = proxied_hub.api.port
    await proxied_hub.higgsfield()
    proxied_hub.service.update("hf", private_network=True)
    response = await proxied_hub.forward(f"{URL}/echo")
    assert response.status_code == 200, response.text
    assert proxy.asked == [f"{API_HOST}:443"]


async def test_a_proxy_that_refuses_the_address_gets_no_credential_elsewhere(
    proxied_hub: Hub, proxy: FakeProxy, answers: dict[str, list[tuple[str, int]]]
) -> None:
    """A proxy that tunnels only to names refuses; nothing falls back to the name."""
    answers[API_HOST] = [(PUBLIC, 443)]
    proxy.routes[f"{API_HOST}:443"] = proxied_hub.api.port
    await proxied_hub.higgsfield()
    body = _refused(await proxied_hub.forward(f"{URL}/echo"), "upstream_unreachable")
    assert "outbound proxy" in body["message"]
    assert proxy.asked == [f"{PUBLIC}:443"]
    assert proxied_hub.api.seen == []


def test_the_environments_proxies_tunnel_through_checked_transports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("HTTP_PROXY", "ALL_PROXY", "http_proxy", "all_proxy", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://egress.internal:3128")
    monkeypatch.setenv("NO_PROXY", "direct.example")
    built: list[httpx.Proxy] = []

    def backend(proxy: httpx.Proxy) -> CheckedBackend:
        built.append(proxy)
        return CheckedBackend(allow_private=False, proxy=proxy)

    mounts = proxy_mounts(True, backend)
    assert isinstance(mounts["https://"], CheckedTransport)
    assert mounts["all://*direct.example"] is None
    assert [str(p.url) for p in built] == ["http://egress.internal:3128"]


async def test_a_proxy_kind_without_tunnels_fails_each_connection() -> None:
    """A SOCKS proxy in the environment fails the gateway's requests, not the hub."""
    backend = CheckedBackend(allow_private=False, proxy=httpx.Proxy("socks5://127.0.0.1:1080"))
    with pytest.raises(httpcore.ProxyError, match="socks5"):
        await backend.connect_tcp(PUBLIC, 443, timeout=5)


async def test_a_proxy_answer_with_data_after_it_is_refused() -> None:
    """Bytes in the tunnel before TLS began are not the service's; nothing is sent."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def serve() -> None:
        conn, _ = listener.accept()
        with conn:
            conn.recv(4096)
            conn.sendall(b"HTTP/1.1 200 OK\r\n\r\nsurprise")
            with contextlib.suppress(OSError):
                conn.recv(4096)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()

    async def resolve(host: str, port: int) -> list[tuple[str, int]]:
        return [(PUBLIC, port)]

    backend = CheckedBackend(
        allow_private=False, resolve=resolve, proxy=httpx.Proxy(f"http://127.0.0.1:{port}")
    )
    with pytest.raises(httpcore.ProxyError, match="before it was used"):
        await backend.connect_tcp(API_HOST, 443, timeout=5)
    listener.close()
    thread.join(5)
