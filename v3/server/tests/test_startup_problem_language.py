"""Issue 718: a start-up problem is shown in the language of whoever asks.

Problems are recorded before any request exists; ``GET /api/setup`` puts
palaia's own sentences into the asking request's language, and names the
page that fixes each one by exactly the text it shows.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.credentials.service import _T as credentials_texts
from palaia_hub.startup import CREDENTIALS_PAGE, PROBLEM_PAGES, PROBLEMS, report_problem
from palaia_hub.vault import VaultRegistry


@pytest.fixture(autouse=True)
def _no_problems_left() -> Iterator[None]:
    yield
    PROBLEMS.clear()
    PROBLEM_PAGES.clear()


def test_a_problem_is_shown_in_the_asking_language_with_its_page(tmp_path: Path) -> None:
    report_problem(
        credentials_texts.later("grants_left", grants="mail → work"), page=CREDENTIALS_PAGE
    )
    report_problem("tailscale: some words of another program")
    client = TestClient(
        create_app(HubConfig(), home=tmp_path, vault_registry=VaultRegistry(tmp_path))
    )

    german = client.get("/api/setup", headers={"Accept-Language": "de-DE,de;q=0.9"}).json()
    english = client.get("/api/setup").json()

    shown = german["problems"][0]
    assert shown.startswith("Einige Zugangsdaten wurden KI-App-Verbindungen freigegeben")
    assert "mail → work" in shown
    assert german["problems"][1] == "tailscale: some words of another program"
    assert german["problem_pages"] == {shown: CREDENTIALS_PAGE}
    assert english["problems"][0].startswith("Some credentials were granted")
    assert english["problem_pages"] == {english["problems"][0]: CREDENTIALS_PAGE}
