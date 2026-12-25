"""SPEC-709 host helper: the network route of the AI tools.

Requests carry each tool's route (required key), the helper sets the proxy
variables and confines every process it starts for a routed tool with
Landlock network rules; ``route_check`` tests the route under exactly that
environment and confinement. The Landlock tests run on this host's kernel
and are skipped where it has no network rules (ABI < 4).
"""

from __future__ import annotations

import asyncio
import base64
import errno
import json
import os
import socket
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from _helper_harness import NO_ROUTES

from palaia_hub.aitools import helper as h

if TYPE_CHECKING:
    from _helper_harness import HelperClient, HelperEnv

PASSWORD = "0123456789abcdef0123456789abcdef01234567"
PROXY = f"http://aitool-claude.1a2b3c4d:{PASSWORD}@172.30.0.2:3128"
NO_PROXY = "localhost,127.0.0.0/8,::1,10.0.0.0/8,.local,.ts.net"
ROUTE: dict[str, Any] = {"proxy": PROXY, "no_proxy": NO_PROXY}

LANDLOCK = h.Landlock()
needs_landlock = pytest.mark.skipif(
    not LANDLOCK.available, reason=f"no Landlock network rules here: {LANDLOCK.reason}"
)


def _free_port() -> int:
    """A loopback port nothing listens on (found by connecting, never by
    listening)."""
    for port in range(47011, 47999):
        with socket.socket() as probe:
            probe.settimeout(1)
            if probe.connect_ex(("127.0.0.1", port)) == errno.ECONNREFUSED:
                return port
    raise AssertionError("no free loopback port")


def _helper(tmp_path: Path) -> h.Helper:
    """An in-process helper that finds no tool (its search dir is empty)."""
    empty = tmp_path / "bin"
    empty.mkdir()
    return h.Helper(
        h.Settings(
            home=tmp_path, state_dir=tmp_path / "state", hub_uid=os.getuid(), search_dirs=(empty,)
        )
    )


# ------------------------------------------------------------------ schema


def _run_request(**changes: Any) -> dict[str, Any]:
    request: dict[str, Any] = {
        "op": "run",
        "tool": "claude",
        "prompt": "Tidy up.",
        "mcp_url": "http://127.0.0.1:8420/mcp/curator",
        "token": "tok_ABCdef0123456789.session-xyz",
        "timeout": 300,
        "max_turns": 20,
        "route": ROUTE,
    }
    request.update(changes)
    return request


@pytest.mark.parametrize(
    "request_",
    [
        _run_request(),
        _run_request(route=None),
        _run_request(route={"proxy": "http://hub.x1:pw@[fd00::2]:3128", "no_proxy": ""}),
        _run_request(route={"proxy": "http://hub:pw@palaia-route.internal:1", "no_proxy": "a"}),
        {"op": "install", "tool": "codex", "route": ROUTE},
        {"op": "login", "tool": "agy", "action": "sign_in", "cols": 80, "rows": 24, "route": ROUTE},
        {"op": "route_check", "tool": "grok", "route": ROUTE},
        {"op": "route_check", "tool": "grok", "route": None},
        {"op": "detect", "refresh": False, "route": {**NO_ROUTES, "claude": ROUTE}},
        {"op": "detect", "refresh": False, "route": {**NO_ROUTES, "agy": False}},
    ],
)
def test_requests_with_a_route_pass(request_: dict[str, Any]) -> None:
    parsed, problem = h.parse_request(json.dumps(request_).encode())
    assert problem is None, problem
    assert parsed == request_


@pytest.mark.parametrize(
    "request_",
    [
        {"op": "detect", "refresh": False},
        {k: v for k, v in _run_request().items() if k != "route"},
        {"op": "install", "tool": "codex"},
        {"op": "login", "tool": "agy", "action": "sign_in", "cols": 80, "rows": 24},
        {"op": "route_check", "tool": "grok"},
    ],
)
def test_a_request_without_route_is_refused_naming_the_key(request_: dict[str, Any]) -> None:
    # What a hub older than the route sends: a 1.1 helper refuses it.
    parsed, problem = h.parse_request(json.dumps(request_).encode())
    assert parsed is None
    assert problem is not None and "takes exactly the keys" in problem and "route" in problem


