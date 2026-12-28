"""Roam Research JSON import (``importers/roam_source.py``).

The golden fixture (``fixtures/import-roam/``) pins a whole graph; these
cases pin the single rules: references and anchors, what stays untouched,
times, and what is reported instead of imported.
"""

from __future__ import annotations

import json
import weakref
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

from palaia_hub.importers import ImportOptions, MappedNote, SkippedItem, SourceItem
from palaia_hub.importers.roam_source import SOURCE, _is_roam_export


def _block(uid: str, string: str, *children: dict[str, Any], **extra: Any) -> dict[str, Any]:
    block: dict[str, Any] = {"string": string, "uid": uid, **extra}
    if children:
        block["children"] = list(children)
    return block


def _page(title: str, uid: str, *children: dict[str, Any], **extra: Any) -> dict[str, Any]:
    page: dict[str, Any] = {
        "title": title,
        "uid": uid,
        "create-time": 1764577200000,
        "edit-time": 1764577260000,
        ":create/user": {":user/uid": "u1"},
        **extra,
    }
    if children:
        page["children"] = list(children)
    return page


def _item(*pages: dict[str, Any], path: str = "graph.json") -> SourceItem:
    return SourceItem(
        path, json.dumps(list(pages)).encode(), mtime=datetime(2030, 1, 1, tzinfo=UTC)
    )


def _notes(*pages: dict[str, Any]) -> dict[str, MappedNote]:
    out = SOURCE.map([_item(*pages)], ImportOptions())
    return {entry.title: entry for entry in out if isinstance(entry, MappedNote)}


def test_detection_wants_roam_shaped_json_only() -> None:
    assert SOURCE.detect([_item(_page("A", "aaaaaaaaa", _block("b1", "text")))]) == 100
    for text in ("{}", "[]", '[{"title": "x"}]', '[{"title": "x", "children": [{"text": "y"}]}]'):
        assert SOURCE.detect([SourceItem("other.json", text.encode())]) == 0, text
    assert SOURCE.detect([SourceItem("notes.md", b"[[A]]")]) == 0


def test_detection_holds_one_page_at_a_time() -> None:
    """Each page may be large, so they are not collected first."""
    held: list[weakref.ref[_Page]] = []

    def pages() -> Iterator[_Page]:
        for n in range(5):
            page = _Page(_page(f"P{n}", f"u{n}", _block(f"b{n}", "text")))
            held.append(weakref.ref(page))
            yield page
            del page
            assert sum(ref() is not None for ref in held) <= 1

    assert _is_roam_export(pages())


class _Page(dict[str, Any]):
    """A page that can be referred to weakly."""


def test_invalid_or_foreign_json_is_reported() -> None:
    out = list(
        SOURCE.map(
            [SourceItem("bad.json", b"[{"), SourceItem("other.json", b'{"pages": []}')],
            ImportOptions(),
        )
    )
    assert [(entry.source_path, type(entry)) for entry in out] == [
        ("bad.json", SkippedItem),
        ("other.json", SkippedItem),
    ]
    assert isinstance(out[0], SkippedItem) and "not valid JSON" in out[0].reason
    assert isinstance(out[1], SkippedItem) and "Export All" in out[1].reason


def test_block_reference_embeds_the_block_and_anchors_it() -> None:
    notes = _notes(
        _page("Source", "pSource01", _block("Abc-12345", "the fact"), _block("gh6_VrFIC", "other")),
        _page("Reader", "pReader01", _block("r1", "see ((Abc-12345)) and ((gh6_VrFIC))")),
    )
    source, reader = notes["Source"], notes["Reader"]
    # A uid that is a valid anchor id is kept; one with "_" is hashed (§5.4).
    assert "- the fact ^Abc-12345" in source.body
    other_anchor = next(line for line in source.body.split("\n") if line.startswith("- other ^"))
    anchor = other_anchor.rsplit("^", 1)[1]
    assert anchor.startswith("r") and len(anchor) == 13
    assert f"![[{source.permalink}#^Abc-12345]]" in reader.body
    assert f"![[{source.permalink}#^{anchor}]]" in reader.body


def test_unknown_references_and_code_stay_as_written() -> None:
    notes = _notes(
        _page("Target", "pTarget01", _block("t1", "here")),
        _page(
            "Page",
            "pPage0001",
            _block("p1", "missing ((nosuchblk)) and [[Nowhere]]"),
            _block("p2", "code `[[Target]] ((t1))` stays"),
            _block("p3", "```\n[[Target]]\n```"),
        ),
    )
    body = notes["Page"].body
    assert "- missing ((nosuchblk)) and [[Nowhere]]" in body
    assert "- code `[[Target]] ((t1))` stays" in body
    assert "  [[Target]]\n" in body
    assert "^t1" not in notes["Target"].body  # a reference inside code anchors nothing


