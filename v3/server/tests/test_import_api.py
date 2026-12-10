"""The dashboard's zip import over HTTP (issue #739, :mod:`palaia_hub.import_api`).

Through the real app (``create_app`` with a vault registry), so the
cross-site rule, the routing and the import core all take part.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from palaia_hub import import_api
from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.importers import ImportOptions, SourceItem, registry
from palaia_hub.importers.items import ATTACHMENT_REASON, UNSAFE_PATH_REASON
from palaia_hub.importers.models import MappedNote, SkippedItem
from palaia_hub.vault import VaultRegistry

FIXTURES = Path(__file__).parent / "fixtures"
BM_VAULT = FIXTURES / "import-basic-memory" / "source"
NGINX_TEMPLATE = Path(__file__).resolve().parents[2] / "deploy" / "nginx.conf.template"
ZIP = {"content-type": "application/zip"}


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(HubConfig(), vault_registry=VaultRegistry(tmp_path / "home"))
    with TestClient(app) as test_client:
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


def _preview(client: TestClient, body: bytes, **params: Any) -> Any:
    return client.post("/api/vaults/work/import/preview", params=params, content=body, headers=ZIP)


def _apply(client: TestClient, body: bytes, **params: Any) -> list[dict[str, Any]]:
    """The apply's stream, one JSON object per line."""
    response = client.post(
        "/api/vaults/work/import/apply", params=params, content=body, headers=ZIP
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in response.text.splitlines()]


def _notes(client: TestClient) -> list[str]:
    return sorted(note["permalink"] for note in client.get("/api/vaults/work/notes").json())


def test_the_screen_learns_the_sources_and_the_cap(client: TestClient) -> None:
    body = client.get("/api/vaults/import-sources").json()

    names = [source["name"] for source in body["sources"]]
    assert names == list(registry.sources())
    assert all(source["label"] for source in body["sources"])
    assert body["max_upload_bytes"] == import_api.MAX_UPLOAD_BYTES


def test_preview_then_apply_then_again(client: TestClient) -> None:
    upload = _zip(BM_VAULT, extra={"../evil.md": b"---\npermalink: evil\n---\nx\n"})

    preview = _preview(client, upload, filename="notes.zip")
    assert preview.status_code == 200, preview.text
    report = preview.json()
    assert (report["vault"], report["dry_run"], report["detected"]) == ("work", True, True)
    assert report["source"] == "basic-memory"
    assert report["source_path"] == "notes.zip"
    # Every file it cannot take, with the reason.
    assert {"source_path": "assets/diagram.png", "reason": ATTACHMENT_REASON} in report["skipped"]
    assert {"source_path": "../evil.md", "reason": UNSAFE_PATH_REASON} in report["skipped"]
    assert report["created"] > 0
    assert _notes(client) == []

    lines = _apply(client, upload, source="basic-memory")
    # One progress line per item, counting up, then the report.
    total = len(report["items"])
    assert lines[:-1] == [{"done": n, "total": total} for n in range(1, total + 1)]
    applied = lines[-1]["report"]
    assert applied["dry_run"] is False
    created = [item for item in applied["items"] if item["outcome"] == "created"]
    assert len(created) == report["created"]
    assert all(item["permalink"].startswith("imported/basic-memory/") for item in created)
    assert _notes(client) == sorted(item["permalink"] for item in created)

    again = _apply(client, upload, source="basic-memory")[-1]["report"]
    assert again["created"] == 0
    assert again["already_imported"] == len(created)
    assert _notes(client) == sorted(item["permalink"] for item in created)


