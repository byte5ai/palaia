"""SPEC-605: the one-time setup page that joins a server to the tailnet.

``v3/deploy/setup-page.py`` is run for real here, against a fake
``tailscale`` on ``PATH`` — no network, no real tailnet. The fake prints a
login link like ``tailscale up`` does without a key, and only reports an
address once the test "logs in" (creates a marker file). That proves the
promises the SPEC makes:

- without the right code, the login link is never served — not on the
  page, not in the status answer;
- with it, the page offers "Connect with Tailscale" with that link;
- once the server has its tailnet address the page says done and the
  program exits 0, so the installer can continue;
- on timeout it exits 1 and the port is closed; each step behind the code
  gives the page its full time again, and a login that finishes as the page
  closes is no failure (#732);
- the login the page started ends with the page: finished at Tailscale
  later, it cannot join the server (#751). The fake keeps a waiting login as
  tailscaled does, in the daemon, past the end of `tailscale up`, and
  `tailscale logout` leaves it be; only tailscaled's local API (a fake on a
  Unix socket here) or a restart of tailscaled (a fake ``systemctl``) ends
  it. No test reaches a real tailscaled or systemd;
- a page that is stopped (SIGTERM) or ends on its own leaves nothing it
  started running; every test checks that for each page it started (#716);
- the copy embedded in ``get-palaia.sh`` is the same file, byte for byte
  (one source of truth; cloud-init.yaml runs that installer).
"""

from __future__ import annotations

import http.client
import json
import os
import re
import signal
import socket
import socketserver
import subprocess
import sys
import textwrap
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest

# Runs the real setup-page helper process: deselected on pull requests, run in v3-ci-batch.yml
# (the `integration` marker, v3/pyproject.toml).
pytestmark = pytest.mark.integration

DEPLOY_ROOT = Path(__file__).resolve().parents[3] / "deploy"
SETUP_PAGE = DEPLOY_ROOT / "setup-page.py"
LOGIN_URL = "https://login.tailscale.com/a/test0123456789"
CODE = "ABCD-EFGH-JKLM"

FAKE_TAILSCALE = textwrap.dedent(
    """\
    #!/bin/sh
    # Fake tailscale: `up` starts a login in "tailscaled" (the `pending`
    # file, holding its link, which outlives `up` as tailscaled's does),
    # prints the link and waits for the marker; `ip -4` answers only once the
    # marker exists; with an `up-fails` file `up` prints that file and fails;
    # with a `join-on-stop` file the login finishes just as the page stops
    # `up` (#732). `status` reports MagicDNS on only when the `magicdns` file
    # exists (it holds the machine's name), and the login waiting (AuthURL)
    # and whether there is a node key (the marker or a `node-key` file).
    # `logout` logs out only with a node key; without one it changes nothing,
    # as tailscaled's Logout (#751).
    # Any `serve` or `funnel` call is logged: the address step must not
    # change Tailscale's settings. With a `funnel-waits` file, `funnel` asks
    # to allow Funnel for the tailnet and waits, as Tailscale does.
    marker="$FAKE_TS_DIR/logged-in"
    name="$(cat "$FAKE_TS_DIR/magicdns" 2>/dev/null || echo palaia.tail1234.ts.net)"
    case "$1" in
      up)
        if [ -f "$FAKE_TS_DIR/up-fails" ]; then
          cat "$FAKE_TS_DIR/up-fails" >&2
          exit 1
        fi
        if [ -f "$FAKE_TS_DIR/join-on-stop" ]; then
          trap 'touch "$marker"; rm -f "$FAKE_TS_DIR/pending"; exit 143' TERM
        fi
        echo "@LOGIN_URL@" > "$FAKE_TS_DIR/pending"
        printf '\\nTo authenticate, visit:\\n\\n\\t@LOGIN_URL@\\n\\n' >&2
        while [ ! -f "$marker" ]; do sleep 0.2; done
        echo Success. >&2
        exit 0 ;;
      ip)
        [ -f "$marker" ] && echo 100.64.0.7 && exit 0
        exit 1 ;;
      status)
        enabled=false
        [ -f "$FAKE_TS_DIR/magicdns" ] && enabled=true
        key=false
        { [ -f "$marker" ] || [ -f "$FAKE_TS_DIR/node-key" ]; } && key=true
        auth="$(cat "$FAKE_TS_DIR/pending" 2>/dev/null || true)"
        tailnet='{"Name": "t", "MagicDNSSuffix": "tail1234.ts.net", "MagicDNSEnabled": %s}'
        login='"AuthURL": "%s", "HaveNodeKey": %s'
        printf '{"Self": {"DNSName": "%s."}, "CurrentTailnet": '"$tailnet"', '"$login"'}\\n' \\
          "$name" "$enabled" "$auth" "$key"
        exit 0 ;;
      funnel)
        echo "$*" >> "$FAKE_TS_DIR/serve-calls"
        if [ -f "$FAKE_TS_DIR/funnel-waits" ]; then
          echo "To allow, visit: https://login.tailscale.com/f/funnel?node=n1"
          exec sleep 600
        fi
        exit 0 ;;
      serve)
        echo "$*" >> "$FAKE_TS_DIR/serve-calls"
        exit 0 ;;
      logout)
        echo logout >> "$FAKE_TS_DIR/logout-calls"
        if [ -f "$marker" ] || [ -f "$FAKE_TS_DIR/node-key" ]; then
          rm -f "$marker" "$FAKE_TS_DIR/pending"
          touch "$FAKE_TS_DIR/logged-out"
        fi
        exit 0 ;;
    esac
    exit 0
    """
).replace("@LOGIN_URL@", LOGIN_URL)
MAGIC_NAME = "palaia.tail1234.ts.net"

#: A stand-in for `systemctl`: `restart tailscaled` ends a waiting login,
#: as a restart of the real daemon does (it keeps that login in memory only);
#: with a `restart-fails` file it fails. Every call is logged.
FAKE_SYSTEMCTL = textwrap.dedent(
    """\
    #!/bin/sh
    echo "$*" >> "$FAKE_TS_DIR/systemctl-calls"
    [ ! -f "$FAKE_TS_DIR/restart-fails" ] || exit 1
    [ "$1 $2" != "restart tailscaled" ] || rm -f "$FAKE_TS_DIR/pending"
    exit 0
    """
)


