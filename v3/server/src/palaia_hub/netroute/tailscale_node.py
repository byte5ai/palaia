"""The route gateway's own Tailscale device (SPEC-709 "Route gateway").

For the ``tailscale`` route the gateway starts ``tailscaled`` inside its
container in userspace networking mode, signs it in to the owner's tailnet
and selects the exit node. The gateway then hands connections to tailscaled's
SOCKS5 server on 127.0.0.1:1055, and only while :meth:`TailscaleNode.check`
says the exit node is selected and online.

The same logic as palaia-browser's ``entrypoint.sh`` (``tailscale_setup``)
and ``route-proxy.cjs`` (``probeTailscale``), which proved it in a real
tailnet. Tailscale facts this relies on, checked against Tailscale 1.106.6
(the version pinned in ``v3/deploy/Dockerfile``) on 2026-12-21:

- ``tailscaled --tun=userspace-networking`` runs without a TUN device, so the
  container needs no capability and the host's routing is never touched
  (https://tailscale.com/kb/1112/userspace-networking; flag help in
  ``cmd/tailscaled/tailscaled.go``: 'use "userspace-networking" (beta) to not
  use TUN'). ``--port=0`` picks the WireGuard UDP port automatically,
  ``--statedir`` keeps the device's identity on the volume,
  ``--no-logs-no-support`` disables log uploads.
- ``--socks5-server=[ip]:port`` (``cmd/tailscaled/proxy.go``) dials with
  ``tsdial.Dialer.UserDial`` (``net/tsdial/tsdial.go``): while an exit node is
  in use, names are resolved through the exit node's DNS proxy and traffic
  goes through it; without an exit node it dials through the container's own
  network, i.e. directly. Hence nothing is handed to the SOCKS5 server until
  the exit node this gateway selected is online.
- ``tailscale up --auth-key=file:<path>`` reads the key from a file ("if it
  begins with "file:", then it's a path to a file containing the authkey"),
  so it never appears on a command line. Without ``--reset``, ``up`` refuses
  to change settings unless every non-default flag is repeated ("changing
  settings via 'tailscale up' requires mentioning all non-default flags"), so
  a sign-in uses ``--reset`` (``cmd/tailscale/cli/up.go``). ``up`` runs only
  when the device needs a login or the auth key changed: re-running it on a
  signed-in device can fail against some control servers (palaia-browser
  finding with Headscale).
- ``tailscale set --exit-node=<IP or name>`` takes a Tailscale IP or machine
  name (https://tailscale.com/kb/1080/cli; flag help: "IP, base name, or
  auto:any"). The CLI is used on purpose: config-file mode treats a non-IP
  exit node as a StableNodeID, not a name (palaia-browser finding).
- LocalAPI on tailscaled's socket: ``GET /localapi/v0/status?peers=false``
  and ``POST /localapi/v0/ping?ip=<ip>&type=disco``; the Host header must be
  ``local-tailscaled.sock`` (``ipn/localapi/localapi.go``). ``BackendState``
  is one of NoState, NeedsLogin, NeedsMachineAuth, Stopped, Starting,
  Running; ``ExitNodeStatus`` (``ID``, ``Online``, ``TailscaleIPs``) is absent
  when no exit node is in use (``ipn/ipnstate/ipnstate.go``). A control
  server may report a stopped exit node online for minutes, so a disco ping
  through the tailnet confirms it.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote

log = logging.getLogger("palaia.route")

#: tailscaled's SOCKS5 server, inside the gateway's container only.
TAILSCALE_SOCKS_HOST = "127.0.0.1"
TAILSCALE_SOCKS_PORT = 1055
#: The device's state (its identity in the tailnet) on the gateway's volume.
TAILSCALE_STATE_DIR = Path("/data/tailscale")
#: The Host header tailscaled's LocalAPI accepts.
_LOCAL_API_HOST = "local-tailscaled.sock"
#: The largest LocalAPI reply read, head and body.
_MAX_REPLY_BYTES = 1 << 20

#: Runs a command, answers its exit status and its output (one line).
Runner = Callable[[Sequence[str]], Awaitable[tuple[int, str]]]
#: Calls tailscaled's LocalAPI: (method, path, timeout) -> the JSON answer.
LocalApi = Callable[[str, str, float], Awaitable[Any]]


class Daemon(Protocol):
    """A started tailscaled (an :class:`asyncio.subprocess.Process`)."""

    @property
    def returncode(self) -> int | None: ...

    async def wait(self) -> int: ...

    def terminate(self) -> None: ...


#: Starts tailscaled with the given command line.
Spawner = Callable[[Sequence[str]], Awaitable[Daemon]]


@dataclass(frozen=True)
class TailscaleSettings:
    """The ``tailscale`` part of the gateway's configuration."""

    exit_node: str
    auth_key: str | None
    hostname: str

    @property
    def label(self) -> str:
        return f"exit node {self.exit_node}"


