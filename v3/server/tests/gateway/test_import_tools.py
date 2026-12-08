"""Issue #739: the import tools a connected agent uses, end to end.

``import_preview`` / ``import_apply`` from :mod:`palaia_hub.gateway.
memory_tools`, called through a fastmcp client, over the real adapter
(:class:`~palaia_hub.gateway.wiring.EngineVaultService`) and a real vault
engine — the import core's runner needs git history, which the in-memory
fake does not have.
"""

from __future__ import annotations

import base64
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client, FastMCP

from palaia_hub.gateway.config import VaultMountConfig
from palaia_hub.gateway.memory_tools import IMPORT_BATCH_HINT, build_vault_server
from palaia_hub.gateway.wiring import EngineVaultService
from palaia_hub.importers import BATCH_LIMITS, ImportOptions, SourceItem, registry
from palaia_hub.importers.compose import build_item
from palaia_hub.importers.items import ATTACHMENT_REASON
from palaia_hub.importers.models import MappedNote, SkippedItem
from palaia_hub.importers.timestamps import source_times
from palaia_hub.vault import VaultEngine

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"
V2_STORE = FIXTURES / "import-v2" / "source"
BM_VAULT = FIXTURES / "import-basic-memory" / "source"


@pytest.fixture
async def engine(tmp_path: Path) -> VaultEngine:
    vault = VaultEngine(tmp_path / "vault", "work")
    await vault.open(purpose="import tools test vault")
    return vault


def _server(engine: VaultEngine) -> FastMCP:
    config = VaultMountConfig(key="work", name="work", purpose="A palaia memory vault.")
    return build_vault_server(config, EngineVaultService(engine))


def _files(root: Path) -> list[dict[str, Any]]:
    """Every file under ``root`` as an agent sends it: text, or base64 for
    a file that is not UTF-8."""
    files: list[dict[str, Any]] = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        relative = path.relative_to(root).as_posix()
        data = path.read_bytes()
        try:
            files.append({"path": relative, "text": data.decode("utf-8")})
        except UnicodeDecodeError:
            files.append({"path": relative, "base64": base64.b64encode(data).decode("ascii")})
    return files


async def _call(server: FastMCP, tool: str, arguments: dict[str, Any]) -> tuple[bool, str, Any]:
    async with Client(server) as client:
        result = await client.call_tool_mcp(tool, arguments)
    text = "".join(getattr(block, "text", "") for block in result.content)
    return bool(result.isError), text, result.structuredContent


def _vault_files(engine: VaultEngine) -> set[str]:
    return {path for path in engine.catalog if not path.startswith("meta/")}


async def test_preview_names_the_memory_and_writes_nothing(engine: VaultEngine) -> None:
    head = engine.git.head()
    error, text, report = await _call(
        _server(engine), "import_preview", {"source": "auto", "files": _files(V2_STORE)}
    )

    assert not error, text
    assert report["vault"] == "work"
    assert "into memory 'work'" in text
    assert (report["source"], report["detected"], report["dry_run"]) == ("v2", True, True)
    assert report["created"] == 4
    # Every file it cannot take is named with its reason, in the text too.
    for skip in report["skipped"]:
        assert f"- {skip['source_path']}: {skip['reason']}" in text
    assert "work_memory_import_apply" in text
    assert engine.git.head() == head
    assert _vault_files(engine) == set()


async def test_apply_writes_into_the_import_folder_and_repeats_safely(
    engine: VaultEngine,
) -> None:
    server = _server(engine)
    files = _files(V2_STORE)
    _, _, preview = await _call(server, "import_preview", {"source": "v2", "files": files})

    error, text, applied = await _call(server, "import_apply", {"source": "v2", "files": files})

    assert not error, text
    assert applied["dry_run"] is False
    # The preview promised exactly what the apply did.
    assert [(i["permalink"], i["outcome"]) for i in applied["items"]] == [
        (i["permalink"], i["outcome"]) for i in preview["items"]
    ]
    created = [item for item in applied["items"] if item["outcome"] == "created"]
    assert created and all(item["commit"] for item in created)
    for item in created:
        folder = "imported/v2/" if item["destination"] == "note" else "inbox/"
        assert item["permalink"].startswith(folder)
        assert engine.path_for_permalink(item["permalink"]) is not None
    assert {path.split("/", 1)[0] for path in _vault_files(engine)} == {"imported", "inbox"}

    head = engine.git.head()
    error, _, again = await _call(server, "import_apply", {"source": "v2", "files": files})

    assert not error
    assert again["created"] == 0
    assert again["already_imported"] == len(created)
    assert engine.git.head() == head


