"""The shared MCP App shell: one self-contained HTML page builder.

SPEC-208 deliverable #1. Every app this package serves is rendered by
:func:`render_app_page`, which produces one complete, self-contained
``<!doctype html>`` document. A panel is one quiet part of somebody else's
chat (``v3/docs/design/system.md`` §8), so the shell decides, once for all of
them:

- **It looks like the chat it is in.** No background, frame or shadow of its
  own; text, dividers and typeface come from the host's style variables, and
  the light or dark theme from the host too. Where a host sends none,
  the design system's tokens apply (:data:`COLORS`, from
  ``v3/design/tokens.json`` — ``server/tests/gateway/test_apps_shell.py``
  keeps the values equal). Status colours and the one filled button are
  always palaia's.
- **It speaks the chat's language**: :data:`PANEL_LOCALES`, picked from the
  host's ``locale``, English otherwise.
- **It says nothing until it has something to say**: the page is empty until
  the result arrives, and a failed call is one plain line.
- **The vendored MCP Apps view SDK** (``vendor/mcp_app_bridge.js`` — see that
  file's own header for provenance), and on top of it ``window.palaiaPanel``
  (``panel.js``): the few building blocks every panel uses. A panel builds
  its page from elements, never from HTML strings, so no text from a note,
  an add-on or another agent can become markup.

Zero external network reference of any kind appears anywhere in the
produced page: no ``<script src=`` / ``<link href=`` / ``@import url(`` /
``fetch(`` / ``XMLHttpRequest`` / ``WebSocket(`` naming an external origin.
``server/tests/gateway/test_apps_shell.py`` asserts exactly that (the CSP
acceptance criterion), by parsing the produced HTML for those constructs
rather than a blanket text scan (a scan for the substring ``"https://"``
would also flag this module's own doc comments once inlined, which name no
live resource).
"""

from __future__ import annotations

import html
import json
from functools import lru_cache
from pathlib import Path

from fastmcp.apps import AppConfig

from ...i18n import DEFAULT_LOCALE, LOCALES, Messages, define_messages

_APPS_DIR = Path(__file__).resolve().parent
_VENDOR_DIR = _APPS_DIR / "vendor"

#: How every panel's page is registered: the host draws no frame around it.
PANEL_PAGE = AppConfig(prefers_border=False)

#: The languages a panel speaks.
PANEL_LOCALES = LOCALES


@lru_cache(maxsize=1)
def _app_bridge_js() -> str:
    return (_VENDOR_DIR / "mcp_app_bridge.js").read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def _panel_js() -> str:
    return (_APPS_DIR / "panel.js").read_text(encoding="utf-8")


#: The words every panel may need. A text with a count comes as ``…_one`` and
#: ``…_other``; the page picks by the language's own plural rule.
_SHARED = define_messages(
    "app_panels",
    {
        "en": {
            "failed": "palaia couldn't load this.",
            "action_failed": "That didn't work: {reason}",
            "show_all": "Show all {count}",
            "never": "not used yet",
        },
        "de": {
            "failed": "palaia konnte das nicht laden.",
            "action_failed": "Das hat nicht geklappt: {reason}",
            "show_all": "Alle {count} anzeigen",
            "never": "noch nicht genutzt",
        },
        "es": {
            "failed": "palaia no pudo cargar esto.",
            "action_failed": "No funcionó: {reason}",
            "show_all": "Mostrar las {count}",
            "never": "sin usar todavía",
        },
        "fr": {
            "failed": "palaia n'a pas pu charger ceci.",
            "action_failed": "Ça n'a pas marché : {reason}",
            "show_all": "Tout afficher ({count})",
            "never": "pas encore utilisée",
        },
        "it": {
            "failed": "palaia non è riuscito a caricarlo.",
            "action_failed": "Non ha funzionato: {reason}",
            "show_all": "Mostra tutto ({count})",
            "never": "non ancora usata",
        },
    },
)


