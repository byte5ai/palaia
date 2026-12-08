"""Evernote ENEX import (``importers/evernote_source.py``).

The golden fixture (``fixtures/import-evernote/``) pins the whole mapping;
these cases pin what it cannot show on its own: hostile XML is refused
before anything is expanded, every attachment is reported, times come from
the note and never from the file, and identity survives a re-export.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from palaia_hub.cli import main
from palaia_hub.importers import ImportOptions, MappedNote, SkippedItem, SourceItem
from palaia_hub.importers.evernote_source import SOURCE, UnsafeXmlError, read_enex

FIXTURE = Path(__file__).parent.parent / "fixtures" / "import-evernote" / "source"

HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE en-export SYSTEM "http://xml.evernote.com/pub/evernote-export4.dtd">\n'
)


def _note(title: str, body: str, created: str = "20251103T090000Z", extra: str = "") -> str:
    return (
        f"<note><title>{title}</title><created>{created}</created>"
        f"<updated>20251104T101500Z</updated>{extra}"
        f'<content><![CDATA[<?xml version="1.0" encoding="UTF-8" standalone="no"?>'
        f'<!DOCTYPE en-note SYSTEM "http://xml.evernote.com/pub/enml2.dtd">'
        f"<en-note>{body}</en-note>]]></content></note>"
    )


def _enex(*notes: str, head: str = HEAD) -> bytes:
    return (
        head + '<en-export export-date="20251110T080000Z" application="Evernote" '
        'version="10.68.2">' + "".join(notes) + "</en-export>"
    ).encode()


def _map(*items: SourceItem) -> list[MappedNote | SkippedItem]:
    return list(SOURCE.map(list(items), ImportOptions()))


# ------------------------------------------------------------ safe XML

BILLION_LAUGHS = (
    '<?xml version="1.0"?>\n<!DOCTYPE en-export [\n<!ENTITY a "aaaaaaaaaa">\n'
    '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">\n'
    '<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">\n]>\n'
    "<en-export><note><title>&c;</title><content/></note></en-export>"
)
EXTERNAL_ENTITY = (
    '<?xml version="1.0"?>\n<!DOCTYPE en-export [<!ENTITY secret SYSTEM "file:///etc/hostname">]>\n'
    "<en-export><note><title>&secret;</title><content/></note></en-export>"
)
PARAMETER_ENTITY = (
    '<?xml version="1.0"?>\n<!DOCTYPE en-export [<!ENTITY % remote SYSTEM '
    '"http://example.invalid/evil.dtd"> %remote;]>\n<en-export/>'
)
INTERNAL_SUBSET_ONLY = (
    '<?xml version="1.0"?>\n<!DOCTYPE en-export [<!ELEMENT en-export ANY>]>\n<en-export/>'
)


@pytest.mark.parametrize(
    "document",
    [BILLION_LAUGHS, EXTERNAL_ENTITY, PARAMETER_ENTITY, INTERNAL_SUBSET_ONLY],
    ids=["entity-expansion", "external-entity", "parameter-entity", "internal-subset"],
)
def test_a_dtd_subset_or_entity_is_refused_before_anything_expands(document: str) -> None:
    with pytest.raises(UnsafeXmlError):
        read_enex(document.encode())
    [skipped] = _map(SourceItem("evil.enex", document.encode()))
    assert isinstance(skipped, SkippedItem)
    assert skipped.reason.startswith("refused:")
    assert "export the notebook from Evernote again" in skipped.reason


def test_the_doctype_evernote_writes_is_accepted_and_never_fetched() -> None:
    # The SYSTEM id points at evernote.com; the reader must not resolve it
    # (no network in tests: a fetch attempt would fail this case).
    export = read_enex(_enex(_note("Hello", "<div>hi</div>")))
    assert [note.title for note in export.notes] == ["Hello"]
    assert (export.application, export.version) == ("Evernote", "10.68.2")


def test_unreadable_and_empty_exports_are_reported_per_file() -> None:
    items = [
        SourceItem("broken.enex", b"<en-export><note><title>x</title>"),
        SourceItem("other.enex", b"<?xml version='1.0'?><html/>"),
        SourceItem("empty.enex", _enex()),
        SourceItem("good.enex", _enex(_note("Kept", "<div>text</div>"))),
    ]
    out = _map(*items)
    reasons = {entry.source_path: entry.reason for entry in out if isinstance(entry, SkippedItem)}
    assert reasons["broken.enex"].startswith("not a readable ENEX export")
    assert reasons["other.enex"].startswith("not a readable ENEX export")
    assert reasons["empty.enex"] == "the ENEX file holds no notes"
    assert [entry.title for entry in out if isinstance(entry, MappedNote)] == ["Kept"]


# ------------------------------------------------------------ detection


def test_detects_enex_by_its_root_element_only() -> None:
    enex = SourceItem("Work.enex", _enex(_note("A", "<div>a</div>")))
    renamed_markdown = SourceItem("notes.enex", b"# not an export\n")
    assert SOURCE.detect([enex]) == 100
    assert SOURCE.detect([renamed_markdown]) == 0
    assert SOURCE.wants("Work.enex") and SOURCE.wants("dir/x.ENEX")
    assert not SOURCE.wants("Work.md")


# ------------------------------------------------------------ attachments


def test_every_attachment_is_named_in_the_note_and_reported() -> None:
    resource = (
        "<resource><data encoding='base64'>aGVsbG8=</data><mime>application/pdf</mime>"
        "<resource-attributes><file-name>{name}</file-name></resource-attributes></resource>"
    )
    md5_hello = "5d41402abc4b2a76b9719d911017c592"
    body = f'<div>see <en-media hash="{md5_hello}" type="application/pdf"/></div>'
    extra = resource.format(name="spec.pdf") + resource.format(name="unused.pdf")
    out = _map(SourceItem("n.enex", _enex(_note("Docs", body, extra=extra))))
    notes = [entry for entry in out if isinstance(entry, MappedNote)]
    skips = [entry for entry in out if isinstance(entry, SkippedItem)]
    assert len(notes) == 1
    assert "see (attachment not imported: spec.pdf, application/pdf, 5 bytes)" in notes[0].body
    assert "- (attachment not imported: unused.pdf, application/pdf, 5 bytes)" in notes[0].body
    assert [skip.source_path for skip in skips] == [
        "n.enex#Docs/spec.pdf",
        "n.enex#Docs/unused.pdf",
    ]
    assert all("does not import attachments" in skip.reason for skip in skips)


# ------------------------------------------------------------ times and identity


def test_times_come_from_the_note_never_from_the_file() -> None:
    late = datetime(2030, 1, 1, tzinfo=UTC)
    item = SourceItem("t.enex", _enex(_note("Timed", "<div>x</div>")), mtime=late)
    [note] = _map(item)
    assert isinstance(note, MappedNote)
    assert note.created is not None and note.updated is not None
    assert (note.created.value, note.created.origin) == ("2025-11-03T09:00:00Z", "tool:created")
    assert (note.updated.value, note.updated.origin) == ("2025-11-04T10:15:00Z", "tool:updated")


def test_a_note_without_times_gets_none_instead_of_the_file_time() -> None:
    document = _enex(
        "<note><title>Undated</title><content><![CDATA[<en-note>x</en-note>]]></content></note>"
    )
    [note] = _map(SourceItem("u.enex", document, mtime=datetime(2030, 1, 1, tzinfo=UTC)))
    assert isinstance(note, MappedNote)
    assert (note.created, note.updated) == (None, None)


def test_identity_survives_an_edit_and_separates_equal_titles() -> None:
    first = _map(SourceItem("w.enex", _enex(_note("Same", "<div>v1</div>"))))
    edited = _map(SourceItem("w.enex", _enex(_note("Same", "<div>v2, edited</div>"))))
    twins = _map(
        SourceItem(
            "w.enex",
            _enex(
                _note("Same", "<div>one</div>"),
                _note("Same", "<div>two</div>", created="20251105T090000Z"),
            ),
        )
    )
    assert isinstance(first[0], MappedNote) and isinstance(edited[0], MappedNote)
    assert first[0].permalink == edited[0].permalink
    permalinks = {entry.permalink for entry in twins if isinstance(entry, MappedNote)}
    assert len(permalinks) == 2


def test_note_links_resolve_only_to_a_unique_title() -> None:
    link = '<a href="evernote:///view/1/s1/a/a/">{}</a>'
    document = _enex(
        _note("Hub", "<div>" + link.format("Target") + " " + link.format("Twin") + "</div>"),
        _note("Target", "<div>t</div>"),
        _note("Twin", "<div>1</div>", created="20251101T000000Z"),
        _note("Twin", "<div>2</div>", created="20251102T000000Z"),
    )
    notes = [
        entry for entry in _map(SourceItem("l.enex", document)) if isinstance(entry, MappedNote)
    ]
    hub = next(note for note in notes if note.title == "Hub")
    target = next(note for note in notes if note.title == "Target")
    assert f"[[{target.permalink}|Target]]" in hub.body
    assert "[Twin](evernote:///view/1/s1/a/a/)" in hub.body


# ------------------------------------------------------------ CLI


def test_cli_imports_one_enex_file_and_a_rerun_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    vault = tmp_path / "vault"
    enex = FIXTURE / "Work.enex"
    main(["import", "auto", str(enex), "--vault", str(vault), "--json"])
    first = json.loads(capsys.readouterr().out)
    assert (first["source"], first["detected"], first["created"]) == ("evernote", True, 4)
    assert first["unmappable"] == 2  # the two attachments
    main(["import", "evernote", str(enex), "--vault", str(vault), "--json"])
    second = json.loads(capsys.readouterr().out)
    assert (second["created"], second["already_imported"]) == (0, 4)