@pytest.mark.parametrize(
    ("route", "field"),
    [
        ("http://u:p@h:1", "route must be null or an object"),
        ({"proxy": PROXY}, "route must be null or an object"),
        ({**ROUTE, "extra": 1}, "route must be null or an object"),
        ({**ROUTE, "proxy": PROXY.replace("http://", "https://")}, "route.proxy"),
        ({**ROUTE, "proxy": PROXY.replace("http://", "socks5://")}, "route.proxy"),
        ({**ROUTE, "proxy": PROXY.replace(":3128", "")}, "route.proxy"),
        ({**ROUTE, "proxy": PROXY.replace(":3128", ":0")}, "route.proxy port"),
        ({**ROUTE, "proxy": PROXY.replace(":3128", ":70000")}, "route.proxy port"),
        ({**ROUTE, "proxy": PROXY + "/path"}, "route.proxy"),
        ({**ROUTE, "proxy": PROXY.replace("aitool-claude", "ai_tool")}, "route.proxy"),
        ({**ROUTE, "proxy": PROXY.replace(PASSWORD, PASSWORD + "%2F")}, "route.proxy"),
        ({**ROUTE, "proxy": PROXY.replace("172.30.0.2", "bad_host")}, "route.proxy"),
        ({**ROUTE, "proxy": PROXY.replace("172.30.0.2", "300.1.1.1")}, "route.proxy host"),
        ({**ROUTE, "proxy": PROXY.replace("172.30.0.2", "[fd00::zz]")}, "route.proxy"),
        ({**ROUTE, "proxy": PROXY.replace("172.30.0.2", "-a.example")}, "route.proxy host"),
        ({**ROUTE, "proxy": PROXY.replace("@", "@x@")}, "route.proxy"),
        ({**ROUTE, "proxy": PROXY + "x" * 600}, "route.proxy"),
        ({**ROUTE, "no_proxy": "a b"}, "route.no_proxy"),
        ({**ROUTE, "no_proxy": "x" * 2049}, "route.no_proxy"),
        ({**ROUTE, "no_proxy": None}, "route.no_proxy"),
    ],
)
def test_a_bad_route_is_refused_by_field_never_by_value(route: Any, field: str) -> None:
    _, problem = h.parse_request(json.dumps(_run_request(route=route)).encode())
    assert problem is not None and problem.startswith(field), problem
    # The proxy URL holds a credential: never echoed.
    assert PASSWORD not in problem and "172.30.0.2" not in problem


@pytest.mark.parametrize(
    ("routes", "field"),
    [
        ({"claude": None}, "route must be an object with exactly the keys"),
        ({**NO_ROUTES, "bash": None}, "route must be an object with exactly the keys"),
        ({**NO_ROUTES, "codex": True}, "route.codex must be null"),
        ({**NO_ROUTES, "grok": {**ROUTE, "proxy": "http://x"}}, "route.grok.proxy"),
        (None, "route must be an object"),
    ],
)
def test_detect_routes_are_one_per_tool(routes: Any, field: str) -> None:
    request = {"op": "detect", "refresh": True, "route": routes}
    _, problem = h.parse_request(json.dumps(request).encode())
    assert problem is not None and problem.startswith(field), problem


def test_parse_route_keeps_host_and_port() -> None:
    route = h.parse_route({"proxy": "http://hub.ab:pw@[fd00::2]:3128", "no_proxy": ""})
    assert route is not None and (route.host, route.port, route.key) == (
        "fd00::2",
        3128,
        "fd00::2:3128",
    )
    assert h.parse_route(None) is None


# --------------------------------------------------------------- environment


def test_env_without_route_has_no_proxy_variables(tmp_path: Path) -> None:
    env = _helper(tmp_path).tool_env("claude", None)
    assert not set(env) & {"HTTPS_PROXY", "https_proxy", "NO_PROXY", "NODE_USE_ENV_PROXY"}


def test_env_with_route_has_every_proxy_variable(tmp_path: Path) -> None:
    route = h.parse_route(ROUTE)
    env = _helper(tmp_path).tool_env(
        "claude", None, route=route, mcp_url="http://192.168.1.5:8420/mcp/curator"
    )
    for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
        assert env[name] == PROXY
    assert env["NODE_USE_ENV_PROXY"] == "1"
    # The MCP host is added as is: a network entry (10.0.0.0/8 and the like)
    # is not read by every HTTP client.
    assert env["NO_PROXY"] == env["no_proxy"] == NO_PROXY + ",192.168.1.5"
    # The tool's own variables stay.
    assert env["DISABLE_AUTOUPDATER"] == "1"


