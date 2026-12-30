"""Notion "Markdown & CSV" import (``importers/notion_source.py``).

The golden fixtures (``fixtures/import-notion/`` for the 2026 layout,
``fixtures/import-notion-2024/`` for the older one) pin whole exports;
these cases pin single rules: ids out of names, links, row properties,
relations, times, databases, and what is reported.
"""

from __future__ import annotations

import csv
import dataclasses
import io
import shutil
import zipfile
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import pytest

from palaia_hub.importers import (
    CLI_LIMITS,
    ImportOptions,
    ImportReport,
    ImportService,
    LoadResult,
    MappedNote,
    SkippedItem,
    SourceItem,
    items_from_directory,
    items_from_zip,
)
from palaia_hub.importers.items import ATTACHMENT_REASON, ImportLimitError, extract_zip
from palaia_hub.importers.notion_source import SOURCE, export_root, split_id
from palaia_hub.importers.registry import LEFT_OUT_REASON, NoSourceDetectedError
from palaia_hub.vault.engine import VaultEngine

A = "a" * 32
B = "b" * 32
C = "c" * 32
D = "d" * 32
LATE = datetime(2030, 1, 1, tzinfo=UTC)
FIXTURE = Path(__file__).parent.parent / "fixtures" / "import-notion" / "source"
EXPORT = "Export-380f3f1d-b14f-41ad-b4b9-446b185caf9a"


def _item(path: str, text: str, *, csv: bool = False) -> SourceItem:
    data = ("﻿" + text).encode() if csv else text.encode()
    return SourceItem(path, data, mtime=LATE)


def _enc(path: str) -> str:
    return quote(path, safe="/&()',")


def _map(*items: SourceItem, **extra: str) -> list[MappedNote | SkippedItem]:
    return list(SOURCE.map(list(items), ImportOptions(extra=extra)))


def _notes(*items: SourceItem, **extra: str) -> dict[str, MappedNote]:
    return {entry.title: entry for entry in _map(*items, **extra) if isinstance(entry, MappedNote)}


def test_split_id_reads_notion_names() -> None:
    assert split_id(f"Team Wiki {A}") == ("Team Wiki", A, False)
    assert split_id(f"People {A}_all") == ("People", A, True)
    assert split_id("Plain name") == ("Plain name", None, False)
    assert split_id(f"Upper {A.upper()}") == (f"Upper {A.upper()}", None, False)


def test_detection_needs_notion_ids_in_the_names() -> None:
    page = _item(f"Page {A}.md", "# Page")
    plain = _item("notes/readme.md", "# Readme")
    v2_entry = _item("hot/a1111111-1111-4111-8111-111111111111.md", "---\nid: x\n---\n")
    assert SOURCE.detect([page]) == 100
    assert SOURCE.detect([page, plain]) == 100
    assert SOURCE.detect([page, plain, plain, plain]) == 30
    assert SOURCE.detect([plain, v2_entry]) == 0
    assert not SOURCE.wants("index.html") and SOURCE.wants("sub/index.html")
    assert not SOURCE.wants(f"{EXPORT}/index.html")


def test_permalinks_ignore_ids_so_both_layouts_agree() -> None:
    old = _notes(_item(f"Space {A}/Page {B}.md", "# Page"))["Page"]
    new = _notes(_item(f"Space/Page {B}.md", "# Page"))["Page"]
    assert old.permalink == new.permalink
    assert old.permalink.startswith("imported/notion/space/page-")
    assert A not in old.permalink and B not in old.permalink


def test_the_export_folder_is_found_only_when_everything_sits_in_it() -> None:
    assert export_root([f"{EXPORT}/Page {A}.md", f"{EXPORT}/Page {A}/Sub {B}.md"]) == f"{EXPORT}/"
    assert export_root([f"{EXPORT}/Page {A}.md", f"Other {B}.md"]) == ""
    assert export_root([f"{EXPORT}/Page {A}.md", f"{EXPORT[:-1]}0/Page {B}.md"]) == ""
    assert export_root([f"Workspace/Page {A}.md"]) == ""


async def _preview(load: LoadResult, tmp_path: Path) -> ImportReport:
    engine = VaultEngine(tmp_path / "vault", "t")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    report = await ImportService(engine_for, limits=CLI_LIMITS).preview(
        load, source="auto", vault="t"
    )
    assert report.source == "notion"
    return report


