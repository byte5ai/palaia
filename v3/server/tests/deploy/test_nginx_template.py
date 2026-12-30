"""Issue #400: the packaged nginx sets the dashboard's browser headers on
the static locations only — a server-level `add_header` inherits into the
proxy location, which declares none, so API/MCP/OAuth responses carried the
dashboard policy a second time."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).resolve().parents[3] / "deploy" / "nginx.conf.template"


def _blocks() -> tuple[str, dict[str, str]]:
    """(server-level text outside any location, {location header: body})."""
    text = TEMPLATE.read_text(encoding="utf-8")
    server = text[text.index("server {") : text.index("listen ${TUNNEL_LISTEN};")]
    locations: dict[str, str] = {}
    outside = []
    depth = 0
    current: list[str] | None = None
    header = ""
    for line in server.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue  # comments may mention directives without setting them
        if current is None and stripped.startswith("location "):
            header = stripped.rstrip("{").strip()
            current = []
            depth = 1
            continue
        if current is not None:
            depth += stripped.count("{") - stripped.count("}")
            if depth <= 0:
                locations[header] = "\n".join(current)
                current = None
                continue
            current.append(line)
        else:
            outside.append(line)
    return "\n".join(outside), locations


def test_no_browser_header_is_set_at_server_level() -> None:
    outside, _ = _blocks()
    assert "add_header" not in outside


def test_the_proxy_location_declares_no_browser_headers() -> None:
    _, locations = _blocks()
    proxy = next(body for header, body in locations.items() if "api|mcp" in header)
    assert "add_header" not in proxy
    assert "client_max_body_size" in proxy
    # Only the add-on screen's location upgrades to a WebSocket (issue #493).
    assert "Upgrade" not in proxy


def _screen_location() -> tuple[str, str]:
    _, locations = _blocks()
    return next((h, b) for h, b in locations.items() if "screen" in h)


@pytest.mark.parametrize(
    ("path", "upgraded"),
    [
        ("/api/market/installed/browser/screen", True),
        ("/api/market/installed/browser/screen/x", False),
        ("/api/market/installed/browser", False),
        ("/api/market/installed/a/b/screen", False),
        ("/mcp/screen", False),
    ],
)
def test_only_the_add_on_screen_is_upgraded_to_a_websocket(path: str, upgraded: bool) -> None:
    header, body = _screen_location()
    assert bool(re.search(header.split("~", 1)[1].strip(), path)) is upgraded, path
    assert "proxy_set_header Upgrade $http_upgrade;" in body
    assert 'proxy_set_header X-Palaia-Entry "";' in body
    assert "proxy_set_header Host $http_host;" in body
    text = TEMPLATE.read_text(encoding="utf-8")
    # First regex match wins in nginx: the screen comes before the generic proxy.
    assert text.index(header) < text.index("location ~ ^/(api|mcp")
    # And never through the cloud entry.
    assert text.index(header) < text.index("listen ${CLOUD_LISTEN};")


def test_both_static_locations_carry_the_dashboard_policy() -> None:
    _, locations = _blocks()
    for header in ("location /", "location = /index.html"):
        body = locations[header]
        assert re.search(r'add_header Content-Security-Policy ".*frame-ancestors \'none\'', body)
        assert 'add_header X-Frame-Options "DENY" always;' in body


def _proxied_prefix_pattern() -> re.Pattern[str]:
    """The proxy location's own regex, compiled as written in the template.

    nginx matches ``location ~`` with PCRE; this regex uses nothing PCRE and
    Python disagree on, so the template's literal is the thing under test —
    not a second copy of it kept in this file."""
    _, locations = _blocks()
    header = next(header for header in locations if "api|mcp" in header)
    return re.compile(header.split("~", 1)[1].strip())


@pytest.mark.parametrize(
    "path",
    [
        "/api/health",
        "/mcp/default/",
        # Issue #705: the address palaia hands out has no trailing slash.
        "/mcp/default",
        "/oauth/token",
        "/.well-known/oauth-authorization-server",
        # Issue #439: Telegram's webhook deliveries reach the hub, not the SPA.
        "/telegram/webhook/support",
        "/telegram/webhook",
    ],
)
def test_every_backend_prefix_is_proxied_to_the_hub(path: str) -> None:
    assert _proxied_prefix_pattern().search(path), path


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/index.html",
        "/assets/app.js",
        "/telegramx",
        "/explorer/telegram",
        # Issue #570: `/telegram` is an old dashboard address that redirects
        # to Settings › Telegram; the hub has no route there.
        "/telegram",
        "/telegram/",
        "/settings/telegram",
    ],
)
def test_the_dashboard_stays_with_the_static_locations(path: str) -> None:
    assert not _proxied_prefix_pattern().search(path), path


def test_the_proxy_forwards_the_host_header_with_its_port() -> None:
    """``$host`` drops the port; the hub builds redirects and the Claude
    Desktop bundle's address from this header."""
    text = TEMPLATE.read_text(encoding="utf-8")
    assert "proxy_set_header Host $http_host;" in text
    assert "proxy_set_header Host $host;" not in text


