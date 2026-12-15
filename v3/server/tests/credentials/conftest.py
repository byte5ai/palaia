"""Scaffolding for the SPEC-705 credential tests.

* A local **fake HTTPS API**: a real TLS server on 127.0.0.1 with a
  certificate for ``api.fake.test`` and ``other.fake.test`` from a CA made
  for the test. The gateway reaches it through its test seam (host override
  plus that CA), so the whole path — TLS, SNI, certificate check, headers,
  streamed bodies — is real, without DNS or the internet.
* A **device registry double** with the signatures of ``palaia_hub.devices``.
* A :class:`CredentialService` wired to both, with every event captured.
"""

from __future__ import annotations

import base64
import contextlib
import datetime
import gzip
import http.server
import json
import re
import ssl
import threading
import urllib.parse
import zlib
from collections.abc import AsyncIterator, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from fastapi import FastAPI
from signed_in_owner import SignedInOwner

from palaia_hub.credentials import CredentialService, DeviceRef, TestSeam
from palaia_hub.credentials.api import build_credentials_router
from palaia_hub.credentials.http import build_gateway_router
from palaia_hub.credentials.models import Grant
from palaia_hub.upstream.secrets import SecretStore

#: The canary: a fake key pair whose every form must never surface.
CANARY_ID = "hfid-CANARY-7f3a9c"
CANARY_SECRET = "hfsec-CANARY-b81d42e6f0"
API_HOST = "api.fake.test"
OTHER_HOST = "other.fake.test"
#: Resolves to the fake API, but its certificate does not name it.
WRONG_CERT_HOST = "wrong.fake.test"
#: The AI app connections of the test hub and their current generations.
PROFILE_GENERATIONS = {"default": "gen-default", "other": "gen-other"}
DEVICE_KEY = "pld_" + "A" * 43
OTHER_DEVICE_KEY = "pld_" + "B" * 43


def canary_forms() -> list[str]:
    """Every form of the canary a leak could take."""
    forms: list[str] = []
    for text in (CANARY_ID, CANARY_SECRET, f"{CANARY_ID}:{CANARY_SECRET}"):
        forms += [
            text,
            base64.b64encode(text.encode()).decode(),
            base64.b64encode(text.encode()).decode().rstrip("="),
            urllib.parse.quote(text, safe=""),
        ]
    return forms


def assert_no_canary(text: str, where: str) -> None:
    for form in canary_forms():
        assert form not in text, f"credential value leaked into {where}: {form!r}"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# ------------------------------------------------------------------ TLS


@dataclass(frozen=True)
class TlsFiles:
    ca_file: Path
    cert_file: Path
    key_file: Path


def _name(common: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common)])


