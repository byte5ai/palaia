"""What each in-chat panel shows, drawn in a Node process.

``panel_probe.js`` is a document small enough to read and a host that hands
one tool result to the page's own scripts. That is where a panel breaks: a
text missing in a language, a field the result does not have, a button that
calls the wrong tool.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.gateway.apps.hub_status_app import render_hub_status_html
from palaia_hub.gateway.apps.market_app import render_marketplace_html
from palaia_hub.gateway.apps.review_app import (
    FILE_ADVICE,
    proposal_text,
    render_review_queue_html,
)
from palaia_hub.gateway.apps.shell import PANEL_LOCALES
from palaia_hub.gateway.apps.stash_browser_app import render_stash_browser_html
from palaia_hub.gateway.apps.team_app import render_team_html

_PROBE = Path(__file__).parent / "panel_probe.js"


def _draw(
    html: str,
    result: dict[str, Any],
    *,
    locale: str = "en",
    clicks: list[str] | None = None,
    answers: dict[str, Any] | None = None,
    raw: bool = False,
) -> dict[str, Any]:
    scripts = re.findall(r"<script>(.*?)</script>", html, re.DOTALL)[1:]
    given = {
        "scripts": scripts,
        "locale": locale,
        "result": result if raw else {"structuredContent": result},
        "clicks": clicks or [],
        "answers": answers or {},
    }
    run = subprocess.run(
        ["node", str(_PROBE)], input=json.dumps(given), capture_output=True, text=True, timeout=30
    )
    assert run.returncode == 0, run.stderr
    drawn: dict[str, Any] = json.loads(run.stdout)
    return drawn


_STATUS = {
    "version": "3.1.0",
    "vaults": [
        {"key": "standard", "note_count": 1204, "embed_progress_percent": 40},
        {"key": "work", "note_count": 1, "embed_progress_percent": None},
    ],
    "clients": [
        {"name": "Claude", "last_used_at": "2026-01-01T10:00:00+00:00"},
        {"name": "Codex", "last_used_at": None},
    ],
}
_ENTRY = {
    "id": "example.files",
    "name": "Files",
    "one_liner": "Reads files.",
    "verified": True,
    "maintainer": "Example",
    "permissions": ["network"],
}
_MARKET = {"entries": [_ENTRY], "dashboard_url": "https://hub.example.com/"}
_TEAM = {
    "sessions": [
        {"handle": "a-1", "scope": "Tests", "platform": "codex", "host": "", "status": "active"},
        {"handle": "b-2", "scope": "", "platform": "", "host": "", "status": "stale"},
        {"handle": "c-3", "scope": "Docs", "platform": "", "host": "", "status": "idle"},
    ],
    "flows": [{"from": "a-1", "recipient": "c-3", "subject": "Done", "created_at": 1_760_000_000}],
    "dashboard_url": "https://hub.example.com",
}
_STASH = {"namespace": "", "namespaces": {"build": 2, "one": 1}, "total_bytes": 4200, "entries": []}
_AREA = {
    "namespace": "build",
    "entries": [
        {"key": "x", "size_bytes": 10, "stale": False, "expires_at": None},
        {"key": "y", "size_bytes": 10, "stale": True, "expires_at": 1.0},
        {"key": "z", "size_bytes": 10, "stale": False, "expires_at": 9_999_999_999.0},
    ],
}
_REVIEW = {
    "total": 2,
    "decide_tool": "work_memory_review_decide",
    "proposals": [
        {
            "permalink": f"review/{n}",
            "title": f"Merge {n}",
            "status": "proposed",
            "body": "\n".join(f"- Step {i} of [[notes/x|the note]]" for i in range(9)),
        }
        for n in ("one", "two")
    ],
}

_FULL = {
    "status": (render_hub_status_html, _STATUS),
    "market": (render_marketplace_html, _MARKET),
    "market_without_dashboard": (render_marketplace_html, {**_MARKET, "dashboard_url": None}),
    "team": (render_team_html, _TEAM),
    "stash": (render_stash_browser_html, _STASH),
    "stash_area": (render_stash_browser_html, _AREA),
    "review": (render_review_queue_html, _REVIEW),
}
_EMPTY = {
    "status": (render_hub_status_html, {"version": "3.1.0", "vaults": [], "clients": []}),
    "market": (render_marketplace_html, {"entries": [], "dashboard_url": None}),
    "team": (render_team_html, {"sessions": [], "flows": [], "dashboard_url": None}),
    "stash": (
        render_stash_browser_html,
        {"namespace": "", "namespaces": {}, "total_bytes": 0, "entries": []},
    ),
    "stash_area": (render_stash_browser_html, {"namespace": "gone", "entries": []}),
    "review": (render_review_queue_html, {"total": 0, "decide_tool": "x", "proposals": []}),
}


@pytest.mark.parametrize("locale", PANEL_LOCALES)
@pytest.mark.parametrize("name", sorted(_FULL))
def test_a_panel_draws_in_every_language(name: str, locale: str) -> None:
    render, result = _FULL[name]
    text = _draw(render(), result, locale=locale)["text"]
    assert text
    # An unfilled placeholder or a missing value would be on screen as is.
    assert not re.search(r"\{\w+\}|undefined|NaN|null", text), text


@pytest.mark.parametrize("name", sorted(_EMPTY))
def test_an_empty_answer_is_one_or_two_plain_lines(name: str) -> None:
    render, result = _EMPTY[name]
    text = _draw(render(), result)["text"]
    assert text and len(text.splitlines()) <= 4, text


def test_the_panel_follows_the_chats_language() -> None:
    german = _draw(render_stash_browser_html(), _STASH, locale="de-DE")["text"]
    assert "Notizblock" in german and "4,2" in german
    # A language palaia does not speak falls back to English.
    assert "Scratchpad" in _draw(render_stash_browser_html(), _STASH, locale="pt-BR")["text"]


def test_a_failed_call_is_its_reason_in_one_line() -> None:
    result = {"isError": True, "content": [{"type": "text", "text": "Not allowed."}]}
    assert _draw(render_team_html(), result, raw=True)["text"] == "Not allowed."


def test_approving_calls_the_memorys_own_tool_and_tells_the_assistant() -> None:
    drawn = _draw(render_review_queue_html(), _REVIEW, clicks=["Approve", "Reject"])
    assert [a["arguments"] for a in drawn["asked"] if "arguments" in a] == [
        {"permalink": "review/one", "decision": "approved"},
        {"permalink": "review/two", "decision": "rejected"},
    ]
    assert {a["name"] for a in drawn["asked"] if "name" in a} == {"work_memory_review_decide"}
    told = [a["content"][0]["text"] for a in drawn["asked"] if "content" in a]
    # A host keeps the last update only, so it has to say both.
    assert "review/one" in told[-1] and "review/two" in told[-1]
    assert drawn["text"].splitlines() == ["Approved: Merge one", "Rejected: Merge two"]


def test_a_refused_decision_keeps_the_proposal_on_screen() -> None:
    refused = {"isError": True, "content": [{"type": "text", "text": "Read-only access."}]}
    drawn = _draw(
        render_review_queue_html(),
        _REVIEW,
        clicks=["Approve"],
        answers={"work_memory_review_decide": refused},
    )
    assert "Read-only access." in drawn["text"]
    assert "Merge one" in drawn["text"] and "Approve" in drawn["text"]


def test_a_proposal_is_read_without_its_machine_half() -> None:
    body = (
        f"{FILE_ADVICE} Approve by setting `status: approved`.\n\n"
        "- Merge A into B: same subject\n\n"
        '```json plan\n{"operations": []}\n```\n\n'
        "## Pre-images (2026-01-01)\n\nold text\n"
    )
    assert proposal_text(body) == "- Merge A into B: same subject"


def test_the_introduction_left_out_is_the_one_consolidation_writes() -> None:
    source = (
        Path(__file__).resolve().parents[2] / "src/palaia_hub/consolidation/service.py"
    ).read_text(encoding="utf-8")
    assert FILE_ADVICE in source