def _directives(text: str) -> list[str]:
    """Directive lines, comments dropped (they may mention directives)."""
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def test_nginx_own_redirects_on_the_private_door_stay_relative() -> None:
    """Issue #620: a browser that reached the hub on port 80 (the Pi image's
    redirect, the tailnet's `tailscale serve --http=80`) must never be sent
    to `:8420` by a redirect nginx makes itself — with `absolute_redirect`
    on (nginx's default), the Location names this listener's port."""
    outside, _ = _blocks()
    assert "absolute_redirect off;" in _directives(outside)


def test_the_template_issues_no_redirect_that_needs_an_absolute_location() -> None:
    """`absolute_redirect off` only stays harmless while nothing in the
    template builds its own redirect target. The hub's redirects pass through
    the proxy unchanged (only a Location starting with the `proxy_pass` URL is
    rewritten, `proxy_redirect default`)."""
    directives = _directives(TEMPLATE.read_text(encoding="utf-8"))
    assert not [d for d in directives if re.match(r"return\s+30[12378]\b", d)]
    assert not [d for d in directives if d.startswith("rewrite ")]
    assert not [d for d in directives if d.startswith("proxy_redirect ")]


def _forwarded_proto_map() -> dict[str, str]:
    """The `map` that picks the private door's `X-Forwarded-Proto`, as written."""
    text = TEMPLATE.read_text(encoding="utf-8")
    match = re.search(r"map \$http_x_forwarded_proto \$(\w+) \{([^}]*)\}", text)
    assert match, "the private door no longer maps X-Forwarded-Proto"
    _, locations = _blocks()
    private = next(body for header, body in locations.items() if "api|mcp" in header)
    assert f"proxy_set_header X-Forwarded-Proto ${match.group(1)};" in private
    entries = (line.strip().rstrip(";").split() for line in match.group(2).splitlines())
    return {entry[0]: entry[1] for entry in entries if len(entry) == 2}


def _forwarded_proto(sent: str | None, scheme: str = "http") -> str:
    """What the hub sees behind the private door, the way nginx's `map` picks it."""
    table = _forwarded_proto_map()
    value = table.get(sent or "", table["default"])
    return scheme if value == "$scheme" else value


def test_a_tls_tunnel_in_front_of_the_private_door_keeps_https() -> None:
    """Open mode: a tunnel terminates TLS and forwards to port 8420 over http.
    The hub must still learn the browser used https, or its sign-in cookies
    lose `Secure` on the public address."""
    assert _forwarded_proto("https") == "https"


@pytest.mark.parametrize("sent", [None, "http", "ftp"])
def test_a_plain_http_visit_on_the_private_door_stays_http(sent: str | None) -> None:
    """The dashboard over the owner's own network: cookies without `Secure`,
    which a browser keeps on plain http (issue #561)."""
    assert _forwarded_proto(sent) == "http"


# ------------------------------------------------ the cloud entry (#566, #567)


def _cloud_block() -> str:
    text = TEMPLATE.read_text(encoding="utf-8")
    return text[text.index("listen ${CLOUD_LISTEN};") :]


def _cloud_pattern() -> re.Pattern[str]:
    match = re.search(r"location ~ (\S+) \{", _cloud_block())
    assert match, "the cloud entry lost its location"
    return re.compile(match.group(1))


@pytest.mark.parametrize(
    "path",
    [
        "/mcp/default/",
        "/mcp/default",
        "/oauth/authorize",
        "/oauth/login",
        "/.well-known/oauth-authorization-server",
        "/.well-known/oauth-protected-resource/mcp/default",
        "/telegram/webhook/support",
    ],
)
def test_the_cloud_entry_forwards_the_ai_connection(path: str) -> None:
    assert _cloud_pattern().match(path)


@pytest.mark.parametrize(
    "path", ["/", "/index.html", "/assets/app.js", "/api/info", "/api/mode", "/telegram", "/mcpx"]
)
def test_the_cloud_entry_never_forwards_the_dashboard_or_admin_api(path: str) -> None:
    assert not _cloud_pattern().match(path)
    assert 'return 404 "Not found.' in _cloud_block()