class _FakeLocalApi(BaseHTTPRequestHandler):
    """tailscaled's local API, as far as the page uses it (Tailscale 1.106.4,
    ipn/localapi serveProfiles): GET profiles/ lists the kept profiles, PUT
    profiles/ switches to a new empty one (the waiting login ends), POST
    profiles/<id> switches to a kept one. A Host other than tailscaled's own
    is refused, as its validHost does. GET profiles/current names the
    profile in the `current` file ("" without one). With a `localapi-fails` file every
    request fails; with `win-race` the login finished just before the switch
    (tailscaled kept its profile, then left it for the empty one)."""

    server: _LocalApiServer

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - stdlib signature
        return

    def address_string(self) -> str:
        return "unix"

    def _answer(self, status: int, body: bytes = b"") -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _take(self) -> bool:
        folder = self.server.folder
        with (folder / "localapi-calls").open("a", encoding="utf-8") as calls:
            calls.write(f"{self.command} {self.path} host={self.headers.get('Host')}\n")
        if self.headers.get("Host") not in ("", "local-tailscaled.sock"):
            self._answer(403)
            return False
        if (folder / "localapi-fails").exists():
            self._answer(500)
            return False
        return True

    def do_GET(self) -> None:  # noqa: N802 - stdlib name
        if not self._take():
            return
        if self.path == "/localapi/v0/profiles/current":
            current = self.server.folder / "current"
            name = current.read_text(encoding="utf-8").strip() if current.exists() else ""
            self._answer(200, json.dumps({"ID": name}).encode())
            return
        kept = self.server.folder / "profiles"
        ids = kept.read_text(encoding="utf-8").split() if kept.exists() else []
        self._answer(200, json.dumps([{"ID": i} for i in ids]).encode())

    def do_PUT(self) -> None:  # noqa: N802 - stdlib name
        if not self._take():
            return
        folder = self.server.folder
        if self.path != "/localapi/v0/profiles/":
            self._answer(404)
            return
        if (folder / "win-race").exists() and (folder / "pending").exists():
            with (folder / "profiles").open("a", encoding="utf-8") as kept:
                kept.write("p1\n")
        (folder / "pending").unlink(missing_ok=True)
        (folder / "logged-in").unlink(missing_ok=True)
        self._answer(201)

    def do_POST(self) -> None:  # noqa: N802 - stdlib name
        if not self._take():
            return
        folder = self.server.folder
        kept = folder / "profiles"
        wanted = self.path.removeprefix("/localapi/v0/profiles/")
        if kept.exists() and wanted in kept.read_text(encoding="utf-8").split():
            (folder / "logged-in").touch()
            self._answer(204)
            return
        self._answer(500)


class _LocalApiServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path: Path, folder: Path) -> None:
        self.folder = folder
        super().__init__(str(path), _FakeLocalApi)


def _finish_login_at_tailscale(fake_ts: Path) -> bool:
    """The person finishes the page's login at Tailscale, now: tailscaled,
    if it still waits for that login, joins the server. True when it did."""
    if not (fake_ts / "pending").exists():
        return False
    (fake_ts / "pending").unlink()
    (fake_ts / "logged-in").touch()
    with (fake_ts / "profiles").open("a", encoding="utf-8") as kept:
        kept.write("p-late\n")
    return True


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _get(url: str, language: str | None = None) -> tuple[int, str]:
    status, body, _ = _get_with_headers(url, language)
    return status, body


def _get_with_headers(url: str, language: str | None = None) -> tuple[int, str, dict[str, str]]:
    headers = {"Accept-Language": language} if language else {}
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=10) as resp:  # noqa: S310 - local test server
            return resp.status, resp.read().decode(), dict(resp.headers)
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode(), dict(err.headers)


