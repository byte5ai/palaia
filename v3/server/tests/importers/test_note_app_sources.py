"""Joplin JEX/RAW, Bear backups, Apple Notes and Logseq DB mirrors (#743).

The golden fixtures (``fixtures/import-joplin-jex``, ``import-bear``,
``import-apple-notes``, ``import-logseq-mirror``) pin whole exports; these
cases pin the single rules: what is reported instead of imported, how
links and tags are read, and that a note keeps its identity when it is
renamed or moved in the app.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.importers import ImportOptions, MappedNote, SkippedItem, SourceItem
from palaia_hub.importers.apple_notes_source import FORMAT as APPLE_FORMAT
from palaia_hub.importers.apple_notes_source import SOURCE as APPLE
from palaia_hub.importers.apple_notes_source import VERSIONS as APPLE_VERSIONS
from palaia_hub.importers.bear_source import SOURCE as BEAR
from palaia_hub.importers.bear_source import bear_tags
from palaia_hub.importers.guide import migration_guide
from palaia_hub.importers.items import items_from_directory, items_from_zip
from palaia_hub.importers.joplin_jex_source import SOURCE as JEX
from palaia_hub.importers.joplin_jex_source import parse_item
from palaia_hub.importers.logseq_source import SOURCE as LOGSEQ
from palaia_hub.importers.registry import detect_source

FIXTURES = Path(__file__).parent.parent / "fixtures"
V3 = Path(__file__).resolve().parents[3]


def _map(source: Any, items: list[SourceItem]) -> tuple[list[MappedNote], list[SkippedItem]]:
    out = list(source.map(items, ImportOptions()))
    return (
        [entry for entry in out if isinstance(entry, MappedNote)],
        [entry for entry in out if isinstance(entry, SkippedItem)],
    )


# ------------------------------------------------------------------ Joplin


def _joplin(item_id: str, title: str, body: str, **props: str) -> SourceItem:
    fields = {
        "id": item_id,
        "parent_id": "",
        "created_time": "2026-01-02T03:04:05.000Z",
        "updated_time": "2026-01-03T03:04:05.000Z",
        "user_created_time": "2026-01-02T03:04:05.000Z",
        "user_updated_time": "2026-01-03T03:04:05.000Z",
        "markup_language": "1",
        "encryption_applied": "0",
        "deleted_time": "0",
        "is_conflict": "0",
        "type_": "1",
    }
    fields.update(props)
    meta = "\n".join(f"{key}: {value}" for key, value in fields.items())
    text = f"{title}\n\n{body}\n\n{meta}" if body else f"{title}\n\n{meta}"
    return SourceItem(f"{item_id}.md", text.encode())


def _folder(item_id: str, title: str, parent: str = "") -> SourceItem:
    return SourceItem(
        f"{item_id}.md", f"{title}\n\nid: {item_id}\nparent_id: {parent}\ntype_: 2".encode()
    )


A, B, C, F1, F2 = ("a" * 32, "b" * 32, "c" * 32, "1" * 32, "2" * 32)


def test_joplin_item_split_follows_joplins_unserialize() -> None:
    item = parse_item("x.md", "Title\n\nline one\n\nline two\n\nid: " + A + "\ntype_: 1\n")
    assert item is not None
    assert (item.title, item.body, item.id, item.type) == ("Title", "line one\n\nline two", A, 1)
    assert parse_item("x.md", "# Just Markdown\n\ntext\n") is None
    assert parse_item("x.md", "Title\n\nid: " + A + "\n") is None  # no type_


def test_joplin_detection_needs_its_item_files() -> None:
    assert JEX.detect([_joplin(A, "Note", "Body")]) == 100
    assert JEX.detect([SourceItem("Note.md", b"---\ntitle: Note\n---\nBody")]) == 0
    real = items_from_directory(FIXTURES / "import-joplin-jex" / "source").items
    assert detect_source(real).name == "joplin-jex"


def test_joplin_notes_it_cannot_read_are_reported_with_a_reason() -> None:
    notes, skipped = _map(
        JEX,
        [
            _joplin(A, "Secret", "", encryption_applied="1", encryption_cipher_text="xyz"),
            _joplin(B, "Binned", "gone", deleted_time="1797015896830"),
            _joplin(C, "Conflict", "copy", is_conflict="1"),
        ],
    )
    assert notes == []
    reasons = {entry.source_path: entry.reason for entry in skipped}
    assert "end-to-end encryption" in reasons[f"{A}.md"]
    assert "trash" in reasons[f"{B}.md"]
    assert "conflict" in reasons[f"{C}.md"]


def test_joplin_note_links_resolve_and_code_stays_as_written() -> None:
    body = f"See [the other](:/{B}) and `[code](:/{B})` and [gone](:/{C})."
    notes, _ = _map(JEX, [_joplin(A, "First", body), _joplin(B, "Second", "text")])
    first = next(note for note in notes if note.title == "First")
    second = next(note for note in notes if note.title == "Second")
    assert f"[[{second.permalink}|the other]]" in first.body
    assert f"`[code](:/{B})`" in first.body
    assert f"[gone](:/{C})" in first.body


def test_joplin_html_pictures_name_their_resource() -> None:
    html = f'<p>Chart: <img alt="c" src=":/{C}"> and <img src="https://example.org/x.png"></p>'
    notes, _ = _map(
        JEX,
        [
            _joplin(A, "Page", html, markup_language="2"),
            _joplin(C, "chart.png", "", type_="4", mime="image/png"),
        ],
    )
    assert "(attachment not imported: chart.png, image/png)" in notes[0].body


def test_a_joplin_note_moved_to_another_notebook_keeps_its_identity() -> None:
    before, _ = _map(JEX, [_folder(F1, "Inbox"), _joplin(A, "Plan", "x", parent_id=F1)])
    after, _ = _map(JEX, [_folder(F2, "Projects"), _joplin(A, "Plan renamed", "x", parent_id=F2)])
    assert before[0].permalink.startswith("imported/joplin-jex/inbox/plan-")
    assert after[0].permalink.startswith("imported/joplin-jex/projects/plan-renamed-")
    assert before[0].identity == after[0].identity


def test_joplin_takes_the_times_the_user_sees_not_the_sync_times() -> None:
    notes, _ = _map(
        JEX,
        [
            _joplin(
                A,
                "Old",
                "x",
                user_created_time="2020-05-06T07:08:09.000Z",
                created_time="2026-01-02T03:04:05.000Z",
            )
        ],
    )
    assert notes[0].created is not None
    assert notes[0].created.value == "2020-05-06T07:08:09Z"


# -------------------------------------------------------------------- Bear


@pytest.mark.parametrize(
    ("text", "tags"),
    [
        ("Plain #tag and #nested/deep/tag.", ["tag", "nested/deep/tag"]),
        ("Bear's #two words# form", ["two-words"]),
        ("#中文，标签 and #bad!tag", ["中文", "bad"]),
        ("Not tags: #2024, #00ff00, `#code`, \\#escaped, a#b", []),
        ("A word like #facade is a tag", ["facade"]),
        ("```\n#fenced\n```\n#after", ["after"]),
        ("# Heading is no tag", []),
    ],
)
def test_bear_reads_its_own_tag_forms(text: str, tags: list[str]) -> None:
    assert bear_tags(text) == tags


def _bear_item(bundle: str, rest: str, content: str | bytes) -> SourceItem:
    data = content.encode() if isinstance(content, str) else content
    return SourceItem(f"{bundle}.textbundle/{rest}", data)


def _bear_info(uid: str, **extra: Any) -> str:
    meta = {
        "uniqueIdentifier": uid,
        "creationDate": "2026-01-02T03:04:05Z",
        "modificationDate": "2026-02-03T04:05:06Z",
        "archived": 0,
        "trashed": 0,
        "pinned": 0,
        **extra,
    }
    return json.dumps({"net.shinyfrog.bear": meta, "type": "net.daringfireball.markdown"})


def test_bear_detection_needs_bears_metadata() -> None:
    assert BEAR.detect([_bear_item("N", "info.json", _bear_info("ID-1"))]) == 100
    plain = json.dumps({"type": "net.daringfireball.markdown", "version": 2})
    assert BEAR.detect([_bear_item("N", "info.json", plain)]) == 0
    assert BEAR.detect([SourceItem("Note.md", b"# Note\n#tag")]) == 0


def test_bear_links_by_id_and_title_resolve() -> None:
    items = [
        _bear_item(
            "One",
            "text.md",
            "# One\nSee [two](bear://x-callback-url/open-note?id=ID-2), "
            "[again](bear://x-callback-url/open-note?title=Two&id=ID-2&new_window=yes)\n"
            '![](assets/a.png)  <!-- {"width":200} -->',
        ),
        _bear_item("One", "info.json", _bear_info("ID-1")),
        _bear_item("Two", "text.md", "# Two\nBack to [[One]]"),
        _bear_item("Two", "info.json", _bear_info("ID-2")),
    ]
    notes, _ = _map(BEAR, items)
    one = next(note for note in notes if note.title == "One")
    two = next(note for note in notes if note.title == "Two")
    assert f"[[{two.permalink}|two]]" in one.body
    assert f"[[{two.permalink}|again]]" in one.body
    assert "(attachment not imported: a.png)\n" in one.body
    assert f"[[{one.permalink}|One]]" in two.body


def test_a_bear_backup_zip_imports_like_its_folder(tmp_path: Path) -> None:
    source = FIXTURES / "import-bear" / "source"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in sorted(source.rglob("*")):
            if path.is_file():
                name = path.relative_to(source).as_posix()
                archive.write(path, f"Bear Notes 2026-12-11 at 10.00.bear2bk/{name}")
    backup = tmp_path / "Bear Notes 2026-12-11 at 10.00.bear2bk"
    backup.write_bytes(buffer.getvalue())
    zipped = items_from_zip(backup).items
    folder = items_from_directory(source).items
    assert detect_source(zipped).name == "bear"
    assert [note.permalink for note in _map(BEAR, zipped)[0]] == [
        note.permalink for note in _map(BEAR, folder)[0]
    ]


def test_a_renamed_bear_note_keeps_its_identity() -> None:
    before, _ = _map(
        BEAR,
        [_bear_item("A", "text.md", "# A\nx"), _bear_item("A", "info.json", _bear_info("ID-9"))],
    )
    after, _ = _map(
        BEAR,
        [_bear_item("B", "text.md", "# B\nx"), _bear_item("B", "info.json", _bear_info("ID-9"))],
    )
    assert before[0].identity == after[0].identity
    assert before[0].permalink != after[0].permalink


def test_locked_and_trashed_bear_notes_are_reported() -> None:
    notes, skipped = _map(
        BEAR,
        [
            _bear_item("L", "text.md", ""),
            _bear_item("L", "info.json", _bear_info("ID-L", encrypted=1)),
            _bear_item("T", "text.md", "# T\nx"),
            _bear_item("T", "info.json", _bear_info("ID-T", trashed=1)),
        ],
    )
    assert notes == []
    reasons = {entry.source_path: entry.reason for entry in skipped}
    assert "locked" in reasons["L.textbundle"]
    assert "trash" in reasons["T.textbundle"]


# ------------------------------------------------------------ Apple Notes


def _apple(name: str, **fields: Any) -> SourceItem:
    record = {
        "format": "palaia-apple-notes",
        "version": 1,
        "id": "x-coredata://STORE/ICNote/p1",
        "title": "Note",
        "account": "iCloud",
        "folder": ["Notes"],
        "created": "2026-01-02T03:04:05.000Z",
        "modified": "2026-01-03T03:04:05.000Z",
        "locked": False,
        "html": "<div><h1>Note</h1></div><div>text</div>",
        "attachments": [],
        **fields,
    }
    return SourceItem(f"notes/iCloud/Notes/{name}.json", json.dumps(record, indent=2).encode())


def test_apple_notes_detection_needs_the_export_scripts_format() -> None:
    assert APPLE.detect([_apple("Note p1")]) == 100
    assert APPLE.detect([SourceItem("notes.json", b'{"notes": []}')]) == 0


def test_locked_and_newer_apple_notes_are_reported() -> None:
    notes, skipped = _map(
        APPLE,
        [
            _apple("Locked p2", id="x-coredata://STORE/ICNote/p2", locked=True, html=None),
            _apple("Future p3", id="x-coredata://STORE/ICNote/p3", version=2),
        ],
    )
    assert notes == []
    reasons = {entry.source_path.rsplit("/", 1)[-1]: entry.reason for entry in skipped}
    assert "locked" in reasons["Locked p2.json"]
    assert "newer palaia Apple Notes export (version 2)" in reasons["Future p3.json"]


def test_apple_notes_body_and_pictures() -> None:
    notes, _ = _map(
        APPLE,
        [
            _apple(
                "Note p1",
                html='<div><b>Title</b></div><div><img src="attachments/p1/image-1.png"></div>',
                attachments=[{"name": "Scan.pdf"}],
            )
        ],
    )
    body = notes[0].body
    assert "**Title**" in body
    assert "(attachment not imported: image-1.png)" in body
    assert "- (attachment not imported: Scan.pdf)" in body


def test_an_apple_note_moved_to_another_folder_keeps_its_identity() -> None:
    before, _ = _map(APPLE, [_apple("Note p1")])
    after, _ = _map(APPLE, [_apple("Note p1", folder=["Work"], title="Renamed")])
    assert before[0].identity == after[0].identity
    assert after[0].permalink.startswith("imported/apple-notes/icloud/work/renamed-")


_SCRIPT_URL_RE = re.compile(
    r"https://raw\.githubusercontent\.com/byte5ai/palaia/main/(?P<path>v3/clients/apple-notes/[\w.-]+\.js)"
)


def test_the_guide_fetches_the_export_script_this_importer_reads() -> None:
    """The guide and the mapping doc send the user to one script in this
    repository, and that script writes the format and version this source
    reads (a moved or renamed file, or a version bump on one side, fails)."""
    guide = migration_guide()
    found = {m.group("path") for m in _SCRIPT_URL_RE.finditer(guide)}
    assert len(found) == 1, found
    (path,) = found
    docs = (V3 / "docs" / "import-mappings.md").read_text(encoding="utf-8")
    assert path in {m.group("path") for m in _SCRIPT_URL_RE.finditer(docs)}
    script = (V3.parent / path).read_text(encoding="utf-8")
    assert f"format: '{APPLE_FORMAT}'" in script
    written = {int(v) for v in re.findall(r"^\s*version: (\d+),$", script, re.MULTILINE)}
    assert written and written <= APPLE_VERSIONS, written


# ------------------------------------------------------- Logseq DB mirror


PAGE_ID = "6750a1b2-0c3d-4e5f-8a9b-1c2d3e4f5a60"


def _mirror(prefix: str, page: str = "Plan", page_id: str = PAGE_ID) -> list[SourceItem]:
    return [
        SourceItem(f"{prefix}.index.edn", b"{}"),
        SourceItem(
            f"{prefix}pages/{page}.md",
            f"id:: {page_id}\n* tags:: [[work]]\n\n- first block #idea\n".encode(),
        ),
    ]


def test_a_logseq_mirror_is_detected_by_its_index_and_page_ids() -> None:
    assert LOGSEQ.detect(_mirror("")) == 95
    assert LOGSEQ.detect(_mirror("mirror/markdown/")) == 95
    without_index = [_mirror("")[1]]
    assert LOGSEQ.detect(without_index) == 0
    no_ids = [SourceItem(".index.edn", b"{}"), SourceItem("pages/P.md", b"- block\n")]
    assert LOGSEQ.detect(no_ids) == 0


def test_a_logseq_mirror_reads_the_same_from_the_graph_folder() -> None:
    inside, _ = _map(LOGSEQ, _mirror(""))
    graph, _ = _map(LOGSEQ, _mirror("mirror/markdown/"))
    assert [note.permalink for note in inside] == [note.permalink for note in graph]
    note = inside[0]
    assert note.frontmatter["tags"] == ["work", "idea"]
    assert "id::" not in note.body


def test_a_page_renamed_in_logseq_keeps_its_note() -> None:
    before, _ = _map(LOGSEQ, _mirror("", page="Plan"))
    after, _ = _map(LOGSEQ, _mirror("", page="Release plan"))
    assert before[0].identity == after[0].identity
    other, _ = _map(LOGSEQ, _mirror("", page="Plan", page_id=PAGE_ID[:-1] + "1"))
    assert other[0].identity != before[0].identity


def _mirror_page(name: str, body: str, page_id: str) -> SourceItem:
    return SourceItem(f"pages/{name}.md", f"id:: {page_id}\n\n{body}\n".encode())


def test_a_reference_finds_the_mirror_page_logseq_renamed_for_its_file() -> None:
    """rc16 review (#906): the mirror writes ``Projects/Orion`` as
    ``Projects_Orion.md``; ``[[Projects/Orion]]`` stayed unresolved."""
    items = [
        SourceItem(".index.edn", b"{}"),
        _mirror_page("Projects_Orion", "- the plan", PAGE_ID),
        _mirror_page("Notes", "- see [[Projects/Orion]] and [[Why?]]", PAGE_ID[:-1] + "1"),
        _mirror_page("Why_", "- because", PAGE_ID[:-1] + "2"),
    ]
    notes, _ = _map(LOGSEQ, items)
    by_title = {note.title: note for note in notes}
    body = by_title["Notes"].body
    assert f"[[{by_title['Projects_Orion'].permalink}|Projects/Orion]]" in body
    assert f"[[{by_title['Why_'].permalink}|Why?]]" in body


def test_a_mirror_file_name_two_titles_share_leaves_the_reference_as_written() -> None:
    items = [
        SourceItem(".index.edn", b"{}"),
        _mirror_page("Projects_Orion", "- one", PAGE_ID),
        _mirror_page("Projects_Orion (2)", "- other", PAGE_ID[:-1] + "2"),
        _mirror_page("Notes", "- see [[Projects/Orion]]", PAGE_ID[:-1] + "1"),
    ]
    notes, _ = _map(LOGSEQ, items)
    body = next(note for note in notes if note.title == "Notes").body
    assert "[[Projects/Orion]]" in body
