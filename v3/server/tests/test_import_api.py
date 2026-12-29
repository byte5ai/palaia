"""The dashboard's import over HTTP: resumable upload, job, report (issue
#739, #782, :mod:`palaia_hub.import_api`).

Through the real app (``create_app`` with a vault registry), so the
cross-site rule, the routing, the import jobs and the import core all take
part.
"""

from __future__ import annotations

import io
import re
import time
import zipfile
import zlib
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.importers import ImportOptions, SourceItem, registry
from palaia_hub.importers.items import UNSAFE_PATH_REASON
from palaia_hub.importers.jobs import MAX_CHUNK_BYTES, ImportJobManager
from palaia_hub.importers.models import MappedNote, SkippedItem
from palaia_hub.notifications import NotificationStore
from palaia_hub.vault import VaultRegistry

FIXTURES = Path(__file__).parent / "fixtures"
BM_VAULT = FIXTURES / "import-basic-memory" / "source"
NGINX_TEMPLATE = Path(__file__).resolve().parents[2] / "deploy" / "nginx.conf.template"
OCTETS = {"content-type": "application/octet-stream"}


def _app(home: Path, *, free: int | Callable[[], int] = 1 << 40) -> Any:
    registry_ = VaultRegistry(home)
    notifications = NotificationStore(home / "notifications.sqlite3")
    jobs = ImportJobManager(
        home / "import-jobs",
        registry_.get,
        notify=lambda title, body, link: notifications.create(
            title=title, body=body, source="import", link=link
        ),
        free_bytes=lambda _path: free() if callable(free) else free,
    )
    return create_app(
        HubConfig(),
        vault_registry=registry_,
        notification_store=notifications,
        import_jobs=jobs,
        home=home,
    )


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(_app(tmp_path / "home")) as test_client:
        assert test_client.post("/api/vaults", json={"key": "work"}).status_code == 200
        yield test_client


