"""The import contract end to end: runner, service, registry (SPEC-111 import core).

Acceptance criteria covered here:

- both destinations are written idempotently — a note under
  ``imported/<source>/``, a capture in ``inbox/`` with the §7 keys — and a
  capture stays imported after the curator removed it;
- original times land in ``created``/``modified``, provenance under
  ``import``, one commit per item;
- a dry run reports exactly the outcomes an apply produces, and writes
  nothing;
- auto-detection picks the single best source and refuses to choose
  between two equally likely ones;
- the caps raise a clear error before anything is written.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.importers import (
    IMPORT_INPUT_ERRORS,
    AmbiguousSourceError,
    ImportContractError,
    ImportLimitError,
    ImportLimits,
    ImportOptions,
    ImportRunner,
    ImportService,
    LoadResult,
    MappedNote,
    NoSourceDetectedError,
    ReadOnlyVaultError,
    SkippedItem,
    SourceItem,
    UnknownSourceError,
    items_from_directory,
    registry,
)
from palaia_hub.importers import runner as runner_module
from palaia_hub.importers.compose import build_item
from palaia_hub.importers.registry import LEFT_OUT_REASON
from palaia_hub.importers.timestamps import source_times
from palaia_hub.vault import parse as vparse
from palaia_hub.vault.engine import VaultEngine

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"


class FakeSource:
    """A minimal source: ``*.md`` → notes, ``*.txt`` lines → captures."""

    def __init__(self, name: str = "fake", score: int = 10) -> None:
        self.name = name
        self.label = name.title()
        self.score = score

    def wants(self, path: str) -> bool:
        return path.endswith((".md", ".txt"))

    def detect(self, items: Sequence[SourceItem]) -> int:
        return self.score if any(self.wants(item.path) for item in items) else 0

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        for item in items:
            if item.path.endswith(".txt"):
                for number, line in enumerate(item.text.splitlines(), start=1):
                    if not line.strip():
                        continue
                    yield build_item(
                        self.name,
                        label=self.label,
                        path=item.path,
                        key=f"{item.path}#{line.strip()}",
                        title=line.strip()[:40],
                        body=line.strip(),
                        options=options,
                        destination="capture",
                        provenance={"line": number},
                    )
                continue
            if not item.text.strip():
                yield SkippedItem(item.path, "empty file")
                continue
            yield build_item(
                self.name,
                label=self.label,
                path=item.path,
                title=item.name.removesuffix(".md"),
                body=item.text,
                options=options,
                times=source_times(item, {"created": "2025-02-03T04:05:06Z"}),
            )


def _items(*pairs: tuple[str, str]) -> LoadResult:
    return LoadResult(items=[SourceItem(path=path, content=text.encode()) for path, text in pairs])


async def _engine(tmp_path: Path) -> VaultEngine:
    engine = VaultEngine(tmp_path / "vault", "work")
    await engine.open()
    return engine


def _service(engine: VaultEngine, limits: ImportLimits | None = None) -> ImportService:
    async def engine_for(name: str) -> VaultEngine:
        if name != engine.name:
            raise LookupError(f"no memory {name!r}")
        return engine

    return ImportService(engine_for, limits=limits) if limits else ImportService(engine_for)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeSource:
    source = FakeSource()
    monkeypatch.setattr(registry, "sources", lambda: {source.name: source})
    return source


SAMPLE = (
    ("Gateway.md", "The gateway fronts every service.\n"),
    ("empty.md", "   \n"),
    ("chat.txt", "Prefers short answers\nWorks in Berlin\n"),
)


async def test_note_and_capture_are_written_with_the_contract(
    tmp_path: Path, fake: FakeSource
) -> None:
    engine = await _engine(tmp_path)
    report = await _service(engine).apply(_items(*SAMPLE), source="fake", vault="work")

    assert report.vault == "work"
    assert report.created_count == 3
    assert [skip.source_path for skip in report.skipped] == ["empty.md"]
    note_item, *capture_items = report.items
    assert note_item.destination == "note"
    assert note_item.permalink.startswith("imported/fake/gateway-")
    assert {item.destination for item in capture_items} == {"capture"}

    note = await engine.read_note(note_item.permalink)
    assert note.frontmatter["created"] == "2025-02-03T04:05:06Z"
    assert note.frontmatter["modified"] == "2025-02-03T04:05:06Z"
    assert note.frontmatter["import"]["source"] == "fake"
    assert note.frontmatter["import"]["source_path"] == "Gateway.md"
    assert note.frontmatter["origin"] == {"client": "palaia-import"}
    assert vparse.parse_note(note.text, note.path).warnings == ()

    capture = await engine.read_note(capture_items[0].permalink)
    assert capture.path.startswith("inbox/")
    assert capture.frontmatter["type"] == "capture"
    assert capture.frontmatter["status"] == "uncurated"
    assert "inbox" in capture.frontmatter["tags"]
    assert capture.frontmatter["capture_id"].startswith("cap-")
    assert "- [entity] Prefers short answers" in capture.body
    assert "- [why] " in capture.body
    assert vparse.parse_note(capture.text, capture.path).warnings == ()

    # One attributed commit per batch (issue #782), carrying every item's permalink.
    assert all(item.commit for item in report.items)
    assert len({item.commit for item in report.items}) == 1
    (newest, *_) = engine.git.log(None, limit=1)
    assert newest.sha.startswith(str(report.items[0].commit))
    message = engine.git._run(["log", "-1", "--format=%B"]).stdout
    assert all(f"Palaia-Permalink: {item.permalink}" in message for item in report.items)


async def test_progress_counts_every_item_once_the_files_are_mapped(
    tmp_path: Path, fake: FakeSource
) -> None:
    """Issue #739: what the dashboard's streamed apply shows; files the
    source could not map are not counted, they are never written."""
    engine = await _engine(tmp_path)
    heard: list[tuple[int, int]] = []

    async def progress(done: int, total: int) -> None:
        heard.append((done, total))

    report = await _service(engine).run(
        _items(*SAMPLE),
        source="fake",
        vault="work",
        options=None,
        origin="",
        dry_run=False,
        progress=progress,
        batch_size=1,
    )

    # Told after every batch (issue #782): one item per batch here.
    assert heard == [(1, 3), (2, 3), (3, 3)]
    assert report.created_count == 3
    assert len({item.commit for item in report.items}) == 3


async def test_rerun_is_a_no_op_for_both_destinations(tmp_path: Path, fake: FakeSource) -> None:
    engine = await _engine(tmp_path)
    service = _service(engine)
    first = await service.apply(_items(*SAMPLE), source="fake", vault="work")
    await engine.refresh()
    files = set(engine.catalog)
    head = engine.git.head()

    second = await service.apply(_items(*SAMPLE), source="fake", vault="work")

    assert second.created_count == 0
    assert second.already_imported_count == first.created_count == 3
    await engine.refresh()
    assert set(engine.catalog) == files
    assert engine.git.head() == head


async def test_curated_capture_is_not_imported_again(tmp_path: Path, fake: FakeSource) -> None:
    engine = await _engine(tmp_path)
    service = _service(engine)
    chat = _items(("chat.txt", "Works in Berlin\n"))
    first = await service.apply(chat, source="fake", vault="work")
    capture = first.items[0].permalink
    # The curator files a capture and deletes it (format spec §7 lifecycle).
    await engine.delete_note(capture)

    again = await service.apply(chat, source="fake", vault="work")

    assert again.created_count == 0
    assert again.items[0].outcome == "already-imported"
    assert "curated or removed" in again.items[0].detail
    assert engine.path_for_permalink(capture) is None


async def test_moved_note_still_counts_as_imported(tmp_path: Path, fake: FakeSource) -> None:
    engine = await _engine(tmp_path)
    service = _service(engine)
    first = await service.apply(_items(SAMPLE[0]), source="fake", vault="work")
    await engine.move_note(first.items[0].permalink, "topics/gateway.md")

    again = await service.apply(_items(SAMPLE[0]), source="fake", vault="work")
    assert again.items[0].outcome == "already-imported"


async def test_dry_run_reports_what_apply_does_and_writes_nothing(
    tmp_path: Path, fake: FakeSource
) -> None:
    engine = await _engine(tmp_path)
    service = _service(engine)
    load = _items(*SAMPLE, ("again/Gateway.md", "x"))
    head = engine.git.head()

    preview = await service.preview(load, source="fake", vault="work")
    await engine.refresh()
    assert list(engine.catalog) == ["meta/vault.md"]
    assert engine.git.head() == head

    applied = await service.apply(load, source="fake", vault="work")

    def outcomes(report: object) -> list[tuple[str, str, str]]:
        return [(i.source_path, i.permalink, i.outcome) for i in report.items]  # type: ignore[attr-defined]

    assert preview.dry_run and not applied.dry_run
    assert outcomes(preview) == outcomes(applied)
    assert preview.skipped == applied.skipped


async def test_same_permalink_twice_in_one_run_keeps_the_first(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    note = build_item(
        "fake", label="Fake", path="a.md", title="A", body="a", options=ImportOptions()
    )
    twin = MappedNote(**{**_fields(note), "source_path": "b.md"})
    for dry_run in (True, False):
        report = await ImportRunner(engine).run("fake", "x", [note, twin], dry_run=dry_run)
        assert [item.outcome for item in report.items][1] == "skipped"
        assert "same permalink as 'a.md'" in report.items[1].detail


async def test_links_to_a_second_copy_of_one_item_reach_the_copy_written(tmp_path: Path) -> None:
    """Any source: one item under two paths (the same key) is written once,
    and a link to the copy left out points at the one written."""
    engine = await _engine(tmp_path)

    def item(path: str, body: str, key: str | None = None) -> MappedNote:
        title = path.rsplit("/", 1)[-1].removesuffix(".md").title()
        return build_item(
            "fake",
            label="Fake",
            path=path,
            key=key,
            title=title,
            body=body,
            options=ImportOptions(),
        )

    first = item("a/page.md", "Text.\n", key="page-1")
    copy = item("b/page.md", "Text.\n", key="page-1")
    index = item("index.md", f"See [[{copy.permalink}|the page]].\n")
    assert first.permalink != copy.permalink

    report = await ImportRunner(engine).run("fake", "x", [first, copy, index], dry_run=False)

    assert [entry.outcome for entry in report.items] == ["created", "skipped", "created"]
    path = engine.path_for_permalink(index.permalink)
    assert path is not None
    assert engine.read_note_at(path).body.startswith(f"See [[{first.permalink}|the page]].")


def _fields(note: MappedNote) -> dict[str, object]:
    return {name: getattr(note, name) for name in MappedNote.__dataclass_fields__}


async def test_items_outside_their_folder_break_the_contract(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    note = build_item(
        "fake", label="Fake", path="a.md", title="A", body="a", options=ImportOptions()
    )
    with pytest.raises(ImportContractError, match="imported/other/"):
        await ImportRunner(engine).run("other", "x", [note], dry_run=True)
    stray = MappedNote(**{**_fields(note), "destination": "capture"})
    with pytest.raises(ImportContractError, match="inbox/"):
        await ImportRunner(engine).run("fake", "x", [stray], dry_run=True)


@pytest.mark.parametrize("destination", ["note", "capture"])
async def test_a_title_arrives_as_it_is_and_stays_so(tmp_path: Path, destination: Any) -> None:
    engine = await _engine(tmp_path)
    title = "Shifted one minor after 1.2.1; the 1.2 delta is 1.3 (2026-12-08)"
    note = build_item(
        "fake",
        label="Fake",
        path="a.md",
        title=title,
        body="a",
        options=ImportOptions(),
        destination=destination,
    )
    report = await ImportRunner(engine).run("fake", "x", [note], dry_run=False)
    assert report.items[0].outcome == "created", report.items[0].detail

    written = await engine.read_note(note.permalink)
    assert written.title == title
    assert engine.resolve(title).path == written.path
    # Editing it later is not refused for its title, and nothing calls it a flaw.
    await engine.edit_note(note.permalink, body="b", expected_checksum=written.checksum)
    assert (await engine.read_note(note.permalink)).title == title
    assert "volatile-name" not in {finding.code for finding in await engine.verify()}


async def test_a_volatile_address_is_reported_in_dry_run_like_apply(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    note = build_item(
        "fake", label="Fake", path="a.md", title="A", body="a", options=ImportOptions()
    )
    volatile = MappedNote(**{**_fields(note), "permalink": "imported/fake/release-2026-12-08"})
    for dry_run in (True, False):
        report = await ImportRunner(engine).run("fake", "x", [volatile], dry_run=dry_run)
        assert report.items[0].outcome == "skipped"
        assert "volatile" in report.items[0].detail


# ------------------------------------------------------------ detection


async def test_auto_detects_the_v2_and_basic_memory_fixtures(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    for fixture, expected in (("import-v2", "v2"), ("import-basic-memory", "basic-memory")):
        load = items_from_directory(FIXTURES / fixture / "source")
        report = await _service(engine).preview(load, source="auto", vault="work")
        assert (report.source, report.detected) == (expected, True)


async def test_equal_detection_scores_ask_instead_of_picking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = await _engine(tmp_path)
    one, two, weak = FakeSource("one", 50), FakeSource("two", 50), FakeSource("weak", 10)
    monkeypatch.setattr(registry, "sources", lambda: {s.name: s for s in (one, two, weak)})
    with pytest.raises(AmbiguousSourceError) as caught:
        await _service(engine).preview(_items(SAMPLE[0]), source="auto", vault="work")
    assert {source.name for source in caught.value.candidates} == {"one", "two"}
    assert "ask the user" in str(caught.value)

    monkeypatch.setattr(registry, "sources", lambda: {s.name: s for s in (one, weak)})
    report = await _service(engine).preview(_items(SAMPLE[0]), source="auto", vault="work")
    assert report.source == "one"


async def test_nothing_detected_and_unknown_source_are_clear_errors(
    tmp_path: Path, fake: FakeSource
) -> None:
    engine = await _engine(tmp_path)
    with pytest.raises(NoSourceDetectedError, match="name the source"):
        await _service(engine).preview(_items(("a.json", "{}")), source="auto", vault="work")
    with pytest.raises(UnknownSourceError, match="Known sources: fake"):
        await _service(engine).preview(_items(SAMPLE[0]), source="nope", vault="work")


# ------------------------------------------------------------------ caps


async def test_caps_raise_before_anything_is_written(tmp_path: Path, fake: FakeSource) -> None:
    engine = await _engine(tmp_path)
    limits = ImportLimits(max_items=2, max_item_bytes=1000, max_total_bytes=1000)
    with pytest.raises(ImportLimitError, match="more than 2 files"):
        await _service(engine, limits).apply(_items(*SAMPLE), source="fake", vault="work")
    tight = ImportLimits(max_items=10, max_item_bytes=1000, max_total_bytes=20)
    with pytest.raises(ImportLimitError, match="split it"):
        await _service(engine, tight).apply(_items(*SAMPLE), source="fake", vault="work")
    await engine.refresh()
    assert list(engine.catalog) == ["meta/vault.md"]


async def test_a_read_only_memory_is_refused_by_the_preview_too(
    tmp_path: Path, fake: FakeSource
) -> None:
    """Issue #739: a memory whose folder declares a newer vault format is
    refused before anything is written, and the preview does not promise an
    import the apply could not make."""
    engine = await _engine(tmp_path)
    manifest = engine.root / "meta/vault.md"
    manifest.write_text(
        manifest.read_text(encoding="utf-8").replace("vault_format: 1", "vault_format: 99"),
        encoding="utf-8",
    )
    future = VaultEngine(engine.root, "work")
    await future.open()
    head = future.git.head()
    for run in (_service(future).preview, _service(future).apply):
        with pytest.raises(ReadOnlyVaultError, match="read-only.*Fix: update palaia"):
            await run(_items(*SAMPLE), source="fake", vault="work")
    assert future.git.head() == head
    assert ReadOnlyVaultError in IMPORT_INPUT_ERRORS


def _on_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


class _ThreadProbe(FakeSource):
    """Records whether detection and mapping ran on the event loop."""

    def __init__(self) -> None:
        super().__init__()
        self.on_loop: dict[str, bool] = {}

    def detect(self, items: Sequence[SourceItem]) -> int:
        self.on_loop["detect"] = _on_event_loop()
        return super().detect(items)

    def map(
        self, items: Sequence[SourceItem], options: ImportOptions
    ) -> Iterator[MappedNote | SkippedItem]:
        # Like Notion's: work done as soon as map() is called, then per item.
        self.on_loop["map call"] = _on_event_loop()

        def mapped() -> Iterator[MappedNote | SkippedItem]:
            self.on_loop["mapping"] = _on_event_loop()
            yield from FakeSource.map(self, items, options)

        return mapped()


async def test_detection_and_mapping_run_off_the_event_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #777: parsing a large import (frontmatter, XML) on the event loop
    stalled every other request of the hub while it ran."""
    probe = _ThreadProbe()
    monkeypatch.setattr(registry, "sources", lambda: {probe.name: probe})
    engine = await _engine(tmp_path)

    report = await _service(engine).apply(_items(*SAMPLE), source="auto", vault="work")

    assert report.created_count == 3
    assert probe.on_loop == {"detect": False, "map call": False, "mapping": False}