@pytest.mark.parametrize(
    ("mcp_url", "added"),
    [
        ("http://localhost:8420/mcp", False),
        ("http://palaia.local:8420/mcp", False),  # .local covers it
        ("http://box.tail1.ts.net:8420/mcp", False),
        ("http://127.0.0.1:8420/mcp", True),  # 127.0.0.0/8 alone does not count
        ("http://[::1]:8420/mcp", False),
        ("http://hub.example.com/mcp", True),
    ],
)
def test_no_proxy_names_the_mcp_host_once(mcp_url: str, added: bool) -> None:
    env = h.route_env(h.parse_route(ROUTE), mcp_url)  # type: ignore[arg-type]
    entries = env["NO_PROXY"].split(",")
    assert (len(entries) == len(NO_PROXY.split(",")) + 1) is added


def test_the_per_tool_route_table_is_applied(tmp_path: Path, monkeypatch: Any) -> None:
    spec = h.TOOLS["codex"]
    monkeypatch.setitem(
        h.TOOLS, "codex", h.ToolSpec(**{**spec.__dict__, "route_env": (("X_TOOL_PROXY", "on"),)})
    )
    helper = _helper(tmp_path)
    assert helper.tool_env("codex", None, route=h.parse_route(ROUTE))["X_TOOL_PROXY"] == "on"
    assert "X_TOOL_PROXY" not in helper.tool_env("codex", None)


def test_a_grok_run_gets_the_route_too(tmp_path: Path) -> None:
    # Grok's run environment is built apart from tool_env.
    helper = _helper(tmp_path)
    base = tmp_path / "run"
    work = base / "work"
    work.mkdir(parents=True)
    inv = helper.invocation(
        "grok",
        "/usr/bin/grok",
        base,
        work,
        "p",
        "http://127.0.0.1:8420/mcp/curator",
        "tok_ABCdef0123456789.session-xyz",
        60,
        3,
        h.parse_route(ROUTE),
    )
    assert inv.env["HTTPS_PROXY"] == PROXY and "127.0.0.1" in inv.env["NO_PROXY"].split(",")


def test_confinement_ports() -> None:
    route = h.parse_route(ROUTE)
    assert h.confinement_ports(None) is None
    assert h.confinement_ports(route) == (53, 3128)
    assert h.confinement_ports(route, "http://127.0.0.1:8420/mcp") == (53, 3128, 8420)
    assert h.confinement_ports(route, "https://hub.example/mcp") == (53, 443, 3128)


# ------------------------------------------------------------------- caches


