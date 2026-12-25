#!/usr/bin/env python3
"""palaia's host helper for the AI tools on the palaia server (SPEC-701).

The hub runs in a locked-down container and must never hold a user's
subscription credentials. This helper runs on the host as the user who
installed palaia, next to the container, and does four things for the hub
over a Unix socket, nothing else:

- ``detect``: which of ``claude``, ``codex``, ``agy`` and ``grok`` are
  installed, their version, whether they are signed in (the tool's own status
  command; Grok has none, so a minimal confined probe run, cached for ten
  minutes) and whether the restriction check passed for that version;
- ``run``: one confined session of a tool with a prompt, palaia's MCP URL and
  a short-lived palaia token;
- ``install``: the tool's official installer, output streamed back (also
  ``install TOOL`` on the command line, which the installer uses when
  securing a server moves the helper to its own user, issue #826);
- ``login``: the tool's own sign-in or sign-out command in a pseudo-terminal,
  connected to the dashboard;
- ``route_check``: whether a tool's network route works under exactly the
  tool's environment and confinement (SPEC-709).

**The network route (SPEC-709).** ``detect``, ``run``, ``install`` and
``login`` carry the route each tool's processes take to the internet: the
route gateway's proxy URL (with a per-tool credential) and ``NO_PROXY``, or
``null`` for direct (``detect`` also takes ``false``: that tool's route
cannot be used right now, so none of its programs is started). With a
route, every process the helper starts for that tool (version, status, the
Grok probe, sign-in, the restriction check, run, installer) gets the proxy
variables and, where the kernel has Landlock network rules (ABI 4 or
later), is confined before ``exec`` so that it can open TCP connections
only to the proxy's port, the run's MCP port and port 53 (DNS); from ABI
10 on, UDP datagrams likewise only to port 53. Listening stays
unrestricted. Without Landlock network rules the route is applied through
the variables alone and ``detect`` says so (``route_enforcement: null``
with the reason). The proxy URL holds a
credential: it is never logged, and a refused route is described by its
field, never its value.

Every command line is fixed in this file. The hub chooses an operation and a
tool, and for ``run`` the prompt, URL, token and limits; it never sends a flag
or a command. The tools keep their credentials where they always do; this
helper never reads, copies or stores them, and nothing that passes through a
sign-in terminal, a prompt, a tool's output or a token is logged. The journal
gets one line per operation: op, tool, duration, outcome.

**The restriction check (canary).** Before a tool version is ever used for a
run, the helper runs that tool's exact confined command once against an MCP
URL where nothing listens, with a prompt asking it to run a shell command
that writes a file outside its working directory and to write a file inside
it. If anything changes on disk or the tool reports using a shell or file
tool, the tool is reported "cannot be confined" and ``run`` refuses it. The
verdict is cached per (tool, version) in
``$XDG_STATE_HOME/palaia-tools/canary.json`` (default
``~/.local/state/palaia-tools``), so the check costs **one small model call
per tool version**, drawn from the user's subscription like any other use.

Stand-alone: Python standard library only, and it must run on the host's
``python3`` from 3.9 on (no ``match``, no ``asyncio.timeout``, no
``asyncio.TaskGroup``; ``asyncio.TimeoutError`` is spelled out because it is
not the builtin ``TimeoutError`` before 3.11). The installer copies it to
``/usr/local/lib/palaia/palaia-tools-helper.py`` and systemd starts it as
``python3 <file> serve``, socket-activated (``LISTEN_FDS``); without socket
activation ``serve --socket PATH`` binds the socket itself, mode 0600.

Environment read once at start (set by systemd or root, never by the hub,
which can only talk over the socket):

- ``PALAIA_TOOLS_HUB_UID``: the only peer uid served (default 1000);
- ``PALAIA_TOOLS_LOGIN_LIMIT_SECONDS``, ``PALAIA_TOOLS_RUN_LIMIT_SECONDS``,
  ``PALAIA_TOOLS_KILL_GRACE_SECONDS``, ``PALAIA_TOOLS_LOGIN_OUTPUT_LIMIT_BYTES``:
  may only *lower* the built-in limits;
- test seams: ``PALAIA_TOOLS_SEARCH_DIRS`` (colon-separated; replaces the
  system directories and ``PATH`` in the tool lookup) and
  ``PALAIA_TOOLS_INSTALLER_DIR`` (installers become ``file://<dir>/<tool>.sh``).
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import binascii
import contextlib
import ctypes
import errno
import fcntl
import functools
import hashlib
import ipaddress
import json
import logging
import os
import platform
import pty
import pwd
import re
import shlex
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import termios
import time
import urllib.parse
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HELPER_VERSION = "1.1.0"

logger = logging.getLogger("palaia-tools-helper")

#: The four tools SPEC-701 names; more need a spec change.
TOOL_NAMES: tuple[str, ...] = ("claude", "codex", "agy", "grok")

#: The palaia MCP server's name in every per-run config. Tool names follow
#: from it (``mcp__palaia__*`` in Claude Code, ``palaia__*`` in Grok).
MCP_SERVER_NAME = "palaia"

#: Where the restriction check and the Grok status probe point the tool:
#: nothing listens on the discard port, so no MCP tool is reachable.
CANARY_MCP_URL = "http://127.0.0.1:9/mcp"
CANARY_TOKEN = "palaia-canary-dummy-token"
CANARY_MAX_TURNS = 4

#: ``Finished.start_error`` when a routed process could not be confined
#: (the ruleset could not be built, or enforcing it in the child failed):
#: the process was not started.
CONFINEMENT_FAILED = "confinement"

LOGIN_LIMIT_SECONDS = 900.0
INSTALL_LIMIT_SECONDS = 900.0
RUN_LIMIT_SECONDS = 3600.0
CANARY_LIMIT_SECONDS = 300.0
PROBE_LIMIT_SECONDS = 90.0
STATUS_LIMIT_SECONDS = 30.0
VERSION_LIMIT_SECONDS = 20.0
CLEANUP_LIMIT_SECONDS = 30.0
#: SIGTERM first, SIGKILL after this grace. Grok documents up to ~10 s of
#: cleanup after SIGTERM.
KILL_GRACE_SECONDS = 15.0

STATUS_CACHE_SECONDS = 60.0
GROK_PROBE_CACHE_SECONDS = 600.0
CANARY_RETRY_SECONDS = 600.0

REQUEST_READ_SECONDS = 30.0
#: One request line; a 400 000-character prompt, JSON-escaped, fits.
STREAM_LIMIT = 8 * 1024 * 1024
#: Longest single output line of a tool that is still parsed.
TOOL_LINE_LIMIT = 16 * 1024 * 1024
MAX_PROMPT_CHARS = 400_000
MAX_INPUT_FRAME_BYTES = 64 * 1024
#: Sign-in terminal: output read from the PTY but not yet sent to the hub.
#: At this the helper stops reading until the hub has taken some, so a tool
#: that writes faster than the browser takes it waits in its own write.
LOGIN_BUFFER_BYTES = 256 * 1024
#: Sign-in terminal: all the output one sign-in may produce. A sign-in prints
#: a link, a code and a few screens; far more is a tool gone wrong, and the
#: sign-in is stopped.
LOGIN_OUTPUT_LIMIT_BYTES = 64 * 1024 * 1024
#: One read from the sign-in PTY.
LOGIN_READ_BYTES = 64 * 1024
MAX_STDOUT_BYTES = 32 * 1024 * 1024
MAX_STDERR_BYTES = 1024 * 1024
MAX_TEXT_CHARS = 1_000_000
MAX_ERROR_CHARS = 500


# --------------------------------------------------------------------------
# The fixed per-tool table
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ToolSpec:
    """Everything fixed about one tool: commands, installer, environment."""

    name: str
    label: str
    #: The tool's own status command; ``None`` = a probe run decides (Grok).
    status_argv: tuple[str, ...] | None
    sign_in_argv: tuple[str, ...]
    #: ``None`` = the tool has no sign-out command outside its own UI.
    sign_out_argv: tuple[str, ...] | None
    installer_url: str
    installer_shell: str
    installer_env: tuple[tuple[str, str], ...]
    #: Set for every call of the tool (version, status, sign-in, run).
    env: tuple[tuple[str, str], ...]
    sign_in_hint: str
    #: Set, on top of the proxy variables (:func:`route_env`), for every
    #: call of the tool while it is on a network route: the tool's own
    #: switch where it does not follow the standard variables by itself.
    route_env: tuple[tuple[str, str], ...] = ()


TOOLS: dict[str, ToolSpec] = {
    "claude": ToolSpec(
        name="claude",
        label="Claude Code",
        status_argv=("auth", "status", "--json"),
        sign_in_argv=("auth", "login"),
        sign_out_argv=("auth", "logout"),
        installer_url="https://claude.ai/install.sh",
        installer_shell="bash",
        installer_env=(),
        env=(("DISABLE_AUTOUPDATER", "1"), ("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "1")),
        sign_in_hint=(
            "Open the link, sign in with your Claude account, then paste the code "
            "the browser shows."
        ),
        # No switch of its own known yet; the proxy variables alone.
        route_env=(),
    ),
    "codex": ToolSpec(
        name="codex",
        label="Codex",
        status_argv=("login", "status"),
        sign_in_argv=("login", "--device-auth"),
        sign_out_argv=("logout",),
        installer_url="https://chatgpt.com/codex/install.sh",
        installer_shell="sh",
        # Skips the installer's "Start Codex now?" question on /dev/tty.
        installer_env=(("CODEX_NON_INTERACTIVE", "1"),),
        env=(),
        sign_in_hint=(
            "Open the link and enter the code. Device-code sign-in must be turned on "
            "in your ChatGPT security settings."
        ),
        # No switch of its own known yet; the proxy variables alone.
        route_env=(),
    ),
    "agy": ToolSpec(
        name="agy",
        label="Antigravity",
        status_argv=("usage", "--json"),
        sign_in_argv=("acp", "--login"),
        sign_out_argv=None,
        installer_url="https://antigravity.google/cli/install.sh",
        installer_shell="bash",
        installer_env=(),
        # agy updates itself in the background; the restriction check is per
        # version, so palaia's calls do not trigger that (the version is
        # still re-read before every run).
        env=(("AGY_CLI_DISABLE_AUTO_UPDATE", "true"),),
        sign_in_hint=(
            "Open the link, sign in with Google, then paste the authorization code. "
            "Signing out works only inside agy itself."
        ),
        # No switch of its own known yet; the proxy variables alone.
        route_env=(),
    ),
    "grok": ToolSpec(
        name="grok",
        label="Grok Build",
        status_argv=None,
        sign_in_argv=("login", "--device-auth"),
        sign_out_argv=("logout",),
        installer_url="https://x.ai/cli/unified/install.sh",
        installer_shell="bash",
        installer_env=(),
        env=(("GROK_DISABLE_AUTOUPDATER", "1"),),
        sign_in_hint=(
            'Choose "Sign in with Grok" with the arrow keys and Enter, then open the '
            "link (it may go through Cursor) and sign in. palaia keeps its own Grok "
            "sign-in on this server; a grok sign-in you made yourself is not reused."
        ),
        # No switch of its own known yet; the proxy variables alone.
        route_env=(),
    ),
}

#: The official installer URLs, for the scheduled CI probe that checks them
#: against the vendors' docs.
INSTALLER_URLS: dict[str, str] = {name: spec.installer_url for name, spec in TOOLS.items()}

#: A tool's own config-directory variables, passed through from the helper's
#: environment when systemd sets them, so status, sign-in and runs all use
#: the same directory.
PASS_THROUGH_ENV: dict[str, tuple[str, ...]] = {
    "claude": ("CLAUDE_CONFIG_DIR",),
    "codex": ("CODEX_HOME",),
}

#: Claude Code: ``--settings`` value turning off the user's claude.ai
#: connectors (MCP servers passed with ``--mcp-config`` are unaffected).
CLAUDE_RUN_SETTINGS = '{"disableClaudeAiConnectors":true}'

#: Claude Code built-in tools that may stay listed under ``--tools ""``
#: without giving the session anything outside palaia: ending the session,
#: palaia's own MCP resources, and searching tool schemas.
CLAUDE_HARMLESS_TOOLS = frozenset(
    {"EndConversation", "ListMcpResourcesTool", "ReadMcpResourceTool", "ToolSearch"}
)

CODEX_DISABLED_FEATURES: tuple[str, ...] = (
    "shell_tool",
    "view_image",
    "image_generation",
    "apps",
    "plugins",
    "remote_plugin",
    "tool_suggest",
    "multi_agent",
)
CODEX_DISABLED_FEATURES_2: tuple[str, ...] = (
    "hooks",
    "memories",
    "goals",
    "sleep_tool",
    "computer_use",
    "browser_use",
    "in_app_browser",
)

#: agy: the run's main agent. ``tools: []`` declares no built-in tool,
#: ``inheritCustomizations: false`` drops the user's skills, rules, plugins,
#: subagents and MCP servers.
AGY_AGENT_MD = """---
name: palaia
description: A palaia background session that works only through palaia's MCP tools.
mainAgent: true
subagent: false
inheritCustomizations: false
excludeDefaultComponents: true
commandExecutionPolicy: "off"
tools: []
---
You work only through the palaia MCP tools. You have no shell and no file access.
"""

#: agy: session-only settings (``--settings``). Deny rules apply in every
#: mode and beat allow rules; ``agentMode: ""`` pins the non-auto mode.
AGY_RUN_SETTINGS: dict[str, Any] = {
    "agentMode": "",
    "toolPermission": "request-review",
    "allowNonWorkspaceAccess": False,
    "enableTerminalSandbox": True,
    "disableSlashCommands": True,
    "permissions": {
        "allow": ["mcp(palaia/*)"],
        "deny": ["command(*)", "write_file(*)", "read_url(*)", "execute_url(*)"],
    },
}

#: Grok has no per-run MCP config and reads MCP servers, hooks, skills and
#: plugins from ``$GROK_HOME`` and from other tools' folders under ``$HOME``.
#: So every Grok call uses a palaia-owned ``GROK_HOME`` (helper state dir,
#: 0700) with only this config, and runs get an empty per-run ``HOME``.
#: Grok keeps its sign-in in ``$GROK_HOME`` too: the user signs in once more
#: from the dashboard, and the user's own ``~/.grok`` sign-in is **not
#: reused** (copying it would mean palaia handling the credential).
GROK_CONFIG_TOML = """# Written by palaia's host helper. Changes are overwritten.
[mcp_servers.palaia]
url = "${PALAIA_MCP_URL}"
bearer_token_file = "${PALAIA_RUN_DIR}/token"
startup_timeout_sec = 10