@pytest.mark.anyio
@pytest.mark.parametrize("transport", ["unpacked-folder", "zip-of-that-folder"])
async def test_the_export_folder_leaves_the_permalinks_as_without_it(
    transport: str, tmp_path: Path
) -> None:
    # Unpacked into a folder of its name, or that folder zipped again, the
    # export keeps Notion's Export-<uuid> folder above its pages.
    unpacked = tmp_path / "Export"
    shutil.copytree(FIXTURE, unpacked / EXPORT)
    (unpacked / EXPORT / "index.html").write_text("<html>contents</html>\n", encoding="utf-8")
    if transport == "unpacked-folder":
        load = items_from_directory(unpacked)
    else:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            for path in sorted(p for p in unpacked.rglob("*") if p.is_file()):
                archive.write(path, f"Export/{path.relative_to(unpacked).as_posix()}")
        load = items_from_zip(buffer.getvalue(), limits=CLI_LIMITS)
    assert all(item.path.startswith(f"{EXPORT}/") for item in load.items)

    nested = await _preview(load, tmp_path / "nested")
    plain = await _preview(items_from_directory(FIXTURE), tmp_path / "plain")

    # The same notes at the same permalinks: one export unpacked either way
    # is imported once.
    assert [(item.permalink, item.outcome) for item in nested.items] == [
        (item.permalink, item.outcome) for item in plain.items
    ]
    # The same files reported, by their real paths; the table of contents
    # is not a page.
    toc = SkippedItem(f"{EXPORT}/index.html", LEFT_OUT_REASON.format(label=SOURCE.label))
    assert set(nested.skipped) == {
        toc,
        *(SkippedItem(f"{EXPORT}/{skip.source_path}", skip.reason) for skip in plain.skipped),
    }


def test_title_comes_from_the_heading_or_the_name() -> None:
    notes = _notes(
        _item(f"File name {A}.md", "# Real title\n\nbody"),
        _item(f"No heading {B}.md", "just text"),
        _item(f"Only title {C}.md", "# Only title"),
    )
    assert set(notes) == {"Real title", "No heading", "Only title"}
    assert notes["Real title"].body.rstrip("\n") == "body"
    assert notes["No heading"].body.rstrip("\n") == "just text"


def test_links_resolve_relative_encoded_and_by_id() -> None:
    target_path = f"Projects & Plans {A}/Q4 (draft) {B}.md"
    source = _item(
        f"Home {C}.md",
        "\n".join(
            [
                "# Home",
                "",
                f"[Plan]({_enc(target_path)})",
                f"[By web link](https://www.notion.so/Q4-draft-{B}?pvs=21)",
                f"[Gone](https://www.notion.so/Gone-{D}?pvs=21)",
                f"[Missing CSV](Home%20{C}.csv)",
                "[Site](https://example.org/a.md)",
                f"![image.png](Home%20{C}/image.png)",
                f"`[Plan]({_enc(target_path)})`",
            ]
        ),
    )
    target = _item(target_path, "# Q4 (draft)\n\nBack to [Home](../" + _enc(f"Home {C}.md") + ")")
    notes = _notes(source, target)
    plan, home = notes["Q4 (draft)"], notes["Home"]
    lines = home.body.rstrip("\n").split("\n")
    assert lines[0] == f"[[{plan.permalink}|Plan]]"
    assert lines[1] == f"[[{plan.permalink}|By web link]]"
    assert lines[2] == f"[Gone](https://www.notion.so/Gone-{D}?pvs=21)"
    assert lines[3] == f"[Missing CSV](Home%20{C}.csv)"  # never resolves to the page itself
    assert lines[4] == "[Site](https://example.org/a.md)"
    assert lines[5] == "(attachment not imported: image.png)"
    assert lines[6] == f"`[Plan]({_enc(target_path)})`"
    assert plan.body.rstrip("\n") == f"Back to [[{home.permalink}|Home]]"


def _tasks_export(
    *, row_body: str = "", extra_rows: tuple[SourceItem, ...] = ()
) -> list[SourceItem]:
    header = "Name,Status,Created,Last edited time,Tags,Is Blocking,Blocked By (old)"
    row = (
        f'Write docs,Open,"March 4, 2025 2:05 PM","March 6, 2025","Docs, Q1",'
        f"Ship it (Ship%20it%20{C}.md),"
    )
    return [
        _item(f"Tasks {A}_all.csv", f"{header}\r\n{row}\r\nShip it,Done,,,,,\r\n", csv=True),
        _item(f"Tasks {A}.csv", f"{header}\r\n{row}\r\n", csv=True),
        _item(
            f"Tasks {A}/Write docs {B}.md",
            "\n".join(
                [
                    "# Write docs",
                    "",
                    "Status: Open",
                    "Created: March 4, 2025 2:05 PM",
                    "Last edited time: March 6, 2025",
                    "Tags: Docs, Q1",
                    f"Is Blocking: Ship it (Ship%20it%20{C}.md)",
                    f"Blocked By (old): Ship it (Ship%20it%20{C}.md)",
                    "",
                    row_body or "The body.",
                ]
            ),
        ),
        _item(f"Tasks {A}/Ship it {C}.md", "# Ship it\n\nNote: not a property."),
        *extra_rows,
    ]