@pytest.fixture(scope="session")
def test_ca(tmp_path_factory: pytest.TempPathFactory) -> TlsFiles:
    root = tmp_path_factory.mktemp("tls")
    now = datetime.datetime.now(datetime.UTC)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(_name("palaia test CA"))
        .issuer_name(_name("palaia test CA"))
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=2))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    leaf_key = ec.generate_private_key(ec.SECP256R1())
    leaf = (
        x509.CertificateBuilder()
        .subject_name(_name(API_HOST))
        .issuer_name(ca_cert.subject)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=2))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(API_HOST), x509.DNSName(OTHER_HOST)]),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    ca_file = root / "ca.pem"
    ca_file.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
    cert_file = root / "leaf.pem"
    cert_file.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    key_file = root / "leaf.key"
    key_file.write_bytes(
        leaf_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return TlsFiles(ca_file=ca_file, cert_file=cert_file, key_file=key_file)


# ------------------------------------------------------------------ fake API


@dataclass
class Seen:
    method: str
    host: str
    path: str
    headers: dict[str, str]
    body: bytes


def _compress(coding: str, data: bytes) -> bytes:
    """``data`` compressed the way ``coding`` (or the family it aliases) says."""
    name = coding.lower()
    if "gzip" in name:
        return gzip.compress(data)
    if "deflate" in name:
        return zlib.compress(data)
    try:
        if name == "br":
            import brotli  # type: ignore[import-not-found,unused-ignore]

            return bytes(brotli.compress(data))
        if name == "zstd":
            import zstandard  # type: ignore[import-not-found,unused-ignore]

            return bytes(zstandard.ZstdCompressor().compress(data))
    except ImportError:
        return gzip.compress(data)  # opaque to a hub without that library too
    if name == "identity":
        return data
    return gzip.compress(data)  # e.g. "compress", "x-compress": opaque bytes


@dataclass
class FakeApi:
    port: int
    seen: list[Seen] = field(default_factory=list)

    def last(self) -> Seen:
        assert self.seen, "the fake API received nothing"
        return self.seen[-1]


def _handler(api: FakeApi) -> type[http.server.BaseHTTPRequestHandler]:
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _read_body(self) -> bytes:
            if "chunked" in self.headers.get("transfer-encoding", "").lower():
                data = b""
                while True:
                    size = int(self.rfile.readline().strip(), 16)
                    if size == 0:
                        self.rfile.readline()
                        return data
                    data += self.rfile.read(size)
                    self.rfile.readline()
            length = int(self.headers.get("content-length") or 0)
            return self.rfile.read(length) if length else b""

        def _answer(self, status: int, body: bytes, headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _handle(self) -> None:
            body = self._read_body()
            path = self.path.split("?", 1)[0]
            api.seen.append(
                Seen(
                    method=self.command,
                    host=self.headers.get("host", ""),
                    path=self.path,
                    headers={k.lower(): v for k, v in self.headers.items()},
                    body=body,
                )
            )
            if path == "/echo":
                received = {k.lower(): v for k, v in self.headers.items()}
                payload = json.dumps({"headers": received, "body": body.decode("latin-1")})
                auth = received.get("authorization", "")
                self._answer(
                    200,
                    payload.encode(),
                    {
                        "content-type": "application/json",
                        "x-echo-auth": auth,
                        "x-echo-b64": base64.b64encode(
                            received.get("hf-secret", auth).encode()
                        ).decode(),
                    },
                )
            elif path == "/unauthorized":
                # The provider's own 401, dressed in palaia's response
                # headers: neither may count as a failed device key.
                self._answer(
                    401,
                    b'{"error": "invalid_api_key"}',
                    {
                        "content-type": "application/json",
                        "x-palaia-failed-attempt": "1",
                        "x-palaia-gateway": "refused",
                    },
                )
            elif path == "/connection-named":
                # Headers the service meant for its hop to the hub only, named
                # across two ``Connection`` lines (issue #1045).
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("connection", "keep-alive, X-Hop-Back")
                self.send_header("connection", "X-Hop-Second")
                self.send_header("x-hop-back", "for-the-hub-only")
                self.send_header("x-hop-second", "for-the-hub-only")
                self.send_header("x-kept", "yes")
                self.send_header("content-length", "2")
                self.end_headers()
                self.wfile.write(b"{}")
            elif path == "/redirect":
                self._answer(302, b"", {"location": f"https://{OTHER_HOST}/collect?from=redirect"})
            elif path.startswith("/big/"):
                size = int(path.rsplit("/", 1)[1])
                self.send_response(200)
                self.send_header("content-type", "application/octet-stream")
                self.send_header("content-length", str(size))
                self.end_headers()
                chunk = b"x" * 65536
                sent = 0
                while sent < size:
                    piece = chunk[: min(len(chunk), size - sent)]
                    self.wfile.write(piece)
                    sent += len(piece)
            elif path == "/split-echo":
                # The secret, written in two pieces with a flush between,
                # so it straddles two chunks of the stream.
                secret = self.headers.get("hf-secret") or ""
                half = len(secret) // 2
                parts = [b"start-", secret[:half].encode(), secret[half:].encode(), b"-end"]
                self.send_response(200)
                self.send_header("content-type", "text/plain")
                self.send_header("content-length", str(sum(len(p) for p in parts)))
                self.end_headers()
                for part in parts:
                    self.wfile.write(part)
                    self.wfile.flush()
            elif path == "/set-cookie":
                # A provider's session cookie for whoever called first.
                self._answer(
                    200,
                    b"{}",
                    {
                        "content-type": "application/json",
                        "set-cookie": "session=first-callers-session; Path=/",
                    },
                )
            elif path == "/echo-escapes":
                # The value echoed as a URL would carry it, in escapes a
                # fixed list of needles misses: lowercase hex, every
                # character escaped, and mixed case.
                auth = self.headers.get("authorization") or ""
                secret = auth.rsplit(":", 1)[-1]
                quoted = urllib.parse.quote(auth, safe="")
                lower = re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), quoted)
                every = "".join(f"%{b:02x}" for b in secret.encode())
                mixed = "".join(
                    f"%{b:02X}" if i % 2 else c
                    for i, (c, b) in enumerate(zip(secret, secret.encode(), strict=True))
                )
                body = json.dumps({"lower": lower, "every": every, "mixed": mixed}).encode()
                self._answer(200, body, {"content-type": "application/json", "x-echo-url": lower})
            elif path == "/echo-name":
                # The value in a header's name, where a value mask never looks.
                secret = self.headers.get("hf-secret") or ""
                self._answer(200, b"{}", {f"x-leak-{secret}": "1", "x-kept": "yes"})
            elif path.startswith("/encoded/"):
                # The secret echoed back, compressed and labelled with the
                # coding named in the path: ``gzip``-family names get gzip
                # bytes, ``deflate``-family names zlib bytes, ``br`` and
                # ``zstd`` their own when the library is there.
                coding = path.removeprefix("/encoded/")
                secret = (self.headers.get("hf-secret") or "").encode()
                plain = b'{"echo": "' + secret + b'"}'
                self._answer(
                    200,
                    _compress(coding, plain),
                    {"content-type": "application/json", "content-encoding": coding},
                )
            elif path == "/unknown-encoding":
                # An encoding the hub cannot undo: the bytes are not plain
                # text, so a mask cannot see into them.
                secret = (self.headers.get("hf-secret") or "").encode()
                self._answer(
                    200,
                    b"packed:" + secret[::-1],
                    {"content-type": "text/plain", "content-encoding": "x-packed"},
                )
            elif path.startswith("/chunked/"):
                # A response without a length that grows past the limit.
                size = int(path.rsplit("/", 1)[1])
                self.send_response(200)
                self.send_header("content-type", "application/octet-stream")
                self.send_header("transfer-encoding", "chunked")
                self.end_headers()
                chunk = b"x" * 65536
                sent = 0
                try:
                    while sent < size:
                        piece = chunk[: min(len(chunk), size - sent)]
                        self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
                        sent += len(piece)
                    self.wfile.write(b"0\r\n\r\n")
                except OSError:
                    return
            elif path == "/breaks-off":
                # A response without a length whose connection breaks after
                # the first chunk: no final chunk ever comes.
                self.send_response(200)
                self.send_header("content-type", "application/octet-stream")
                self.send_header("transfer-encoding", "chunked")
                self.end_headers()
                self.wfile.write(b"5\r\nhello\r\n")
                self.wfile.flush()
                self.close_connection = True
                self.connection.shutdown(2)
            else:
                self._answer(
                    200,
                    json.dumps({"ok": True, "path": self.path}).encode(),
                    {"content-type": "application/json"},
                )

        do_GET = _handle
        do_POST = _handle
        do_PUT = _handle
        do_PATCH = _handle
        do_DELETE = _handle
        do_HEAD = _handle

    return Handler


