"""The packaged nginx, really run: who the hub takes each request to be from.

Needs an ``nginx`` program with the real-ip module (Debian and Ubuntu build it
in); skipped without one. Everything listens on loopback. A caller that is not
a local hop is one that connects to a loopback address the rendered template
does not count as local: ``set_real_ip_from 127.0.0.0/8`` is narrowed to
``127.0.0.1`` for that, and ``127.0.0.2`` plays Docker's gateway,
``127.0.0.9`` another device.
"""

from __future__ import annotations

import http.client
import json
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from palaia_hub.security.client_ip import client_ip_for_scope

NGINX = shutil.which("nginx") or shutil.which("nginx", path="/usr/sbin")
pytestmark = pytest.mark.skipif(NGINX is None, reason="no nginx program here")

TEMPLATE = Path(__file__).resolve().parents[3] / "deploy" / "nginx.conf.template"
GATEWAY = "127.0.0.2"
DEVICE = "127.0.0.9"


class _Hub(BaseHTTPRequestHandler):
    """Answers what the hub would take the request for."""

    def do_GET(self) -> None:
        scope = {
            "client": self.client_address,
            "headers": [(k.lower().encode(), v.encode()) for k, v in self.headers.items()],
        }
        seen = {
            "counted": client_ip_for_scope(scope),
            "peer": self.headers.get("X-Palaia-Peer"),
            "proto": self.headers.get("X-Forwarded-Proto"),
            "entry": self.headers.get("X-Palaia-Entry"),
        }
        body = json.dumps(seen).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


@dataclass
class Doors:
    private: int
    tunnel: int
    cloud: int

    def ask(self, port: int, source: str, **headers: str) -> dict[str, str | None]:
        connection = http.client.HTTPConnection(
            "127.0.0.1", port, timeout=10, source_address=(source, 0)
        )
        sent = {name.replace("_", "-"): value for name, value in headers.items()}
        connection.request("GET", "/mcp/x", headers=sent)
        answer: dict[str, str | None] = json.loads(connection.getresponse().read())
        connection.close()
        return answer


@pytest.fixture(scope="module")
def doors(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Doors]:
    with _running(tmp_path_factory.mktemp("nginx"), private_hop="127.0.0.1") as ports:
        yield ports


@pytest.fixture(scope="module")
def without_tunnel_door(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Doors]:
    with _running(tmp_path_factory.mktemp("nginx"), private_hop=GATEWAY) as ports:
        yield ports


@contextmanager
def _running(folder: Path, private_hop: str) -> Iterator[Doors]:
    assert NGINX is not None
    hub = ThreadingHTTPServer(("127.0.0.1", 0), _Hub)
    threading.Thread(target=hub.serve_forever, daemon=True).start()
    ports = Doors(_free_port(), _free_port(), _free_port())
    conf = TEMPLATE.read_text(encoding="utf-8")
    for name, value in {
        "${PUBLIC_PORT}": str(ports.private),
        "${TUNNEL_LISTEN}": f"127.0.0.1:{ports.tunnel}",
        "${TUNNEL_HOP}": GATEWAY,
        "${PRIVATE_HOP}": private_hop,
        "${CLOUD_LISTEN}": f"127.0.0.1:{ports.cloud}",
        "${PALAIA_HOST}": "127.0.0.1",
        "${PALAIA_PORT}": str(hub.server_address[1]),
        "set_real_ip_from 127.0.0.0/8;": "set_real_ip_from 127.0.0.1;",
        f"listen {ports.private};": f"listen 127.0.0.1:{ports.private};",
        "include /etc/nginx/mime.types;": "",
        "/dev/stdout": str(folder / "access.log"),
        "/dev/stderr": str(folder / "error.log"),
        "/tmp/nginx": str(folder),
    }.items():
        conf = conf.replace(name, value)
    (folder / "nginx.conf").write_text(conf, encoding="utf-8")
    process = subprocess.Popen(  # noqa: S603 - the program found above
        [NGINX, "-p", str(folder), "-c", str(folder / "nginx.conf"), "-g", "daemon off;"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        for _ in range(100):
            with socket.socket() as sock:
                if sock.connect_ex(("127.0.0.1", ports.private)) == 0:
                    break
            assert process.poll() is None, process.communicate()[0]
            time.sleep(0.05)
        yield ports
    finally:
        process.terminate()
        process.wait(timeout=10)
        hub.shutdown()


def test_callers_behind_a_tunnel_are_counted_apart(doors: Doors) -> None:
    """A tunnel connects from loopback, or through a published port from
    Docker's gateway; each names its caller last."""
    for port, hop in ((doors.private, "127.0.0.1"), (doors.tunnel, GATEWAY)):
        for caller in ("203.0.113.5", "203.0.113.6"):
            seen = doors.ask(port, hop, X_Forwarded_For=f"198.51.100.1, {caller}")
            assert seen["counted"] == caller
            assert seen["peer"] == hop


@pytest.mark.parametrize("source", [GATEWAY, DEVICE])
def test_a_direct_caller_is_counted_by_its_connection(doors: Doors, source: str) -> None:
    for claimed in ("198.51.100.1", "127.0.0.1", "198.51.100.1, 127.0.0.1"):
        seen = doors.ask(
            doors.private, source, X_Forwarded_For=claimed, X_Real_IP=claimed, X_Palaia_Peer=claimed
        )
        assert (seen["counted"], seen["peer"]) == (source, source)


def test_without_a_tunnel_door_the_private_door_knows_the_tunnel(
    without_tunnel_door: Doors,
) -> None:
    """Callers are counted apart, and the peer stays the connection's (issue #1449)."""
    port = without_tunnel_door.private
    for caller in ("203.0.113.5", "203.0.113.6"):
        seen = without_tunnel_door.ask(
            port, GATEWAY, X_Forwarded_For=f"198.51.100.1, {caller}", X_Palaia_Peer=caller
        )
        assert (seen["counted"], seen["peer"]) == (caller, GATEWAY)
    seen = without_tunnel_door.ask(port, DEVICE, X_Forwarded_For="203.0.113.5")
    assert (seen["counted"], seen["peer"]) == (DEVICE, DEVICE)


def test_the_tunnel_door_believes_nobody_but_the_tunnel(doors: Doors) -> None:
    seen = doors.ask(
        doors.tunnel, DEVICE, X_Forwarded_For="198.51.100.1", X_Palaia_Peer="198.51.100.1"
    )
    assert (seen["counted"], seen["peer"]) == (DEVICE, DEVICE)


def test_the_tunnel_door_is_the_private_door(doors: Doors) -> None:
    """The browser's scheme arrives, the cloud entry's mark never does."""
    seen = doors.ask(doors.tunnel, GATEWAY, X_Forwarded_Proto="https", X_Palaia_Entry="cloud")
    assert (seen["proto"], seen["entry"]) == ("https", None)


def test_the_cloud_entry_names_the_peer_itself(doors: Doors) -> None:
    seen = doors.ask(doors.cloud, DEVICE, X_Palaia_Peer="198.51.100.1")
    assert (seen["peer"], seen["entry"]) == (DEVICE, "cloud")