def test_an_image_is_named_with_its_caption_and_one_on_the_web_stays() -> None:
    web = "![Logo](https://example.com/logo.png)"
    note = _notes(_item(f"Home {C}.md", f"# Home\n\n![Our plan](Home%20{C}/a%20b.png)\n\n{web}\n"))[
        "Home"
    ]
    assert note.body.rstrip("\n").split("\n") == [
        "Our plan (attachment not imported: a b.png)",
        "",
        web,
    ]


def test_row_properties_become_frontmatter_tags_and_relations() -> None:
    notes = _notes(*_tasks_export())
    row, other, database = notes["Write docs"], notes["Ship it"], notes["Tasks"]
    assert row.frontmatter["properties"] == {
        "Status": "Open",
        "Created": "March 4, 2025 2:05 PM",
        "Last edited time": "March 6, 2025",
        "Tags": "Docs, Q1",
        "Is Blocking": "Ship it",
        "Blocked By (old)": "Ship it",
    }
    assert row.frontmatter["tags"] == ["Docs", "Q1"]
    assert row.body.rstrip("\n").split("\n") == [
        f"- part_of [[{database.permalink}|Tasks]]",
        f"- is_blocking [[{other.permalink}|Ship it]]",
        f'- "Blocked By (old)" [[{other.permalink}|Ship it]]',
        "",
        "The body.",
    ]
    # "Note:" names no column of the database: it stays text.
    assert "properties" not in other.frontmatter
    assert other.body.rstrip("\n").endswith("Note: not a property.")


def test_times_come_from_properties_with_the_original_text() -> None:
    row = _notes(*_tasks_export())["Write docs"]
    assert row.created is not None and row.updated is not None
    assert (row.created.value, row.created.original) == (
        "2025-03-04T14:05:00Z",
        "March 4, 2025 2:05 PM",
    )
    assert (row.updated.value, row.updated.origin) == (
        "2025-03-06T00:00:00Z",
        "tool:Last edited time",
    )


def test_time_properties_can_be_named_and_the_file_time_is_never_used() -> None:
    renamed = _notes(*_tasks_export(), created_property="Last edited time")["Write docs"]
    assert renamed.created is not None and renamed.created.value == "2025-03-06T00:00:00Z"
    plain = _notes(_item(f"Page {A}.md", "# Page\n\ntext"))["Page"]
    assert (plain.created, plain.updated) == (None, None)


def test_a_database_prefers_every_row_and_reports_the_filtered_view() -> None:
    out = _map(*_tasks_export())
    skipped = {entry.source_path: entry.reason for entry in out if isinstance(entry, SkippedItem)}
    assert list(skipped) == [f"Tasks {A}.csv"]
    assert f"Tasks {A}_all.csv" in skipped[f"Tasks {A}.csv"]
    database = next(e for e in out if isinstance(e, MappedNote) and e.title == "Tasks")
    assert database.source_path == f"Tasks {A}_all.csv"
    assert "Notion database, 2 rows." in database.body
    assert "| Write docs | Open | March 4, 2025 2:05 PM |" in database.body
    assert "| Docs, Q1 | Ship it |" in database.body  # a relation shows its title


def test_a_database_page_takes_the_table_in_place_of_its_csv_link() -> None:
    notes = _notes(
        _item(
            f"People {A}.md", f"# People\n\nIntro.\n\n[People](People%20{A}_all.csv)\n\nfilters: "
        ),
        _item(f"People {A}_all.csv", "Name,Role\r\nAda,Lead\r\n", csv=True),
        _item(f"People/Ada {B}.md", "# Ada\n\nRole: Lead"),
    )
    assert set(notes) == {"People", "Ada"}
    people = notes["People"].body
    assert (
        people.index("Intro.") < people.index("Notion database, 1 row.") < people.index("filters:")
    )
    assert "_all.csv" not in people
    assert f"- [[{notes['Ada'].permalink}|Ada]]" in people
    assert notes["Ada"].frontmatter["properties"] == {"Role": "Lead"}


