"""The palaia-channel plugin's files (issue #494) stay what they claim to be.

The plugin ships a copy of the Claude Desktop bundle's stdio-to-hub client,
``tools/build-mcpb/proxy/palaia-proxy.mjs``, because Claude Code installs a
plugin from its own folder only (a marketplace ``source`` may not reach
outside it with ``..``). One client, two places: a fix to the bundle's copy
that is not made to the plugin's fails here.
"""

from __future__ import annotations

import json
from pathlib import Path

V3_ROOT = Path(__file__).resolve().parents[3]
CLIENTS = V3_ROOT / "clients"
PLUGIN = CLIENTS / "channel"


def test_the_plugin_ships_the_bundle_client_unchanged() -> None:
    canonical = V3_ROOT / "tools" / "build-mcpb" / "proxy" / "palaia-proxy.mjs"
    assert (PLUGIN / "palaia-proxy.mjs").read_bytes() == canonical.read_bytes(), (
        "copy tools/build-mcpb/proxy/palaia-proxy.mjs to clients/channel/palaia-proxy.mjs"
    )


def test_the_marketplace_lists_the_plugin_under_its_own_name() -> None:
    # The marketplace sits at the repository's root (issue #655).
    marketplace = json.loads((V3_ROOT.parent / ".claude-plugin" / "marketplace.json").read_text())
    plugin = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    [entry] = [p for p in marketplace["plugins"] if p["source"] == "./v3/clients/channel"]
    assert entry["name"] == plugin["name"] == "palaia-channel"


def test_the_server_it_declares_is_the_script_in_the_plugin() -> None:
    servers = json.loads((PLUGIN / ".mcp.json").read_text())["mcpServers"]
    assert list(servers) == ["palaia-channel"]
    args = servers["palaia-channel"]["args"]
    assert args == ["${CLAUDE_PLUGIN_ROOT}/palaia-channel.mjs"]
    assert (PLUGIN / "palaia-channel.mjs").is_file()