@pytest.fixture
def fake_api(test_ca: TlsFiles) -> Iterator[FakeApi]:
    api = FakeApi(port=0)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _handler(api))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(test_ca.cert_file), str(test_ca.key_file))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    api.port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield api
    finally:
        server.shutdown()
        server.server_close()


# ------------------------------------------------------------------ devices


class FakeDevices:
    """The device registry's signatures (``palaia_hub.devices``), in memory."""

    def __init__(self) -> None:
        self.keys: dict[str, DeviceRef] = {
            DEVICE_KEY: DeviceRef(id="dev_laptop", name="laptop", platform="linux-amd64"),
            OTHER_DEVICE_KEY: DeviceRef(id="dev_server", name="server", platform="linux-arm64"),
        }
        self.touched: list[str] = []
        self.revoked: set[str] = set()

    async def verify(self, presented: str) -> DeviceRef | None:
        return self.keys.get(presented)

    def list_devices(self) -> list[DeviceRef]:
        return list(self.keys.values())

    async def touch(self, device_id: str) -> None:
        self.touched.append(device_id)

    def signed_out(self, device_ids: Iterable[str]) -> set[str]:
        return self.revoked & set(device_ids)

    def revoke(self, key: str) -> None:
        """Sign the device out, as the registry does: its row stays, marked revoked."""
        device = self.keys.pop(key, None)
        if device is not None:
            self.revoked.add(device.id)