#: The design system's colours, ``name: (light, dark)`` — the same values
#: as ``v3/design/tokens.json`` (a test keeps them equal).
COLORS: dict[str, tuple[str, str]] = {
    "surface-muted": ("#EEF1F6", "#141B2B"),
    "border": ("#E2E6EE", "#222A3A"),
    "border-control": ("#808B9B", "#6F7B8C"),
    "text": ("#1D232C", "#EEF2F8"),
    "text-2": ("#4B5563", "#BEC9DC"),
    "text-3": ("#5A6373", "#8E9AB0"),
    "action": ("#0369A1", "#88EAFF"),
    "action-hover": ("#04618F", "#CBF8FF"),
    "on-action": ("#FFFFFF", "#060A12"),
    "focus": ("#0369A1", "#48E3FF"),
    "ok": ("#157A3A", "#4ADE80"),
    "warn": ("#8A5A0A", "#FACC15"),
    "error": ("#B91C1C", "#F87171"),
}


def _color_vars(index: int) -> str:
    return "".join(f"--{name}:{values[index]};" for name, values in COLORS.items())


#: What the host may set itself (the MCP Apps style variables): the
#: structure of a panel. The status colours and the filled button stay
#: palaia's, whose contrast is checked.
HOST_VARIABLES: dict[str, str] = {
    "text": "--color-text-primary",
    "text-2": "--color-text-secondary",
    "text-3": "--color-text-tertiary",
    "border": "--color-border-tertiary",
    "surface-muted": "--color-background-secondary",
}

_HOST = "".join(f"--p-{name}:var({host},var(--{name}));" for name, host in HOST_VARIABLES.items())

#: Light tokens on bare ``:root``; dark tokens both under
#: ``prefers-color-scheme: dark`` (no explicit host choice) and under
#: ``:root[data-theme="dark"]`` (the host's choice, set by ``panel.js``, wins).
APP_CSS = (
    ":root{color-scheme:light dark;"
    "--space-1:4px;--space-2:8px;--space-3:12px;--space-4:16px;"
    "--radius-xs:4px;--radius-sm:8px;"
    "--control-height-sm:28px;--touch-target:44px;"
    "--font:var(--font-sans,Inter,system-ui,-apple-system,'Segoe UI',sans-serif);"
    + _color_vars(0)
    + _HOST
    + "}\n"
    + '@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){'
    + _color_vars(1)
    + "}}\n"
    + ':root[data-theme="dark"]{'
    + _color_vars(1)
    + "}\n"
    + """
*,*::before,*::after{box-sizing:border-box}
html,body{margin:0;padding:0;background:transparent}
body{color:var(--p-text);font-family:var(--font);font-size:14px;line-height:20px;
  overflow-wrap:anywhere}
p,ul{margin:0;padding:0}
button{font:inherit;color:inherit;cursor:pointer}
:focus-visible{outline:2px solid var(--focus);outline-offset:2px;border-radius:var(--radius-xs)}

#panel:not(:empty){padding:var(--space-1)}
.line{color:var(--p-text-2);font-size:13px;line-height:18px}
.line--error{color:var(--error)}
.head{display:flex;align-items:baseline;justify-content:space-between;gap:var(--space-3);
  padding-bottom:var(--space-2)}
.head__title{font-weight:600}
.head__side,.row__side{font-size:12px;line-height:16px;color:var(--p-text-3);
  white-space:nowrap;font-variant-numeric:tabular-nums}
.head__title.is-ok::before{content:"";display:inline-block;width:8px;height:8px;
  margin-right:var(--space-2);border-radius:50%;background:var(--ok)}

.row{display:flex;align-items:center;justify-content:space-between;gap:var(--space-3);
  padding:var(--space-2) 0;border-top:1px solid var(--p-border)}
.row__main{flex:1;min-width:0}
.row__title{font-weight:600}
.row__text{font-size:13px;line-height:18px;color:var(--p-text-2)}
.row__title,.row__text{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.row__side.is-warn{color:var(--warn)}
.row__side.is-ok{color:var(--ok)}

details{border-top:1px solid var(--p-border)}
summary{display:flex;align-items:center;justify-content:space-between;gap:var(--space-3);
  padding:var(--space-2) 0;cursor:pointer;list-style:none}
summary::-webkit-details-marker{display:none}
summary::after{content:"";flex:none;width:7px;height:7px;margin:0 var(--space-1);
  border:solid var(--p-text-3);border-width:0 1.5px 1.5px 0;transform:rotate(45deg)}
summary>.row__side{margin-left:auto}
details[open]>summary::after{transform:rotate(225deg)}
details>.more{padding-bottom:var(--space-3);display:flex;flex-direction:column;
  align-items:flex-start;gap:var(--space-2)}
details>.row{padding-left:var(--space-3)}

.text{font-size:13px;line-height:18px;color:var(--p-text-2);display:flex;
  flex-direction:column;gap:var(--space-1);padding-bottom:var(--space-3)}
.text>.btn{align-self:flex-start}
.text__item{padding-left:var(--space-3);position:relative}
.text__item::before{content:"";position:absolute;left:2px;top:8px;width:4px;height:4px;
  border-radius:50%;background:var(--p-text-3)}
.text__head{font-weight:600;color:var(--p-text)}

.actions{display:flex;gap:var(--space-2)}
.btn{display:inline-flex;align-items:center;justify-content:center;flex:none;
  min-height:var(--control-height-sm);padding:0 var(--space-3);border-radius:var(--radius-sm);
  border:1px solid var(--border-control);background:transparent;color:var(--p-text);
  font-size:13px;line-height:18px;font-weight:600;white-space:nowrap;text-decoration:none}
.btn:hover{background:var(--p-surface-muted)}
.btn:disabled{opacity:.5;cursor:default}
.btn--primary{background:var(--action);border-color:var(--action);color:var(--on-action)}
.btn--primary:hover{background:var(--action-hover);border-color:var(--action-hover)}
.btn--plain{border-color:transparent;padding:0;color:var(--action)}
.btn--plain:hover{background:transparent;color:var(--action-hover)}
@media (pointer:coarse){.btn,summary{min-height:var(--touch-target)}}
"""
)