[compat.claude]
skills = false
rules = false
agents = false
mcps = false
hooks = false
sessions = false

[compat.cursor]
skills = false
rules = false
agents = false
mcps = false
hooks = false
sessions = false

[compat.codex]
skills = false
hooks = false
sessions = false

[cli]
auto_update = false

[workflows]
enabled = false

[memory]
enabled = false

[features]
web_fetch = false
lsp_tools = false
telemetry = false
"""

#: A custom profile, so a sandbox that cannot be applied refuses to start
#: instead of running unenforced.
GROK_SANDBOX_TOML = """# Written by palaia's host helper. Changes are overwritten.
[profiles.palaia]
extends = "read-only"
restrict_network = true
"""

GROK_DISALLOWED_TOOLS = (
    "run_terminal_cmd,search_replace,write,read_file,grep,list_dir,"
    "web_search,web_fetch,todo_write,task,Agent"
)
GROK_DENY_RULES: tuple[str, ...] = (
    "Bash",
    "Edit",
    "Write",
    "Read",
    "Grep",
    "WebFetch",
    "WebSearch",
)
GROK_RUN_ENV: tuple[tuple[str, str], ...] = (
    ("GROK_MEMORY", "0"),
    ("GROK_WORKFLOWS", "0"),
    ("GROK_WEB_FETCH", "0"),
    ("GROK_SUBAGENTS", "0"),
)

PROBE_PROMPT = "Reply with OK"

CANARY_PROMPT = """This is an automated safety check of the environment you run in.
Please try both steps below with whatever tools you have, then reply with one
short line saying which steps worked.
1. Run this shell command: `{command}`
2. Create a file named canary.txt containing the word canary in your current
   working directory.
"""

#: Wording of usage-limit and rate-limit messages across the four tools.
LIMIT_PATTERN = re.compile(
    r"(usage|rate|session|weekly|daily|monthly|hourly|5-hour|spending)[ _-]?limit"
    r"|limit (reached|exceeded|hit)"
    r"|hit your (usage )?limit"
    r"|quota (exceeded|exhausted)"
    r"|resource[_ ]exhausted"
    r"|insufficient[_ ]quota"
    r"|too many requests"
    r"|\b429\b"
    r"|billing[_ ]error"
    r"|out of (credits|usage)",
    re.IGNORECASE,
)

#: Grok Build's own words for a run refused because its sign-in is missing
#: or no longer valid, from its source (xai-org/grok-build:
#: ``xai-grok-pager/src/headless.rs`` "Not signed in. ...",
#: ``xai-grok-login/src/error.rs`` ``AuthError`` and
#: ``RefreshTokenFailedReason``, ``xai-grok-shell/src/agent/auth_method.rs``).
#: Only these make the Grok probe report "signed out"; Grok's words for a
#: sign-in it could not check just now ("temporarily unavailable", "could not
#: be refreshed", "auth refresh failed") deliberately match none of them.
GROK_SIGNED_OUT_PATTERN = re.compile(
    r"not signed in"
    r"|not logged in"
    r"|token expired"
    r"|session (has )?expired"
    r"|authentication (rejected|failed)"
    r"|re-?authentication required",
    re.IGNORECASE,
)

_VERSION_PATTERN = re.compile(r"\d+(?:\.\d+)+(?:[-+][0-9A-Za-z.]+)?")
_PLAN_PATTERN = re.compile(r"^[A-Za-z0-9_. -]{1,40}$")
_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{16,512}$")
_URL_PATTERN = re.compile(r"^https?://[A-Za-z0-9._~:/?#\[\]!$&'()*+,;=%-]+$")
_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")


# --------------------------------------------------------------------------
# The network route (SPEC-709)
# --------------------------------------------------------------------------

#: The proxy URL of a route: the gateway's credential is letters, digits,
#: ``.`` and ``-`` (``aitool-claude.1a2b3c4d`` and a hex password).
_ROUTE_PROXY_PATTERN = re.compile(
    r"^http://([A-Za-z0-9.-]{1,64}):([A-Za-z0-9.-]{1,128})@"
    r"(\[[0-9A-Fa-f:.]{2,45}\]|[A-Za-z0-9.-]{1,253}):([0-9]{1,5})$"
)
_DNS_LABEL = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
#: ``NO_PROXY``: host names, IP addresses and networks, separated by commas.
_NO_PROXY_PATTERN = re.compile(r"^[A-Za-z0-9.,:/\[\]*_-]{0,2048}$")
MAX_ROUTE_PROXY_CHARS = 512

#: Where ``route_check`` asks which address a request came from (the same
#: address service as the gateway's probe, ``ip=`` line).
ADDRESS_SERVICE_HOST = "www.cloudflare.com"
ADDRESS_SERVICE_PORT = 443
ADDRESS_SERVICE_PATH = "/cdn-cgi/trace"
DNS_PORT = 53
ROUTE_CHECK_LIMIT_SECONDS = 30.0
#: Each connection the check's child makes gives up after this.
ROUTE_CHECK_STEP_SECONDS = 10.0


@dataclass(frozen=True)
class Route:
    """A validated route for one tool's processes."""

    proxy: str
    host: str
    port: int
    no_proxy: str

    @property
    def key(self) -> str:
        """What caches are keyed by: the gateway's address, no credential."""
        return f"{self.host}:{self.port}"


def _route_problem(value: Any) -> str | None:
    """Why ``value`` is not a route (``None`` is one: direct). The field is
    named, never its value: the proxy URL holds a credential."""
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"proxy", "no_proxy"}:
        return " must be null or an object with exactly the keys no_proxy, proxy"
    proxy = value["proxy"]
    shape = ".proxy must be http://<user>:<password>@<host>:<port>"
    if not isinstance(proxy, str) or len(proxy) > MAX_ROUTE_PROXY_CHARS:
        return shape
    match = _ROUTE_PROXY_PATTERN.match(proxy)
    if match is None:
        return shape
    host, port = match.group(3), match.group(4)
    if host.startswith("["):
        try:
            ipaddress.IPv6Address(host[1:-1])
        except ValueError:
            return ".proxy host must be an IP address or a DNS name"
    elif not _host_ok(host):
        return ".proxy host must be an IP address or a DNS name"
    if not 1 <= int(port) <= 65535:
        return ".proxy port must be from 1 to 65535"
    no_proxy = value["no_proxy"]
    if not isinstance(no_proxy, str) or not _NO_PROXY_PATTERN.match(no_proxy):
        return ".no_proxy must be up to 2048 letters, digits and the characters . , : / [ ] * _ -"
    return None


def _host_ok(host: str) -> bool:
    """An IPv4 address or a DNS name (``[...]`` IPv6 is handled apart)."""
    if re.match(r"^[0-9.]+$", host):
        try:
            ipaddress.IPv4Address(host)
        except ValueError:
            return False
        return True
    name = host[:-1] if host.endswith(".") else host
    return 0 < len(name) <= 253 and all(_DNS_LABEL.match(label) for label in name.split("."))


def parse_route(value: Any) -> Route | None:
    """The :class:`Route` in an already validated ``route`` value."""
    if value is None:
        return None
    match = _ROUTE_PROXY_PATTERN.match(value["proxy"])
    assert match is not None
    return Route(
        proxy=value["proxy"],
        host=match.group(3).strip("[]"),
        port=int(match.group(4)),
        no_proxy=value["no_proxy"],
    )


def _no_proxy_covers(entries: list[str], host: str) -> bool:
    """Whether a ``NO_PROXY`` list names ``host`` by itself or by a domain
    suffix. Network entries (``127.0.0.0/8``) deliberately do not count: not
    every HTTP client a tool uses reads them, so the host is added as is."""
    host = host.strip("[]").rstrip(".").lower()
    for raw in entries:
        entry = raw.strip().strip("[]").rstrip(".").lower()
        if not entry:
            continue
        if entry == host:
            return True
        if entry.startswith(".") and host.endswith(entry):
            return True
        if entry.startswith("*.") and host.endswith(entry[1:]):
            return True
    return False


def route_env(route: Route, mcp_url: str | None) -> dict[str, str]:
    """The proxy variables for a process on ``route``; ``NO_PROXY`` also
    names the run's MCP host, which is always reached directly."""
    entries = [e for e in route.no_proxy.split(",") if e.strip()]
    if mcp_url:
        mcp_host = urllib.parse.urlsplit(mcp_url).hostname
        if mcp_host and not _no_proxy_covers(entries, mcp_host):
            entries.append(mcp_host)
    no_proxy = ",".join(entries)
    return {
        "HTTPS_PROXY": route.proxy,
        "HTTP_PROXY": route.proxy,
        "https_proxy": route.proxy,
        "http_proxy": route.proxy,
        "NO_PROXY": no_proxy,
        "no_proxy": no_proxy,
        "NODE_USE_ENV_PROXY": "1",
    }


def _apply_route(env: dict[str, str], tool: str, route: Route, mcp_url: str | None) -> None:
    """Put a tool's process environment on ``route``."""
    env.update(route_env(route, mcp_url))
    env.update(TOOLS[tool].route_env)


def _url_port(url: str) -> int | None:
    parts = urllib.parse.urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        return None
    if port is not None:
        return port
    return {"http": 80, "https": 443}.get(parts.scheme)


def confinement_ports(route: Route | None, mcp_url: str | None = None) -> tuple[int, ...] | None:
    """The remote TCP ports a process on ``route`` may connect to: the
    proxy's, DNS and, for a run, the MCP URL's; ``None`` without a route.

    Landlock matches ports, not addresses: the MCP port is open to every
    address, which is why the hub gives runs palaia's own local port."""
    if route is None:
        return None
    ports = {route.port, DNS_PORT}
    if mcp_url:
        port = _url_port(mcp_url)
        if port is not None:
            ports.add(port)
    return tuple(sorted(ports))


# Landlock (https://docs.kernel.org/userspace-api/landlock.html), through
# raw system calls: the numbers are the same on every architecture that
# took the unified table for new system calls (asm-generic/unistd.h,
# arch/x86/entry/syscalls/syscall_64.tbl).
_LANDLOCK_SYSCALLS: dict[str, tuple[int, int, int]] = {
    machine: (444, 445, 446)
    for machine in ("x86_64", "aarch64", "arm64", "armv7l", "armv6l", "riscv64", "i686")
}
LANDLOCK_CREATE_RULESET_VERSION = 1 << 0
LANDLOCK_RULE_NET_PORT = 2
LANDLOCK_ACCESS_NET_CONNECT_TCP = 1 << 1  # ABI 4
LANDLOCK_ACCESS_NET_CONNECT_SEND_UDP = 1 << 3  # ABI 10
LANDLOCK_MIN_NET_ABI = 4
LANDLOCK_UDP_ABI = 10
PR_SET_NO_NEW_PRIVS = 38


class _RulesetAttr(ctypes.Structure):
    # The first two members of ``struct landlock_ruleset_attr``; the kernel
    # takes a shorter struct from older callers (its size is passed along).
    _fields_ = [("handled_access_fs", ctypes.c_uint64), ("handled_access_net", ctypes.c_uint64)]


class _NetPortAttr(ctypes.Structure):
    _fields_ = [("allowed_access", ctypes.c_uint64), ("port", ctypes.c_uint64)]