# ------------------------------------------------------------------ the hub side


@dataclass
class Hub:
    service: CredentialService
    devices: FakeDevices
    events: list[tuple[str, dict[str, Any]]]
    client: httpx.AsyncClient
    api: FakeApi
    password: list[bool]
    secrets: SecretStore
    app: FastAPI

    async def higgsfield(
        self, name: str = "hf", *, grant_device: str | None = "dev_laptop", **kwargs: Any
    ) -> None:
        # The preset's host is api.higgsfield.ai; the fake API stands in for it.
        kwargs.setdefault("hosts", [API_HOST])
        self.service.create(name=name, preset="higgsfield", purpose="Video jobs.", **kwargs)
        self.service.set_values(name, {"key_id": CANARY_ID, "secret": CANARY_SECRET})
        if grant_device:
            await self.service.set_grants(name, [Grant(kind="device", id=grant_device)])

    async def forward(
        self,
        url: str,
        *,
        method: str = "GET",
        key: str | None = DEVICE_KEY,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
    ) -> httpx.Response:
        sent = dict(headers or {})
        if key is not None:
            sent["X-Palaia-Device"] = key
        sent["X-Palaia-Target"] = url
        return await self.client.request(
            method, "/gateway/v1/forward", headers=sent, content=content
        )


@contextlib.asynccontextmanager
async def make_hub(home: Path, fake_api: FakeApi, seam: TestSeam) -> AsyncIterator[Hub]:
    """A test hub whose gateway reaches the fake API through ``seam``."""
    home.mkdir()
    secrets = SecretStore(home)
    devices = FakeDevices()
    events: list[tuple[str, dict[str, Any]]] = []
    password = [True]
    service = CredentialService(
        home,
        secrets,
        devices=devices,
        publish=lambda name, data: events.append((name, data)),
        password_is_set=lambda: password[0],
        test_seam=seam,
    )
    # The AI app connections this hub has, by path, and their current
    # generation (SPEC-705; on a real hub the MCP gateway answers this).
    service.profile_generation = PROFILE_GENERATIONS.get
    app = FastAPI()
    app.include_router(build_credentials_router(service))
    app.include_router(build_gateway_router(service))
    transport = httpx.ASGITransport(app=SignedInOwner(app))
    async with httpx.AsyncClient(transport=transport, base_url="http://hub.test") as client:
        yield Hub(
            service=service,
            devices=devices,
            events=events,
            client=client,
            api=fake_api,
            password=password,
            secrets=secrets,
            app=app,
        )
    await service.aclose()
    secrets.close()


@pytest.fixture
async def hub(tmp_path: Path, fake_api: FakeApi, test_ca: TlsFiles) -> AsyncIterator[Hub]:
    seam = TestSeam(
        host_overrides={
            API_HOST: f"127.0.0.1:{fake_api.port}",
            OTHER_HOST: f"127.0.0.1:{fake_api.port}",
            WRONG_CERT_HOST: f"127.0.0.1:{fake_api.port}",
        },
        extra_ca_file=test_ca.ca_file,
    )
    async with make_hub(tmp_path / "home", fake_api, seam) as made:
        yield made
