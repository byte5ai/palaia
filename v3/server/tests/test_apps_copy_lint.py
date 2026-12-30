"""No jargon in what the in-chat panels say (SPEC-405 deliverable #5).

``docs/design/system.md`` §3 rule 0 is binding, the same rule
``test_signin_copy_lint.py`` lints the sign-in surface against and
``web/src/routes/Exposure.test.tsx`` the exposure wizard: no protocol name,
standard, acronym, transport or implementation word in a label, heading,
button, badge, status line or option name.

Everything a panel says is in its message catalog (``render_app_page`` takes
no other words), so the catalogs are what is scanned, in every language.
"""

from __future__ import annotations

import importlib
import re

import pytest

from palaia_hub.gateway.apps import shell

BANNED = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bmcp\b",
        r"\boauth\b",
        r"\boidc\b",
        r"\bjwt\b",
        r"\bpkce\b",
        r"\bcimd\b",
        r"\bdcr\b",
        r"\bttl\b",
        r"\bcsrf\b",
        r"\basgi\b",
        r"\brfc\s*\d",
        r"\bapi\b",
        r"\bjson\b",
        r"\buuid\b",
        r"\bsqlite\b",
        r"\bbearer\b",
    )
]


def _assert_plain(text: str, *, source: str) -> None:
    for pattern in BANNED:
        assert not pattern.search(text), f"jargon {pattern.pattern!r} in {source}: {text!r}"


@pytest.mark.parametrize(
    "module", ["hub_status_app", "market_app", "review_app", "stash_browser_app", "team_app"]
)
def test_a_panel_has_no_jargon_in_its_copy(module: str) -> None:
    app = importlib.import_module(f"palaia_hub.gateway.apps.{module}")
    _assert_plain(app._TITLE, source=f"{module}._TITLE")
    for catalog in (app._TEXTS, shell._SHARED):
        for locale, texts in catalog.by_locale.items():
            for key, text in texts.items():
                _assert_plain(text, source=f"{module} {locale} {key}")