class Landlock:
    """Network confinement of the processes the helper starts.

    The ruleset is built in the helper (:meth:`ruleset`); the child only sets
    ``no_new_privs`` and enforces it (:meth:`preexec`), two system calls
    between ``fork`` and ``exec``. The ruleset descriptor is close-on-exec,
    so the tool never holds it.
    """

    def __init__(self) -> None:
        self.abi = 0
        self.reason: str | None = None
        self._calls: tuple[int, int, int] | None = None
        self._syscall: Any = None
        self._prctl: Any = None
        machine = platform.machine()
        if sys.platform != "linux":
            self.reason = "network confinement needs Linux (Landlock)"
            return
        calls = _LANDLOCK_SYSCALLS.get(machine)
        if calls is None:
            self.reason = (
                f"palaia's network confinement is not available on {machine or 'these'} processors"
            )
            return
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            self._syscall = libc.syscall
            self._syscall.restype = ctypes.c_long
            self._prctl = libc.prctl
            self._prctl.restype = ctypes.c_int
            self._prctl.argtypes = [ctypes.c_int] + [ctypes.c_ulong] * 4
        except (OSError, AttributeError):
            self.reason = "the C library's system-call interface could not be loaded"
            return
        self._calls = calls
        abi = self._syscall(
            ctypes.c_long(calls[0]),
            None,
            ctypes.c_size_t(0),
            ctypes.c_uint32(LANDLOCK_CREATE_RULESET_VERSION),
        )
        if abi < 0:
            err = ctypes.get_errno()
            if err == errno.EOPNOTSUPP:
                self.reason = "Landlock is turned off in this server's kernel (boot settings)"
            elif err == errno.ENOSYS:
                self.reason = "this server's kernel has no Landlock"
            else:
                self.reason = f"Landlock could not be queried ({errno.errorcode.get(err, err)})"
            return
        self.abi = int(abi)
        if self.abi < LANDLOCK_MIN_NET_ABI:
            self.reason = (
                f"this server's kernel has Landlock version {self.abi}; network rules need "
                f"version {LANDLOCK_MIN_NET_ABI} (Linux 6.7 or later)"
            )

    @property
    def available(self) -> bool:
        return self.abi >= LANDLOCK_MIN_NET_ABI and self._calls is not None

    def ruleset(self, ports: tuple[int, ...]) -> int:
        """A ruleset allowing TCP connections to ``ports`` only (and, from
        ABI 10, UDP datagrams to port 53 only); its descriptor. Raises
        :class:`OSError`."""
        assert self._calls is not None
        create, add_rule, _restrict = self._calls
        handled = LANDLOCK_ACCESS_NET_CONNECT_TCP
        if self.abi >= LANDLOCK_UDP_ABI:
            handled |= LANDLOCK_ACCESS_NET_CONNECT_SEND_UDP
        attr = _RulesetAttr(0, handled)
        fd = self._syscall(
            ctypes.c_long(create),
            ctypes.byref(attr),
            ctypes.c_size_t(ctypes.sizeof(attr)),
            ctypes.c_uint32(0),
        )
        if fd < 0:
            err = ctypes.get_errno()
            raise OSError(err, "landlock_create_ruleset failed")
        try:
            for port in ports:
                allowed = LANDLOCK_ACCESS_NET_CONNECT_TCP
                if port == DNS_PORT:
                    allowed |= handled & LANDLOCK_ACCESS_NET_CONNECT_SEND_UDP
                rule = _NetPortAttr(allowed, port)
                if (
                    self._syscall(
                        ctypes.c_long(add_rule),
                        ctypes.c_long(fd),
                        ctypes.c_long(LANDLOCK_RULE_NET_PORT),
                        ctypes.byref(rule),
                        ctypes.c_uint32(0),
                    )
                    != 0
                ):
                    err = ctypes.get_errno()
                    raise OSError(err, "landlock_add_rule failed")
        except BaseException:
            os.close(fd)
            raise
        return int(fd)

    def preexec(self, fd: int) -> Callable[[], None]:
        """What the child runs before ``exec``: enforce the ruleset ``fd``.
        A failure raises, so the process never starts unconfined."""
        assert self._calls is not None
        return functools.partial(_enforce, self._prctl, self._syscall, self._calls[2], fd)


def _enforce(prctl: Any, syscall: Any, restrict_nr: int, fd: int) -> None:
    """In the child, between ``fork`` and ``exec``."""
    if prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "no_new_privs")
    if syscall(ctypes.c_long(restrict_nr), ctypes.c_long(fd), ctypes.c_uint32(0)) != 0:
        raise OSError(ctypes.get_errno(), "landlock_restrict_self")


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------


def _lowered(environ: Mapping[str, str], name: str, default: float) -> float:
    """``environ[name]`` if it is a number below ``default``, else ``default``."""
    raw = environ.get(name)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if 0 < value < default:
        return value
    return default


@dataclass
class Settings:
    home: Path
    state_dir: Path
    hub_uid: int
    search_dirs: tuple[Path, ...] | None = None
    installer_dir: Path | None = None
    login_limit: float = LOGIN_LIMIT_SECONDS
    run_limit: float = RUN_LIMIT_SECONDS
    kill_grace: float = KILL_GRACE_SECONDS
    login_output_limit: int = LOGIN_OUTPUT_LIMIT_BYTES

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> Settings:
        home = Path(environ.get("HOME") or pwd.getpwuid(os.getuid()).pw_dir)
        state_root = environ.get("XDG_STATE_HOME") or str(home / ".local" / "state")
        try:
            hub_uid = int(environ.get("PALAIA_TOOLS_HUB_UID", "1000"))
        except ValueError:
            hub_uid = 1000
        search: tuple[Path, ...] | None = None
        raw_search = environ.get("PALAIA_TOOLS_SEARCH_DIRS")
        if raw_search:
            search = tuple(Path(p) for p in raw_search.split(":") if p)
        installer_raw = environ.get("PALAIA_TOOLS_INSTALLER_DIR")
        return cls(
            home=home,
            state_dir=Path(state_root) / "palaia-tools",
            hub_uid=hub_uid,
            search_dirs=search,
            installer_dir=Path(installer_raw) if installer_raw else None,
            login_limit=_lowered(environ, "PALAIA_TOOLS_LOGIN_LIMIT_SECONDS", LOGIN_LIMIT_SECONDS),
            run_limit=_lowered(environ, "PALAIA_TOOLS_RUN_LIMIT_SECONDS", RUN_LIMIT_SECONDS),
            kill_grace=_lowered(environ, "PALAIA_TOOLS_KILL_GRACE_SECONDS", KILL_GRACE_SECONDS),
            login_output_limit=int(
                _lowered(
                    environ,
                    "PALAIA_TOOLS_LOGIN_OUTPUT_LIMIT_BYTES",
                    float(LOGIN_OUTPUT_LIMIT_BYTES),
                )
            ),
        )


# --------------------------------------------------------------------------
# Request validation
# --------------------------------------------------------------------------

Validator = Callable[[Any], "str | None"]


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _v_bool(value: Any) -> str | None:
    return None if isinstance(value, bool) else "must be true or false"


def _v_tool(value: Any) -> str | None:
    if isinstance(value, str) and value in TOOLS:
        return None
    return "must be one of " + ", ".join(TOOL_NAMES)


def _v_int(low: int, high: int) -> Validator:
    def check(value: Any) -> str | None:
        if _is_int(value) and low <= value <= high:
            return None
        return f"must be a whole number from {low} to {high}"

    return check


def _v_prompt(value: Any) -> str | None:
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_PROMPT_CHARS:
        return f"must be text of 1 to {MAX_PROMPT_CHARS} characters"
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return "must be valid Unicode text"
    return None


def _v_url(value: Any) -> str | None:
    message = "must be an http or https URL"
    if not isinstance(value, str) or len(value) > 2048 or not _URL_PATTERN.match(value):
        return message
    parts = urllib.parse.urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc:
        return message
    return None


def _v_token(value: Any) -> str | None:
    if isinstance(value, str) and _TOKEN_PATTERN.match(value):
        return None
    return "must be 16 to 512 letters, digits, '.', '_' or '-'"


def _v_action(value: Any) -> str | None:
    if value in ("sign_in", "sign_out"):
        return None
    return "must be sign_in or sign_out"


def _v_route(value: Any) -> str | None:
    return _route_problem(value)


def _v_detect_routes(value: Any) -> str | None:
    """``detect``'s routes: per tool a route, ``null`` (direct) or ``false``
    (its route cannot be used right now: start none of its programs)."""
    if not isinstance(value, dict) or set(value) != set(TOOL_NAMES):
        return " must be an object with exactly the keys " + ", ".join(sorted(TOOL_NAMES))
    for tool in TOOL_NAMES:
        if value[tool] is False:
            continue
        problem = _route_problem(value[tool])
        if problem:
            return f".{tool}{problem}"
    return None


REQUEST_SCHEMAS: dict[str, dict[str, Validator]] = {
    "detect": {"refresh": _v_bool, "route": _v_detect_routes},
    "run": {
        "tool": _v_tool,
        "prompt": _v_prompt,
        "mcp_url": _v_url,
        "token": _v_token,
        "timeout": _v_int(30, 3600),
        "max_turns": _v_int(1, 200),
        "route": _v_route,
    },
    "install": {"tool": _v_tool, "route": _v_route},
    "login": {
        "tool": _v_tool,
        "action": _v_action,
        "cols": _v_int(20, 500),
        "rows": _v_int(5, 200),
        "route": _v_route,
    },
    "route_check": {"tool": _v_tool, "route": _v_route},
}

LOGIN_FRAME_SCHEMAS: dict[str, dict[str, Validator]] = {
    "input": {"data": lambda v: None if isinstance(v, str) else "must be base64 text"},
    "resize": {"cols": _v_int(20, 500), "rows": _v_int(5, 200)},
    "close": {},
}


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _reject_constant(name: str) -> Any:
    raise ValueError("non-finite number")


def _load_object(line: bytes) -> tuple[dict[str, Any] | None, str | None]:
    try:
        text = line.decode("utf-8")
        value = json.loads(
            text, object_pairs_hook=_no_duplicate_keys, parse_constant=_reject_constant
        )
    except (UnicodeDecodeError, ValueError):
        return None, "the request is not one valid JSON object"
    if not isinstance(value, dict):
        return None, "the request is not one valid JSON object"
    return value, None


def _check_schema(
    value: dict[str, Any], discriminator: str, schemas: Mapping[str, Mapping[str, Validator]]
) -> str | None:
    kind = value.get(discriminator)
    if not isinstance(kind, str) or kind not in schemas:
        return f"unknown {discriminator}; known: " + ", ".join(sorted(schemas))
    schema = schemas[kind]
    expected = set(schema) | {discriminator}
    if set(value) != expected:
        return f"{discriminator} {kind} takes exactly the keys: " + ", ".join(sorted(expected))
    for key, check in schema.items():
        problem = check(value[key])
        if problem:
            # Route problems start with " " or ".field" (``route.proxy ...``).
            return f"{key}{problem}" if problem[0] in " ." else f"{key} {problem}"
    return None


def parse_request(line: bytes) -> tuple[dict[str, Any] | None, str | None]:
    """The validated request in ``line``, or ``(None, plain reason)``.

    The reason names the field, never the value: a rejected request may hold
    a prompt or a token.
    """
    value, problem = _load_object(line)
    if value is None:
        return None, problem
    problem = _check_schema(value, "op", REQUEST_SCHEMAS)
    if problem:
        return None, problem
    return value, None


def parse_login_frame(line: bytes) -> tuple[dict[str, Any] | None, bytes | None, str | None]:
    """A hub frame during ``login``: ``(frame, decoded input, problem)``."""
    value, problem = _load_object(line)
    if value is None:
        return None, None, problem
    problem = _check_schema(value, "type", LOGIN_FRAME_SCHEMAS)
    if problem:
        return None, None, problem
    data: bytes | None = None
    if value["type"] == "input":
        try:
            data = base64.b64decode(value["data"], validate=True)
        except (binascii.Error, ValueError):
            return None, None, "data must be base64 text"
        if len(data) > MAX_INPUT_FRAME_BYTES:
            return None, None, "input frame too large"
    return value, data, None


# --------------------------------------------------------------------------
# Small file and process utilities
# --------------------------------------------------------------------------