def test_status_is_cached_per_route(tmp_path: Path, monkeypatch: Any) -> None:
    helper = _helper(tmp_path)
    seen: list[tuple[str | None, tuple[int, ...] | None]] = []

    async def fake_run(argv: list[str], env: dict[str, str], *args: Any, **kwargs: Any) -> Any:
        seen.append((env.get("HTTPS_PROXY"), kwargs.get("ports")))
        return h.Finished(code=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(helper, "run_process", fake_run)
    route_a = h.parse_route(ROUTE)
    route_b = h.parse_route({**ROUTE, "proxy": PROXY.replace("172.30.0.2", "172.30.0.9")})

    async def scenario() -> None:
        for route in (None, None, route_a, route_a, route_b, None):
            await helper.status("codex", "/x/codex", "1.0", False, route)

    asyncio.run(scenario())
    # A status read on one route is never reported for another: asked again
    # on the same route it is cached, on another it is read again.
    assert route_b is not None
    assert [proxy for proxy, _ in seen] == [None, PROXY, route_b.proxy, None]
    assert [ports for _, ports in seen] == [None, (53, 3128), (53, 3128), None]


def test_an_inconclusive_check_waits_per_route(tmp_path: Path, monkeypatch: Any) -> None:
    helper = _helper(tmp_path)
    route = h.parse_route(ROUTE)
    assert route is not None

    async def version(*args: Any) -> str:
        return "1.0"

    async def inconclusive(*args: Any) -> tuple[str, str]:
        return "inconclusive", "the restriction check timed out"

    monkeypatch.setattr(helper, "tool_version", version)
    monkeypatch.setattr(helper, "_canary_once", inconclusive)
    asyncio.run(helper._canary("codex", "/x/codex", "1.0", route))
    assert set(helper.canary_backoff) == {("codex", "1.0", route.key)}


# ------------------------------------------------------------------ Landlock


def _connect_code(*ports: int) -> str:
    return (
        "import errno, socket\n"
        f"for port in {ports!r}:\n"
        "    s = socket.socket()\n"
        "    try:\n"
        "        s.connect(('127.0.0.1', port))\n"
        "        print(port, 'connected')\n"
        "    except OSError as exc:\n"
        "        print(port, errno.errorcode.get(exc.errno, exc.errno))\n"
    )


@needs_landlock
def test_landlock_lets_a_child_connect_only_to_its_ports(tmp_path: Path) -> None:
    allowed, blocked = _free_port(), _free_port() + 1
    helper = _helper(tmp_path)

    async def run(ports: tuple[int, ...] | None) -> str:
        finished = await helper.run_process(
            [sys.executable, "-I", "-c", _connect_code(allowed, blocked)],
            {"PATH": "/usr/bin:/bin"},
            str(tmp_path),
            None,
            30,
            ports=ports,
        )
        assert finished.code == 0, finished
        return finished.stdout.decode()

    confined = asyncio.run(run((allowed, 53)))
    # Allowed and nothing listens: refused by the peer. Not allowed: refused
    # by the confinement, before any packet leaves.
    assert f"{allowed} ECONNREFUSED" in confined
    assert f"{blocked} EACCES" in confined or f"{blocked} EPERM" in confined
    free = asyncio.run(run(None))
    assert f"{blocked} ECONNREFUSED" in free


@needs_landlock
def test_route_check_is_confined_like_the_tool(tmp_path: Path, monkeypatch: Any) -> None:
    proxy_port, service_port = _free_port(), _free_port() + 2
    monkeypatch.setattr(h, "ADDRESS_SERVICE_HOST", "127.0.0.1")
    monkeypatch.setattr(h, "ADDRESS_SERVICE_PORT", service_port)
    route = {"proxy": f"http://aitool-codex.ab12:{PASSWORD}@127.0.0.1:{proxy_port}", "no_proxy": ""}
    report = _route_check(_helper(tmp_path), "codex", route)
    assert report == {
        "type": "route_check",
        "enforced": True,
        # The proxy's port is open (nothing listens there in this test).
        "via_route": {"ok": False, "address": None, "error": "connection failed (ECONNREFUSED)"},
        # The direct connection never left: the confinement refused it.
        "direct_blocked": True,
    }


def test_route_check_without_route_reports_direct(tmp_path: Path, monkeypatch: Any) -> None:
    service_port = _free_port()
    monkeypatch.setattr(h, "ADDRESS_SERVICE_HOST", "127.0.0.1")
    monkeypatch.setattr(h, "ADDRESS_SERVICE_PORT", service_port)
    report = _route_check(_helper(tmp_path), "claude", None)
    assert report == {
        "type": "route_check",
        "enforced": False,
        "via_route": {"ok": False, "address": None, "error": "connection failed (ECONNREFUSED)"},
        # Failed, but not because of a confinement: proves nothing.
        "direct_blocked": None,
    }


def test_route_check_without_landlock_is_not_enforced(tmp_path: Path, monkeypatch: Any) -> None:
    service_port = _free_port()
    monkeypatch.setattr(h, "ADDRESS_SERVICE_HOST", "127.0.0.1")
    monkeypatch.setattr(h, "ADDRESS_SERVICE_PORT", service_port)
    helper = _helper(tmp_path)
    helper.landlock.abi = 3
    route = {"proxy": f"http://aitool-claude:{PASSWORD}@127.0.0.1:{_free_port()}", "no_proxy": ""}
    report = _route_check(helper, "claude", route)
    assert report["enforced"] is False and report["direct_blocked"] is None


class _Writer:
    def __init__(self) -> None:
        self.data = b""

    def write(self, data: bytes) -> None:
        self.data += data

    async def drain(self) -> None:
        return None


def _route_check(helper: h.Helper, tool: str, route: Any) -> dict[str, Any]:
    writer = _Writer()
    request = {"op": "route_check", "tool": tool, "route": route}
    req, problem = h.parse_request(json.dumps(request).encode())
    assert req is not None, problem
    outcome = asyncio.run(helper.op_route_check(req, writer))  # type: ignore[arg-type]
    assert outcome == "failed"
    (line,) = writer.data.splitlines()
    report: dict[str, Any] = json.loads(line)
    assert PASSWORD.encode() not in writer.data
    return report


@pytest.mark.parametrize(
    ("stdout", "via", "direct_blocked"),
    [
        (
            {"direct": "refused", "ok": True, "address": "203.0.113.7", "error": None},
            {"ok": True, "address": "203.0.113.7", "error": None},
            True,
        ),
        (
            {"direct": "connected", "ok": True, "address": "2001:db8::1", "error": None},
            {"ok": True, "address": "2001:db8::1", "error": None},
            False,
        ),
        (
            {"direct": "failed", "ok": False, "address": None, "error": "the route answered 502"},
            {"ok": False, "address": None, "error": "the route answered 502"},
            None,
        ),
        (
            # Never pass on what is not an address or a known kind of error.
            {"direct": "x", "ok": True, "address": "<script>", "error": "http://u:p@h"},
            {"ok": False, "address": None, "error": "the check failed"},
            None,
        ),
    ],
)
def test_route_check_report(
    stdout: dict[str, Any], via: dict[str, Any], direct_blocked: Any
) -> None:
    finished = h.Finished(code=0, stdout=json.dumps(stdout).encode() + b"\n", stderr=b"")
    report = h.route_check_report(finished, True)
    assert report == {
        "type": "route_check",
        "enforced": True,
        "via_route": via,
        "direct_blocked": direct_blocked,
    }


def test_route_check_report_when_the_child_did_not_run() -> None:
    failed = h.Finished(code=127, stdout=b"", stderr=b"", start_error=h.CONFINEMENT_FAILED)
    assert h.route_check_report(failed, True)["via_route"]["error"] == (
        "the network confinement could not be applied"
    )
    timed_out = h.Finished(code=-9, stdout=b"", stderr=b"", timed_out=True)
    assert "in time" in h.route_check_report(timed_out, False)["via_route"]["error"]


def test_landlock_missing_is_reported_and_processes_run_unconfined(
    tmp_path: Path, monkeypatch: Any
) -> None:
    helper = _helper(tmp_path)
    helper.landlock.abi = 3
    helper.landlock.reason = "this server's kernel has Landlock version 3"
    assert helper.confinement((53, 3128)) is None
    report = asyncio.run(helper.detect(False, start_canary=False))
    assert report["helper"]["route_enforcement"] is None
    assert report["helper"]["route_enforcement_reason"].startswith("this server's kernel")


@needs_landlock
def test_a_ruleset_that_cannot_be_built_starts_nothing(tmp_path: Path, monkeypatch: Any) -> None:
    helper = _helper(tmp_path)

    def broken(ports: tuple[int, ...]) -> int:
        raise OSError(errno.EINVAL, "landlock_create_ruleset failed")

    monkeypatch.setattr(helper.landlock, "ruleset", broken)
    marker = tmp_path / "ran"
    finished = asyncio.run(
        helper.run_process(
            ["/bin/sh", "-c", f"touch {marker}"], {}, str(tmp_path), None, 10, ports=(53,)
        )
    )
    assert finished.start_error == h.CONFINEMENT_FAILED and not marker.exists()


@needs_landlock
def test_a_confinement_failing_in_the_child_starts_nothing(
    tmp_path: Path, monkeypatch: Any
) -> None:
    helper = _helper(tmp_path)
    monkeypatch.setattr(helper.landlock, "preexec", lambda fd: _fail_in_child)
    marker = tmp_path / "ran"
    finished = asyncio.run(
        helper.run_process(
            ["/bin/sh", "-c", f"touch {marker}"], {}, str(tmp_path), None, 10, ports=(53,)
        )
    )
    assert finished.start_error == h.CONFINEMENT_FAILED and not marker.exists()


def _fail_in_child() -> None:
    raise OSError(errno.EPERM, "landlock_restrict_self")


# ----------------------------------------------------- through the socket


def _routed_detect(helper: HelperClient, **routes: Any) -> dict[str, dict[str, Any]]:
    (reply,) = helper.request({"op": "detect", "refresh": True, "route": {**NO_ROUTES, **routes}})
    assert reply["type"] == "result", reply
    return {row["tool"]: row for row in reply["tools"]}


def test_detect_runs_a_routed_tool_on_its_route(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("claude", signed_in=True)
    henv.add_tool("codex", signed_in=True)
    rows = _routed_detect(helper, claude=ROUTE)
    assert rows["claude"]["signed_in"] is True and rows["codex"]["signed_in"] is True
    claude_calls = henv.calls("claude")
    assert claude_calls and all(c["env"]["HTTPS_PROXY"] == PROXY for c in claude_calls)
    assert all(c["env"]["NODE_USE_ENV_PROXY"] == "1" for c in claude_calls)
    assert all("HTTPS_PROXY" not in c["env"] for c in henv.calls("codex"))
    # The journal never holds a route.
    log = helper.log_once_it_has("op=detect")
    assert PASSWORD not in log and "172.30.0.2" not in log


def test_detect_starts_nothing_for_a_blocked_tool(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("agy", signed_in=True)
    row = _routed_detect(helper, agy=False)["agy"]
    assert row["found"] is True and row["version"] is None and row["signed_in"] is None
    assert "network route" in row["confinement_reason"]
    assert henv.calls("agy") == []


def test_a_routed_run_gets_the_route(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("codex", signed_in=True)
    _routed_detect(helper, codex=ROUTE)
    helper.wait_confinement("codex")
    reply = helper.run("codex", route=ROUTE)
    assert reply["type"] == "result" and reply["exit_code"] == 0, reply
    (run,) = henv.run_calls("codex")[-1:]
    assert run["env"]["HTTPS_PROXY"] == PROXY
    # The MCP host is reached directly.
    assert "127.0.0.1" in run["env"]["NO_PROXY"].split(",")
    log = helper.log_once_it_has("op=run")
    assert PASSWORD not in log


def test_a_routed_sign_in_works_in_its_terminal(helper: HelperClient, henv: HelperEnv) -> None:
    henv.add_tool("codex")
    conn = helper.connect()
    conn.send(
        {
            "op": "login",
            "tool": "codex",
            "action": "sign_in",
            "cols": 90,
            "rows": 25,
            "route": ROUTE,
        }
    )
    # The fake prints the code, then its terminal checks: wait for the last
    # check line, not just the code, or the read can end in between (#1268).
    shown = conn.output_until(b"ctty=")
    assert b"FAKE-1234" in shown
    assert b"tty=yes" in shown and b"ctty=yes" in shown
    conn.send({"type": "input", "data": base64.b64encode(b"code-1\n").decode()})
    frames = [f for f in conn.frames(timeout=20) if f["type"] != "output"]
    assert frames == [{"type": "exit", "code": 0, "timed_out": False}]
    login = [c for c in henv.calls("codex") if c["argv"][:1] == ["login"]][-1]
    assert login["env"]["HTTPS_PROXY"] == PROXY


@needs_landlock
def test_a_routed_installer_is_confined(helper: HelperClient, henv: HelperEnv) -> None:
    blocked = _free_port()
    (henv.installers / "grok.sh").write_text(
        'echo "proxy=${HTTPS_PROXY:+set}"\n'
        f"(echo > /dev/tcp/127.0.0.1/{blocked}) 2>&1 | sed 's/^.*: //'\n"
    )
    output = b""
    frames = helper.request({"op": "install", "tool": "grok", "route": ROUTE}, timeout=60)
    for frame in frames:
        if frame["type"] == "output":
            output += base64.b64decode(frame["data"])
    assert b"proxy=set" in output
    # bash's own connect, refused by the confinement before it left.
    assert b"Permission denied" in output
    assert frames[-1]["type"] == "exit"


def test_route_enforcement_is_reported(helper: HelperClient) -> None:
    (reply,) = helper.request({"op": "detect", "refresh": False, "route": NO_ROUTES})
    info = reply["helper"]
    assert info["version"] == "1.1.0"
    if LANDLOCK.available:
        assert info["route_enforcement"] == "landlock"
        assert info["route_enforcement_reason"] is None
    else:
        assert info["route_enforcement"] is None and info["route_enforcement_reason"]


async def _grok_status_while_it_runs(helper: h.Helper, route: h.Route | None) -> Any:
    async with helper.lock("grok"):
        return await helper.status("grok", "/usr/bin/grok", "1.0", False, route)


def test_a_running_grok_never_shows_another_route_s_sign_in(tmp_path: Path) -> None:
    """#1259: the status stored for the direct route says nothing about the
    proxy route chosen while a session runs."""
    helper = _helper(tmp_path)
    route = h.parse_route(ROUTE)
    assert route is not None
    key = ("/usr/bin/grok", "1.0", None)
    helper.status_cache["grok"] = h.StatusEntry(key, True, None, float("inf"))
    assert asyncio.run(_grok_status_while_it_runs(helper, route)) == (None, None)
    assert asyncio.run(_grok_status_while_it_runs(helper, None)) == (True, None)
