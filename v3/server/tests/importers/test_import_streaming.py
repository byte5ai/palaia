"""Large imports (issue #782): batch commits, streamed ENEX files and the
job's zip staging.

- ``VaultEngine.create_notes`` writes a batch as ONE commit and reports a
  refused note in its place without losing the rest;
- an ``.enex`` over the per-file cap is a file-backed item, read one
  ``<note>`` at a time, so memory stays bounded however large the file;
- ``extract_zip`` unpacks to disk under exactly the rules of
  ``items_from_zip``.
"""

from __future__ import annotations

import base64
import hashlib
import io
import zipfile
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from peak_probe import measure_peak

from palaia_hub.importers import ImportOptions, ImportService
from palaia_hub.importers.evernote_source import iter_enex
from palaia_hub.importers.items import (
    CLI_LIMITS,
    ImportLimitError,
    ImportLimits,
    extract_zip,
    items_from_directory,
    items_from_zip,
)
from palaia_hub.vault import NewNote, VaultEngine
from palaia_hub.vault.errors import VaultError
from palaia_hub.vault.models import ENGINE

_MIB = 1024 * 1024


async def _engine(root: Path) -> VaultEngine:
    engine = VaultEngine(root, "t")
    await engine.open(purpose="streaming test vault")
    return engine


# ------------------------------------------------------------ batch commits