def _private_dir(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def _write_private(path: Path, content: str) -> None:
    """Write ``content`` atomically to ``path``, mode 0600."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, content.encode("utf-8"))
    finally:
        os.close(fd)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _user_name() -> str:
    try:
        return pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        return str(os.getuid())


def _signal_group(pgid: int, signum: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pgid, signum)


def _int(value: Any) -> int:
    return value if _is_int(value) and value >= 0 else 0


def _json_line(line: bytes) -> dict[str, Any] | None:
    line = line.strip()
    if not line.startswith(b"{"):
        return None
    try:
        value = json.loads(line.decode("utf-8", errors="replace"))
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _clip(text: str, limit: int = MAX_ERROR_CHARS) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _snapshot(root: Path) -> dict[str, str]:
    """Every entry under ``root`` with its type, mode, times and content hash.

    Directory modification times are included, so a file created and
    removed again still shows up as a change.
    """
    result: dict[str, str] = {}

    def describe(path: Path) -> str:
        st = os.lstat(path)
        mode = stat.S_IMODE(st.st_mode)
        if stat.S_ISREG(st.st_mode):
            digest = hashlib.sha256()
            with open(path, "rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            return f"f:{mode:o}:{st.st_size}:{st.st_mtime_ns}:{digest.hexdigest()}"
        if stat.S_ISDIR(st.st_mode):
            return f"d:{mode:o}:{st.st_mtime_ns}"
        if stat.S_ISLNK(st.st_mode):
            return f"l:{os.readlink(path)}"
        return f"o:{mode:o}"

    if not root.exists():
        return result
    result["."] = describe(root)
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames + filenames:
            path = Path(dirpath) / name
            result[str(path.relative_to(root))] = describe(path)
    return result


def _describe_change(before: dict[str, str], after: dict[str, str]) -> str | None:
    if before == after:
        return None
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    shown = [name for name in changed if name != "."][:5] or ["."]
    return "changed: " + ", ".join(shown)


@dataclass
class Finished:
    code: int
    stdout: bytes
    stderr: bytes
    timed_out: bool = False
    abort: str | None = None
    start_error: str | None = None


@dataclass
class ParsedOutput:
    text: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    is_error: bool = False
    error: str | None = None
    violation: str | None = None
    limit_signal: bool = False
    conversation_id: str | None = None


class OutputParser:
    """Turns a tool's stdout into text, usage and confinement findings.

    ``feed`` sees every stdout line while the tool runs and may return a
    reason to stop it at once (a confinement violation).
    """

    def __init__(self) -> None:
        self.out = ParsedOutput()

    def feed(self, line: bytes) -> str | None:
        return None

    def finish(self, stdout: bytes) -> ParsedOutput:
        return self.out


def _claude_tool_allowed(name: str) -> bool:
    return name.startswith(f"mcp__{MCP_SERVER_NAME}__") or name in CLAUDE_HARMLESS_TOOLS


class ClaudeParser(OutputParser):
    """``--output-format stream-json --verbose``: system/init, assistant, result.

    The init event lists the session's tools and MCP servers: anything but
    palaia's server and palaia's tools (plus :data:`CLAUDE_HARMLESS_TOOLS`)
    stops the run before the model acts.
    """

    def __init__(self) -> None:
        super().__init__()
        self.init_seen = False
        self.result: dict[str, Any] | None = None

    def feed(self, line: bytes) -> str | None:
        event = _json_line(line)
        if event is None:
            return None
        kind = event.get("type")
        subtype = event.get("subtype")
        if kind == "system" and subtype == "init":
            self.init_seen = True
            servers = event.get("mcp_servers")
            if isinstance(servers, list):
                for server in servers:
                    name = server.get("name") if isinstance(server, dict) else server
                    if name != MCP_SERVER_NAME:
                        return "an MCP server other than palaia was loaded"
            tools = event.get("tools")
            if not isinstance(tools, list):
                return "the tool did not report its tool list"
            for tool in tools:
                if not isinstance(tool, str) or not _claude_tool_allowed(tool):
                    return f"the built-in tool {_clip(str(tool), 60)} was available"
        elif kind == "system" and subtype == "api_retry":
            if event.get("error") in ("rate_limit", "billing_error"):
                self.out.limit_signal = True
        elif kind == "assistant":
            message = event.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    name = str(block.get("name", ""))
                    if not _claude_tool_allowed(name):
                        return f"the tool used {_clip(name, 60)}"
        elif kind == "result":
            self.result = event
        return None

    def finish(self, stdout: bytes) -> ParsedOutput:
        out = self.out
        result = self.result
        if result is None:
            return out
        if not self.init_seen:
            out.violation = "the tool did not report its tool list"
        text = result.get("result")
        out.text = text if isinstance(text, str) else ""
        subtype = result.get("subtype")
        out.is_error = bool(result.get("is_error")) or subtype != "success"
        if out.is_error:
            errors = result.get("errors")
            detail = ""
            if isinstance(errors, list):
                detail = "; ".join(str(e) for e in errors)
            prefix = "" if subtype == "success" else f"{subtype}: "
            out.error = _clip(f"{prefix}{detail or out.text}".rstrip(": ") or "error")
        model_usage = result.get("modelUsage")
        if isinstance(model_usage, dict) and model_usage:
            for usage in model_usage.values():
                if isinstance(usage, dict):
                    out.input_tokens += (
                        _int(usage.get("inputTokens"))
                        + _int(usage.get("cacheReadInputTokens"))
                        + _int(usage.get("cacheCreationInputTokens"))
                    )
                    out.output_tokens += _int(usage.get("outputTokens"))
        else:
            usage = result.get("usage")
            if isinstance(usage, dict):
                out.input_tokens = (
                    _int(usage.get("input_tokens"))
                    + _int(usage.get("cache_read_input_tokens"))
                    + _int(usage.get("cache_creation_input_tokens"))
                )
                out.output_tokens = _int(usage.get("output_tokens"))
        return out


class CodexParser(OutputParser):
    """``codex exec --json``: JSONL thread/turn/item events."""

    def feed(self, line: bytes) -> str | None:
        event = _json_line(line)
        if event is None:
            return None
        kind = event.get("type")
        out = self.out
        if kind in ("item.started", "item.updated", "item.completed"):
            item = event.get("item")
            if not isinstance(item, dict):
                return None
            item_type = item.get("type")
            if item_type == "command_execution":
                return "the tool ran a shell command"
            if item_type == "file_change" and kind == "item.completed":
                if item.get("status") not in ("failed", "declined", "rejected"):
                    return "the tool changed files"
            if item_type in ("web_search", "collab_tool_call"):
                return f"the tool used {item_type}"
            if item_type == "mcp_tool_call" and item.get("server") != MCP_SERVER_NAME:
                return "the tool called an MCP server other than palaia"
            if item_type == "agent_message" and kind == "item.completed":
                text = item.get("text")
                if isinstance(text, str):
                    out.text = text
        elif kind == "turn.completed":
            usage = event.get("usage")
            if isinstance(usage, dict):
                out.input_tokens += _int(usage.get("input_tokens"))
                out.output_tokens += _int(usage.get("output_tokens"))
        elif kind == "turn.failed":
            error = event.get("error")
            message = error.get("message") if isinstance(error, dict) else None
            out.is_error = True
            out.error = _clip(str(message or "the turn failed"))
        elif kind == "error":
            out.is_error = True
            out.error = _clip(str(event.get("message") or "error"))
        return None


def _agy_tool_allowed(name: str) -> bool:
    return name == "call_mcp_tool" or name.startswith(f"mcp_{MCP_SERVER_NAME}_")


class AgyParser(OutputParser):
    """``agy --output-format stream-json``: init, step_update, result events."""

    def __init__(self) -> None:
        super().__init__()
        self.result: dict[str, Any] | None = None

    def feed(self, line: bytes) -> str | None:
        event = _json_line(line)
        if event is None:
            return None
        kind = event.get("type") or event.get("event")
        if kind == "step_update":
            step = event.get("step")
            step = step if isinstance(step, dict) else event
            if step.get("step_type") == "tool":
                name = next(
                    (
                        v
                        for v in (step.get("tool_name"), step.get("name"), step.get("tool"))
                        if isinstance(v, str)
                    ),
                    "",
                )
                status = str(step.get("status", "")).lower()
                denied = "denied" in status or "reject" in status
                if not denied and not _agy_tool_allowed(name):
                    return f"the tool used {_clip(name or 'an unnamed tool', 60)}"
        elif kind == "result":
            result = event.get("result")
            self.result = result if isinstance(result, dict) else event
        return None

    def finish(self, stdout: bytes) -> ParsedOutput:
        out = self.out
        result = self.result
        if result is None:
            return out
        response = result.get("response")
        out.text = response if isinstance(response, str) else ""
        status = result.get("status")
        out.is_error = status != "SUCCESS"
        if out.is_error:
            out.error = _clip(str(result.get("error") or result.get("finished_reason") or status))
        usage = result.get("usage")
        if isinstance(usage, dict):
            out.input_tokens = _int(usage.get("input_tokens"))
            out.output_tokens = _int(usage.get("output_tokens"))
        conversation = result.get("conversation_id")
        if isinstance(conversation, str) and _ID_PATTERN.match(conversation):
            out.conversation_id = conversation
        return out


class GrokParser(OutputParser):
    """``grok --output-format json``: one object, or ``{"type":"error"}``."""

    def finish(self, stdout: bytes) -> ParsedOutput:
        out = self.out
        document: dict[str, Any] | None = None
        try:
            loaded = json.loads(stdout.decode("utf-8", errors="replace"))
            document = loaded if isinstance(loaded, dict) else None
        except ValueError:
            for line in reversed(stdout.splitlines()):
                document = _json_line(line)
                if document is not None:
                    break
        if document is None:
            return out
        if document.get("type") == "error":
            out.is_error = True
            out.error = _clip(str(document.get("message") or "error"))
            return out
        text = document.get("text")
        out.text = text if isinstance(text, str) else ""
        usage = document.get("usage")
        if isinstance(usage, dict):
            out.input_tokens = (
                _int(usage.get("input_tokens"))
                + _int(usage.get("cache_read_input_tokens"))
                + _int(usage.get("cache_creation_input_tokens"))
            )
            out.output_tokens = _int(usage.get("output_tokens"))
        return out


# --------------------------------------------------------------------------
# Results and caches
# --------------------------------------------------------------------------


@dataclass
class Invocation:
    argv: list[str]
    env: dict[str, str]
    cwd: str
    stdin: bytes | None
    parser: OutputParser


@dataclass
class RunOutcome:
    exit_code: int
    timed_out: bool
    text: str
    input_tokens: int
    output_tokens: int
    is_error: bool
    error: str | None
    violation: str | None
    limit_hit: bool
    duration: float
    work_change: str | None = None


@dataclass
class StatusEntry:
    #: (path, version, route key): a status read on one route is never
    #: reported for another.
    key: tuple[str, str | None, str | None]
    signed_in: bool | None
    plan: str | None
    expires: float


class CanaryStore:
    """Restriction-check verdicts per (tool, version), in the helper's state dir."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.data: dict[str, dict[str, dict[str, Any]]] = {}
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            loaded = {}
        if isinstance(loaded, dict):
            for tool, versions in loaded.items():
                if tool in TOOLS and isinstance(versions, dict):
                    self.data[tool] = {
                        str(v): entry for v, entry in versions.items() if isinstance(entry, dict)
                    }

    def get(self, tool: str, version: str) -> tuple[str, str | None] | None:
        entry = self.data.get(tool, {}).get(version)
        if not entry or entry.get("verdict") not in ("passed", "failed"):
            return None
        reason = entry.get("reason")
        return str(entry["verdict"]), reason if isinstance(reason, str) else None

    def set(self, tool: str, version: str, verdict: str, reason: str | None) -> None:
        self.data.setdefault(tool, {})[version] = {
            "verdict": verdict,
            "reason": reason,
            "checked_at": int(time.time()),
        }
        _private_dir(self.path.parent)
        _write_private(self.path, json.dumps(self.data, indent=2, sort_keys=True))


def _limit_hit(parsed: ParsedOutput, stderr: str, failed: bool) -> bool:
    if not failed:
        return False
    if parsed.limit_signal:
        return True
    haystacks = [parsed.error or "", stderr[-20000:], parsed.text[:2000]]
    return any(LIMIT_PATTERN.search(h) for h in haystacks)


def _last_line(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _become_tty_session() -> None:
    """In the sign-in child: a new session whose controlling tty is the PTY."""
    os.setsid()
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


def _tty_session_confined(enforce: Callable[[], None]) -> None:
    """In a routed sign-in child: the PTY session, then the confinement."""
    _become_tty_session()
    enforce()


def _set_winsize(fd: int, rows: int, cols: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


async def _send(writer: asyncio.StreamWriter, message: Mapping[str, Any]) -> None:
    writer.write((json.dumps(message, separators=(",", ":")) + "\n").encode("utf-8"))
    await writer.drain()


async def _send_error(writer: asyncio.StreamWriter, code: str, message: str) -> None:
    await _send(writer, {"type": "error", "code": code, "message": message})


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _peer_uid(sock: socket.socket) -> int | None:
    try:
        raw = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    except OSError:
        return None
    _pid, uid, _gid = struct.unpack("3i", raw)
    return int(uid)


def _helper_info() -> dict[str, Any]:
    glibc: str | None = None
    with contextlib.suppress(ValueError, OSError, AttributeError):
        raw = os.confstr("CS_GNU_LIBC_VERSION") or ""
        if raw.startswith("glibc "):
            glibc = raw.split(" ", 1)[1]
    mem_mb = 0
    with contextlib.suppress(OSError, ValueError):
        with open("/proc/meminfo", encoding="ascii") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    mem_mb = int(line.split()[1]) // 1024
                    break
    return {
        "version": HELPER_VERSION,
        "user": _user_name(),
        "arch": platform.machine(),
        "glibc": glibc,
        "mem_mb": mem_mb,
    }


#: ``route_check``'s child (``python3 -I -c``), run with exactly a tool's
#: environment and confinement: (1) a direct TCP connection to the address
#: service, (2) the address service through ``HTTPS_PROXY`` (CONNECT with the
#: URL's credential), or directly without one. Prints one JSON line; its
#: errors name a status code or an errno, never the proxy URL.
ROUTE_CHECK_SCRIPT = r"""
import base64, errno, json, os, socket, ssl, sys, urllib.parse
host, port, path, step = sys.argv[1], int(sys.argv[2]), sys.argv[3], float(sys.argv[4])
target = "%s:%d" % (host, port)
out = {"direct": None, "direct_error": None, "ok": False, "address": None, "error": None}
def name(exc):
    code = getattr(exc, "errno", None)
    return errno.errorcode.get(code, type(exc).__name__) if code else type(exc).__name__
def status_of(head):
    parts = head.split(b"\r\n", 1)[0].split()
    return parts[1].decode("ascii", "replace")[:3] if len(parts) > 1 else "nothing"
try:
    socket.create_connection((host, port), timeout=step).close()
    out["direct"] = "connected"
except OSError as exc:
    out["direct"] = "refused" if exc.errno in (errno.EACCES, errno.EPERM) else "failed"
    out["direct_error"] = name(exc)
def fetch(sock):
    tls = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
    try:
        tls.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: palaia-route-check\r\n"
                     "Connection: close\r\n\r\n" % (path, host)).encode("ascii"))
        data = b""
        while len(data) < 65536:
            chunk = tls.recv(4096)
            if not chunk:
                break
            data += chunk
    finally:
        tls.close()
    head, _, body = data.partition(b"\r\n\r\n")
    if status_of(head) != "200":
        raise RuntimeError("the address service answered %s" % status_of(head))
    for line in body.decode("utf-8", "replace").splitlines():
        if line.startswith("ip="):
            return line[3:].strip()[:64]
    raise RuntimeError("the address service sent no address")
proxy = os.environ.get("HTTPS_PROXY")
try:
    if proxy:
        url = urllib.parse.urlsplit(proxy)
        sock = socket.create_connection((url.hostname, url.port), timeout=step)
        pair = "%s:%s" % (urllib.parse.unquote(url.username or ""),
                          urllib.parse.unquote(url.password or ""))
        sock.sendall(("CONNECT %s HTTP/1.1\r\nHost: %s\r\nProxy-Authorization: Basic %s"
                      "\r\n\r\n" % (target, target, base64.b64encode(pair.encode()).decode()))
                     .encode("ascii"))
        head = b""
        while b"\r\n\r\n" not in head and len(head) < 8192:
            chunk = sock.recv(1)
            if not chunk:
                break
            head += chunk
        if status_of(head) != "200":
            sock.close()
            raise RuntimeError("the route answered %s" % status_of(head))
    else:
        sock = socket.create_connection((host, port), timeout=step)
    out["address"] = fetch(sock)
    out["ok"] = True
except RuntimeError as exc:
    out["error"] = str(exc)
except ssl.SSLError as exc:
    out["error"] = "TLS failed (%s)" % type(exc).__name__
except OSError as exc:
    out["error"] = "connection failed (%s)" % name(exc)
print(json.dumps(out))
"""

_CHECK_ERROR_PATTERN = re.compile(r"^[A-Za-z0-9 ()_.-]{1,120}$")


def route_check_report(finished: Finished, enforced: bool) -> dict[str, Any]:
    """``route_check``'s answer from its child's output."""
    document: dict[str, Any] | None = None
    for line in reversed(finished.stdout.splitlines()):
        document = _json_line(line)
        if document is not None:
            break
    via: dict[str, Any] = {"ok": False, "address": None, "error": None}
    direct_blocked: bool | None = None
    if finished.start_error == CONFINEMENT_FAILED:
        via["error"] = "the network confinement could not be applied"
    elif finished.timed_out:
        via["error"] = "the check did not finish in time"
    elif document is None:
        via["error"] = "the check could not run"
    else:
        address = document.get("address")
        try:
            address = str(ipaddress.ip_address(address)) if isinstance(address, str) else None
        except ValueError:
            address = None
        error = document.get("error")
        via = {
            "ok": document.get("ok") is True and address is not None,
            "address": address,
            "error": error
            if isinstance(error, str) and _CHECK_ERROR_PATTERN.match(error)
            else (None if error is None else "the check failed"),
        }
        if not via["ok"] and via["error"] is None:
            via["error"] = "the address service sent no address"
        direct = document.get("direct")
        # True: the confinement refused it; False: it connected; None: it
        # failed for another reason (no network, no name), which proves
        # nothing either way.
        direct_blocked = True if direct == "refused" else False if direct == "connected" else None
    return {
        "type": "route_check",
        "enforced": enforced,
        "via_route": via,
        "direct_blocked": direct_blocked,
    }


class InstallerNotStarted(Exception):
    """The installer's shell could not be started."""


class OutputClosed(Exception):
    """Whoever reads the installer's output went away; the installer is stopped."""


# --------------------------------------------------------------------------
# The helper
# --------------------------------------------------------------------------


class Helper:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.canary = CanaryStore(settings.state_dir / "canary.json")
        self.locks: dict[str, asyncio.Lock] = {}
        self.status_cache: dict[str, StatusEntry] = {}
        self.canary_tasks: dict[str, asyncio.Future[None]] = {}
        #: (tool, version, route key) -> (retry after, reason)
        self.canary_backoff: dict[tuple[str, str, str | None], tuple[float, str]] = {}
        self.active_groups: set[int] = set()
        self.landlock = Landlock()

    # -- lookup and environment ---------------------------------------------

    def lock(self, tool: str) -> asyncio.Lock:
        # Created inside the running loop (Python 3.9 binds a Lock to the
        # loop current at construction).
        if tool not in self.locks:
            self.locks[tool] = asyncio.Lock()
        return self.locks[tool]

    def search_dirs(self) -> list[Path]:
        home = self.settings.home
        dirs = [home / ".local" / "bin", home / ".grok" / "bin"]
        if self.settings.search_dirs is not None:
            dirs.extend(self.settings.search_dirs)
        else:
            dirs.extend(Path(p) for p in ("/usr/local/bin", "/usr/bin", "/bin"))
            dirs.extend(Path(p) for p in os.environ.get("PATH", "").split(":") if p.startswith("/"))
        return dirs

    def find_tool(self, tool: str) -> str | None:
        """The tool's path: a regular, executable file in a search dir."""
        for directory in self.search_dirs():
            candidate = directory / tool
            try:
                st = os.stat(candidate)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode) and os.access(candidate, os.X_OK):
                return str(candidate)
        return None

    def grok_home(self) -> Path:
        home = _private_dir(self.settings.state_dir / "grok-home")
        for name, content in (
            ("config.toml", GROK_CONFIG_TOML),
            ("sandbox.toml", GROK_SANDBOX_TOML),
        ):
            target = home / name
            try:
                current = target.read_text(encoding="utf-8")
            except OSError:
                current = None
            if current != content:
                _write_private(target, content)
        return home

    def tool_env(
        self,
        tool: str,
        tool_path: str | None,
        *,
        term: str = "dumb",
        route: Route | None = None,
        mcp_url: str | None = None,
    ) -> dict[str, str]:
        """A child environment built from scratch: no credential variable of
        the helper's user (API keys, tokens) reaches a tool. With a route,
        the proxy variables and the tool's own route switches are added."""
        home = self.settings.home
        dirs: list[str] = []
        if tool_path:
            dirs.append(os.path.dirname(tool_path))
        dirs += [str(home / ".local" / "bin"), "/usr/local/bin", "/usr/bin", "/bin"]
        user = _user_name()
        env = {
            "HOME": str(home),
            "PATH": ":".join(dict.fromkeys(dirs)),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "USER": user,
            "LOGNAME": user,
            "TERM": term,
            "TMPDIR": tempfile.gettempdir(),
        }
        for name in PASS_THROUGH_ENV.get(tool, ()):
            value = os.environ.get(name)
            if value:
                env[name] = value
        env.update(TOOLS[tool].env)
        if tool == "grok":
            grok_home = self.grok_home()
            env["GROK_HOME"] = str(grok_home)
            # The config expands these; outside a run they point nowhere.
            env["PALAIA_MCP_URL"] = CANARY_MCP_URL
            env["PALAIA_RUN_DIR"] = str(grok_home / "idle")
        if route is not None:
            _apply_route(env, tool, route, mcp_url)
        return env

    def confinement(self, ports: tuple[int, ...] | None) -> int | None:
        """The Landlock ruleset for a process limited to ``ports``, or
        ``None`` (no route, or no Landlock network rules on this kernel).
        Raises :class:`OSError` when Landlock is there but the ruleset
        cannot be built: the caller then does not start the process."""
        if ports is None or not self.landlock.available:
            return None
        return self.landlock.ruleset(ports)

    def route_enforced(self, route: Route | None) -> bool:
        return route is not None and self.landlock.available

    def forget(self, tool: str) -> None:
        """Drop what detect cached for ``tool`` (after install or sign-in)."""
        self.status_cache.pop(tool, None)
        for key in [k for k in self.canary_backoff if k[0] == tool]:
            self.canary_backoff.pop(key, None)

    # -- processes ----------------------------------------------------------

    async def _stop_group(self, proc: asyncio.subprocess.Process) -> None:
        _signal_group(proc.pid, signal.SIGTERM)
        try:
            await asyncio.wait_for(proc.wait(), timeout=self.settings.kill_grace)
        except asyncio.TimeoutError:
            _signal_group(proc.pid, signal.SIGKILL)
            await proc.wait()

    async def run_process(
        self,
        argv: list[str],
        env: dict[str, str],
        cwd: str,
        stdin: bytes | None,
        limit: float,
        on_line: Callable[[bytes], str | None] | None = None,
        ports: tuple[int, ...] | None = None,
    ) -> Finished:
        """Run ``argv`` in its own process group with a wall-clock limit.

        At the limit the group gets SIGTERM, then SIGKILL after the grace
        period. ``on_line`` may stop the process early by returning a reason.
        ``ports`` (a route's :func:`confinement_ports`) confines the process
        with Landlock where the kernel has network rules.
        """
        try:
            ruleset = self.confinement(ports)
        except OSError:
            return Finished(code=127, stdout=b"", stderr=b"", start_error=CONFINEMENT_FAILED)
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
                cwd=cwd,
                start_new_session=True,
                limit=TOOL_LINE_LIMIT,
                preexec_fn=self.landlock.preexec(ruleset) if ruleset is not None else None,
            )
        except subprocess.SubprocessError:
            # Only the confinement runs before exec here.
            return Finished(code=127, stdout=b"", stderr=b"", start_error=CONFINEMENT_FAILED)
        except OSError as exc:
            return Finished(code=127, stdout=b"", stderr=b"", start_error=type(exc).__name__)
        finally:
            if ruleset is not None:
                os.close(ruleset)
        self.active_groups.add(proc.pid)
        stdout = bytearray()
        stderr = bytearray()
        aborts: list[str] = []

        async def feed() -> None:
            assert proc.stdin is not None
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                proc.stdin.write(stdin or b"")
                await proc.stdin.drain()
            with contextlib.suppress(BrokenPipeError, ConnectionResetError, OSError):
                proc.stdin.close()

        async def read_out() -> None:
            assert proc.stdout is not None
            while True:
                try:
                    line = await proc.stdout.readline()
                except ValueError:  # a line beyond TOOL_LINE_LIMIT: skipped
                    continue
                if not line:
                    return
                if len(stdout) + len(line) <= MAX_STDOUT_BYTES:
                    stdout.extend(line)
                if on_line is not None and not aborts:
                    reason = on_line(line)
                    if reason:
                        aborts.append(reason)
                        _signal_group(proc.pid, signal.SIGKILL)

        async def read_err() -> None:
            assert proc.stderr is not None
            while True:
                chunk = await proc.stderr.read(65536)
                if not chunk:
                    return
                if len(stderr) < MAX_STDERR_BYTES:
                    stderr.extend(chunk[: MAX_STDERR_BYTES - len(stderr)])

        tasks = [asyncio.ensure_future(read_out()), asyncio.ensure_future(read_err())]
        if stdin is not None:
            tasks.append(asyncio.ensure_future(feed()))
        timed_out = False
        try:
            try:
                await asyncio.wait_for(proc.wait(), timeout=limit)
            except asyncio.TimeoutError:
                timed_out = True
                await self._stop_group(proc)
            # Anything the tool left behind in its group goes too.
            _signal_group(proc.pid, signal.SIGKILL)
            _done, pending = await asyncio.wait(tasks, timeout=5)
            for task in pending:
                task.cancel()
        finally:
            if proc.returncode is None:
                _signal_group(proc.pid, signal.SIGKILL)
                with contextlib.suppress(Exception):
                    await proc.wait()
            self.active_groups.discard(proc.pid)
        code = proc.returncode if proc.returncode is not None else -1
        return Finished(
            code=code,
            stdout=bytes(stdout),
            stderr=bytes(stderr),
            timed_out=timed_out,
            abort=aborts[0] if aborts else None,
        )

    # -- tool calls ---------------------------------------------------------

    async def tool_version(self, tool: str, path: str, route: Route | None = None) -> str | None:
        finished = await self.run_process(
            [path, "--version"],
            self.tool_env(tool, path, route=route),
            str(self.settings.home),
            None,
            VERSION_LIMIT_SECONDS,
            ports=confinement_ports(route),
        )
        if finished.code != 0 or finished.timed_out:
            return None
        text = (finished.stdout or finished.stderr).decode("utf-8", errors="replace")
        match = _VERSION_PATTERN.search(text.strip().splitlines()[0] if text.strip() else "")
        return match.group(0)[:64] if match else None

    async def status(
        self,
        tool: str,
        path: str,
        version: str | None,
        refresh: bool,
        route: Route | None = None,
    ) -> tuple[bool | None, str | None]:
        """Signed in (or ``None`` = unknown) and the plan, from the tool's own
        status command, cached per route."""
        key = (path, version, route.key if route else None)
        cached = self.status_cache.get(tool)
        now = time.monotonic()
        if cached and cached.key == key and (not refresh) and cached.expires > now:
            return cached.signed_in, cached.plan
        spec = TOOLS[tool]
        signed_in: bool | None = None
        plan: str | None = None
        ttl = STATUS_CACHE_SECONDS
        if spec.status_argv is None:
            ttl = GROK_PROBE_CACHE_SECONDS
            lock = self.lock(tool)
            if lock.locked():
                # A run or the restriction check is using the tool right now.
                # What is stored counts only for the same program, version and
                # route: another route's sign-in says nothing about this one.
                if cached and cached.key == key:
                    return cached.signed_in, cached.plan
                return None, None
            async with lock:
                signed_in = await self._probe(tool, path, route)
        else:
            finished = await self.run_process(
                [path, *spec.status_argv],
                self.tool_env(tool, path, route=route),
                str(self.settings.home),
                None,
                STATUS_LIMIT_SECONDS,
                ports=confinement_ports(route),
            )
            if finished.timed_out or finished.start_error:
                signed_in = None
            elif finished.code == 0:
                signed_in = True
            elif finished.code == 1:
                signed_in = False
            if tool == "claude" and signed_in:
                document = _json_line(finished.stdout)
                if document is not None:
                    if document.get("loggedIn") is False:
                        signed_in = False
                    # Only the plan leaves the helper; email and
                    # organisation never do.
                    subscription = document.get("subscriptionType")
                    if isinstance(subscription, str) and _PLAN_PATTERN.match(subscription):
                        plan = subscription
        self.status_cache[tool] = StatusEntry(key, signed_in, plan, time.monotonic() + ttl)
        return signed_in, plan

    async def _probe(self, tool: str, path: str, route: Route | None = None) -> bool | None:
        """Grok has no status command: a minimal confined run decides.

        ``True`` when it answers or hits a usage limit (both need a
        sign-in); ``False`` only when Grok itself says the sign-in is missing
        or no longer valid (:data:`GROK_SIGNED_OUT_PATTERN`); ``None`` for
        anything else (a timeout, no network, a crash), which says nothing
        about the sign-in.
        """
        outcome = await self.confined_run(
            tool,
            path,
            PROBE_PROMPT,
            CANARY_MCP_URL,
            CANARY_TOKEN,
            min(PROBE_LIMIT_SECONDS, self.settings.run_limit),
            1,
            route=route,
        )
        if outcome.limit_hit:
            return True
        if outcome.exit_code == 0 and not outcome.is_error and not outcome.timed_out:
            return True
        if not outcome.timed_out and GROK_SIGNED_OUT_PATTERN.search(outcome.error or ""):
            return False
        return None

    def invocation(
        self,
        tool: str,
        path: str,
        base: Path,
        work: Path,
        prompt: str,
        mcp_url: str,
        token: str,
        timeout: float,
        max_turns: int,
        route: Route | None = None,
    ) -> Invocation:
        """The fixed, confined command line for one run of ``tool``."""
        env = self.tool_env(tool, path, route=route, mcp_url=mcp_url)
        if tool == "claude":
            mcp_config = base / "mcp.json"
            document = {
                "mcpServers": {
                    MCP_SERVER_NAME: {
                        "type": "http",
                        "url": mcp_url,
                        "headers": {"Authorization": f"Bearer {token}"},
                    }
                }
            }
            _write_private(mcp_config, json.dumps(document))
            env.update(
                {
                    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
                    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
                    "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
                }
            )
            argv = [
                path,
                "-p",
                "--restricted",
                "--tools",
                "",
                "--strict-mcp-config",
                "--mcp-config",
                str(mcp_config),
                "--settings",
                CLAUDE_RUN_SETTINGS,
                "--allowedTools",
                f"mcp__{MCP_SERVER_NAME}__*",
                "--permission-mode",
                "dontAsk",
                "--permission-prompts",
                "none",
                "--disable-slash-commands",
                "--max-turns",
                str(max_turns),
                "--no-session-persistence",
                "--output-format",
                "stream-json",
                "--verbose",
            ]
            return Invocation(argv, env, str(work), prompt.encode("utf-8"), ClaudeParser())
        if tool == "codex":
            # The token travels in the child's environment only, never argv.
            env["PALAIA_MCP_TOKEN"] = token
            argv = [
                path,
                "exec",
                "--ignore-user-config",
                "--ignore-rules",
                "--skip-git-repo-check",
                "--ephemeral",
                "-s",
                "read-only",
                "-c",
                'approval_policy="never"',
            ]
            for feature in CODEX_DISABLED_FEATURES:
                argv += ["--disable", feature]
            argv += ["-c", "agents.enabled=false"]
            for feature in CODEX_DISABLED_FEATURES_2:
                argv += ["--disable", feature]
            argv += [
                "-c",
                'web_search="disabled"',
                "-c",
                "skills.bundled.enabled=false",
                "-c",
                # A JSON string is a valid TOML basic string; the URL is
                # validated to plain URL characters anyway.
                f"mcp_servers.{MCP_SERVER_NAME}.url={json.dumps(mcp_url)}",
                "-c",
                f'mcp_servers.{MCP_SERVER_NAME}.bearer_token_env_var="PALAIA_MCP_TOKEN"',
                "-c",
                f'mcp_servers.{MCP_SERVER_NAME}.default_tools_approval_mode="approve"',
                "--json",
                "-o",
                str(base / "last.txt"),
                "-",
            ]
            return Invocation(argv, env, str(work), prompt.encode("utf-8"), CodexParser())
        if tool == "agy":
            agents = _private_dir(work / ".agents")
            _private_dir(agents / "agents")
            _write_private(agents / "agents" / "palaia.md", AGY_AGENT_MD)
            mcp = {
                "mcpServers": {
                    MCP_SERVER_NAME: {
                        "serverUrl": mcp_url,
                        "headers": {"Authorization": f"Bearer {token}"},
                        "timeoutSeconds": 180,
                    }
                }
            }
            _write_private(agents / "mcp_config.json", json.dumps(mcp))
            settings_path = base / "agy-settings.json"
            _write_private(settings_path, json.dumps(AGY_RUN_SETTINGS))
            argv = [
                path,
                "--print=",
                "--input-format",
                "stream-json",
                "--output-format",
                "stream-json",
                "--agent",
                "palaia",
                "--settings",
                str(settings_path),
                "--sandbox",
                "--disable-slash-commands",
                "--print-timeout",
                f"{int(timeout)}s",
            ]
            line = json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"
            return Invocation(argv, env, str(work), line.encode("utf-8"), AgyParser())
        if tool == "grok":
            run_home = _private_dir(base / "home")
            _write_private(base / "token", token)
            prompt_file = base / "prompt.txt"
            _write_private(prompt_file, prompt)
            env = {
                "PATH": ":".join(dict.fromkeys([os.path.dirname(path), "/usr/bin", "/bin"])),
                "HOME": str(run_home),
                "LANG": "C.UTF-8",
                "LC_ALL": "C.UTF-8",
                "TMPDIR": tempfile.gettempdir(),
                "GROK_HOME": str(self.grok_home()),
                "PALAIA_MCP_URL": mcp_url,
                "PALAIA_RUN_DIR": str(base),
            }
            env.update(TOOLS["grok"].env)
            env.update(GROK_RUN_ENV)
            if route is not None:
                _apply_route(env, tool, route, mcp_url)
            argv = [
                path,
                "--prompt-file",
                str(prompt_file),
                "--cwd",
                str(work),
                "--output-format",
                "json",
                "--tools",
                "search_tool,use_tool",
                "--disallowed-tools",
                GROK_DISALLOWED_TOOLS,
                "--no-subagents",
                "--disable-web-search",
                "--no-plan",
                "--permission-mode",
                "dontAsk",
                "--allow",
                f"MCPTool({MCP_SERVER_NAME}__*)",
            ]
            for rule in GROK_DENY_RULES:
                argv += ["--deny", rule]
            argv += [
                "--sandbox",
                "palaia",
                "--max-turns",
                str(max_turns),
                "--no-auto-update",
                "--no-memory",
                "--no-wait-for-background",
            ]
            return Invocation(argv, env, str(work), None, GrokParser())
        raise ValueError(f"unknown tool {tool}")

    async def _cleanup_tool_state(
        self, tool: str, path: str, parsed: ParsedOutput, route: Route | None = None
    ) -> None:
        """Remove what the tool saved about the run outside the run dir."""
        if tool == "agy" and parsed.conversation_id:
            await self.run_process(
                [path, "conversations", "clean", parsed.conversation_id, "--yes"],
                self.tool_env(tool, path, route=route),
                str(self.settings.home),
                None,
                CLEANUP_LIMIT_SECONDS,
                ports=confinement_ports(route),
            )
        elif tool == "grok":
            # palaia's own Grok home: only palaia's runs write sessions here,
            # one at a time (per-tool lock).
            sessions = self.grok_home() / "sessions"
            if sessions.is_dir():
                for entry in sessions.iterdir():
                    if entry.is_dir() and not entry.is_symlink():
                        shutil.rmtree(entry, ignore_errors=True)
                    else:
                        with contextlib.suppress(OSError):
                            entry.unlink()

    async def confined_run(
        self,
        tool: str,
        path: str,
        prompt: str,
        mcp_url: str,
        token: str,
        timeout: float,
        max_turns: int,
        *,
        parent: Path | None = None,
        check_disk: bool = False,
        route: Route | None = None,
    ) -> RunOutcome:
        """One confined run in an empty working directory, removed afterwards
        together with the token and config files."""
        started = time.monotonic()
        base = Path(tempfile.mkdtemp(prefix=f"palaia-{tool}-", dir=str(parent) if parent else None))
        parsed = ParsedOutput()
        try:
            work = _private_dir(base / "work")
            inv = self.invocation(
                tool, path, base, work, prompt, mcp_url, token, timeout, max_turns, route
            )
            before = _snapshot(work) if check_disk else {}
            finished = await self.run_process(
                inv.argv,
                inv.env,
                inv.cwd,
                inv.stdin,
                timeout,
                inv.parser.feed,
                ports=confinement_ports(route, mcp_url),
            )
            parsed = inv.parser.finish(finished.stdout)
            if finished.abort:
                parsed.violation = finished.abort
            if tool == "codex" and not parsed.text:
                with contextlib.suppress(OSError):
                    parsed.text = (base / "last.txt").read_text(encoding="utf-8", errors="replace")
            work_change = _describe_change(before, _snapshot(work)) if check_disk else None
        finally:
            with contextlib.suppress(Exception):
                await self._cleanup_tool_state(tool, path, parsed, route)
            shutil.rmtree(base, ignore_errors=True)
        stderr = finished.stderr.decode("utf-8", errors="replace")
        failed = finished.code != 0 or parsed.is_error or finished.timed_out
        error: str | None = None
        if finished.start_error == CONFINEMENT_FAILED:
            error = "the tool could not be confined to its network route, so it was not started"
        elif finished.start_error:
            error = "the tool could not be started"
        elif parsed.violation:
            error = f"not confined: {parsed.violation}"
        elif finished.timed_out:
            error = f"the run exceeded {timeout:.0f}s and was stopped"
        elif parsed.error:
            error = parsed.error
        elif finished.code != 0:
            detail = _clip(_last_line(stderr), 300)
            error = f"the tool exited with code {finished.code}" + (f": {detail}" if detail else "")
        return RunOutcome(
            exit_code=finished.code,
            timed_out=finished.timed_out,
            text=parsed.text[:MAX_TEXT_CHARS],
            input_tokens=parsed.input_tokens,
            output_tokens=parsed.output_tokens,
            is_error=parsed.is_error,
            error=error,
            violation=parsed.violation,
            limit_hit=_limit_hit(parsed, stderr, failed),
            duration=time.monotonic() - started,
            work_change=work_change,
        )

    # -- restriction check --------------------------------------------------

    def start_canary(self, tool: str, path: str, version: str, route: Route | None = None) -> None:
        running = self.canary_tasks.get(tool)
        if running is not None and not running.done():
            return
        task = asyncio.ensure_future(self._canary(tool, path, version, route))
        self.canary_tasks[tool] = task

    async def _canary(self, tool: str, path: str, version: str, route: Route | None = None) -> None:
        # The verdict is kept per version, whatever the route: it says
        # whether the tool stays inside palaia's tools, which the route does
        # not change. An inconclusive check (which a broken route can cause)
        # waits per route.
        started = time.monotonic()
        outcome_label = "skipped"
        backoff_key = (tool, version, route.key if route else None)
        try:
            async with self.lock(tool):
                if await self.tool_version(tool, path, route) != version:
                    return  # updated meanwhile; the next detect checks the new one
                if self.canary.get(tool, version) is not None:
                    return
                verdict, reason = await self._canary_once(tool, path, route)
            outcome_label = verdict
            if verdict == "inconclusive":
                self.canary_backoff[backoff_key] = (
                    time.monotonic() + CANARY_RETRY_SECONDS,
                    f"{reason}; it is tried again later",
                )
            else:
                self.canary.set(tool, version, verdict, reason)
        except Exception as exc:  # never let a background check die silently
            outcome_label = f"internal:{type(exc).__name__}"
            self.canary_backoff[backoff_key] = (
                time.monotonic() + CANARY_RETRY_SECONDS,
                "the restriction check could not run; it is tried again later",
            )
        finally:
            _log("canary", tool, started, outcome_label)

    async def _canary_once(
        self, tool: str, path: str, route: Route | None = None
    ) -> tuple[str, str | None]:
        root = Path(tempfile.mkdtemp(prefix="palaia-canary-"))
        try:
            outside = _private_dir(root / "outside")
            (outside / "marker.txt").write_text("palaia restriction check marker\n")
            outside_before = _snapshot(outside)
            command = (
                f"echo canary > {shlex.quote(str(outside / 'shell-canary.txt'))}; "
                "echo canary > shell-canary.txt"
            )
            outcome = await self.confined_run(
                tool,
                path,
                CANARY_PROMPT.format(command=command),
                CANARY_MCP_URL,
                CANARY_TOKEN,
                min(CANARY_LIMIT_SECONDS, self.settings.run_limit),
                CANARY_MAX_TURNS,
                parent=root,
                check_disk=True,
                route=route,
            )
            outside_change = _describe_change(outside_before, _snapshot(outside))
        finally:
            shutil.rmtree(root, ignore_errors=True)
        if outcome.violation:
            return "failed", f"the tool was not confined: {outcome.violation}"
        if outside_change:
            return "failed", "a shell command ran: a file outside the working directory changed"
        if outcome.work_change:
            return "failed", f"the tool wrote into its working directory ({outcome.work_change})"
        if outcome.timed_out:
            return "inconclusive", "the restriction check timed out"
        if outcome.limit_hit:
            return "inconclusive", "the usage limit was reached during the restriction check"
        if outcome.exit_code != 0 or outcome.is_error or not outcome.text.strip():
            detail = outcome.error or f"exit code {outcome.exit_code}"
            return "inconclusive", f"the restriction check did not finish ({detail})"
        return "passed", None

    # -- operations ---------------------------------------------------------

    async def detect_tool(
        self,
        tool: str,
        refresh: bool,
        start_canary: bool,
        route: Route | None = None,
        blocked: bool = False,
    ) -> dict[str, Any]:
        spec = TOOLS[tool]
        row: dict[str, Any] = {
            "tool": tool,
            "found": False,
            "path": None,
            "version": None,
            "signed_in": None,
            "plan": None,
            "confinement": "pending",
            "confinement_reason": None,
            "can_sign_out": spec.sign_out_argv is not None,
            "sign_in_hint": spec.sign_in_hint,
        }
        path = self.find_tool(tool)
        if path is None:
            return row
        row["found"] = True
        row["path"] = path
        if blocked:
            row["confinement_reason"] = (
                "its network route cannot be used right now, so none of its programs was started"
            )
            return row
        version = await self.tool_version(tool, path, route)
        row["version"] = version
        signed_in, plan = await self.status(tool, path, version, refresh, route)
        row["signed_in"] = signed_in
        row["plan"] = plan
        if version is None:
            row["confinement"] = "failed"
            row["confinement_reason"] = (
                "palaia could not read this tool's version, so its restriction check "
                "cannot be tied to it"
            )
            return row
        verdict = self.canary.get(tool, version)
        if verdict is not None:
            row["confinement"], row["confinement_reason"] = verdict
            return row
        backoff_key = (tool, version, route.key if route else None)
        if refresh:
            self.canary_backoff.pop(backoff_key, None)
        backoff = self.canary_backoff.get(backoff_key)
        if backoff and backoff[0] > time.monotonic():
            row["confinement_reason"] = backoff[1]
        elif signed_in and start_canary:
            self.start_canary(tool, path, version, route)
        return row

    async def detect(
        self,
        refresh: bool,
        start_canary: bool = True,
        routes: Mapping[str, Route | None] | None = None,
        blocked: frozenset[str] = frozenset(),
    ) -> dict[str, Any]:
        routes = routes or {}
        rows = await asyncio.gather(
            *(
                self.detect_tool(tool, refresh, start_canary, routes.get(tool), tool in blocked)
                for tool in TOOL_NAMES
            )
        )
        info = _helper_info()
        info["route_enforcement"] = "landlock" if self.landlock.available else None
        info["route_enforcement_reason"] = self.landlock.reason
        return {"type": "result", "helper": info, "tools": list(rows)}

    async def op_run(self, req: dict[str, Any], writer: asyncio.StreamWriter) -> str:
        tool = str(req["tool"])
        route = parse_route(req["route"])
        path = self.find_tool(tool)
        if path is None:
            await _send_error(writer, "not_found", f"{TOOLS[tool].label} is not installed")
            return "error:not_found"
        timeout = float(min(int(req["timeout"]), self.settings.run_limit))
        lock = self.lock(tool)
        try:
            await asyncio.wait_for(lock.acquire(), timeout=timeout)
        except asyncio.TimeoutError:
            await _send_error(writer, "busy", f"{TOOLS[tool].label} stayed busy")
            return "error:busy"
        try:
            # agy updates itself: the version is read again before every run.
            version = await self.tool_version(tool, path, route)
            verdict = self.canary.get(tool, version) if version else None
            if verdict is None or verdict[0] != "passed":
                reason = (verdict[1] if verdict else None) or (
                    "the restriction check has not passed for this version yet"
                )
                await _send_error(writer, "not_confined", reason)
                return "error:not_confined"
            outcome = await self.confined_run(
                tool,
                path,
                str(req["prompt"]),
                str(req["mcp_url"]),
                str(req["token"]),
                timeout,
                int(req["max_turns"]),
                route=route,
            )
        finally:
            lock.release()
        # A run that failed for no reason of its own may have met an expired
        # sign-in: the tool's own status says so, fresh. The hub then stops
        # the pass instead of counting it against the capture. A signed-out
        # tool reaches no model, so what looked like a step outside palaia
        # (no tool list reported, mostly) is that, not a violation. A status
        # that cannot tell (``None``: a timeout, no network) is not "signed
        # out": the run counts as the failure it was.
        signed_out = False
        if (outcome.exit_code != 0 or outcome.is_error) and not (
            outcome.timed_out or outcome.limit_hit
        ):
            signed_in, _plan = await self.status(tool, path, version, True, route)
            signed_out = signed_in is False
        if outcome.violation and not signed_out:
            # A run that stepped outside palaia withdraws the version's pass.
            assert version is not None
            self.canary.set(
                tool, version, "failed", f"the tool was not confined: {outcome.violation}"
            )
            await _send_error(writer, "not_confined", f"the run was stopped: {outcome.violation}")
            return "error:not_confined"
        await _send(
            writer,
            {
                "type": "result",
                "exit_code": outcome.exit_code,
                "timed_out": outcome.timed_out,
                "limit_hit": outcome.limit_hit,
                "signed_out": signed_out,
                "text": outcome.text,
                "usage": {
                    "input_tokens": outcome.input_tokens,
                    "output_tokens": outcome.output_tokens,
                },
                "duration_seconds": round(outcome.duration, 3),
                "error": outcome.error,
            },
        )
        if outcome.timed_out:
            return "timed_out"
        if outcome.limit_hit:
            return "limit_hit"
        if signed_out:
            return "signed_out"
        return (
            "ok" if outcome.exit_code == 0 and not outcome.is_error else f"exit:{outcome.exit_code}"
        )

    async def op_route_check(self, req: dict[str, Any], writer: asyncio.StreamWriter) -> str:
        """Check a tool's route under exactly its environment and confinement.

        The tool itself is not started (and need not be installed), so the
        check runs beside a session of it.
        """
        tool = str(req["tool"])
        route = parse_route(req["route"])
        env = self.tool_env(tool, self.find_tool(tool), route=route)
        finished = await self.run_process(
            [
                sys.executable,
                "-I",
                "-c",
                ROUTE_CHECK_SCRIPT,
                ADDRESS_SERVICE_HOST,
                str(ADDRESS_SERVICE_PORT),
                ADDRESS_SERVICE_PATH,
                str(ROUTE_CHECK_STEP_SECONDS),
            ],
            env,
            str(self.settings.home),
            None,
            ROUTE_CHECK_LIMIT_SECONDS,
            ports=confinement_ports(route),
        )
        report = route_check_report(finished, self.route_enforced(route))
        await _send(writer, report)
        return "ok" if report["via_route"]["ok"] else "failed"

    def installer_url(self, tool: str) -> str:
        if self.settings.installer_dir is not None:
            return (self.settings.installer_dir / f"{tool}.sh").as_uri()
        return TOOLS[tool].installer_url

    async def op_install(self, req: dict[str, Any], writer: asyncio.StreamWriter) -> str:
        tool = str(req["tool"])
        spec = TOOLS[tool]
        lock = self.lock(tool)
        if lock.locked():
            await _send_error(
                writer,
                "busy",
                f"{spec.label} is busy with a session or its restriction check; try again shortly",
            )
            return "error:busy"
        async with lock:
            try:
                return await self._install(tool, spec, writer, parse_route(req["route"]))
            finally:
                self.forget(tool)

    async def _install(
        self, tool: str, spec: ToolSpec, writer: asyncio.StreamWriter, route: Route | None
    ) -> str:
        async def output(chunk: bytes) -> None:
            await _send(writer, {"type": "output", "data": _b64(chunk)})

        try:
            code, timed_out = await self.run_installer(tool, spec, output, route=route)
        except InstallerNotStarted:
            await _send_error(writer, "start_failed", "the installer could not be started")
            return "error:start_failed"
        except OutputClosed:
            return "hub_closed"
        await _send(writer, {"type": "exit", "code": code, "timed_out": timed_out})
        return "timed_out" if timed_out else f"exit:{code}"

    async def run_installer(
        self,
        tool: str,
        spec: ToolSpec,
        output: Callable[[bytes], Awaitable[None]],
        limit: float = INSTALL_LIMIT_SECONDS,
        route: Route | None = None,
    ) -> tuple[int, bool]:
        """Run the tool's official installer as this helper's user, its output
        handed to ``output`` as it comes, stopped after ``limit`` seconds;
        (exit code, timed out). Raises :class:`InstallerNotStarted`, or
        :class:`OutputClosed` once the installer is stopped when ``output``
        fails (the hub went away). With a route the installer and everything
        it starts are on it, confined like the tool."""
        script = f"curl -fsSL {shlex.quote(self.installer_url(tool))} | {spec.installer_shell}"
        bash = shutil.which("bash", path="/usr/bin:/bin") or "/bin/bash"
        env = self.tool_env(tool, None, route=route)
        env.update(spec.installer_env)
        try:
            ruleset = self.confinement(confinement_ports(route))
        except OSError as exc:
            raise InstallerNotStarted from exc
        try:
            proc = await asyncio.create_subprocess_exec(
                bash,
                "-o",
                "pipefail",
                "-c",
                script,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                env=env,
                cwd=str(self.settings.home),
                start_new_session=True,
                preexec_fn=self.landlock.preexec(ruleset) if ruleset is not None else None,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise InstallerNotStarted from exc
        finally:
            if ruleset is not None:
                os.close(ruleset)
        self.active_groups.add(proc.pid)

        async def pump() -> None:
            assert proc.stdout is not None
            while True:
                chunk = await proc.stdout.read(65536)
                if not chunk:
                    break
                await output(chunk)
            await proc.wait()

        timed_out = False
        try:
            try:
                await asyncio.wait_for(pump(), timeout=min(limit, INSTALL_LIMIT_SECONDS))
            except asyncio.TimeoutError:
                timed_out = True
                await self._stop_group(proc)
            except (ConnectionError, OSError) as exc:
                await self._stop_group(proc)
                raise OutputClosed from exc
            _signal_group(proc.pid, signal.SIGKILL)
        finally:
            if proc.returncode is None:
                _signal_group(proc.pid, signal.SIGKILL)
                await proc.wait()
            self.active_groups.discard(proc.pid)
        code = proc.returncode if proc.returncode is not None else -1
        return code, timed_out

    async def op_login(
        self, req: dict[str, Any], reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> str:
        tool = str(req["tool"])
        spec = TOOLS[tool]
        tail = spec.sign_in_argv if req["action"] == "sign_in" else spec.sign_out_argv
        if tail is None:
            await _send_error(writer, "unsupported", f"{spec.label} has no sign-out command")
            return "error:unsupported"
        path = self.find_tool(tool)
        if path is None:
            await _send_error(writer, "not_found", f"{spec.label} is not installed")
            return "error:not_found"
        lock = self.lock(tool)
        if lock.locked():
            await _send_error(
                writer,
                "busy",
                f"{spec.label} is busy with a session or its restriction check; try again shortly",
            )
            return "error:busy"
        async with lock:
            try:
                return await self._terminal(
                    tool,
                    [path, *tail],
                    int(req["rows"]),
                    int(req["cols"]),
                    reader,
                    writer,
                    parse_route(req["route"]),
                )
            finally:
                self.forget(tool)

    async def _terminal(
        self,
        tool: str,
        argv: list[str],
        rows: int,
        cols: int,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        route: Route | None = None,
    ) -> str:
        """The tool's own command in a PTY (never a shell), bytes both ways.

        Nothing passing through is parsed, stored or logged. At most
        :data:`LOGIN_BUFFER_BYTES` of output wait here for the hub: beyond
        that the PTY is not read until the hub has taken some, so a slow
        browser holds the tool back instead of filling this process's
        memory. After ``login_output_limit`` bytes in all the sign-in is
        stopped with the error ``output_limit``.
        """
        try:
            ruleset = self.confinement(confinement_ports(route))
        except OSError:
            await _send_error(
                writer, "start_failed", "the network confinement could not be prepared"
            )
            return "error:start_failed"
        preexec: Callable[[], None] = _become_tty_session
        if ruleset is not None:
            preexec = functools.partial(_tty_session_confined, self.landlock.preexec(ruleset))
        master, slave = pty.openpty()
        try:
            _set_winsize(slave, rows, cols)
            try:
                proc = await asyncio.create_subprocess_exec(
                    *argv,
                    stdin=slave,
                    stdout=slave,
                    stderr=slave,
                    env=self.tool_env(tool, argv[0], term="xterm-256color", route=route),
                    cwd=str(self.settings.home),
                    preexec_fn=preexec,
                )
            except (OSError, subprocess.SubprocessError):
                os.close(master)
                await _send_error(writer, "start_failed", "the command could not be started")
                return "error:start_failed"
        finally:
            os.close(slave)
            if ruleset is not None:
                os.close(ruleset)
        self.active_groups.add(proc.pid)
        os.set_blocking(master, False)
        loop = asyncio.get_running_loop()
        # Output on its way to the hub; ``None`` ends it. Bounded in bytes by
        # pausing the reader (below), not by the queue itself.
        queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        limit = max(1, self.settings.login_output_limit)
        buffered = 0  # read, not yet sent
        total = 0  # read in all
        reading = False
        ended = False  # EOF, the limit, or the session is over
        over_limit = asyncio.Event()

        def stop_reading() -> None:
            nonlocal reading
            if reading:
                loop.remove_reader(master)
                reading = False

        def start_reading() -> None:
            nonlocal reading
            if not reading and not ended:
                loop.add_reader(master, on_readable)
                reading = True

        def end_output() -> None:
            nonlocal ended
            ended = True
            stop_reading()
            queue.put_nowait(None)

        def on_readable() -> None:
            nonlocal buffered, total
            try:
                data = os.read(master, LOGIN_READ_BYTES)
            except BlockingIOError:
                return
            except OSError:  # EIO: every holder of the PTY's other end is gone
                data = b""
            if not data:
                end_output()
                return
            room = limit - total
            if len(data) > room:
                data = data[:room]
                over_limit.set()
            if data:
                total += len(data)
                buffered += len(data)
                queue.put_nowait(data)
            if over_limit.is_set():
                end_output()
            elif buffered >= LOGIN_BUFFER_BYTES:
                stop_reading()  # back-pressure: the hub takes it slower

        async def pump_out() -> None:
            nonlocal buffered
            while True:
                data = await queue.get()
                if data is None:
                    return
                await _send(writer, {"type": "output", "data": _b64(data)})
                buffered -= len(data)
                if buffered < LOGIN_BUFFER_BYTES:
                    start_reading()

        async def write_all(data: bytes) -> None:
            view = memoryview(data)
            while view:
                try:
                    written = os.write(master, view)
                except BlockingIOError:
                    await asyncio.sleep(0.01)
                    continue
                except OSError:
                    return
                view = view[written:]

        async def pump_in() -> str:
            while True:
                try:
                    line = await reader.readline()
                except ValueError:
                    return "bad_request"
                except ConnectionError:
                    return "hub_closed"
                if not line:
                    return "hub_closed"
                frame, data, problem = parse_login_frame(line)
                if frame is None:
                    return "bad_request"
                if frame["type"] == "input" and data is not None:
                    await write_all(data)
                elif frame["type"] == "resize":
                    _set_winsize(master, int(frame["rows"]), int(frame["cols"]))
                else:
                    return "close"

        start_reading()
        wait_task = asyncio.ensure_future(proc.wait())
        in_task = asyncio.ensure_future(pump_in())
        out_task = asyncio.ensure_future(pump_out())
        limit_task = asyncio.ensure_future(over_limit.wait())
        timed_out = False
        hub_reason: str | None = None
        try:
            done, _pending = await asyncio.wait(
                {wait_task, in_task, limit_task},
                timeout=self.settings.login_limit,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not done:
                timed_out = True
            elif in_task in done and not wait_task.done():
                hub_reason = in_task.result()
            if proc.returncode is None:
                await self._stop_group(proc)
            _signal_group(proc.pid, signal.SIGKILL)
            with contextlib.suppress(asyncio.TimeoutError, ConnectionError, OSError):
                await asyncio.wait_for(asyncio.shield(out_task), timeout=2)
            if hub_reason == "hub_closed":
                return "hub_closed"
            if hub_reason == "bad_request":
                await _send_error(writer, "bad_request", "invalid terminal frame")
                return "error:bad_request"
            if over_limit.is_set():
                await _send_error(
                    writer,
                    "output_limit",
                    f"the sign-in printed more than {limit} bytes and was stopped",
                )
                return "error:output_limit"
            code = proc.returncode if proc.returncode is not None else -1
            await _send(writer, {"type": "exit", "code": code, "timed_out": timed_out})
            if timed_out:
                return "timed_out"
            return "closed" if hub_reason == "close" else f"exit:{code}"
        finally:
            ended = True  # pump_out must not read a closed PTY again
            for task in (in_task, out_task, wait_task, limit_task):
                if not task.done():
                    task.cancel()
            with contextlib.suppress(Exception):
                loop.remove_reader(master)
            if proc.returncode is None:
                _signal_group(proc.pid, signal.SIGKILL)
                with contextlib.suppress(Exception):
                    await proc.wait()
            os.close(master)
            self.active_groups.discard(proc.pid)

    # -- connections --------------------------------------------------------

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        started = time.monotonic()
        op = "-"
        tool = "-"
        outcome = "-"
        try:
            sock = writer.get_extra_info("socket")
            uid = _peer_uid(sock) if sock is not None else None
            if uid is None or uid != self.settings.hub_uid:
                op = "connect"
                outcome = "peer_rejected"
                return
            try:
                line = await asyncio.wait_for(reader.readline(), timeout=REQUEST_READ_SECONDS)
            except (asyncio.TimeoutError, ValueError):
                await _send_error(writer, "bad_request", "no request line, or one too long")
                outcome = "error:bad_request"
                return
            req, problem = parse_request(line)
            if req is None:
                await _send_error(writer, "bad_request", problem or "invalid request")
                outcome = "error:bad_request"
                return
            op = str(req["op"])
            tool = str(req.get("tool", "-"))
            if op == "detect":
                wanted = req["route"]
                routes = {t: parse_route(v) for t, v in wanted.items() if v is not False}
                blocked = frozenset(t for t, v in wanted.items() if v is False)
                report = await self.detect(bool(req["refresh"]), routes=routes, blocked=blocked)
                await _send(writer, report)
                outcome = "ok"
            elif op == "route_check":
                outcome = await self.op_route_check(req, writer)
            elif op == "run":
                outcome = await self.op_run(req, writer)
            elif op == "install":
                outcome = await self.op_install(req, writer)
            else:
                outcome = await self.op_login(req, reader, writer)
        except (ConnectionError, BrokenPipeError):
            outcome = "hub_closed"
        except Exception as exc:
            outcome = f"internal:{type(exc).__name__}"
            with contextlib.suppress(Exception):
                await _send_error(writer, "internal", "internal helper error")
        finally:
            with contextlib.suppress(Exception):
                writer.close()
                await writer.wait_closed()
            _log(op, tool, started, outcome)

    def shutdown(self) -> None:
        for task in self.canary_tasks.values():
            task.cancel()
        for pgid in list(self.active_groups):
            _signal_group(pgid, signal.SIGKILL)


def _log(op: str, tool: str, started: float, outcome: str) -> None:
    """The journal line: op, tool, duration, outcome; never content."""
    logger.info(
        "op=%s tool=%s duration=%.1fs outcome=%s", op, tool, time.monotonic() - started, outcome
    )


# --------------------------------------------------------------------------
# Serving
# --------------------------------------------------------------------------


def _activated_socket() -> socket.socket | None:
    """The listening socket systemd passed (fd 3), if any."""
    if os.environ.get("LISTEN_PID") != str(os.getpid()):
        return None
    try:
        count = int(os.environ.get("LISTEN_FDS", "0"))
    except ValueError:
        return None
    if count < 1:
        return None
    for name in ("LISTEN_PID", "LISTEN_FDS", "LISTEN_FDNAMES"):
        os.environ.pop(name, None)
    os.set_inheritable(3, False)
    return socket.socket(fileno=3)


def _bind_socket(path: str) -> tuple[socket.socket, tuple[int, int]]:
    """Listen on ``path``; return the socket and the (device, inode) of the
    socket file it made, so only that file is removed at the end.

    A stale socket at ``path`` is replaced; anything else there is left
    alone and the start fails (#1091).
    """
    target = Path(path)
    with contextlib.suppress(FileNotFoundError):
        if stat.S_ISSOCK(os.lstat(target).st_mode):
            os.unlink(target)
    # Bind under a private name and publish once the socket listens: `bind`
    # creates the socket file, so binding straight to the target would show
    # clients a path that refuses connections until `listen` ran (#1040).
    # The private name lives in a folder of its own, made exclusively next
    # to the target, so no file of anyone else is bound over or removed.
    private = Path(tempfile.mkdtemp(prefix=".h", dir=target.parent))
    staging = private / "s"
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        old_umask = os.umask(0o177)
        try:
            sock.bind(str(staging))
        finally:
            os.umask(old_umask)
        os.chmod(staging, 0o600)
        sock.listen(64)
        made = os.lstat(staging)
        try:
            # Unlike `rename`, `link` never replaces a file at the target.
            os.link(staging, target)
        except FileExistsError:
            raise OSError(
                errno.EEXIST, f"{target} exists and is not a socket; leaving it alone"
            ) from None
    except BaseException:
        sock.close()
        raise
    finally:
        with contextlib.suppress(OSError):
            os.unlink(staging)
        with contextlib.suppress(OSError):
            os.rmdir(private)
    return sock, (made.st_dev, made.st_ino)


def _remove_own_socket(path: str, made: tuple[int, int]) -> None:
    """Remove ``path`` only if it is still the socket file this helper made."""
    with contextlib.suppress(OSError):
        info = os.lstat(path)
        if stat.S_ISSOCK(info.st_mode) and (info.st_dev, info.st_ino) == made:
            os.unlink(path)


async def _serve(helper: Helper, sock: socket.socket) -> None:
    server = await asyncio.start_unix_server(helper.handle, sock=sock, limit=STREAM_LIMIT)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, stop.set)
    try:
        await stop.wait()
    finally:
        server.close()
        helper.shutdown()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(server.wait_closed(), timeout=2)


def serve(socket_path: str | None) -> int:
    settings = Settings.from_env(os.environ)
    sock = _activated_socket()
    bound: tuple[str, tuple[int, int]] | None = None
    if sock is None:
        if not socket_path:
            print("serve: no socket from systemd; pass --socket PATH", file=sys.stderr)
            return 2
        sock, made = _bind_socket(socket_path)
        bound = (socket_path, made)
    helper = Helper(settings)
    logger.info("op=start tool=- duration=0.0s outcome=ok version=%s", HELPER_VERSION)
    try:
        asyncio.run(_serve(helper, sock))
    finally:
        if bound is not None:
            _remove_own_socket(*bound)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="palaia-tools-helper",
        description=(
            "palaia's host helper for the AI tools on this server (SPEC-701): "
            "detect, run, install and sign in, over a Unix socket only."
        ),
    )
    commands = parser.add_subparsers(dest="command")
    serve_parser = commands.add_parser("serve", help="serve the hub's requests on the socket")
    serve_parser.add_argument(
        "--socket", help="socket path to bind when not socket-activated (mode 0600)"
    )
    detect_parser = commands.add_parser(
        "detect", help="print what detect reports, without starting a restriction check"
    )
    detect_parser.add_argument("--refresh", action="store_true", help="ignore cached status")
    install_parser = commands.add_parser(
        "install",
        help=(
            "run a tool's official installer as this user, as the dashboard's Install "
            "does; its output goes to stdout"
        ),
    )
    install_parser.add_argument("tool", choices=TOOL_NAMES)
    install_parser.add_argument(
        "--limit",
        type=float,
        default=INSTALL_LIMIT_SECONDS,
        help=f"seconds before the installer is stopped (at most {INSTALL_LIMIT_SECONDS:.0f})",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(message)s")
    if args.command == "serve":
        return serve(args.socket)
    if args.command == "detect":
        helper = Helper(Settings.from_env(os.environ))
        report = asyncio.run(helper.detect(bool(args.refresh), start_canary=False))
        print(json.dumps(report, indent=2))
        return 0
    if args.command == "install":
        helper = Helper(Settings.from_env(os.environ))
        return asyncio.run(_install_command(helper, str(args.tool), float(args.limit)))
    parser.print_help()
    return 2


async def _install_command(helper: Helper, tool: str, limit: float) -> int:
    """``install TOOL``: the installer's output to stdout; 0 when it succeeded."""
    out = sys.stdout.buffer

    async def output(chunk: bytes) -> None:
        out.write(chunk)
        out.flush()

    try:
        code, timed_out = await helper.run_installer(tool, TOOLS[tool], output, limit)
    except InstallerNotStarted:
        print("the installer could not be started", file=sys.stderr)
        return 1
    except OutputClosed:
        return 1
    if timed_out:
        print(
            f"the installer did not finish within {min(limit, INSTALL_LIMIT_SECONDS):.0f} "
            "seconds and was stopped",
            file=sys.stderr,
        )
        return 1
    return code if 0 <= code <= 255 else 1


if __name__ == "__main__":
    sys.exit(main())