def test_of_the_dashboard_the_cloud_entry_serves_only_the_icon() -> None:
    """AI apps show the icon of a connector's address (issue #837)."""
    served = re.findall(r"location (.+?) \{[^}]*\broot\b", _cloud_block())
    assert served == ["= /favicon.ico", "= /favicon.svg"]
    public = Path(__file__).parents[3] / "web" / "public"
    assert {p.removeprefix("= /") for p in served} <= {p.name for p in public.iterdir()}


def test_the_cloud_entry_marks_its_requests_and_the_private_door_clears_the_mark() -> None:
    cloud = _cloud_block()
    assert "proxy_set_header X-Palaia-Entry cloud;" in cloud
    assert "proxy_set_header X-Forwarded-Proto https;" in cloud
    _, locations = _blocks()
    private = next(body for header, body in locations.items() if "api|mcp" in header)
    assert 'proxy_set_header X-Palaia-Entry "";' in private


def _cloud_patterns() -> list[re.Pattern[str]]:
    """Every proxied location of the cloud entry (the AI connection, the gateway)."""
    return [re.compile(p) for p in re.findall(r"location ~ (\S+) \{", _cloud_block())]


def test_the_cloud_entry_and_the_hub_agree_on_the_routes() -> None:
    from palaia_hub.modes.cloud_entry import CLOUD_ENTRY_PREFIXES

    routed: set[str] = set()
    for pattern in _cloud_patterns():
        alternatives = pattern.pattern.split("(", 1)[1].split(")", 1)[0].split("|")
        routed |= {"/" + alt.replace("\\.", ".") for alt in alternatives}
    assert routed == set(CLOUD_ENTRY_PREFIXES)


# ------------------------------------------- the credential gateway (SPEC-705)


def _gateway_location(block: str) -> str:
    match = re.search(r"location ~ \^/\(?gateway\)?\(/\|\$\) \{(.*?)\n        \}", block, re.S)
    assert match, "no /gateway location"
    return match.group(1)


def _private_block() -> str:
    text = TEMPLATE.read_text(encoding="utf-8")
    return text[: text.index("listen ${TUNNEL_LISTEN};")]


@pytest.mark.parametrize("path", ["/gateway/v1/forward", "/gateway/v1/config", "/gateway"])
def test_both_doors_send_the_gateway_to_the_hub(path: str) -> None:
    private = [
        re.compile(p)
        for p in re.findall(r"location ~ (\S+) \{", _private_block())
        if "gateway" in p
    ]
    assert any(p.match(path) for p in private), path
    assert any(p.match(path) for p in _cloud_patterns()), path


@pytest.mark.parametrize("path", ["/gatewayx", "/api/gateway", "/gateways/v1"])
def test_the_gateway_location_takes_only_the_gateway(path: str) -> None:
    for pattern in _cloud_patterns():
        if "gateway" in pattern.pattern:
            assert not pattern.match(path), path


@pytest.mark.parametrize("door", ["private", "cloud"])
def test_the_gateway_streams_and_allows_the_largest_credential_limit(door: str) -> None:
    from palaia_hub.credentials.models import MAX_SIZE_LIMIT_MB

    body = _gateway_location(_private_block() if door == "private" else _cloud_block())
    assert f"client_max_body_size {MAX_SIZE_LIMIT_MB}m;" in body
    assert "proxy_request_buffering off;" in body
    assert "proxy_buffering off;" in body
    if door == "cloud":
        assert "proxy_set_header X-Palaia-Entry cloud;" in body
    else:
        assert 'proxy_set_header X-Palaia-Entry "";' in body


def _trusted_hops(block: str) -> set[str]:
    assert "real_ip_header X-Forwarded-For;" in block
    assert "real_ip_recursive on;" in block
    return set(re.findall(r"set_real_ip_from (\S+);", block))


def _tunnel_block() -> str:
    text = TEMPLATE.read_text(encoding="utf-8")
    start = text.index("listen ${TUNNEL_LISTEN};")
    return text[start : text.index("listen ${CLOUD_LISTEN};")]


