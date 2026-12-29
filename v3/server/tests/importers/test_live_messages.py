"""Why a live import failed, in the language of who asks (issue #1335).

The reason is kept in ``job.json`` and shown by the import API; logs, agents
and notifications get the English words.
"""

from __future__ import annotations

import contextlib
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.importers.jobs import ImportJobManager
from palaia_hub.importers.live import LiveServer
from palaia_hub.upstream.secrets import SecretStore
from palaia_hub.upstream.service import UpstreamService
from palaia_hub.vault import VaultRegistry

GERMAN = {"accept-language": "de-DE,de;q=0.9,en;q=0.5"}
ENGLISH = {"accept-language": "en"}

Answer = Callable[[str, dict[str, Any]], Awaitable[Any]]


async def _no_notes(tool: str, _arguments: dict[str, Any]) -> Any:
    if tool == "bm_project_list":
        return {"projects": [{"name": "main"}]}
    return {"nodes": [], "total": 0}


async def _unreadable_folder(tool: str, _arguments: dict[str, Any]) -> Any:
    if tool == "bm_project_list":
        return {"projects": [{"name": "main"}]}
    return "something else"


def _hub(home: Path, answer: Answer = _no_notes) -> tuple[TestClient, ImportJobManager]:
    registry = VaultRegistry(home)
    jobs = ImportJobManager(home / "import-jobs", registry.get, free_bytes=lambda _path: 1 << 40)

    @contextlib.asynccontextmanager
    async def connect(_key: str) -> AsyncIterator[LiveServer]:
        tools = ("bm_project_list", "bm_list", "bm_read")
        accepted = frozenset({"output_format", "include_frontmatter", "page"})
        yield LiveServer("My notes", answer, dict.fromkeys(tools, accepted))

    jobs.connect = connect
    app = create_app(
        HubConfig(),
        vault_registry=registry,
        import_jobs=jobs,
        upstream_service=UpstreamService([], secret_store=SecretStore(home)),
        home=home,
    )
    return TestClient(app), jobs


def _failed(client: TestClient, jobs: ImportJobManager) -> str:
    """The id of a live import whose reading failed, started from a German page."""
    assert client.post("/api/vaults", json={"key": "work"}).status_code == 200
    assert client.portal is not None

    async def create() -> str:
        job = await jobs.create(
            vault="work", source="basic-memory", transport="live", origin="My notes", server="bm"
        )
        return job.id

    job_id = client.portal.call(create)
    started = client.post(f"/api/import/jobs/{job_id}/preview", headers=GERMAN, json={})
    assert started.status_code == 200
    deadline = time.monotonic() + 20
    while client.get(f"/api/import/jobs/{job_id}").json()["state"] == "previewing":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    return job_id


def _error(client: TestClient, job_id: str, headers: dict[str, str]) -> str:
    return str(client.get(f"/api/import/jobs/{job_id}", headers=headers).json()["error"])


@pytest.mark.parametrize(
    ("answer", "german", "english"),
    [
        (_no_notes, "In My notes gibt es keine Notizen.", "There are no notes in My notes."),
        (
            _unreadable_folder,
            "palaia konnte den Ordner / von My notes nicht vollständig lesen",
            "palaia could not read its folder / completely from My notes",
        ),
    ],
)
def test_the_reason_follows_the_language_also_after_a_restart(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    answer: Answer,
    german: str,
    english: str,
) -> None:
    home = tmp_path / "home"
    client, jobs = _hub(home, answer)
    with client:
        job_id = _failed(client, jobs)
        assert _error(client, job_id, GERMAN).startswith(german)
        assert _error(client, job_id, ENGLISH).startswith(english)
        # What agents and the log get, though a German page started it.
        assert (jobs.get(job_id).error or "").startswith(english)
        logged = capsys.readouterr().out
        assert english in logged and german not in logged

    restarted, _ = _hub(home, answer)
    with restarted:
        assert _error(restarted, job_id, GERMAN).startswith(german)
        assert _error(restarted, job_id, ENGLISH).startswith(english)


@pytest.mark.parametrize(
    "error_text",
    [
        None,  # stored before there was one
        {"catalog": "importers.live", "key": "a key of another version", "params": {}},
        {"catalog": "importers.live", "key": "no_notes", "params": {}},
    ],
)
def test_a_job_whose_reason_has_only_its_english_words_still_loads(
    tmp_path: Path, error_text: dict[str, Any] | None
) -> None:
    home = tmp_path / "home"
    client, jobs = _hub(home)
    with client:
        job_id = _failed(client, jobs)
    path = home / "import-jobs" / job_id / "job.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    stored["error"] = "The words of an older palaia."
    del stored["error_text"]
    if error_text is not None:
        stored["error_text"] = error_text
    path.write_text(json.dumps(stored), encoding="utf-8")

    restarted, _ = _hub(home)
    with restarted:
        assert _error(restarted, job_id, GERMAN) == "The words of an older palaia."


def test_an_address_refused_at_once_is_said_in_the_language_of_the_page(tmp_path: Path) -> None:
    client, jobs = _hub(tmp_path / "home")
    with client:
        assert client.post("/api/vaults", json={"key": "work"}).status_code == 200
        refused = {
            language: client.post(
                "/api/vaults/work/import/live",
                headers={"accept-language": language},
                json={"source": "zep", "address": "nowhere"},
            )
            for language in ("de", "en")
        }
    assert [answer.status_code for answer in refused.values()] == [400, 400]
    assert refused["de"].json()["detail"].startswith("Das ist keine Webadresse.")
    assert refused["en"].json()["detail"].startswith("This is not a web address.")
    assert jobs.list() == []