@pytest.mark.anyio
async def test_a_batch_ends_at_its_byte_budget_before_its_note_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A batch holds at most BATCH_BYTES of note text: large notes are
    written in more, smaller batches instead of BATCH_SIZE of them at once."""
    from palaia_hub.importers import runner

    monkeypatch.setattr(runner, "BATCH_BYTES", 1000)
    export = tmp_path / "export"
    export.mkdir()
    for index in range(6):
        (export / f"note {index}.md").write_text(f"# Note {index}\n\n" + "a" * 600 + "\n")
    engine = await _engine(tmp_path / "vault")

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    report = await ImportService(engine_for, limits=CLI_LIMITS).run(
        items_from_directory(export, limits=CLI_LIMITS),
        source="auto",
        vault="t",
        options=ImportOptions(),
        origin="export",
        dry_run=False,
        workdir=tmp_path / "work",
    )

    assert [item.outcome for item in report.items] == ["created"] * 6
    assert len({item.commit for item in report.items}) == 3


@pytest.mark.anyio
async def test_a_batch_is_one_commit_and_a_refused_note_keeps_its_place(tmp_path: Path) -> None:
    engine = await _engine(tmp_path / "vault")
    await engine.write_note("notes/taken.md", body="# Taken\n", title="Taken", must_create=True)
    before = len(engine.git.log(None, limit=1000))

    results = await engine.create_notes(
        [
            NewNote(path="notes/a.md", body="# A\n", title="A"),
            NewNote(path="notes/taken.md", body="# Again\n", title="Taken"),
            NewNote(path="notes/b.md", body="# B\n", title="B"),
        ],
        summary="import a batch",
    )

    first, refused, last = results
    assert isinstance(refused, VaultError)
    assert not isinstance(first, VaultError) and not isinstance(last, VaultError)
    assert first.commit and first.commit == last.commit
    assert len(engine.git.log(None, limit=1000)) == before + 1
    assert (tmp_path / "vault" / "notes" / "taken.md").read_text().count("Again") == 0
    assert {"notes/a.md", "notes/b.md"} <= set(engine.catalog)


@pytest.mark.anyio
async def test_a_batch_written_but_not_committed_is_committed_on_resume(tmp_path: Path) -> None:
    engine = await _engine(tmp_path / "vault")
    (tmp_path / "vault" / "notes").mkdir()
    (tmp_path / "vault" / "notes" / "left.md").write_text("# Left\n", encoding="utf-8")
    head = engine.git.head()

    sha = await engine.commit_paths_if_dirty(
        ["notes/left.md", "notes/never.md"], attribution=ENGINE, summary="resume"
    )

    assert sha and engine.git.head() != head
    assert (
        await engine.commit_paths_if_dirty(["notes/left.md"], attribution=ENGINE, summary="resume")
        is None
    )


# ------------------------------------------------------------------- ENEX


def _write_enex(path: Path, notes: int, attachment_bytes: int) -> None:
    """An Evernote export of ``notes`` notes, each with one attachment of
    ``attachment_bytes`` (base64 in the file, as Evernote writes it)."""
    blob = base64.encodebytes(bytes(range(256)) * (attachment_bytes // 256)).decode("ascii")
    with path.open("w", encoding="utf-8") as out:
        out.write(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE en-export SYSTEM "http://xml.evernote.com/pub/evernote-export4.dtd">\n'
            '<en-export export-date="20261201T120000Z" application="Evernote" version="10">\n'
        )
        for n in range(notes):
            out.write(
                f"<note><title>Note {n}</title>"
                f"<created>20260101T0{n % 10}0000Z</created>"
                '<content><![CDATA[<?xml version="1.0" encoding="UTF-8"?>'
                '<!DOCTYPE en-note SYSTEM "http://xml.evernote.com/pub/enml2.dtd">'
                f"<en-note><div>Body of note {n}.</div></en-note>]]></content>"
                '<resource><data encoding="base64">'
            )
            out.write(blob)
            out.write(
                "</data><mime>application/octet-stream</mime>"
                f"<resource-attributes><file-name>a{n}.bin</file-name></resource-attributes>"
                "</resource></note>\n"
            )
        out.write("</en-export>\n")


def test_iter_enex_reads_note_by_note_and_digests_attachments(tmp_path: Path) -> None:
    path = tmp_path / "book.enex"
    _write_enex(path, notes=3, attachment_bytes=4096)
    data = bytes(range(256)) * 16

    with path.open("rb") as handle:
        notes = list(iter_enex(handle))

    assert [note.title for note in notes] == ["Note 0", "Note 1", "Note 2"]
    [resource] = notes[0].resources
    assert (resource.size, resource.md5) == (len(data), hashlib.md5(data).hexdigest())


async def _large_enex_probe(root: str) -> Callable[[], Awaitable[list[str]]]:
    """Runs in the measuring process (see ``peak_probe``): the import of the
    staged ENEX is the part to measure; the outcome of every item goes back."""
    base = Path(root)
    export = base / "export"
    load = items_from_directory(export, limits=CLI_LIMITS)
    engine = await _engine(base / "vault")

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    async def run() -> list[str]:
        report = await ImportService(engine_for, limits=CLI_LIMITS).run(
            load,
            source="evernote",
            vault="t",
            options=ImportOptions(),
            origin="Big book.enex",
            dry_run=False,
            workdir=base / "work",
        )
        return [item.outcome for item in report.items]

    return run


def test_a_large_enex_imports_with_bounded_memory(tmp_path: Path) -> None:
    """A 40 MB export (2.5x the per-file cap) with 1 MB attachments: the
    import's peak Python allocation stays far below the file's size, and
    every note lands. Measured in a process of its own, so no other thread
    of the test process counts toward the peak."""
    export = tmp_path / "export"
    export.mkdir()
    path = export / "Big book.enex"
    _write_enex(path, notes=30, attachment_bytes=_MIB)
    size = path.stat().st_size
    assert size > CLI_LIMITS.max_item_bytes

    load = items_from_directory(export, limits=CLI_LIMITS)
    [item] = load.items
    assert item.file == path and item.content == b"" and item.size == size
    del load

    peak, outcomes = measure_peak(_large_enex_probe, str(tmp_path))

    assert outcomes == ["created"] * 30
    assert peak < size / 4, f"peak {peak} bytes for a {size}-byte file"


def test_an_enex_over_the_stream_cap_is_reported_not_read(tmp_path: Path) -> None:
    path = tmp_path / "book.enex"
    _write_enex(path, notes=2, attachment_bytes=64 * 1024)
    limits = ImportLimits(
        max_items=10, max_item_bytes=1024, max_total_bytes=10 * _MIB, max_stream_bytes=2048
    )

    load = items_from_directory(tmp_path, limits=limits)

    assert load.items == []
    [skipped] = load.skipped
    assert skipped.source_path == "book.enex"


# -------------------------------------------------------------- zip staging


def _zip(entries: dict[str, bytes], *, symlink: str | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.create_system = 3
            info.external_attr = 0o120777 << 16
            archive.writestr(info, "/etc/passwd")
    return buffer.getvalue()


def test_extract_zip_follows_the_rules_of_items_from_zip(tmp_path: Path) -> None:
    data = _zip(
        {
            "export/notes/a.md": b"# A\n",
            "export/notes/b.md": b"# B\n",
            "export/../../evil.md": b"# Evil\n",
            "export/photo.png": b"\x89PNG",
        },
        symlink="export/link.md",
    )
    source = tmp_path / "upload.zip"
    source.write_bytes(data)
    dest = tmp_path / "files"

    skipped = extract_zip(source, dest, limits=CLI_LIMITS)

    in_memory = items_from_zip(data, limits=CLI_LIMITS)
    staged = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
    assert staged == sorted(item.path for item in in_memory.items) == ["notes/a.md", "notes/b.md"]
    assert sorted(s.source_path for s in skipped) == sorted(
        s.source_path for s in in_memory.skipped
    )
    assert not (tmp_path / "evil.md").exists()


def test_extract_zip_refuses_more_files_than_the_cap(tmp_path: Path) -> None:
    source = tmp_path / "upload.zip"
    source.write_bytes(_zip({f"n{i}.md": b"# N\n" for i in range(5)}))
    limits = ImportLimits(max_items=3, max_item_bytes=_MIB, max_total_bytes=_MIB)

    with pytest.raises(ImportLimitError):
        extract_zip(source, tmp_path / "files", limits=limits)