#: Content-Security-Policy for the page's own ``<meta>`` tag — defense in
#: depth alongside the host-enforced CSP the tool's ``AppConfig`` carries
#: (:mod:`palaia_hub.gateway.apps`, no ``csp`` set there at all, which per
#: the MCP Apps extension is the strictest default: no external origin is
#: allowed to begin with). Everything this page needs is already inlined, so the
#: policy below denies network access entirely rather than allowlisting
#: anything.
_CSP = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "connect-src 'none'; "
    "frame-src 'none'; "
    "form-action 'none'"
)


def _catalog_json(messages: Messages) -> str:
    """Every language's words for one page, safe inside a ``<script>``."""
    texts = {
        locale: {**_SHARED.by_locale[locale], **messages.by_locale[locale]}
        for locale in PANEL_LOCALES
    }
    return json.dumps(texts, ensure_ascii=False).replace("<", "\\u003c")


def render_app_page(*, title: str, messages: Messages, script_js: str) -> str:
    """Render one complete, self-contained MCP App page.

    ``messages`` are the panel's words in every language, ``script_js`` its
    own script: one ``palaiaPanel(name, render)`` call. The script is not
    escaped — it is this codebase's own, not user input.
    """
    return (
        "<!doctype html>\n"
        f'<html lang="{DEFAULT_LOCALE}">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<meta name="color-scheme" content="light dark">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{_CSP}">\n'
        f"<title>{html.escape(title)}</title>\n"
        f"<style>{APP_CSS}</style>\n"
        "</head>\n"
        '<body>\n<div id="panel" aria-live="polite"></div>\n'
        f"<script>{_app_bridge_js()}</script>\n"
        f"<script>window.PALAIA_TEXTS={_catalog_json(messages)};</script>\n"
        f"<script>{_panel_js()}</script>\n"
        f"<script>{script_js}</script>\n"
        "</body>\n"
        "</html>\n"
    )


__all__ = [
    "APP_CSS",
    "COLORS",
    "HOST_VARIABLES",
    "PANEL_LOCALES",
    "PANEL_PAGE",
    "render_app_page",
]