def _zip(root: Path, *, extra: dict[str, bytes] | None = None) -> bytes:
    """``root`` zipped the way a person does it: inside one top folder."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            archive.write(path, f"export/{path.relative_to(root).as_posix()}")
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _upload(
    client: TestClient,
    data: bytes,
    *,
    chunk: int = 1000,
    filename: str = "export.zip",
    **choices: Any,
) -> dict[str, Any]:
    created = client.post(
        "/api/vaults/work/import/jobs",
        json={"filename": filename, "size": len(data), **choices},
    )
    assert created.status_code == 201, created.text
    job: dict[str, Any] = created.json()
    for start in range(0, len(data), chunk):
        sent = client.put(
            f"/api/import/jobs/{job['id']}/upload",
            params={"offset": start},
            content=data[start : start + chunk],
            headers=OCTETS,
        )
        assert sent.status_code == 200, sent.text
        job = sent.json()
    assert job["upload_received"] == len(data)
    return job


def _until(client: TestClient, job_id: str, *states: str) -> dict[str, Any]:
    for _ in range(400):
        job: dict[str, Any] = client.get(f"/api/import/jobs/{job_id}").json()
        if job["state"] in states and not (
            job["state"] == "open" and job["preview_counts"] is None and not job["error"]
        ):
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} never reached {states}: {job}")


def _bell(client: TestClient) -> list[str]:
    titles: list[str] = []
    for _ in range(400):
        entries = client.get("/api/notifications").json()
        assert all(entry["link"].startswith("/memories/import?job=") for entry in entries)
        titles = [entry["title"] for entry in entries]
        if titles:
            return titles
        time.sleep(0.02)
    return titles


def _notes(client: TestClient) -> list[str]:
    return sorted(note["permalink"] for note in client.get("/api/vaults/work/notes").json())


def test_the_screen_learns_the_sources_the_cap_and_the_chunk(client: TestClient) -> None:
    body = client.get("/api/vaults/import-sources").json()

    assert [source["name"] for source in body["sources"]] == list(registry.sources())
    # The 16 MB zip cap is gone (issue #782): the cap is the job's, 8 GB,
    # and the free disk space is checked on top.
    assert body["max_upload_bytes"] >= 2 * 1024**3
    assert body["chunk_bytes"] == MAX_CHUNK_BYTES


def test_chunks_fit_through_the_packaged_nginx() -> None:
    sizes = re.findall(r"client_max_body_size (\d+)m;", NGINX_TEMPLATE.read_text())
    assert sizes
    assert all(int(size) * 1024 * 1024 > MAX_CHUNK_BYTES for size in sizes)


def test_upload_preview_apply_and_the_job_stays_visible(tmp_path: Path) -> None:
    home = tmp_path / "home"
    with TestClient(_app(home)) as client:
        assert client.post("/api/vaults", json={"key": "work"}).status_code == 200
        job = _upload(client, _zip(BM_VAULT), source="basic-memory")

        assert client.post(f"/api/import/jobs/{job['id']}/preview", json={}).status_code == 200
        job = _until(client, job["id"], "open")
        assert job["preview_counts"]["created"] > 0
        assert _notes(client) == []
        preview = client.get(f"/api/import/jobs/{job['id']}/report", params={"kind": "preview"})
        assert preview.status_code == 200 and preview.json()["dry_run"] is True
        # Every reason comes with the kind the screen explains it by.
        assert preview.json()["reason_kinds"].keys() == {
            skip["reason"] for skip in preview.json()["skipped"]
        }

        # The same files into another memory, and back.
        assert client.post("/api/vaults", json={"key": "home"}).status_code == 200
        preview_url = f"/api/import/jobs/{job['id']}/preview"
        assert client.post(preview_url, params={"memory": "nowhere"}, json={}).status_code == 404
        for memory in ("home", "work"):
            assert client.post(preview_url, params={"memory": memory}, json={}).status_code == 200
            job = _until(client, job["id"], "open")
            assert job["vault"] == memory

        assert client.post(f"/api/import/jobs/{job['id']}/start", json={}).status_code == 200
        job = _until(client, job["id"], "done", "failed")
        assert job["state"] == "done", job["error"]
        created = job["counts"]["created"]
        assert created == job["preview_counts"]["created"]
        assert len(_notes(client)) == created
        # The bell entry comes after the job is stored as done and its staged
        # files are gone, so it can trail the state the poll above saw.
        assert _bell(client) == ["Import finished"]

    # The browser was closed and the hub restarted: the job and its report
    # are still there.
    with TestClient(_app(home)) as client:
        jobs = client.get("/api/vaults/work/import/jobs").json()
        assert [entry["id"] for entry in jobs] == [job["id"]]
        assert jobs[0]["counts"]["created"] == created
        report = client.get(f"/api/import/jobs/{job['id']}/report").json()
        assert report["created"] == created and report["dry_run"] is False

        # The same export again: nothing new.
        again = _upload(client, _zip(BM_VAULT), source="basic-memory")
        client.post(f"/api/import/jobs/{again['id']}/start", json={})
        again = _until(client, again["id"], "done", "failed")
        assert again["counts"]["created"] == 0
        assert again["counts"]["already_imported"] == created


def test_a_single_file_keeps_the_time_the_browser_knows(client: TestClient) -> None:
    """rc15 review: a single uploaded file took its upload time as its own,
    so Mem0 judged expiry against an export date nobody gave. The browser
    sends ``File.lastModified``; without it the file has no time."""
    data = (
        b'{"results": [{"id": "m1", "memory": "Plans the offsite", '
        b'"expiration_date": "2026-03-31"}]}'
    )

    def created(**choices: Any) -> int:
        job = _upload(client, data, filename="alex.json", source="mem0", **choices)
        assert client.post(f"/api/import/jobs/{job['id']}/preview", json={}).status_code == 200
        job = _until(client, job["id"], "open")
        count: int = job["preview_counts"]["created"]
        return count

    assert created() == 1
    assert created(last_modified=1_780_272_000_000) == 0  # 2026-06-01, after the expiry
    assert created(last_modified=1_772_323_200_000) == 1  # 2026-03-01, before it


def test_an_interrupted_upload_resumes_where_it_stands(client: TestClient) -> None:
    data = _zip(BM_VAULT)
    job = client.post(
        "/api/vaults/work/import/jobs", json={"filename": "e.zip", "size": len(data)}
    ).json()
    url = f"/api/import/jobs/{job['id']}/upload"
    assert (
        client.put(url, params={"offset": 0}, content=data[:500], headers=OCTETS).status_code == 200
    )
    # The browser reloads and sends from the wrong place: told where to go on.
    wrong = client.put(url, params={"offset": 900}, content=data[900:1000], headers=OCTETS)
    assert wrong.status_code == 409
    assert wrong.json()["job"]["upload_received"] == 500
    stands = client.get(f"/api/import/jobs/{job['id']}").json()["upload_received"]
    assert (
        client.put(
            url, params={"offset": stands}, content=data[stands:], headers=OCTETS
        ).status_code
        == 200
    )
    client.post(f"/api/import/jobs/{job['id']}/start", json={})
    assert _until(client, job["id"], "done", "failed")["state"] == "done"


def test_an_unpacked_zip_keeps_the_zip_rules(client: TestClient) -> None:
    upload = _zip(BM_VAULT, extra={"../escape.md": b"# nope\n", "export/picture.png": b"\x89PNG"})
    job = _upload(client, upload, source="basic-memory")
    client.post(f"/api/import/jobs/{job['id']}/start", json={})
    job = _until(client, job["id"], "done", "failed")
    report = client.get(f"/api/import/jobs/{job['id']}/report").json()
    reasons = {skip["source_path"]: skip["reason"] for skip in report["skipped"]}
    assert reasons["../escape.md"] == UNSAFE_PATH_REASON
    assert not any("escape" in permalink for permalink in _notes(client))


def test_an_import_over_the_cap_or_the_disk_is_refused_before_any_upload(
    tmp_path: Path,
) -> None:
    with TestClient(_app(tmp_path / "home", free=50 * 1024 * 1024)) as client:
        assert client.post("/api/vaults", json={"key": "work"}).status_code == 200
        too_big = client.post(
            "/api/vaults/work/import/jobs", json={"filename": "x.zip", "size": 100 * 1024**3}
        )
        assert too_big.status_code == 413
        no_room = client.post(
            "/api/vaults/work/import/jobs", json={"filename": "x.zip", "size": 1024**3}
        )
        assert no_room.status_code == 507
        assert "free disk space" in no_room.json()["detail"]


def test_a_chunk_the_disk_has_no_room_for_is_refused_and_not_resent(tmp_path: Path) -> None:
    """The disk fills while a file uploads: the next chunk is refused as
    "not enough space" (507), which the browser shows, and not as a
    conflict (409), which makes it send the chunk again and again."""
    free = [1 << 40]
    data = _zip(BM_VAULT)
    with TestClient(_app(tmp_path / "home", free=lambda: free[0])) as client:
        assert client.post("/api/vaults", json={"key": "work"}).status_code == 200
        job = client.post(
            "/api/vaults/work/import/jobs", json={"filename": "e.zip", "size": len(data)}
        ).json()
        url = f"/api/import/jobs/{job['id']}/upload"
        first = client.put(url, params={"offset": 0}, content=data[:500], headers=OCTETS)
        assert first.status_code == 200
        free[0] = 0
        refused = client.put(url, params={"offset": 500}, content=data[500:1000], headers=OCTETS)
        assert refused.status_code == 507
        assert "free disk space" in refused.json()["detail"]
        assert client.get(f"/api/import/jobs/{job['id']}").json()["upload_received"] == 500


class _TieSource:
    def __init__(self, name: str) -> None:
        self.name = name
        self.label = name.title()

    def wants(self, path: str) -> bool:
        return True

    def detect(self, items: Sequence[SourceItem]) -> int:
        return 10

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        return iter(())


def test_files_two_sources_claim_alike_ask_which(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ties = {name: _TieSource(name) for name in ("one", "two")}
    monkeypatch.setattr(registry, "sources", lambda: ties)
    job = _upload(client, _zip(BM_VAULT))

    client.post(f"/api/import/jobs/{job['id']}/preview", json={})
    job = _until(client, job["id"], "open")

    assert job["candidates"] == [{"name": "one", "label": "One"}, {"name": "two", "label": "Two"}]


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({"filename": "x.zip", "size": 10, "source": "no-such-tool"}, 400),
        ({"filename": "x.zip", "size": 0}, 400),
    ],
)
def test_bad_choices_are_refused_up_front(
    client: TestClient, payload: dict[str, Any], status: int
) -> None:
    response = client.post("/api/vaults/work/import/jobs", json=payload)
    assert response.status_code == status, response.text


def test_an_unknown_memory_or_job_is_a_404(client: TestClient) -> None:
    created = client.post("/api/vaults/nope/import/jobs", json={"filename": "x", "size": 3})
    assert created.status_code == 404
    assert client.get("/api/import/jobs/nope").status_code == 404


def test_the_upload_says_what_it_holds_for_a_resume(client: TestClient) -> None:
    """Issues #921, #957: a browser continues a cut-off upload only for the
    same file: it compares the modification date and each received chunk's
    CRC-32 before it sends the rest."""
    data = _zip(BM_VAULT)
    job = client.post(
        "/api/vaults/work/import/jobs",
        json={"filename": "e.zip", "size": len(data), "last_modified": 1_780_272_000_123},
    ).json()
    assert job["upload_last_modified"] == 1_780_272_000_123
    url = f"/api/import/jobs/{job['id']}/upload"
    for start in (0, 500):
        sent = client.put(
            url, params={"offset": start}, content=data[start : start + 500], headers=OCTETS
        )
        assert sent.status_code == 200, sent.text

    held = client.get(url)
    assert held.status_code == 200
    assert held.json() == {
        "received": 1000,
        "chunks": [
            {"offset": 0, "length": 500, "crc32": zlib.crc32(data[:500])},
            {"offset": 500, "length": 500, "crc32": zlib.crc32(data[500:1000])},
        ],
    }
    assert client.get("/api/import/jobs/nope/upload").status_code == 404


def test_closing_a_memory_over_http_drops_what_waits_for_it(client: TestClient) -> None:
    assert client.post("/api/vaults", json={"key": "trip", "ephemeral": True}).status_code == 200
    made = client.post("/api/vaults/trip/import/jobs", json={"filename": "a.zip", "size": 3})
    assert made.status_code == 201
    closed = client.post("/api/vaults/trip/close", json={"confirm": "trip"})
    assert closed.status_code == 200, closed.text
    assert client.get(f"/api/import/jobs/{made.json()['id']}").status_code == 404