class TailscaleError(Exception):
    """tailscaled could not be started (the gateway cannot run the route)."""


async def run_command(args: Sequence[str]) -> tuple[int, str]:
    """The default :data:`Runner`: no stdin, output joined into one line."""
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=120)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return 1, "no answer within 120 s"
    text = " ".join(out.decode("utf-8", "replace").split())
    return proc.returncode or 0, text[:500]


async def spawn_daemon(args: Sequence[str]) -> Daemon:
    """The default :data:`Spawner`: tailscaled logs to the gateway's stderr."""
    try:
        return await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.DEVNULL)
    except OSError as exc:
        raise TailscaleError(f"cannot start tailscaled ({exc.strerror or exc})") from exc


async def read_http_reply(reader: asyncio.StreamReader) -> tuple[bytes, bytes]:
    """One whole HTTP/1.0 reply: its head and its body, however many reads
    they arrive in. The body ends after ``Content-Length`` bytes, or where
    the connection ends when the head names no length. Raises
    :class:`OSError` for a reply that is cut short or larger than
    :data:`_MAX_REPLY_BYTES`."""
    too_large = "the reply is larger than 1 MiB"
    try:
        head = (await reader.readuntil(b"\r\n\r\n"))[:-4]
    except asyncio.IncompleteReadError:
        raise OSError("the reply was cut short") from None
    except asyncio.LimitOverrunError:
        raise OSError(too_large) from None
    room = _MAX_REPLY_BYTES - len(head)
    length: int | None = None
    for line in head.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"content-length":
            if not value.strip().isdigit():
                raise OSError("the reply has no valid length")
            length = int(value)
    if length is not None:
        if length > room:
            raise OSError(too_large)
        try:
            return head, await reader.readexactly(length)
        except asyncio.IncompleteReadError:
            raise OSError("the reply was cut short") from None
    body = bytearray()
    while chunk := await reader.read(65536):
        body += chunk
        if len(body) > room:
            raise OSError(too_large)
    return head, bytes(body)


def unix_local_api(socket_path: str) -> LocalApi:
    """A :data:`LocalApi` that talks HTTP/1.0 to tailscaled's unix socket."""

    async def call(method: str, path: str, timeout: float) -> Any:
        async def exchange() -> tuple[bytes, bytes]:
            reader, writer = await asyncio.open_unix_connection(socket_path, limit=_MAX_REPLY_BYTES)
            try:
                writer.write(
                    f"{method} {path} HTTP/1.0\r\nHost: {_LOCAL_API_HOST}\r\n"
                    "Content-Length: 0\r\n\r\n".encode("ascii")
                )
                await writer.drain()
                return await read_http_reply(reader)
            finally:
                writer.close()

        head, body = await asyncio.wait_for(exchange(), timeout)
        status = head.split(b"\r\n", 1)[0].split()
        if len(status) < 2 or status[1] != b"200":
            code = status[1].decode("ascii", "replace") if len(status) > 1 else "no status"
            raise OSError(f"HTTP {code}")
        return json.loads(body)

    return call