def test_page_links_tags_and_aliases_point_at_imported_notes() -> None:
    notes = _notes(
        _page("Target Page", "pTarget01", _block("t1", "here")),
        _page("Empty", "pEmpty001"),
        _page(
            "Linker",
            "pLinker01",
            _block("l1", "[[Target Page]], #[[Target Page]], [alias]([[Target Page]]), [[Empty]]"),
        ),
    )
    target = notes["Target Page"].permalink
    assert notes["Linker"].body.rstrip("\n") == (
        f"- [[{target}|Target Page]], [[{target}|Target Page]], [[{target}|alias]], [[Empty]]"
    )


def test_bare_hashtags_are_page_links_too() -> None:
    notes = _notes(
        _page("Target", "pTarget01", _block("t1", "here")),
        _page("roam/css", "pRoamCss1", _block("c1", "styles")),
        _page(
            "Tagger",
            "pTagger01",
            _block("g1", "#Target, (#Target) #Elsewhere #roam/css #42 #.rm-hide a#b"),
            _block("g2", "[[Meeting #Target]] `#Target` {{query: #Target}}"),
        ),
    )
    target, css = notes["Target"].permalink, notes["roam/css"].permalink
    assert notes["Tagger"].body.rstrip("\n").split("\n") == [
        # A page the graph has links to its note, one it lacks stays a link
        # by title; a number, a CSS class and a "#" inside a word are no tags.
        f"- [[{target}|Target]], (#Target) [[Elsewhere]] [[{css}|roam/css]] #42 #.rm-hide a#b",
        # Inside a link, code or a component a "#" is the link's, the code's
        # or the query's own.
        "- [[Meeting #Target]] `#Target` {{query: #Target}}",
    ]


def test_a_referenced_heading_block_keeps_its_anchor_at_the_line_end() -> None:
    notes = _notes(
        _page(
            "Plan",
            "pPlan0001",
            _block("top", "Goals", heading=1),
            _block("p1", "Phase", _block("b1", "Section", heading=2), _block("p2", "step")),
        ),
        _page("Reader", "pReader01", _block("r1", "see ((b1)) and ((top))")),
    )
    plan = notes["Plan"]
    assert plan.body.rstrip("\n").split("\n") == [
        "# Goals ^top",
        "",
        "- Phase",
        "  - **Section** ^b1",
        "  - step",
    ]
    assert notes["Reader"].body.rstrip("\n") == (
        f"- see ![[{plan.permalink}#^b1]] and ![[{plan.permalink}#^top]]"
    )


def test_todo_done_attributes_and_inline_markup() -> None:
    notes = _notes(
        _page(
            "Tasks",
            "pTasks001",
            _block("a", "{{[[TODO]]}} open"),
            _block("b", "{{DONE}} closed"),
            _block("c", "Status:: draft"),
            _block("d", "2024:: not a category"),
            _block("e", "__soft__ and ^^marked^^"),
        )
    )
    assert notes["Tasks"].body.rstrip("\n").split("\n") == [
        "- [ ] open",
        "- [x] closed",
        "- [status] draft",
        "- 2024:: not a category",
        "- *soft* and ==marked==",
    ]


def test_block_tree_becomes_a_nested_list_and_headings_stay_headings() -> None:
    notes = _notes(
        _page(
            "Tree",
            "pTree0001",
            _block("h", "Section", _block("c1", "child", _block("g1", "grandchild")), heading=2),
            _block("x", "", _block("lifted", "child of an empty block")),
        )
    )
    assert notes["Tree"].body.rstrip("\n").split("\n") == [
        "## Section",
        "",
        "- child",
        "  - grandchild",
        "- child of an empty block",
    ]


def test_times_come_from_the_graph_never_from_the_file() -> None:
    notes = _notes(
        _page("Timed", "pTimed001", _block("b", "edited later", **{"edit-time": 1764663600000}))
    )
    timed = notes["Timed"]
    assert timed.created is not None and timed.updated is not None
    assert timed.created.value == "2025-12-01T08:20:00Z"
    assert timed.updated.value == "2025-12-02T08:20:00Z"  # the newest block edit


def test_empty_and_duplicate_pages_are_reported_not_dropped() -> None:
    out = list(
        SOURCE.map(
            [
                _item(
                    _page("Kept", "pKept0001", _block("k", "text")),
                    _page("Again", "pKept0001", _block("k2", "same uid")),
                    _page("Hollow", "pHollow01"),
                    {"uid": "no-title"},
                )
            ],
            ImportOptions(),
        )
    )
    notes = [entry for entry in out if isinstance(entry, MappedNote)]
    skips = [entry.reason for entry in out if isinstance(entry, SkippedItem)]
    assert [note.title for note in notes] == ["Kept"]
    assert any("'Hollow'" in reason for reason in skips)
    assert any(reason.startswith("2 entries without a page title") for reason in skips)
