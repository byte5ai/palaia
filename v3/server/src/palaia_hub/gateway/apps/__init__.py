"""palaia's in-chat panels (MCP Apps, SPEC-208).

- :mod:`palaia_hub.gateway.apps.shell` — the shared, self-contained
  HTML/CSS/JS page builder every app below renders through.
- :mod:`palaia_hub.gateway.apps.hub_status_app` — the hub-level
  ``hub_status`` tool + its app page.
- :mod:`palaia_hub.gateway.apps.stash_browser_app` and
  :mod:`palaia_hub.gateway.apps.team_app` — the scratchpad and the sessions
  at work.
- :mod:`palaia_hub.gateway.apps.review_app` — the review-queue app page
  attached to the memory tool family's ``review_queue`` tool.
- :mod:`palaia_hub.gateway.apps.market_app` — SPEC-304's marketplace app:
  a hub-level ``browse_marketplace`` tool + its card-grid page. Its
  "Install" control always deep-links to the dashboard; it never installs
  anything itself.

``search`` and ``recall`` have none on purpose: their answer is for the
assistant, and a panel per lookup would bury the conversation.

``vendor/`` holds the third-party asset these pages embed inline (the MCP
Apps view SDK bundle) — see
``vendor/mcp_app_bridge.js``'s own header and ``shell.py``'s docstring for
provenance and licensing.
"""

from __future__ import annotations

__all__: list[str] = []