class TailscaleNode:
    """Starts tailscaled, signs it in, selects the exit node, reports health."""

    def __init__(
        self,
        settings: TailscaleSettings,
        *,
        state_dir: Path = TAILSCALE_STATE_DIR,
        runtime_dir: Path,
        socks_port: int = TAILSCALE_SOCKS_PORT,
        tailscaled: str = "tailscaled",
        tailscale: str = "tailscale",
        runner: Runner = run_command,
        spawner: Spawner = spawn_daemon,
        local_api: LocalApi | None = None,
        retry_delay: float = 10.0,
        poll_delay: float = 0.5,
    ) -> None:
        self.settings = settings
        self._state_dir = state_dir
        self._runtime_dir = runtime_dir
        self._socket = str(runtime_dir / "tailscaled.sock")
        self._socks_port = socks_port
        self._tailscaled = tailscaled
        self._cli = [tailscale, f"--socket={self._socket}"]
        self._run = runner
        self._spawn = spawner
        self._api = local_api or unix_local_api(self._socket)
        self._retry_delay = retry_delay
        self._poll_delay = poll_delay
        self._daemon: Daemon | None = None
        self._setup_task: asyncio.Task[None] | None = None
        #: Set once this process selected the exit node; until then nothing
        #: passes, even if the state on the volume names an exit node (it may
        #: be an earlier one).
        self.exit_node_selected = False
        #: What the setup is doing or why it is stuck (plain words).
        self.setup_detail = "starting tailscaled"
        #: Called after the exit node was selected (the gateway checks then).
        self.on_selected: Callable[[], None] | None = None

    @property
    def name(self) -> str:
        return self.settings.exit_node

    def _scrub(self, text: str) -> str:
        """``text`` without the auth key, should a tool ever echo it."""
        key = self.settings.auth_key
        return text.replace(key, "…") if key else text

    async def start(self) -> None:
        """Start tailscaled and wait until it answers; the sign-in and the
        exit node follow in the background. Raises :class:`TailscaleError`."""
        try:
            self._state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError as exc:
            raise TailscaleError(
                f"cannot create {self._state_dir} (is the volume mounted?): {exc.strerror}"
            ) from exc
        log.info(
            "starting tailscaled (userspace networking, SOCKS5 on %s:%d)",
            TAILSCALE_SOCKS_HOST,
            self._socks_port,
        )
        self._daemon = await self._spawn(
            [
                self._tailscaled,
                "--tun=userspace-networking",
                f"--statedir={self._state_dir}",
                f"--socket={self._socket}",
                f"--socks5-server={TAILSCALE_SOCKS_HOST}:{self._socks_port}",
                "--port=0",
                "--no-logs-no-support",
            ]
        )
        for _ in range(int(20 / self._poll_delay)):
            if self._daemon.returncode is not None:
                raise TailscaleError(f"tailscaled exited (status {self._daemon.returncode})")
            try:
                await self._api("GET", "/localapi/v0/status?peers=false", 2.0)
                break
            except (OSError, ValueError, TimeoutError):
                await asyncio.sleep(self._poll_delay)
        else:
            raise TailscaleError("tailscaled did not answer on its socket within 20 s")
        self._setup_task = asyncio.create_task(self._setup(), name="tailscale-setup")

    async def wait_daemon(self) -> int:
        """Wait until tailscaled exits (then the gateway stops)."""
        assert self._daemon is not None
        return await self._daemon.wait()

    async def stop(self) -> None:
        if self._setup_task is not None:
            self._setup_task.cancel()
            await asyncio.gather(self._setup_task, return_exceptions=True)
        if self._daemon is not None and self._daemon.returncode is None:
            self._daemon.terminate()
            try:
                await asyncio.wait_for(self._daemon.wait(), 10)
            except TimeoutError:
                log.warning("tailscaled did not stop within 10 s")

    async def _backend_state(self) -> str:
        try:
            status = await self._api("GET", "/localapi/v0/status?peers=false", 5.0)
        except (OSError, ValueError, TimeoutError):
            return ""
        state = status.get("BackendState") if isinstance(status, dict) else None
        return state if isinstance(state, str) else ""

    async def _setup(self) -> None:
        """Sign in when needed, then select the exit node; retry until done."""
        state = ""
        for _ in range(int(30 / self._poll_delay)):
            state = await self._backend_state()
            if state and state != "NoState":
                break
            await asyncio.sleep(self._poll_delay)
        key = self.settings.auth_key
        key_sum = hashlib.sha256(key.encode()).hexdigest() if key else ""
        sum_file = self._state_dir / "auth-key.sha256"
        try:
            stored = sum_file.read_text(encoding="ascii").strip()
        except OSError:
            stored = ""
        if state == "NeedsLogin" or (key_sum and stored != key_sum):
            if not key:
                self.setup_detail = (
                    "this device is signed out of the tailnet; enter a new Tailscale auth key"
                )
                log.warning("tailscale: %s", self.setup_detail)
                return
            await self._sign_in(key, key_sum, sum_file, reauth=state != "NeedsLogin")
        await self._select_exit_node()

    async def _sign_in(self, key: str, key_sum: str, sum_file: Path, *, reauth: bool) -> None:
        self.setup_detail = "signing in to the tailnet"
        key_file = self._runtime_dir / "tailscale-auth-key"
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(key)
        up = [
            *self._cli,
            "up",
            "--reset",
            f"--hostname={self.settings.hostname}",
            f"--auth-key=file:{key_file}",
            "--timeout=60s",
        ]
        # Signed in before with another key: sign in again with this one
        # (another tailnet, or a key the owner replaced).
        if reauth:
            up.append("--force-reauth")
        said = ""
        try:
            while True:
                code, out = await self._run(up)
                if code == 0:
                    break
                out = self._scrub(out)
                self.setup_detail = f"the Tailscale sign-in failed: {out or f'status {code}'}"
                if out != said:
                    log.warning("tailscale: %s", self.setup_detail)
                said = out
                await asyncio.sleep(self._retry_delay)
        finally:
            key_file.unlink(missing_ok=True)
        sum_file.write_text(key_sum + "\n", encoding="ascii")
        log.info("tailscale: signed in")

    async def _select_exit_node(self) -> None:
        self.setup_detail = f"selecting the exit node {self.name}"
        cmd = [
            *self._cli,
            "set",
            f"--exit-node={self.name}",
            "--exit-node-allow-lan-access=false",
        ]
        said = ""
        while True:
            code, out = await self._run(cmd)
            if code == 0:
                break
            out = self._scrub(out)
            self.setup_detail = f"cannot use the exit node {self.name}: {out or f'status {code}'}"
            if out != said:
                log.warning("tailscale: %s", self.setup_detail)
            said = out
            await asyncio.sleep(self._retry_delay)
        self.exit_node_selected = True
        self.setup_detail = f"exit node {self.name} selected"
        log.info("tailscale: exit node %s selected", self.name)
        if self.on_selected is not None:
            self.on_selected()

    async def check(self) -> tuple[bool, str]:
        """Whether traffic may go to tailscaled's SOCKS5 server now, and why."""
        if not self.exit_node_selected:
            return False, self.setup_detail
        try:
            status = await self._api("GET", "/localapi/v0/status?peers=false", 5.0)
        except (OSError, ValueError, TimeoutError) as exc:
            return False, f"tailscaled does not answer ({_reason(exc)})"
        if not isinstance(status, dict):
            return False, "tailscaled gave an unexpected answer"
        backend = status.get("BackendState")
        if backend == "NeedsLogin":
            return False, "Tailscale is not signed in: the auth key is missing, used up or expired"
        if backend == "NeedsMachineAuth":
            return False, "the device waits for approval in the Tailscale admin console"
        if backend != "Running":
            return False, f"Tailscale is not running ({backend or 'unknown state'})"
        exit_node = status.get("ExitNodeStatus")
        if not isinstance(exit_node, dict) or not exit_node.get("ID"):
            return False, (
                f"no exit node in use: {self.name} was not found or not offered to this device"
            )
        if not exit_node.get("Online"):
            return False, f"the exit node {self.name} is offline"
        ips = [str(p).split("/", 1)[0] for p in exit_node.get("TailscaleIPs") or []]
        if ips:
            path = f"/localapi/v0/ping?ip={quote(ips[0])}&type=disco"
            try:
                pong = await self._api("POST", path, 8.0)
            except (OSError, ValueError, TimeoutError) as exc:
                return False, f"the exit node {self.name} does not answer ({_reason(exc)})"
            if isinstance(pong, dict) and pong.get("Err"):
                return False, f"the exit node {self.name} does not answer ({pong['Err']})"
        return True, f"exit node {self.name} online"


def _reason(exc: BaseException) -> str:
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, OSError) and exc.errno:
        return os.strerror(exc.errno).lower()
    return str(exc) or type(exc).__name__


__all__ = [
    "TAILSCALE_SOCKS_HOST",
    "TAILSCALE_SOCKS_PORT",
    "TAILSCALE_STATE_DIR",
    "Daemon",
    "LocalApi",
    "Runner",
    "Spawner",
    "TailscaleError",
    "TailscaleNode",
    "TailscaleSettings",
    "run_command",
    "spawn_daemon",
    "unix_local_api",
]