@pytest.mark.parametrize("with_page", [True, False], ids=["2026-with-page", "2024-csv-only"])
def test_a_database_whose_csv_cannot_be_read_is_reported_not_written(with_page: bool) -> None:
    # A cell longer than the CSV reader takes (a long text property).
    long_cell = "x" * (csv.field_size_limit() + 1)
    items = [
        _item(f"People {A}_all.csv", f"Name,Bio\r\nAda,{long_cell}\r\n", csv=True),
        _item(f"People/Ada {B}.md", "# Ada\n\nBio: short"),
    ]
    if with_page:
        items.insert(0, _item(f"People {A}.md", f"# People\n\n[People](People%20{A}_all.csv)\n"))
    out = _map(*items)

    reasons = {entry.source_path: entry.reason for entry in out if isinstance(entry, SkippedItem)}
    assert reasons.pop(f"People {A}_all.csv").startswith("the CSV cannot be read (")
    if with_page:
        assert reasons.pop(f"People {A}.md") == (
            f"the page of the Notion database 'People', whose rows are in "
            f"'People {A}_all.csv', which cannot be read; not imported without its rows"
        )
    assert reasons == {}
    # No note claims the database, with or without rows.
    assert [entry.title for entry in out if isinstance(entry, MappedNote)] == ["Ada"]


def test_html_and_attachments_are_reported() -> None:
    out = _map(
        _item(f"Page {A}.md", "# Page"),
        _item(f"Page {A}.html", "<html></html>"),
        _item(f"Page {A}/notes.txt", "plain"),
    )
    reasons = {entry.source_path: entry.reason for entry in out if isinstance(entry, SkippedItem)}
    assert "Markdown & CSV" in reasons[f"Page {A}.html"]
    assert reasons[f"Page {A}/notes.txt"] == ATTACHMENT_REASON


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("September 17, 2024 1:52 PM", "2024-09-17T13:52:00Z"),
        ("September 17, 2024 12:05 AM", "2024-09-17T00:05:00Z"),
        ("November 7, 2022", "2022-11-07T00:00:00Z"),
        ("April 23, 2024 → May 22, 2024", "2024-04-23T00:00:00Z"),
    ],
)
def test_notion_dates_are_read_without_the_locale(raw: str, expected: str) -> None:
    row = _notes(
        _item(f"DB {A}_all.csv", "Name,Created\r\nRow,x\r\n", csv=True),
        _item(f"DB {A}/Row {B}.md", f"# Row\n\nCreated: {raw}"),
    )["Row"]
    assert row.created is not None and row.created.value == expected


def _replaced(items: list[SourceItem], path: str, old: str, new: str) -> list[SourceItem]:
    return [
        SourceItem(item.path, item.content.replace(old.encode(), new.encode()), mtime=item.mtime)
        if item.path == path
        else item
        for item in items
    ]


@pytest.mark.anyio
async def test_a_changed_row_property_is_a_change_of_the_row(tmp_path: Path) -> None:
    """rc16 review (#880): a row whose Status went from Open to Done, prose
    unchanged, was reported as already imported and kept "Open"."""
    engine = VaultEngine(tmp_path / "vault", "t")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    service = ImportService(engine_for, limits=CLI_LIMITS)
    row = f"Tasks {A}/Write docs {B}.md"

    async def outcome(items: list[SourceItem]) -> tuple[str, str]:
        report = await service.apply(LoadResult(items=items), source="notion", vault="t")
        (entry,) = [item for item in report.items if item.source_path == row]
        return entry.outcome, entry.detail

    assert (await outcome(_tasks_export()))[0] == "created"
    assert (await outcome(_tasks_export()))[0] == "already-imported"
    # The export's bookkeeping is no change.
    edited = _replaced(_tasks_export(), row, "Last edited time: March 6", "Last edited time: May 6")
    assert (await outcome(edited))[0] == "already-imported"
    done, detail = await outcome(_replaced(_tasks_export(), row, "Status: Open", "Status: Done"))
    assert done == "skipped" and "has changed since" in detail


@pytest.mark.anyio
async def test_a_database_page_waits_for_its_csv_the_loader_left_out(tmp_path: Path) -> None:
    """rc16 review (#880): a database CSV over the per-file cap was left out
    by the loader, its page was imported without the rows, and the readable
    CSV later only got "changed since"."""
    source = tmp_path / "export"
    (source / "People").mkdir(parents=True)
    (source / f"People {A}.md").write_text(f"# People\n\n[People](People%20{A}_all.csv)\n")
    (source / f"People {A}_all.csv").write_text("Name,Bio\r\n" + "Ada,Lead\r\n" * 40)
    (source / "People" / f"Ada {B}.md").write_text("# Ada\n\nBio: Lead\n")
    small = dataclasses.replace(CLI_LIMITS, max_item_bytes=200)

    report = await _preview(items_from_directory(source, limits=small), tmp_path / "a")
    reasons = {entry.source_path: entry.reason for entry in report.skipped}
    assert f"People {A}.md" not in {item.source_path for item in report.items}
    assert reasons[f"People {A}.md"] == (
        f"the page of the Notion database 'People', whose rows are in "
        f"'People {A}_all.csv', which cannot be read; not imported without its rows"
    )
    assert "over the per-file limit" in reasons[f"People {A}_all.csv"]

    report = await _preview(items_from_directory(source, limits=CLI_LIMITS), tmp_path / "b")
    page = next(item for item in report.items if item.source_path == f"People {A}.md")
    assert page.outcome == "created"