async def test_deeply_nested_frontmatter_is_kept_as_text_not_raised(tmp_path: Path) -> None:
    """Issue #777: a header past the nesting limit is never read; a note
    app's note is imported with it as text."""
    engine = await _engine(tmp_path)
    deep = "---\nkey: " + "[" * 2000 + "]" * 2000 + "\n---\n\nText.\n"
    load = _items(("deep.md", deep), ("fine.md", "# Fine\n\nText.\n"))

    report = await _service(engine).apply(load, source="markdown", vault="work")

    assert [(item.source_path, item.outcome) for item in report.items] == [
        ("deep.md", "created"),
        ("fine.md", "created"),
    ]
    written = (tmp_path / "vault" / f"{report.items[0].permalink}.md").read_text("utf-8")
    assert "\nText.\n\n```yaml\nkey: [[" in written


async def test_loader_skips_reach_the_report(tmp_path: Path, fake: FakeSource) -> None:
    engine = await _engine(tmp_path)
    load = _items(SAMPLE[0])
    load.skipped.append(SkippedItem("img.md", "cannot decode file as UTF-8 text"))
    load.skipped.append(SkippedItem("ignored.bin", "not wanted by the source"))
    report = await _service(engine).preview(load, source="fake", vault="work")
    # A file the source does not read is listed as not imported (#766).
    assert [(skip.source_path, skip.reason) for skip in report.skipped] == [
        ("img.md", "cannot decode file as UTF-8 text"),
        ("ignored.bin", LEFT_OUT_REASON.format(label=fake.label)),
    ]


def test_the_spill_asks_the_disk_guard_for_every_piece_of_a_large_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A note larger than the amount one disk check covers is spilled in
    pieces, the guard asked before each (rc16 review, #913): one check
    before the whole note let a very large note fill the volume."""
    monkeypatch.setattr(runner_module, "DISK_CHECK_BYTES", 4096)
    small = build_item(
        "fake", label="Fake", path="a.md", title="A", body="a", options=ImportOptions()
    )
    large = build_item(
        "fake", label="Fake", path="b.md", title="B", body="b" * 40_000, options=ImportOptions()
    )
    checks: list[int] = []
    path = tmp_path / "mapped.pickle"
    spill = runner_module._Spill(path, checks.append)
    spill.fill([small, large, small])

    size = path.stat().st_size
    assert size > 40_000
    assert checks[0] == 0
    for before, after in zip(checks, [*checks[1:], size], strict=True):
        assert 0 < after - before <= 4096, (checks, size)
    assert [note.body for note in spill.read(skip=0)] == [small.body, large.body, small.body]
    spill.close()