def test_each_door_believes_only_its_own_local_hops() -> None:
    """The hub counts failed sign-ins per caller. A door takes the caller from
    X-Forwarded-For only when a local hop connected to it: on the private door
    that is loopback and the one hop entrypoint.sh names (issue #1449)."""
    text = TEMPLATE.read_text(encoding="utf-8")
    private = text[: text.index("listen ${TUNNEL_LISTEN};")]
    assert _trusted_hops(private) == {"127.0.0.0/8", "::1", "${PRIVATE_HOP}"}
    assert _trusted_hops(_tunnel_block()) == {"127.0.0.0/8", "${TUNNEL_HOP}"}
    assert _trusted_hops(_cloud_block()) == {"127.0.0.0/8", "::1", "172.16.0.0/12"}


def test_every_proxied_location_names_the_peer_of_the_connection() -> None:
    """Issue #1450: the hub decides by it who may open palaia at all, and
    nginx sets it over whatever the caller sent."""
    text = TEMPLATE.read_text(encoding="utf-8")
    locations = re.findall(r"^        location .+? \{\n(.*?)^        \}", text, re.M | re.S)
    proxied = [body for body in locations if "proxy_pass" in body]
    assert len(proxied) == 7
    for body in proxied:
        assert re.search(
            r"proxy_set_header X-Palaia-Peer \$(palaia_peer|realip_remote_addr);", body
        ), body


ENTRYPOINT = TEMPLATE.parent / "entrypoint.sh"


