"""The in-chat panels' shared shell: self-containment (CSP), theme tokens,
languages, and the vendored bridge script (SPEC-208 deliverable #1 + the
"zero external network requests" acceptance criterion).

What the panels show is in ``test_apps_render.py``, which draws each of them
in a Node process. The CSP scan here is a static analysis of the produced
HTML for the constructs that cause a browser to make a network request
(``<script src=``, ``<link href=``, ``@import url(``, ``fetch(``,
``XMLHttpRequest``, ``new WebSocket(``) — deliberately not a blanket scan for
the substring ``"https://"``, which would also flag inert string literals in
the vendored library.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from palaia_hub.gateway.apps.hub_status_app import render_hub_status_html
from palaia_hub.gateway.apps.market_app import render_marketplace_html
from palaia_hub.gateway.apps.review_app import render_review_queue_html
from palaia_hub.gateway.apps.shell import (
    APP_CSS,
    COLORS,
    HOST_VARIABLES,
    PANEL_LOCALES,
    render_app_page,
)
from palaia_hub.gateway.apps.stash_browser_app import render_stash_browser_html
from palaia_hub.gateway.apps.team_app import render_team_html
from palaia_hub.i18n import define_messages

_PAGES = {
    "hub_status": render_hub_status_html,
    "marketplace": render_marketplace_html,
    "review_queue": render_review_queue_html,
    "team": render_team_html,
    "stash_browser": render_stash_browser_html,
}

_TOKENS = json.loads(
    (Path(__file__).resolve().parents[3] / "design" / "tokens.json").read_text(encoding="utf-8")
)

# Constructs that cause a browser to make a network request. Not "https://"
# as a bare substring — see the module docstring for why.
_NETWORK_PATTERNS = [
    re.compile(r"<script[^>]+src\s*=", re.IGNORECASE),
    re.compile(r"<link[^>]+href\s*=", re.IGNORECASE),
    re.compile(r"@import\s+url\(", re.IGNORECASE),
    re.compile(r"\bfetch\s*\(", re.IGNORECASE),
    re.compile(r"\bXMLHttpRequest\b"),
    re.compile(r"\bnew\s+WebSocket\s*\("),
]


@pytest.mark.parametrize("name", sorted(_PAGES))
def test_page_makes_zero_external_network_requests(name: str) -> None:
    html = _PAGES[name]()
    for pattern in _NETWORK_PATTERNS:
        assert not pattern.search(html), (
            f"{name} page contains a network-request construct: {pattern.pattern}"
        )


@pytest.mark.parametrize("name", sorted(_PAGES))
def test_page_is_one_self_contained_document_with_a_csp_meta_tag(name: str) -> None:
    html = _PAGES[name]()
    assert html.startswith("<!doctype html>")
    assert '<meta http-equiv="Content-Security-Policy"' in html
    assert "default-src 'none'" in html
    # The bridge script is inline, not referenced, and the page brings no
    # typeface: it is set in the chat's own.
    assert "@font-face" not in html
    assert "window.McpAppLib" in html


@pytest.mark.parametrize("name", sorted(_PAGES))
def test_page_carries_theme_aware_tokens_for_both_color_schemes(name: str) -> None:
    html = _PAGES[name]()
    assert "prefers-color-scheme:dark" in html
    assert '[data-theme="dark"]' in html


@pytest.mark.parametrize("name", sorted(_PAGES))
def test_page_speaks_every_language(name: str) -> None:
    html = _PAGES[name]()
    match = re.search(r"window\.PALAIA_TEXTS=(.*?);</script>", html)
    assert match is not None
    texts = json.loads(match.group(1))
    assert set(texts) == set(PANEL_LOCALES)


def test_render_app_page_escapes_a_hostile_title_and_text() -> None:
    messages = define_messages(
        "test_panel", {locale: {"word": "</script><b>"} for locale in PANEL_LOCALES}
    )
    html = render_app_page(title="<script>alert(1)</script>", messages=messages, script_js="")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "</script><b>" not in html


def test_vendored_bridge_exposes_the_expected_view_sdk_classes() -> None:
    """Run the exact, byte-for-byte vendored file every page embeds in a
    real Node process and assert it exposes ``window.McpAppLib.{App,
    PostMessageTransport}`` as constructible classes — the automated,
    non-mocked half of "does the bridge script actually work" this test
    suite can check without a browser."""
    bridge_path = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "palaia_hub"
        / "gateway"
        / "apps"
        / "vendor"
        / "mcp_app_bridge.js"
    )
    assert bridge_path.is_file()
    probe = (
        "global.window = {};"
        f"eval(require('fs').readFileSync({str(bridge_path)!r}, 'utf8'));"
        "if (typeof window.McpAppLib.App !== 'function') throw new Error('App missing');"
        "if (typeof window.McpAppLib.PostMessageTransport !== 'function')"
        " throw new Error('PostMessageTransport missing');"
        "console.log('ok');"
    )
    result = subprocess.run(["node", "-e", probe], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_the_panel_colours_are_the_design_tokens_of_the_same_name() -> None:
    """The panels carry the token values inline (an MCP App loads nothing);
    they must stay equal to ``v3/design/tokens.json`` (issue 570)."""
    tokens = {
        token["name"]: (token["value"]["light"], token["value"]["dark"])
        for token in _TOKENS["color"]["tokens"]
    }
    for name, (light, dark) in COLORS.items():
        assert tokens.get(name) == (light, dark), name
        assert f"--{name}:{light};" in APP_CSS
        assert f"--{name}:{dark};" in APP_CSS


def test_the_panel_radii_are_the_design_tokens() -> None:
    radii = {token["name"]: token["value"] for token in _TOKENS["radius"]["tokens"]}
    for name in ("radius-xs", "radius-sm"):
        assert f"--{name}:{radii[name]};" in APP_CSS


def test_the_chat_sets_text_dividers_and_typeface() -> None:
    """A panel looks like the chat it is in, with the tokens as fallback."""
    for name, host in HOST_VARIABLES.items():
        assert f"--p-{name}:var({host},var(--{name}));" in APP_CSS
    assert "--font:var(--font-sans," in APP_CSS
    assert "background:transparent" in APP_CSS