async def test_batches_add_up_to_the_same_import(engine: VaultEngine, tmp_path: Path) -> None:
    files = _files(BM_VAULT)
    whole_engine = VaultEngine(tmp_path / "whole", "work")
    await whole_engine.open(purpose="one-call import")
    _, _, whole = await _call(
        _server(whole_engine), "import_apply", {"source": "auto", "files": files}
    )

    server = _server(engine)
    _, _, first = await _call(server, "import_apply", {"source": "auto", "files": files[:2]})
    # Later batches pass the source the first one detected.
    _, _, second = await _call(
        server, "import_apply", {"source": first["source"], "files": files[2:]}
    )
    _, _, repeat = await _call(
        server, "import_apply", {"source": first["source"], "files": files[:2]}
    )

    assert first["detected"] is True and second["detected"] is False
    assert first["created"] + second["created"] == whole["created"]
    assert _vault_files(engine) == _vault_files(whole_engine)
    assert repeat["created"] == 0
    assert repeat["already_imported"] == first["created"]


async def test_a_binary_file_is_reported_not_imported(engine: VaultEngine) -> None:
    files = [
        {"path": "notes/a.md", "text": "---\ntitle: A\npermalink: a\n---\nbody\n"},
        {"path": "assets/pic.png", "base64": base64.b64encode(b"\x89PNG\r\n\x1a\n\0").decode()},
    ]
    error, text, report = await _call(
        _server(engine), "import_preview", {"source": "basic-memory", "files": files}
    )

    assert not error, text
    assert {"source_path": "assets/pic.png", "reason": ATTACHMENT_REASON} in report["skipped"]


@pytest.mark.parametrize(
    ("entry", "complaint"),
    [
        ({"path": "a.md", "text": "x", "base64": "eA=="}, "exactly one of them"),
        ({"path": "a.md"}, "exactly one of them"),
        ({"path": "a.md", "base64": "not base64!"}, "does not decode"),
        ({"path": "a.md", "text": "x", "modified": "last tuesday"}, "not an ISO 8601"),
        ({"path": "a.md", "text": "x", "modified": "2026-03-01T09:30:00"}, "no time zone"),
    ],
)
async def test_an_unreadable_entry_fails_the_call_before_any_write(
    engine: VaultEngine, entry: dict[str, Any], complaint: str
) -> None:
    head = engine.git.head()
    files = [{"path": "ok.md", "text": "---\ntitle: Ok\npermalink: ok\n---\nbody\n"}, entry]

    error, text, _ = await _call(
        _server(engine), "import_apply", {"source": "basic-memory", "files": files}
    )

    assert error
    assert complaint in text and "a.md" in text
    assert engine.git.head() == head


async def test_a_batch_over_the_cap_is_refused_with_a_way_out(engine: VaultEngine) -> None:
    files = [{"path": f"n{i}.md", "text": "x"} for i in range(BATCH_LIMITS.max_items + 1)]

    error, text, _ = await _call(
        _server(engine), "import_preview", {"source": "basic-memory", "files": files}
    )

    assert error
    assert "split it into several calls" in text


async def test_an_unknown_source_lists_the_known_ones(engine: VaultEngine) -> None:
    error, text, _ = await _call(
        _server(engine),
        "import_preview",
        {"source": "no-such-tool", "files": [{"path": "a.md", "text": "x"}]},
    )

    assert error
    assert "'v2'" not in text  # names, not reprs
    assert "v2" in text and "basic-memory" in text


class _DatedSource:
    """A source that dates its notes the way the core's helper does (file
    name, then modification time), to see the agent's ``modified`` arrive."""

    name = "dated"
    label = "Dated test source"

    def wants(self, path: str) -> bool:
        return path.endswith(".md")

    def detect(self, items: Sequence[SourceItem]) -> int:
        return 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        for item in items:
            yield build_item(
                self.name,
                label=self.label,
                path=item.path,
                title=item.name.removesuffix(".md"),
                body=item.text,
                options=options,
                times=source_times(item),
            )


async def test_the_files_modified_time_dates_the_note(
    engine: VaultEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(registry, "sources", lambda: {"dated": _DatedSource()})
    files = [{"path": "plan.md", "text": "the plan\n", "modified": "2024-05-06T07:08:09+02:00"}]

    error, text, report = await _call(
        _server(engine), "import_apply", {"source": "dated", "files": files}
    )

    assert not error, text
    note = await engine.read_note(report["items"][0]["permalink"])
    assert str(note.frontmatter["created"]) == "2024-05-06T05:08:09Z"


async def test_the_batch_size_the_tools_announce_is_the_cap() -> None:
    megabytes = BATCH_LIMITS.max_total_bytes // (1024 * 1024)
    expected = f"at most {BATCH_LIMITS.max_items} files and {megabytes} MB per call"
    assert IMPORT_BATCH_HINT == expected