@pytest.mark.parametrize("source", ["v2", "auto"])
def test_a_v2_store_zipped_from_its_tier_folders_imports_its_entries(
    client: TestClient, source: str
) -> None:
    """The rc14 review: with warm/ and cold/ empty, only their directory
    entries are in the zip; hot/ must not be taken for a wrapper folder."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for folder in ("hot/", "warm/", "cold/"):
            archive.writestr(folder, b"")
        archive.writestr("hot/7f3a.md", b"---\nid: 7f3a\ntype: memory\n---\n\nUse blue-green.\n")

    preview = _preview(client, buffer.getvalue(), source=source)

    assert preview.status_code == 200, preview.text
    report = preview.json()
    assert (report["source"], report["created"]) == ("v2", 1)
    assert [item["source_path"] for item in report["items"]] == ["hot/7f3a.md"]


def test_an_upload_over_the_cap_is_refused_with_a_way_out(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(import_api, "MAX_UPLOAD_BYTES", 1024)
    upload = _zip(BM_VAULT)
    assert len(upload) > 1024

    declared = _preview(client, upload)

    def chunks() -> Iterator[bytes]:  # no Content-Length: counted while it streams
        for start in range(0, len(upload), 512):
            yield upload[start : start + 512]

    streamed = client.post("/api/vaults/work/import/apply", content=chunks(), headers=ZIP)

    for response in (declared, streamed):
        assert response.status_code == 413, response.text
        assert "split it into several zips" in response.json()["detail"]
    assert _notes(client) == []


def test_the_upload_cap_fits_through_the_packaged_nginx() -> None:
    sizes = re.findall(r"client_max_body_size (\d+)m;", NGINX_TEMPLATE.read_text())
    assert sizes
    assert all(int(size) * 1024 * 1024 >= import_api.MAX_UPLOAD_BYTES for size in sizes)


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
    monkeypatch.setattr(registry, "sources", lambda: {n: _TieSource(n) for n in ("one", "two")})

    for route in ("preview", "apply"):
        response = client.post(
            f"/api/vaults/work/import/{route}", content=_zip(BM_VAULT), headers=ZIP
        )

        assert response.status_code == 409, response.text
        assert response.json()["candidates"] == [
            {"name": "one", "label": "One"},
            {"name": "two", "label": "Two"},
        ]


def test_an_upload_for_a_named_source_lists_the_files_it_does_not_read(
    client: TestClient,
) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(".obsidian/app.json", b"{}\n")
        archive.writestr("MEMORY.md", b"- [Orion](Orion.md)\n")
        archive.writestr("Orion.md", b"---\ntype: project\n---\nOrion\n")
        archive.writestr("notes/a.md", b"# A\n")

    preview = _preview(client, buffer.getvalue(), source="claude-code")

    assert preview.status_code == 200, preview.text
    report = preview.json()
    assert [item["source_path"] for item in report["items"]] == ["MEMORY.md", "Orion.md"]
    label = registry.get_source("claude-code").label
    assert report["skipped"] == [
        {
            "source_path": ".obsidian/",
            "reason": registry.HIDDEN_FOLDER_REASON.format(count=1, plural=""),
        },
        {"source_path": "notes/a.md", "reason": registry.LEFT_OUT_REASON.format(label=label)},
    ]


@pytest.mark.parametrize(
    ("body", "params", "complaint"),
    [
        (b"not a zip at all", {}, "not a readable zip"),
        (None, {"source": "no-such-tool"}, "Known sources"),
    ],
)
@pytest.mark.parametrize("route", ["preview", "apply"])
def test_bad_input_is_a_400_that_says_why(
    client: TestClient,
    body: bytes | None,
    params: dict[str, str],
    complaint: str,
    route: str,
) -> None:
    response = client.post(
        f"/api/vaults/work/import/{route}",
        params=params,
        content=body if body is not None else _zip(BM_VAULT),
        headers=ZIP,
    )

    assert response.status_code == 400, response.text
    assert complaint in response.json()["detail"]
    assert _notes(client) == []


@pytest.mark.parametrize("route", ["preview", "apply"])
def test_an_unknown_memory_is_a_404(client: TestClient, route: str) -> None:
    response = client.post(f"/api/vaults/nope/import/{route}", content=_zip(BM_VAULT), headers=ZIP)

    assert response.status_code == 404


def test_a_failure_half_way_ends_the_stream_with_an_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from palaia_hub.importers import runner

    calls = 0
    original = runner.ImportRunner._one

    async def fail_on_second(self: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("disk full")
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(runner.ImportRunner, "_one", fail_on_second)

    lines = _apply(client, _zip(BM_VAULT), source="basic-memory")

    assert lines[0]["done"] == 1
    assert "disk full" in lines[-1]["error"]
    assert len(_notes(client)) == 1