def _zipped(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


@pytest.mark.anyio
async def test_an_export_split_into_several_zips_imports_as_one(tmp_path: Path) -> None:
    """Issue #1386: the parts are one export, recognised without a source."""
    files = {
        path.relative_to(FIXTURE).as_posix(): path.read_bytes()
        for path in sorted(FIXTURE.rglob("*"))
        if path.is_file()
    }
    names = sorted(files)
    parts = {
        f"{EXPORT}-Part-{number}.zip": _zipped(
            {f"{EXPORT}/{name}": files[name] for name in names[number - 1 :: 2]}
        )
        for number in (1, 2)
    }
    upload = tmp_path / "export.zip"
    upload.write_bytes(_zipped(parts))
    declared: list[int] = []
    skipped = extract_zip(
        upload, tmp_path / "files", limits=CLI_LIMITS, budget=declared.append, guard=declared.append
    )
    assert declared
    assert [path.name for path in tmp_path.iterdir() if path.name.startswith(".parts")] == []

    split = items_from_directory(tmp_path / "files")
    split.skipped += skipped
    in_memory = items_from_zip(upload.read_bytes(), limits=CLI_LIMITS)
    assert [i.path for i in in_memory.items] == [i.path for i in split.items]

    whole = await _preview(items_from_directory(FIXTURE), tmp_path / "whole")
    report = await _preview(split, tmp_path / "split")
    assert [(i.permalink, i.outcome) for i in report.items] == [
        (i.permalink, i.outcome) for i in whole.items
    ]


def test_the_parts_of_a_split_export_share_the_limits(tmp_path: Path) -> None:
    page = b"# Page\n" + b"x" * 900
    upload = _zipped({f"Part-{n}.zip": _zipped({"same.md": page + b"%d" % n}) for n in (1, 2, 3)})
    limits = replace(CLI_LIMITS, max_total_bytes=4000)
    # A path that several parts have loses none of them.
    load = items_from_zip(upload, limits=limits)
    assert [item.path for item in load.items] == ["Part-2/same.md", "Part-3/same.md", "same.md"]
    with pytest.raises(ImportLimitError):
        items_from_zip(upload, limits=replace(limits, max_total_bytes=2000))
    with pytest.raises(ImportLimitError):
        items_from_zip(upload, limits=replace(limits, max_items=5))
    # Highly compressed parts: what they declare is not what they may take.
    bomb = _zipped({"Part-1.zip": _zipped({"a.txt": b"0" * 200_000})})
    with pytest.raises(ImportLimitError):
        items_from_zip(bomb, limits=limits)


def test_parts_of_one_name_in_several_folders_lose_no_file(tmp_path: Path) -> None:
    """Issue #1422: the name a file falls back to can be taken as well."""
    upload = tmp_path / "all.zip"
    folders = ("w", "x", "y", "z")
    upload.write_bytes(
        _zipped({f"{at}/P.zip": _zipped({"a.md": f"# {at}".encode()}) for at in folders})
    )
    expected = {"a.md": "# w", "P/a.md": "# x", "P-2/a.md": "# y", "P-3/a.md": "# z"}

    load = items_from_zip(upload, limits=CLI_LIMITS)
    assert {item.path: item.content.decode() for item in load.items} == expected
    out = tmp_path / "out"
    out.mkdir()
    assert extract_zip(upload, out, limits=CLI_LIMITS) == []
    assert {
        path.relative_to(out).as_posix(): path.read_text() for path in out.rglob("*.md")
    } == expected


@pytest.mark.anyio
async def test_a_zip_next_to_other_files_is_named_when_nothing_is_recognised(
    tmp_path: Path,
) -> None:
    load = items_from_zip(_zipped({"Part-1.zip": _zipped({"a.md": b"# A"}), "b.csv": b"1,2"}))
    with pytest.raises(NoSourceDetectedError, match="import that zip on its own") as raised:
        await _preview(load, tmp_path)
    assert "each zip in it on its own" in raised.value.text.render("en")
