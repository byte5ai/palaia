"""Mem0 import (issue #742).

``fixtures/import-mem0*/`` hold what the open-source library writes (made
by mem0ai 2.2.1 itself, see that folder's README) and the platform's
documented ``get_all`` page; the Mem0 CLI envelope is built here from its
source (``cli/python/src/mem0_cli/output.py``: ``format_agent_envelope``,
``sanitize_agent_data`` for ``list``), since producing it needs a Mem0
platform account. These tests cover detection against the neighbours, the
three export shapes, superseded and expired memories, and identity.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from palaia_hub.importers import (
    ImportOptions,
    ImportService,
    LoadResult,
    SourceItem,
    detect_source,
    get_source,
    items_from_directory,
    sources,
)
from palaia_hub.importers.mem0_source import NOT_AN_EXPORT_REASON
from palaia_hub.vault.engine import VaultEngine

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"
OSS = FIXTURES / "import-mem0" / "source"
OWN_FIXTURES = ("import-mem0", "import-mem0-notes", "import-mem0-platform")


def _cli_envelope(*records: dict[str, object], user_id: str = "alex") -> str:
    """``mem0 list --user-id alex --output json``, as ``format_agent_envelope`` prints it."""
    envelope = {
        "status": "success",
        "command": "list",
        "duration_ms": 41,
        "scope": {"user_id": user_id},
        "count": len(records),
        "data": list(records),
    }
    return json.dumps(envelope, indent=2)


def _record(memory_id: str, memory: str, **fields: object) -> dict[str, object]:
    return {"id": memory_id, "memory": memory, "created_at": "2026-05-04T10:00:00Z", **fields}


def _items(*pairs: tuple[str, str], mtime: datetime | None = None) -> LoadResult:
    return LoadResult(
        items=[SourceItem(path=path, content=text.encode(), mtime=mtime) for path, text in pairs]
    )


async def _service(tmp_path: Path) -> tuple[ImportService, VaultEngine]:
    engine = VaultEngine(tmp_path / "vault", "work")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    return ImportService(engine_for), engine


# ------------------------------------------------------------ detection


def test_own_exports_are_detected_as_mem0_by_a_clear_margin() -> None:
    cli = _items(("alex.json", _cli_envelope(_record("m1", "Prefers tea"))))
    loads = {name: items_from_directory(FIXTURES / name / "source").items for name in OWN_FIXTURES}
    loads["cli"] = cli.items
    for name, items in loads.items():
        assert detect_source(items).name == "mem0", name
        others = [s.detect(items) for key, s in sources().items() if key != "mem0"]
        assert max(others, default=0) < get_source("mem0").detect(items), name


def test_mem0_claims_no_other_sources_export() -> None:
    mem0 = get_source("mem0")
    for fixture in sorted(FIXTURES.glob("import-*")):
        if fixture.name in OWN_FIXTURES or not (fixture / "source").is_dir():
            continue
        items = items_from_directory(fixture / "source").items
        assert mem0.detect(items) == 0, fixture.name


def test_a_bare_list_is_weaker_evidence_than_an_envelope() -> None:
    mem0 = get_source("mem0")
    records = [_record("m1", "Prefers tea")]
    assert mem0.detect(_items(("a.json", json.dumps(records))).items) == 50
    assert mem0.detect(_items(("a.json", json.dumps({"results": records}))).items) == 100
    # id and memory alone are not Mem0's: other tools write those keys too.
    plain = [{"id": "1", "memory": "x"}]
    assert mem0.detect(_items(("a.json", json.dumps(plain))).items) == 0


# ------------------------------------------------------------ the three shapes


async def test_cli_envelope_lends_its_scope_and_categories_become_tags(tmp_path: Path) -> None:
    service, engine = await _service(tmp_path)
    record = _record("m1", "Prefers tea over coffee", categories=["Food & Drink", "preferences"])
    load = _items(("alex.json", _cli_envelope(record)))

    report = await service.apply(load, source="mem0", vault="work")

    [item] = report.items
    capture = await engine.read_note(item.permalink)
    assert capture.frontmatter["tags"] == ["inbox", "food-drink", "preferences"]
    assert capture.frontmatter["import"]["user_id"] == "alex"
    assert capture.frontmatter["import"]["source_key"] == "m1"
    assert capture.frontmatter["created"] == "2026-05-04T10:00:00Z"
    assert "(user alex)" in capture.body
    assert "status" not in capture.frontmatter["import"]


async def test_a_cli_error_is_reported_not_imported(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    error = json.dumps({"status": "error", "command": "list", "error": "Invalid API key"})
    report = await service.preview(_items(("alex.json", error)), source="mem0", vault="work")
    assert [(s.source_path, s.reason) for s in report.skipped] == [
        ("alex.json", "the Mem0 CLI reported an error instead of memories: Invalid API key")
    ]


async def test_one_memory_in_several_files_is_imported_once(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    record = _record("m1", "Wants a weekly summary", user_id="alex", run_id="onboarding")
    load = _items(
        ("by-user.json", json.dumps({"results": [record]})),
        ("by-run.json", json.dumps({"results": [record]})),
    )

    report = await service.preview(load, source="mem0", vault="work")

    assert [(item.source_path, item.outcome) for item in report.items] == [
        ("by-user.json", "created")
    ]
    assert report.skipped == []


async def test_notes_are_filed_by_owner(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    load = _items(
        (
            "export.json",
            json.dumps(
                [
                    _record("m1", "Prefers tea", user_id="alex"),
                    _record("m2", "Answers in English", agent_id="support/bot"),
                    _record("m3", "Has no owner"),
                ]
            ),
        )
    )
    options = ImportOptions(destination="note")

    report = await service.preview(load, source="mem0", vault="work", options=options)

    folders = [item.permalink.rsplit("/", 1)[0] for item in report.items]
    assert folders == [
        "imported/mem0/users/alex",
        "imported/mem0/agents/support-bot",
        "imported/mem0",
    ]


# ------------------------------------------------------------ superseded and expired


async def test_superseded_memories_are_skipped_unless_asked_for(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    page = {
        "count": 2,
        "next": None,
        "previous": None,
        "results": [
            _record("old", "Lives in New York", user_id="alex", replaced_by="new"),
            _record("new", "Lives in San Francisco", user_id="alex"),
        ],
    }
    load = _items(("page-1.json", json.dumps(page)))

    default = await service.preview(load, source="mem0", vault="work")
    assert [item.source_path for item in default.items] == ["page-1.json"]
    [skip] = default.skipped
    assert skip.source_path == "page-1.json#old"
    assert "replaced memory old with new" in skip.reason
    assert "--option superseded=include" in skip.reason

    asked = ImportOptions(extra={"superseded": "include"})
    kept = await service.preview(load, source="mem0", vault="work", options=asked)
    assert kept.created_count == 2
    assert kept.skipped == []


async def test_expiry_is_judged_against_the_export_date(tmp_path: Path) -> None:
    service, engine = await _service(tmp_path)
    record = _record("m1", "Is planning the offsite", user_id="alex", expiration_date="2026-03-31")
    exported_june = datetime(2026, 6, 1, tzinfo=UTC)
    on_the_day = datetime(2026, 3, 31, 23, 0, tzinfo=UTC)

    def load(mtime: datetime) -> LoadResult:
        return _items(("alex.json", json.dumps({"results": [record]})), mtime=mtime)

    # Written after the expiry: skipped. On the expiry day itself it still holds (Mem0's rule).
    late = await service.preview(load(exported_june), source="mem0", vault="work")
    assert late.created_count == 0
    assert "expired on 2026-03-31, before the export (2026-06-01)" in late.skipped[0].reason
    same_day = await service.preview(load(on_the_day), source="mem0", vault="work")
    assert same_day.created_count == 1

    # --exported-at wins over the file's time.
    stated = ImportOptions(exported_at="2026-03-01T00:00:00Z")
    early = await service.preview(load(exported_june), source="mem0", vault="work", options=stated)
    assert early.created_count == 1

    asked = ImportOptions(extra={"expired": "include"})
    kept = await service.apply(load(exported_june), source="mem0", vault="work", options=asked)
    capture = await engine.read_note(kept.items[0].permalink)
    assert "Mem0 expired this memory on 2026-03-31." in capture.body


async def test_an_unknown_option_value_is_reported_and_the_default_kept(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    record = _record("old", "Old fact", user_id="alex", replaced_by="new")
    load = _items(("a.json", json.dumps({"results": [record]})))
    options = ImportOptions(extra={"superseded": "yes"})

    report = await service.preview(load, source="mem0", vault="work", options=options)

    assert [skip.source_path for skip in report.skipped] == ["--option superseded", "a.json#old"]
    assert "use 'skip' or 'include'" in report.skipped[0].reason


# ------------------------------------------------------------ identity and refusals


async def test_rerun_after_more_memories_imports_only_the_new_ones(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    exported = datetime(2026, 12, 8, tzinfo=UTC)
    original = (OSS / "mem0-alex.json").read_text(encoding="utf-8")
    first = await service.apply(
        _items(("mem0-alex.json", original), mtime=exported), source="mem0", vault="work"
    )
    grown = json.loads(original)
    # Mem0 lists in no fixed order: the new memory may come first.
    grown["results"].insert(0, _record("m-new", "Started learning Portuguese", user_id="alex"))
    load = _items(("mem0-alex.json", json.dumps(grown)), mtime=exported)

    again = await service.apply(load, source="mem0", vault="work")

    # Five memories of alex, one of them expired before the export.
    assert first.created_count == 4
    assert again.created_count == 1
    assert again.already_imported_count == 4
    assert [skip.source_path for skip in again.skipped] == [
        "mem0-alex.json#9a5ee3b3-25f2-4fac-bffe-294c08a5fc5a"
    ]


async def test_records_and_files_that_are_not_mem0_are_reported(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    load = _items(
        ("a.json", json.dumps({"results": [{"memory": "no id"}, _record("m1", "   ")]})),
        ("notes.json", '{"title": "something else"}'),
        ("broken.json", "{not json"),
    )

    report = await service.preview(load, source="mem0", vault="work")

    reasons = {skip.source_path: skip.reason for skip in report.skipped}
    assert reasons["a.json#0"] == "not a Mem0 memory record (no 'id' or 'memory'); not imported"
    assert reasons["a.json#m1"] == "Mem0 memory m1 has no text; not imported"
    assert reasons["notes.json"] == NOT_AN_EXPORT_REASON
    assert reasons["broken.json"] == NOT_AN_EXPORT_REASON
    assert report.created_count == 0