def _redirect(port: int, path: str) -> tuple[int, str | None]:
    """Status and Location of a request, not followed: the page's Tailscale
    buttons lead on to tailscale.com, which no test opens."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        resp.read()
        return resp.status, resp.getheader("Location")
    finally:
        conn.close()


def _wait_for_port(port: int, proc: subprocess.Popen[str]) -> None:
    for _ in range(100):
        if proc.poll() is not None:
            raise AssertionError(
                f"setup page exited early: {proc.stdout.read() if proc.stdout else ''}"
            )
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.1)
    raise AssertionError("setup page never started listening")


#: The setup pages each test started, by the test's fake-Tailscale folder.
#: The ``fake_ts`` fixture stops them and fails the test if any left a
#: process behind (#716).
_STARTED: dict[Path, list[subprocess.Popen[str]]] = {}


def _group_members(group: int) -> list[str]:
    """The live processes of a process group, as ``pid args``. Zombies do
    not count: they have ended, only their parent has not collected them."""
    table = subprocess.run(
        ["ps", "-A", "-o", "pid=,pgid=,stat=,args="],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    members = []
    for line in table.splitlines():
        pid, pgid, stat, *args = line.split(None, 3)
        if int(pgid) == group and not stat.startswith("Z"):
            members.append(" ".join([pid, *args]))
    return members


def _left_behind(page: subprocess.Popen[str]) -> list[str]:
    """What is still running of a setup page that has ended.

    The page runs in a session of its own, so its ``tailscale up``,
    ``tailscale logout`` and the fake's ``sleep`` all carry its process
    group, even once the page itself is gone. A child the page has just
    stopped gets a moment to go (the fake's ``sleep 0.2``).
    """
    deadline = time.monotonic() + 5
    while (left := _group_members(page.pid)) and time.monotonic() < deadline:
        time.sleep(0.1)
    return left


def _stop(proc: subprocess.Popen[str]) -> list[str]:
    """Stop a setup page the way the installer or a person does and return
    what it left behind.

    SIGTERM is the page's own way out: it ends its waiting ``tailscale up``
    and drops the pending login. Whatever is still alive in its process
    group a moment later is a leak — reported, then killed, so no test run
    leaves a fake ``tailscale up`` waiting forever.
    """
    problems = []
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            problems.append(f"setup page {proc.pid} did not stop on SIGTERM")
    problems += [f"left running: {line}" for line in _left_behind(proc)]
    if problems:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.wait(timeout=10)
    if proc.stdout:
        proc.stdout.close()
    return problems


def _api_socket(fake_ts: Path) -> Path:
    """The fake tailscaled's local API socket; every page a test starts is
    pointed at it, never at a real tailscaled."""
    return fake_ts / "ts.sock"


@pytest.fixture
def fake_ts(tmp_path: Path) -> Iterator[Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    tailscale = bin_dir / "tailscale"
    tailscale.write_text(FAKE_TAILSCALE, encoding="utf-8")
    tailscale.chmod(0o755)
    systemctl = bin_dir / "systemctl"
    systemctl.write_text(FAKE_SYSTEMCTL, encoding="utf-8")
    systemctl.chmod(0o755)
    api = _LocalApiServer(_api_socket(tmp_path), tmp_path)
    threading.Thread(target=api.serve_forever, daemon=True).start()
    _STARTED[tmp_path] = []
    yield tmp_path
    # Also after a failed or timed-out test: every page it started is stopped.
    problems = [problem for proc in _STARTED.pop(tmp_path) for problem in _stop(proc)]
    api.shutdown()
    api.server_close()
    if problems:
        pytest.fail("a setup-page test left processes behind:\n" + "\n".join(problems))


def _start(
    fake_ts: Path,
    port: int,
    timeout: int = 60,
    code: str = CODE,
    port_80: str = "0",
    cloud_target: str = "",
) -> subprocess.Popen[str]:
    env = {
        **os.environ,
        "PATH": f"{fake_ts / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "FAKE_TS_DIR": str(fake_ts),
        "PALAIA_SETUP_CODE": code,
    }
    proc = subprocess.Popen(
        [
            sys.executable,
            str(SETUP_PAGE),
            "--bind",
            "127.0.0.1",
            "--port",
            str(port),
            "--port-80",
            port_80,
            "--timeout",
            str(timeout),
            "--linger",
            "1",
            "--tailscaled-socket",
            str(_api_socket(fake_ts)),
            *(["--cloud-target", cloud_target] if cloud_target else []),
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        # Its own process group: whatever the page starts can be found and
        # stopped by that group after the test.
        start_new_session=True,
    )
    _STARTED[fake_ts].append(proc)
    return proc


@pytest.fixture
def running(fake_ts: Path) -> tuple[subprocess.Popen[str], int]:
    # `fake_ts` stops the page after the test, with SIGTERM: a SIGKILL here
    # left its `tailscale up` waiting for a login forever (#716).
    port = _free_port()
    proc = _start(fake_ts, port)
    _wait_for_port(port, proc)
    return proc, port


def _connect_page(port: int, code: str, language: str | None = None) -> tuple[int, str]:
    # The login link appears a moment after start; the page says "preparing" until then.
    for _ in range(50):
        status, body = _get(f"http://127.0.0.1:{port}/connect?code={code}", language)
        if status != 200 or ("Preparing" not in body and "vorbereitet" not in body):
            return status, body
        time.sleep(0.1)
    return status, body


def test_the_start_page_asks_for_the_code_and_never_shows_the_link(running) -> None:
    _, port = running
    status, body = _get(f"http://127.0.0.1:{port}/")
    assert status == 200
    assert "setup code" in body
    assert "tailscale.com/a/" not in body


def test_a_wrong_code_never_gets_the_link(running) -> None:
    _, port = running
    status, body = _connect_page(port, "WRONG-CODE-0000")
    assert status == 403
    assert "not right" in body
    assert "tailscale.com/a/" not in body
    status, body = _get(f"http://127.0.0.1:{port}/status?code=WRONG-CODE-0000")
    assert status == 403
    assert "tailscale.com/a/" not in body
    assert _redirect(port, "/login?code=WRONG-CODE-0000") == (403, None)


def test_the_right_code_shows_connect_and_the_login_link(running) -> None:
    _, port = running
    # Case, spaces and dashes do not matter when typing the code.
    status, body = _connect_page(port, "abcdefghjklm")
    assert status == 200
    assert "Connect with Tailscale" in body
    # The button leads through the page, so opening it counts as a step on
    # it (#732), and from there to Tailscale's login link.
    assert 'href="/login?code=ABCDEFGHJKLM"' in body
    assert _redirect(port, "/login?code=abcd-efgh-jklm") == (303, LOGIN_URL)


def test_the_page_shows_the_time_it_has_left(running) -> None:
    """#732: every screen before "Done" says how long the page stays open;
    this page has a minute, so it warns already. The status an open page
    polls carries the same time, so its countdown follows a step taken in
    another tab."""
    _, port = running
    _, start = _get(f"http://127.0.0.1:{port}/")
    assert re.search(r'id="left">This page closes in [01]:\d\d\.', start)
    status, body = _connect_page(port, CODE)
    assert status == 200
    assert re.search(r'id="left">This page closes in [01]:\d\d\.', body)
    assert "else setLeft(s.left)" in body
    status, answer = _get(f"http://127.0.0.1:{port}/status?code={CODE}")
    assert status == 200 and 1 <= json.loads(answer)["left"] <= 60


def test_a_german_browser_gets_the_page_in_german(running) -> None:
    """#704, #718: the language follows the browser's Accept-Language header,
    on every screen and also for a wrong code; a language the page does not
    speak gets English."""
    _, port = running
    german = "de-DE,de;q=0.9,en;q=0.8"
    status, body, headers = _get_with_headers(f"http://127.0.0.1:{port}/", german)
    assert status == 200
    assert '<html lang="de">' in body and "Setup-Code" in body
    assert headers["Content-Language"] == "de"
    assert "Accept-Language" in headers["Vary"]
    status, body = _connect_page(port, "WRONG-CODE-0000", german)
    assert status == 403 and "Dieser Code stimmt nicht." in body
    assert "tailscale.com/a/" not in body
    status, body = _connect_page(port, CODE, german)
    assert status == 200
    assert "Mit Tailscale verbinden" in body and 'href="/login?code=ABCDEFGHJKLM"' in body
    assert "Diese Seite schließt sich in" in body
    status, body = _get(f"http://127.0.0.1:{port}/", "fr-FR,fr;q=0.9")
    assert '<html lang="fr">' in body and "Code de configuration" in body
    status, body = _get(f"http://127.0.0.1:{port}/", "nl-NL,nl;q=0.9")
    assert '<html lang="en">' in body and "Setup code" in body


def test_after_login_it_reports_done_and_exits_zero(running, fake_ts: Path) -> None:
    proc, port = running
    _connect_page(port, CODE)
    (fake_ts / "logged-in").touch()
    for _ in range(50):
        status, body = _get(f"http://127.0.0.1:{port}/status?code={CODE}")
        if '"joined": true' in body:
            break
        time.sleep(0.2)
    assert status == 200 and '"joined": true' in body
    _, page = _get(f"http://127.0.0.1:{port}/connect?code={CODE}")
    assert "http://100.64.0.7:8420/" in page
    assert proc.wait(timeout=60) == 0


def test_keep_it_private_ends_with_its_own_status(fake_ts: Path) -> None:
    """The person's "Keep it private" ends the page with 7, so the
    installer can keep it for every later run, the update button's too."""
    (fake_ts / "funnel-waits").touch()
    port = _free_port()
    proc = _start(fake_ts, port, cloud_target="http://127.0.0.1:8422")
    _wait_for_port(port, proc)
    _connect_page(port, CODE)
    (fake_ts / "logged-in").touch()
    for _ in range(100):
        _, body = _get(f"http://127.0.0.1:{port}/status?code={CODE}")
        if '"phase": "cloud-link"' in body:
            break
        time.sleep(0.1)
    assert '"phase": "cloud-link"' in body
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/skip?code={CODE}", data=b"", method="POST"
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        assert response.status == 200
    assert proc.wait(timeout=60) == 7


def test_cloud_access_that_is_not_set_up_still_ends_with_zero(fake_ts: Path) -> None:
    """Funnel that did not come on is no choice of the person's: status 0,
    and the installer offers it again on a later run."""
    port = _free_port()
    proc = _start(fake_ts, port, cloud_target="http://127.0.0.1:8422")
    _wait_for_port(port, proc)
    _connect_page(port, CODE)
    (fake_ts / "logged-in").touch()
    assert proc.wait(timeout=60) == 0


def _done_page(proc: subprocess.Popen[str], port: int, fake_ts: Path) -> str:
    _connect_page(port, CODE)
    (fake_ts / "logged-in").touch()
    for _ in range(50):
        _, body = _get(f"http://127.0.0.1:{port}/status?code={CODE}")
        if '"joined": true' in body:
            break
        time.sleep(0.2)
    _, page = _get(f"http://127.0.0.1:{port}/connect?code={CODE}")
    assert proc.wait(timeout=60) == 0
    return page


def _serve_calls(fake_ts: Path) -> list[str]:
    calls = fake_ts / "serve-calls"
    return calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []


def test_with_magicdns_and_port_80_done_names_palaia_without_a_port(fake_ts: Path) -> None:
    """#619/#620: the "Done" screen gives a name — the first sign-in happens at
    the address shown here, so it must be the name, not the number — and no
    port when the installer publishes the hub on port 80 too. Tailscale's own
    settings stay untouched."""
    (fake_ts / "magicdns").write_text(MAGIC_NAME, encoding="utf-8")
    port = _free_port()
    proc = _start(fake_ts, port, port_80="1")
    _wait_for_port(port, proc)
    page = _done_page(proc, port, fake_ts)
    assert 'href="http://palaia/"' in page
    assert f"http://{MAGIC_NAME}/" in page
    assert "100.64.0.7" not in page
    assert _serve_calls(fake_ts) == []


def test_with_port_80_taken_done_keeps_the_port_and_says_why(running, fake_ts: Path) -> None:
    proc, port = running  # started with --port-80 0
    (fake_ts / "magicdns").write_text(MAGIC_NAME, encoding="utf-8")
    page = _done_page(proc, port, fake_ts)
    assert 'href="http://palaia:8420/"' in page
    assert "Port 80 on this server" in page
    assert _serve_calls(fake_ts) == []


def test_without_magicdns_done_gives_the_number_and_says_why(fake_ts: Path) -> None:
    port = _free_port()
    proc = _start(fake_ts, port, port_80="1")
    _wait_for_port(port, proc)
    page = _done_page(proc, port, fake_ts)
    assert 'href="http://100.64.0.7:8420/"' in page
    assert "MagicDNS turned off" in page
    assert _serve_calls(fake_ts) == []


def _address(fake_ts: Path, port_80: str) -> dict[str, str]:
    env = {
        **os.environ,
        "PATH": f"{fake_ts / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "FAKE_TS_DIR": str(fake_ts),
    }
    out = subprocess.run(
        [sys.executable, str(SETUP_PAGE), "address", "--port", "8420", "--port-80", port_80],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout
    return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)


def test_the_address_command_follows_the_port_80_publish(fake_ts: Path) -> None:
    """The installer's last line comes from here, told whether it published port 80."""
    (fake_ts / "logged-in").touch()
    (fake_ts / "magicdns").write_text(MAGIC_NAME, encoding="utf-8")
    assert _address(fake_ts, "1") == {
        "address": "http://palaia/",
        "full_address": f"http://{MAGIC_NAME}/",
        "address_note": "",
    }
    busy = _address(fake_ts, "0")
    assert busy["address"] == "http://palaia:8420/"
    assert busy["full_address"] == f"http://{MAGIC_NAME}:8420/"
    assert "Port 80 on this server's tailnet address is already used" in busy["address_note"]
    assert _serve_calls(fake_ts) == []


def test_the_address_command_without_magicdns_gives_the_number(fake_ts: Path) -> None:
    (fake_ts / "logged-in").touch()
    answer = _address(fake_ts, "1")
    assert answer["address"] == "http://100.64.0.7:8420/"
    assert answer["full_address"] == ""
    assert "MagicDNS turned off" in answer["address_note"]


def test_a_taken_name_gives_the_name_tailscale_chose(fake_ts: Path) -> None:
    (fake_ts / "logged-in").touch()
    (fake_ts / "magicdns").write_text("palaia-1.tail1234.ts.net", encoding="utf-8")
    assert _address(fake_ts, "1")["address"] == "http://palaia-1/"


def test_timeout_exits_one_closes_the_port_and_drops_the_pending_login(fake_ts: Path) -> None:
    port = _free_port()
    proc = _start(fake_ts, port, timeout=2)
    _wait_for_port(port, proc)
    assert proc.wait(timeout=30) == 1
    with socket.socket() as sock:
        assert sock.connect_ex(("127.0.0.1", port)) != 0
    # The login link must not stay usable after the page is gone.
    assert not (fake_ts / "pending").exists()
    assert not _finish_login_at_tailscale(fake_ts)


def test_a_step_behind_the_code_keeps_the_page_open_past_its_time(fake_ts: Path) -> None:
    """#732: the page closed 30 minutes after it opened, even while someone
    was using it. Entering the code gives it its full time again — here 10 s
    from second 5 — so at second 13.5 it is still open, past the 10 s it had
    from the start and the 2 s between its checks; then it closes by itself."""
    port = _free_port()
    began = time.monotonic()
    proc = _start(fake_ts, port, timeout=10)
    _wait_for_port(port, proc)
    time.sleep(max(0.0, began + 5 - time.monotonic()))
    status, body = _connect_page(port, CODE)
    assert status == 200 and "Connect with Tailscale" in body
    time.sleep(max(0.0, began + 13.5 - time.monotonic()))
    assert proc.poll() is None, "the page closed although the code was entered 8.5 s ago"
    with socket.socket() as sock:
        assert sock.connect_ex(("127.0.0.1", port)) == 0
    assert proc.wait(timeout=30) == 1


def test_a_login_that_finishes_as_the_page_closes_is_no_failure(fake_ts: Path) -> None:
    """#732: the time ran out while the person logged in at Tailscale; the
    login finished as the page closed, and the page reported a failure
    although the server had joined. Here the login finishes the moment the
    page stops `tailscale up`: the page says the server joined (status 6,
    no error) and does not log it out again."""
    (fake_ts / "join-on-stop").touch()
    proc = _start(fake_ts, _free_port(), timeout=2)
    out, _ = proc.communicate(timeout=60)
    assert proc.returncode == 6, out
    assert "joined the tailnet as 100.64.0.7" in out
    assert "ERROR" not in out
    assert not (fake_ts / "logged-out").exists()


def test_a_timeout_is_not_reported_as_a_tailscale_failure(fake_ts: Path) -> None:
    """#647: the page stops the waiting `tailscale up` itself on timeout;
    that is no join failure (status 1, not 5, and no Tailscale lines)."""
    port = _free_port()
    proc = _start(fake_ts, port, timeout=2)
    out, _ = proc.communicate(timeout=60)
    assert proc.returncode == 1, out
    assert "could not join" not in out
    assert "nobody completed the setup page in time" in out


def test_a_plain_kill_still_cleans_up(fake_ts: Path) -> None:
    port = _free_port()
    proc = _start(fake_ts, port)
    _wait_for_port(port, proc)
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(timeout=30) != 0
    with socket.socket() as sock:
        assert sock.connect_ex(("127.0.0.1", port)) != 0
    assert not _finish_login_at_tailscale(fake_ts)
    # The fake `tailscale up` (waiting for a login) was stopped, not orphaned.
    assert _left_behind(proc) == []


def test_a_joined_server_is_not_logged_out(running, fake_ts: Path) -> None:
    proc, _ = running
    (fake_ts / "logged-in").touch()
    assert proc.wait(timeout=60) == 0
    assert not (fake_ts / "logged-out").exists()
    assert "PUT" not in _localapi_calls(fake_ts)


def _localapi_calls(fake_ts: Path) -> str:
    calls = fake_ts / "localapi-calls"
    return calls.read_text(encoding="utf-8") if calls.exists() else ""


def test_a_login_finished_after_the_page_closed_cannot_join_the_server(fake_ts: Path) -> None:
    """#751: tailscaled keeps the page's login waiting after `tailscale up`
    ends, and `tailscale logout` leaves it be (no node key yet). The page
    ends it through tailscaled's local API, as tailscaled's own host, so a
    login finished at Tailscale minutes later finds nothing to join."""
    proc = _start(fake_ts, _free_port(), timeout=2)
    out, _ = proc.communicate(timeout=60)

    assert proc.returncode == 1, out
    assert not _finish_login_at_tailscale(fake_ts)
    assert not (fake_ts / "logged-in").exists()
    calls = _localapi_calls(fake_ts)
    assert "PUT /localapi/v0/profiles/ host=local-tailscaled.sock" in calls, calls
    assert not (fake_ts / "systemctl-calls").exists()
    assert "WARNING" not in out


def test_a_login_finished_just_before_it_ended_counts_as_joined(fake_ts: Path) -> None:
    """The login finished at Tailscale in the moment between the page's last
    look and the end of the login: tailscaled kept its profile. That is a
    join (#732): the page switches back to it and says so (status 6)."""
    (fake_ts / "win-race").touch()
    proc = _start(fake_ts, _free_port(), timeout=2)
    out, _ = proc.communicate(timeout=60)

    assert proc.returncode == 6, out
    assert "joined the tailnet as 100.64.0.7" in out
    assert "POST /localapi/v0/profiles/p1" in _localapi_calls(fake_ts)
    assert (fake_ts / "logged-in").exists()


def test_without_the_local_api_a_restart_of_tailscaled_ends_the_login(fake_ts: Path) -> None:
    (fake_ts / "localapi-fails").touch()
    proc = _start(fake_ts, _free_port(), timeout=2)
    out, _ = proc.communicate(timeout=60)

    assert proc.returncode == 1, out
    assert (fake_ts / "systemctl-calls").read_text(encoding="utf-8") == "restart tailscaled\n"
    assert not _finish_login_at_tailscale(fake_ts)
    assert "WARNING" not in out


def test_a_login_nothing_could_end_is_named_with_the_one_command_that_ends_it(
    fake_ts: Path,
) -> None:
    (fake_ts / "localapi-fails").touch()
    (fake_ts / "restart-fails").touch()
    proc = _start(fake_ts, _free_port(), timeout=2)
    out, _ = proc.communicate(timeout=90)

    assert proc.returncode == 1, out
    assert (
        "WARNING: the Tailscale login started on this page may still be finished at Tailscale,"
        " and would then join this server. This ends it: sudo systemctl restart tailscaled"
    ) in out


def test_a_login_of_an_account_the_server_had_is_logged_out_as_before(fake_ts: Path) -> None:
    """With a node key (an account this server had before, its key expired),
    `tailscale logout` does end the login; the local API is left alone."""
    (fake_ts / "node-key").touch()
    (fake_ts / "profiles").write_text("p-old\n", encoding="utf-8")
    (fake_ts / "current").write_text("p-old\n", encoding="utf-8")
    proc = _start(fake_ts, _free_port(), timeout=2)
    out, _ = proc.communicate(timeout=60)

    assert proc.returncode == 1, out
    assert (fake_ts / "logged-out").exists()
    assert "PUT" not in _localapi_calls(fake_ts)


class _Tailscaled:
    """tailscaled as stop_pending_login sees it, for the moments a real run
    cannot time: a node key, the current profile, the tailnet address."""

    def __init__(self, current: str, *, ip: str | None = None) -> None:
        self.current = current
        self.ip = ip
        self.logouts = 0

    def install(self, module: object, monkeypatch: pytest.MonkeyPatch) -> None:
        def run(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            if args[:2] == ["tailscale", "logout"]:
                self.logouts += 1
                return subprocess.CompletedProcess(args, 0, "", "")
            raise AssertionError(f"unexpected command {args}")

        def local_api(method: str, path: str, _sockets: object) -> tuple[int, bytes] | None:
            if (method, path) == ("GET", "/localapi/v0/profiles/current"):
                return 200, json.dumps({"ID": self.current}).encode()
            raise AssertionError(f"unexpected local API call {method} {path}")

        monkeypatch.setattr(module, "tailscale_json", lambda *_: {"HaveNodeKey": True})
        monkeypatch.setattr(module, "local_api", local_api)
        monkeypatch.setattr(module, "tailnet_ip", lambda: self.ip)
        monkeypatch.setattr(module.subprocess, "run", run)  # type: ignore[attr-defined]
        monkeypatch.setattr(module.time, "sleep", lambda _s: None)  # type: ignore[attr-defined]


def test_a_login_that_finished_after_the_last_look_is_not_logged_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The page's login finished between its last look at the address and
    the end of the login: a node key now, in a profile that was not there
    when the page opened. That is the new account, not an old one; logging
    it out would delete it (review of rc16, #879). It counts as joined."""
    module = _page_module()
    tailscaled = _Tailscaled("p-new", ip="100.64.0.7")
    tailscaled.install(module, monkeypatch)
    assert module.stop_pending_login(["sock"], set()) == "100.64.0.7"
    assert module.stop_pending_login(["sock"], {"p-old"}) == "100.64.0.7"
    assert tailscaled.logouts == 0


def test_only_a_profile_known_from_before_the_page_is_logged_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _page_module()
    old = _Tailscaled("p-old")
    old.install(module, monkeypatch)
    assert module.stop_pending_login(["sock"], {"p-old"}) is None
    assert old.logouts == 1
    # The old account's own login finished just now: it is on the tailnet.
    joined = _Tailscaled("p-old", ip="100.64.0.7")
    joined.install(module, monkeypatch)
    assert module.stop_pending_login(["sock"], {"p-old"}) == "100.64.0.7"
    assert joined.logouts == 0


def test_idle_connections_cannot_pile_up(running) -> None:
    """Connections that never send a request are capped and time out, so a
    flood of them cannot lock the owner out of the page."""
    _, port = running
    idle = [socket.create_connection(("127.0.0.1", port)) for _ in range(40)]
    try:
        time.sleep(0.5)
        # Over the cap: some of those were closed by the server right away.
        closed = 0
        for sock in idle:
            sock.settimeout(0.2)
            try:
                if sock.recv(1) == b"":
                    closed += 1
            except (TimeoutError, OSError):
                pass
        assert closed >= 1
    finally:
        for sock in idle:
            sock.close()
    # Once the idle ones are gone, the page answers again.
    status, _ = _get(f"http://127.0.0.1:{port}/")
    assert status == 200


def test_refuses_a_code_that_is_too_short(fake_ts: Path) -> None:
    proc = _start(fake_ts, _free_port(), code="short")
    assert proc.wait(timeout=10) == 2


def test_without_a_code_it_makes_one_up_and_prints_it(fake_ts: Path) -> None:
    port = _free_port()
    proc = _start(fake_ts, port, timeout=2, code="")
    out, _ = proc.communicate(timeout=30)
    match = re.search(r"Code\s+([A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4})", out)
    assert match, out
    assert not set(match.group(1).replace("-", "")) & set("01IO")
    assert f":{port}/" in out


def test_a_taken_port_ends_with_its_own_status_and_no_traceback(fake_ts: Path) -> None:
    """#646: an earlier page still holding the port made a rerun fail with a
    Python traceback; the installer needs a status it can explain."""
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        port = holder.getsockname()[1]
        proc = _start(fake_ts, port)
        out, _ = proc.communicate(timeout=30)
    assert proc.returncode == 4, out
    assert "Traceback" not in out
    assert f"cannot open port {port}" in out
    # Nothing was started: no pending login to drop, no `tailscale up` left.
    assert not (fake_ts / "logged-out").exists()


#: What `tailscale up` prints when the machine has settings of its own
#: (tailscale/cmd/tailscale/cli/up.go, accidentalUpPrefix), with a key in the
#: suggested command to prove keys are masked.
SETTINGS_ERROR = (
    "Error: changing settings via 'tailscale up' requires mentioning all\n"
    "non-default flags. To proceed, either re-run your command with --reset or\n"
    "use the command below to explicitly mention the current value of\n"
    "all non-default settings:\n\n"
    "\ttailscale up --hostname=palaia --advertise-exit-node --auth-key=tskey-auth-kSECRET0123\n"
)


def test_a_failing_tailscale_up_shows_what_it_said(fake_ts: Path) -> None:
    """#647: Tailscale's own lines reach the installer's output and log
    (stderr here), without a key, with the cause named; status 5."""
    (fake_ts / "up-fails").write_text(SETTINGS_ERROR, encoding="utf-8")
    proc = _start(fake_ts, _free_port())
    out, _ = proc.communicate(timeout=60)
    assert proc.returncode == 5, out
    assert "requires mentioning all" in out
    assert "tailscale up --hostname=palaia --advertise-exit-node" in out
    assert "kSECRET0123" not in out
    if Path("/dev/net/tun").exists():
        assert "already has settings of its own" in out


@pytest.mark.parametrize(
    ("said", "tun", "cause"),
    [
        (SETTINGS_ERROR, True, "already has settings of its own"),
        (SETTINGS_ERROR, False, "no /dev/net/tun"),
        (
            "failed to connect to local tailscaled; it doesn't appear to be running"
            " (sudo systemctl start tailscaled ?)",
            True,
            "is not running",
        ),
        ("backend error: something new", True, ""),
    ],
)
def test_the_likely_cause_of_a_failed_join_is_named(said: str, tun: bool, cause: str) -> None:
    """The daemon message is tailscale/cmd/tailscale/cli/diag.go's; without a
    tun device tailscaled cannot start, whatever `up` then says."""
    found = _page_module().tailscale_cause(said.splitlines(), tun)
    assert (cause in found) if cause else found == ""


def test_already_joined_server_skips_the_page(fake_ts: Path) -> None:
    (fake_ts / "logged-in").touch()
    proc = _start(fake_ts, _free_port())
    assert proc.wait(timeout=10) == 0


# --- one source of truth ------------------------------------------------------


def _source() -> str:
    return SETUP_PAGE.read_text(encoding="utf-8")


def test_get_palaia_embeds_the_setup_page_verbatim() -> None:
    script = (DEPLOY_ROOT / "get-palaia.sh").read_text(encoding="utf-8")
    match = re.search(r"<<'PALAIA_SETUP_PAGE'\n(.*?)^PALAIA_SETUP_PAGE$", script, re.S | re.M)
    assert match, "get-palaia.sh no longer embeds setup-page.py in a 'PALAIA_SETUP_PAGE' heredoc"
    assert match.group(1) == _source()


def _page_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("palaia_setup_page", SETUP_PAGE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_page_colours_are_the_design_tokens_of_the_same_name() -> None:
    """The page cannot load the dashboard's stylesheet (it runs before palaia
    exists), so it carries the token values; they must stay equal to
    ``v3/design/tokens.json`` (issue 570)."""
    import json

    tokens_file = DEPLOY_ROOT.parent / "design" / "tokens.json"
    tokens = {
        token["name"]: (token["value"]["light"], token["value"]["dark"])
        for token in json.loads(tokens_file.read_text(encoding="utf-8"))["color"]["tokens"]
    }
    module = _page_module()
    page = module.render("", "en")
    for name, (light, dark) in module.COLORS.items():
        assert tokens.get(name) == (light, dark), name
        assert f"--{name}: {light};" in page
        assert f"--{name}: {dark};" in page
    assert "prefers-color-scheme: dark" in page
    # Inline styles and an inline mark only: the page fetches nothing.
    assert re.search(r'(src|href)="https?://', page) is None
    # url(#…) points into the page itself (the logo's gradient); any other
    # url( would be a request.
    assert "@import" not in page and re.search(r"url\((?!#)", page) is None


def test_the_page_typeface_and_radii_are_the_design_tokens() -> None:
    """The page states its typeface and radii itself, like its colours."""
    import json

    tokens_file = DEPLOY_ROOT.parent / "design" / "tokens.json"
    data = json.loads(tokens_file.read_text(encoding="utf-8"))
    typeface = data["type"]["families"]["sans"].split(",")[0].strip().strip('"')
    radii = {token["value"] for token in data["radius"]["tokens"]}
    page = _page_module().render("", "en")
    assert f'"{typeface}",system-ui' in page
    used = set(re.findall(r"border-radius:\s*([0-9.]+px)", page))
    assert used, "the page states no radius at all"
    assert used <= radii, f"radii outside tokens.json: {sorted(used - radii)}"


def test_a_waiting_page_reloads_when_the_phase_differs_from_the_one_it_shows() -> None:
    """The phase can change between rendering and the first poll (the login
    link arrives a moment later): the page must compare with what it shows,
    not with the first answer, or it keeps the old view until the timeout."""
    module = _page_module()
    script = module.poll_script("abcd-efgh-jkmn", "preparing")
    assert 'const p="preparing"' in script
    assert "if(s.phase!==p)location.reload()" in script


# --- #706: beside other services' Serve and Funnel entries ---------------------

TARGET = "http://127.0.0.1:8422"


def _tailscale(module, monkeypatch, status: dict, serve: dict) -> None:
    """Tailscale's `status --json` and `serve status --json`, standing in."""

    def fake(*args: str) -> dict:
        return serve if args[:1] == ("serve",) else status

    monkeypatch.setattr(module, "tailscale_json", fake)


#: Another service's Funnel on 443 (HTTPS), its plain-HTTP Serve on port 80
#: and a TCP forward — the shape `tailscale serve status --json` prints.
OTHER_SERVE = {
    "TCP": {
        "443": {"HTTPS": True},
        "80": {"HTTP": True},
        "5432": {"TCPForward": "127.0.0.1:5432"},
    },
    "Web": {
        "box.tail1234.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}},
        "box.tail1234.ts.net:80": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:9000"}}},
    },
    "AllowFunnel": {"box.tail1234.ts.net:443": True},
}
BOX_STATUS = {
    "Self": {"DNSName": "box.tail1234.ts.net."},
    "CurrentTailnet": {"MagicDNSEnabled": True},
}


def test_look_reports_ports_other_entries_and_the_next_free_funnel_port(
    monkeypatch, capsys
) -> None:
    module = _page_module()
    _tailscale(module, monkeypatch, BOX_STATUS, OTHER_SERVE)
    assert module.main(["look", "--target", TARGET]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:2] == ["name=box.tail1234.ts.net", "magicdns=1"]
    assert [line for line in lines if line.startswith("served_port=")] == [
        "served_port=80",
        "served_port=443",
        "served_port=5432",
    ]
    assert [line for line in lines if line.startswith("other_entry=")] == [
        "other_entry=http://box.tail1234.ts.net:80/ -> http://127.0.0.1:9000",
        "other_entry=https://box.tail1234.ts.net:443/ -> http://127.0.0.1:3000 (Funnel on)",
        "other_entry=tcp port 5432 -> 127.0.0.1:5432",
    ]
    assert lines[-1] == "funnel_port=8443"


def test_look_leaves_palaias_own_entry_out_and_names_its_address(monkeypatch, capsys) -> None:
    module = _page_module()
    own = {
        "TCP": {"443": {"HTTPS": True}},
        "Web": {"palaia.tail1234.ts.net:443": {"Handlers": {"/": {"Proxy": TARGET}}}},
        "AllowFunnel": {"palaia.tail1234.ts.net:443": True},
    }
    status = {"Self": {"DNSName": "palaia.tail1234.ts.net."}, "CurrentTailnet": {}}
    _tailscale(module, monkeypatch, status, own)
    module.main(["look", "--target", TARGET])
    lines = capsys.readouterr().out.splitlines()
    assert not [line for line in lines if line.startswith("other_entry=")]
    assert "magicdns=0" in lines
    assert lines[-1] == "cloud_url=https://palaia.tail1234.ts.net"


def test_a_cloud_address_off_443_says_why(monkeypatch, capsys) -> None:
    """Funnel moved to 8443 because another entry holds 443 (#706): the
    address the person gets carries a port, and the reason is said."""
    module = _page_module()
    assert module.funnel_note("https://palaia.tail1234.ts.net") == ""
    note = module.funnel_note("https://palaia.tail1234.ts.net:8443")
    assert "Port 443" in note and "another Serve or Funnel entry" in note
    assert note.endswith("ends in :8443.")
    serve = {
        **OTHER_SERVE,
        "Web": {
            **OTHER_SERVE["Web"],
            "box.tail1234.ts.net:8443": {"Handlers": {"/": {"Proxy": TARGET}}},
        },
        "AllowFunnel": {"box.tail1234.ts.net:443": True, "box.tail1234.ts.net:8443": True},
    }
    _tailscale(module, monkeypatch, BOX_STATUS, serve)
    assert module.main(["cloud", "--target", TARGET, "--check-only"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == ["cloud_url=https://box.tail1234.ts.net:8443", f"cloud_note={note}"]


def test_funnel_never_takes_a_port_another_entry_uses(monkeypatch) -> None:
    module = _page_module()
    taken = {
        "TCP": {"443": {"HTTPS": True}, "8443": {"HTTPS": True}, "10000": {"HTTPS": True}},
        "Web": {
            f"box.tail1234.ts.net:{port}": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:1"}}}
            for port in (443, 8443, 10000)
        },
    }
    _tailscale(module, monkeypatch, BOX_STATUS, taken)
    started = []
    monkeypatch.setattr(module.subprocess, "Popen", lambda *a, **k: started.append(a))
    cloud = module.Cloud(TARGET)
    cloud.run(1)
    assert started == []
    assert cloud.result == module.FUNNEL_PORTS_TAKEN
    assert "443, 8443 and 10000" in cloud.result


def test_a_foreground_serve_session_holds_its_port_too(monkeypatch, capsys) -> None:
    """`tailscale funnel 443 …` without `--bg` sits in the config's
    `Foreground` map, one config per session (ipn.ServeConfig): its port is
    taken all the same, so palaia's Funnel moves on and the entry is named."""
    module = _page_module()
    serve = {
        "Foreground": {
            "a1b2c3": {
                "TCP": {"443": {"HTTPS": True}},
                "Web": {
                    "box.tail1234.ts.net:443": {
                        "Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}
                    }
                },
                "AllowFunnel": {"box.tail1234.ts.net:443": True},
            }
        }
    }
    _tailscale(module, monkeypatch, BOX_STATUS, serve)
    assert module.main(["look", "--target", TARGET]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "served_port=443" in lines
    assert (
        "other_entry=https://box.tail1234.ts.net:443/ -> http://127.0.0.1:3000 (Funnel on)" in lines
    )
    assert lines[-1] == "funnel_port=8443"


def test_the_settings_cause_never_tells_anyone_to_reset_tailscale() -> None:
    """#706: on a server where another service set Tailscale up, `--reset`
    drops that service's settings. The message says not to, and asks
    whoever set it up to reconnect it."""
    cause = _page_module().SETTINGS_CAUSE
    assert "Never use '--reset' here" in cause
    assert "or 'tailscale up --reset'" not in cause
    assert "another service may rely on" in cause
    script = (DEPLOY_ROOT / "get-palaia.sh").read_text(encoding="utf-8")
    assert "Never use '--reset' here: it drops those settings." in script
    assert "or 'tailscale up --reset' to drop" not in script