def _listen_address(env: dict[str, str]) -> str:
    """CLOUD_LISTEN as entrypoint.sh's own defaults block computes it."""
    text = ENTRYPOINT.read_text(encoding="utf-8")
    block = text[text.index(': "${PUBLIC_PORT:=8420}"') : text.index("export PUBLIC_PORT")]
    result = subprocess.run(  # noqa: S603 - fixed argv, the script's own text
        ["bash", "-c", f'set -eu\n{block}\nprintf %s "$CLOUD_LISTEN"'],  # noqa: S607
        env={"PATH": "/usr/bin:/bin", **env},
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def test_the_cloud_entry_listens_on_every_container_address_by_default() -> None:
    # Docker's bridge network: only the loopback port the installer and
    # compose publish reaches it.
    assert _listen_address({}) == "8422"


def test_on_the_host_network_the_cloud_entry_listens_on_loopback_only() -> None:
    # Issue #619: the host-network commands set PALAIA_CLOUD_BIND, so the
    # local network never reaches the cloud entry directly.
    assert _listen_address({"PALAIA_CLOUD_BIND": "127.0.0.1"}) == "127.0.0.1:8422"
    assert _listen_address({"PALAIA_CLOUD_BIND": "127.0.0.1", "CLOUD_PORT": "9422"}) == (
        "127.0.0.1:9422"
    )


def _tunnel_settings(tmp_path: Path, routes: str, env: dict[str, str]) -> tuple[str, str, str]:
    """TUNNEL_LISTEN, TUNNEL_HOP and PRIVATE_HOP as entrypoint.sh computes them."""
    table = tmp_path / "route"
    table.write_text(routes, encoding="utf-8")
    text = ENTRYPOINT.read_text(encoding="utf-8")
    block = text[text.index(': "${PUBLIC_PORT:=8420}"') : text.index("export PUBLIC_PORT")]
    result = subprocess.run(  # noqa: S603 - fixed argv, the script's own text
        [
            "bash",
            "-c",
            f'set -euo pipefail\n{block}\necho "$TUNNEL_LISTEN $TUNNEL_HOP $PRIVATE_HOP"',
        ],  # noqa: S607
        env={
            "PATH": "/usr/bin:/bin",
            "ROUTE_TABLE": str(table),
            "NET_CLASS": str(tmp_path / "net"),
            **env,
        },
        capture_output=True,
        text=True,
        check=True,
    )
    listen, hop, private = result.stdout.split()
    return listen, hop, private


ROUTES = (
    "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\n"
    "eth0\t000011AC\t00000000\t0001\t0\t0\t0\t0000FFFF\n"
    "eth0\t00000000\t010011AC\t0003\t0\t0\t0\t00000000\n"
)


def test_the_tunnel_door_knows_the_gateway_of_its_bridge(tmp_path: Path) -> None:
    assert _tunnel_settings(tmp_path, ROUTES, {})[:2] == ("8423", "172.17.0.1")
    assert _tunnel_settings(tmp_path, "", {})[:2] == ("8423", "127.0.0.1")


@pytest.mark.parametrize(
    ("env", "hop"),
    [
        # No tunnel door: a tunnel comes in where everybody does.
        ({}, "172.17.0.1"),
        ({"PALAIA_INSTALL": "docker"}, "172.17.0.1"),
        ({"PALAIA_INSTALL": "installer", "PALAIA_TUNNEL_DOOR": "0"}, "172.17.0.1"),
        # get-palaia.sh publishes the door, and says so since issue #1449.
        ({"PALAIA_INSTALL": "installer", "PALAIA_TUNNEL_DOOR": "1"}, "127.0.0.1"),
        ({"PALAIA_INSTALL": "installer"}, "127.0.0.1"),
        ({"PALAIA_HUB_HOST_PORT": "8420"}, "127.0.0.1"),
        # The host network: the gateway is the network's router.
        ({"PALAIA_CLOUD_BIND": "127.0.0.1"}, "127.0.0.1"),
    ],
)
def test_the_private_door_believes_the_gateway_only_without_a_tunnel_door(
    tmp_path: Path, env: dict[str, str], hop: str
) -> None:
    assert _tunnel_settings(tmp_path, ROUTES, env)[2] == hop


def test_a_router_of_the_network_is_no_hop(tmp_path: Path) -> None:
    """The host network without PALAIA_CLOUD_BIND: Docker's bridge is in sight."""
    (tmp_path / "net" / "docker0").mkdir(parents=True)
    assert _tunnel_settings(tmp_path, ROUTES, {})[1:] == ("127.0.0.1", "127.0.0.1")


def test_on_the_host_network_the_tunnel_door_takes_no_port(tmp_path: Path) -> None:
    listen, _, _ = _tunnel_settings(tmp_path, ROUTES, {"PALAIA_CLOUD_BIND": "127.0.0.1"})
    assert listen.startswith("unix:")


def test_every_template_variable_is_rendered_by_the_entrypoint() -> None:
    used = set(re.findall(r"\$\{([A-Z_]+)\}", TEMPLATE.read_text(encoding="utf-8")))
    rendered_line = next(
        line for line in ENTRYPOINT.read_text(encoding="utf-8").splitlines() if "envsubst" in line
    )
    assert used == set(re.findall(r"\$\{([A-Z_]+)\}", rendered_line))


@pytest.mark.parametrize(
    ("path", "upgraded"),
    [
        ("/api/ai-tools/claude/terminal", True),
        ("/api/ai-tools/claude/terminal/x", False),
        ("/api/ai-tools/terminal", False),
        ("/api/ai-tools/a/b/terminal", False),
        ("/mcp/ai-tools/claude/terminal", False),
    ],
)
def test_the_sign_in_terminal_is_upgraded_to_a_websocket(path: str, upgraded: bool) -> None:
    """SPEC-701: the AI tools' sign-in terminal is a WebSocket; nginx forwards
    the upgrade only in that path's own location, as for the add-on screen."""
    _, locations = _blocks()
    header, body = next((h, b) for h, b in locations.items() if "terminal" in h)
    assert bool(re.search(header.split("~", 1)[1].strip(), path)) is upgraded, path
    assert "proxy_http_version 1.1;" in body
    assert "proxy_set_header Upgrade $http_upgrade;" in body
    assert 'proxy_set_header Connection "upgrade";' in body
    assert 'proxy_set_header X-Palaia-Entry "";' in body
    text = TEMPLATE.read_text(encoding="utf-8")
    # First regex match wins in nginx: before the generic proxy, and never
    # through the cloud entry.
    assert text.index(header) < text.index("location ~ ^/(api|mcp")
    assert text.index(header) < text.index("listen ${CLOUD_LISTEN};")
    assert "Upgrade" not in _cloud_block()


def test_the_access_log_keeps_no_query() -> None:
    """Issue #1044: the return from a sign-in carries an authorization code
    and its state in the query. nginx's default access line has the whole
    request line; the template logs the path without the query instead
    (checked once against nginx 1.24: the callback logs as
    ``"GET /api/gateway/upstream-oauth/callback HTTP/1.1"``)."""
    text = "\n".join(
        line
        for line in TEMPLATE.read_text(encoding="utf-8").splitlines()
        if not line.strip().startswith("#")
    )
    access_logs = re.findall(r"^\s*access_log\s+([^;]+);", text, flags=re.MULTILINE)
    # The tunnel door logs nothing: the private door behind it does.
    assert access_logs == ["/dev/stdout palaia_no_query", "off"]
    fmt = text[text.index("log_format palaia_no_query") :]
    fmt = fmt[: fmt.index(";")]
    for whole in (
        "$request ",
        '$request"',
        "$request_uri",
        "$args",
        "$query_string",
        "$http_referer",
    ):
        assert whole not in fmt, whole
    assert '"$request_method $palaia_log_path $server_protocol"' in fmt
    assert "map $request_uri $palaia_log_path" in text
