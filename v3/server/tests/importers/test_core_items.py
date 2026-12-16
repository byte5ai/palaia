"""The import core's loaders: folder, zip and single items (SPEC-111 import core).

Acceptance: every transport hands sources the same safe items — relative
paths, no link followed, no path leaving the source, binary and oversized
files reported with a reason, caps enforced with a clear error.
"""

from __future__ import annotations

import io
import os
import stat
import struct
import zipfile
import zlib
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from peak_probe import measure_peak

from palaia_hub.importers import ImportLimitError, ImportLimits, SkippedItem, SourceItem
from palaia_hub.importers.items import (
    ATTACHMENT_REASON,
    COMPRESSION_REASON,
    NESTED_ARCHIVE_REASON,
    SYMLINK_REASON,
    UNDECODABLE_REASON,
    UNSAFE_PATH_REASON,
    UnsafePathError,
    extract_zip,
    items_from_batch,
    items_from_directory,
    items_from_file,
    items_from_zip,
    make_item,
    normalize_item_path,
)

SMALL = ImportLimits(max_items=3, max_item_bytes=64, max_total_bytes=100)
ROOMY = ImportLimits(max_items=100, max_item_bytes=1024, max_total_bytes=10_000)
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


def _zip(entries: dict[str, bytes], *, symlinks: tuple[str, ...] = ()) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            info = zipfile.ZipInfo(name, date_time=(2025, 3, 4, 5, 6, 8))
            if name in symlinks:
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, data)
    return buffer.getvalue()


# --------------------------------------------------------------- item paths


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("notes/a.md", "notes/a.md"), ("notes\\sub\\a.md", "notes/sub/a.md"), ("./a//b.md", "a/b.md")],
)
def test_paths_are_normalised_to_relative_slash_form(raw: str, expected: str) -> None:
    assert normalize_item_path(raw) == expected


@pytest.mark.parametrize("raw", ["/etc/passwd", "../outside.md", "a/../../b.md", "C:\\x.md", ""])
def test_paths_leaving_the_source_are_refused(raw: str) -> None:
    with pytest.raises(UnsafePathError):
        normalize_item_path(raw)


def test_source_item_rejects_unnormalised_paths_and_naive_mtimes() -> None:
    with pytest.raises(UnsafePathError):
        SourceItem(path="../a.md", content=b"x")
    with pytest.raises(ValueError, match="timezone"):
        SourceItem(path="a.md", content=b"x", mtime=datetime(2026, 1, 1))  # noqa: DTZ001


def test_make_item_reports_binary_undecodable_large_and_unsafe() -> None:
    assert make_item("img/a.png", PNG, limits=ROOMY) == SkippedItem("img/a.png", ATTACHMENT_REASON)
    latin1 = "Grüße".encode("latin-1")
    assert make_item("a.md", latin1, limits=ROOMY) == SkippedItem("a.md", UNDECODABLE_REASON)
    too_big = make_item("big.md", b"x" * 65, limits=SMALL)
    assert isinstance(too_big, SkippedItem) and "per-file limit" in too_big.reason
    assert make_item("../a.md", b"x", limits=ROOMY) == SkippedItem("../a.md", UNSAFE_PATH_REASON)
    ok = make_item("a.md", "Grüße".encode(), limits=ROOMY)
    assert isinstance(ok, SourceItem) and ok.text == "Grüße"


# ----------------------------------------------------------------- folders


def test_directory_loader_reads_sorted_items_with_aware_mtimes(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "z.md").write_text("z", encoding="utf-8")
    (tmp_path / "a-c.md").write_text("ac", encoding="utf-8")
    (tmp_path / "a" / "img.png").write_bytes(PNG)
    os.utime(tmp_path / "a-c.md", (1_700_000_000, 1_700_000_000))

    load = items_from_directory(tmp_path, limits=ROOMY)

    # Path order folder by folder, like pathlib (which the v2 and
    # basic-memory readers sorted by): "a/z.md" before "a-c.md", although
    # "-" sorts before "/" as plain text.
    assert [item.path for item in load.items] == ["a/z.md", "a-c.md"]
    assert load.items[1].mtime == datetime.fromtimestamp(1_700_000_000, tz=UTC)
    assert load.skipped == [SkippedItem("a/img.png", ATTACHMENT_REASON)]


def test_directory_loader_never_follows_links(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("secret", encoding="utf-8")
    root = tmp_path / "root"
    root.mkdir()
    (root / "note.md").write_text("note", encoding="utf-8")
    (root / "linked-dir").symlink_to(outside, target_is_directory=True)
    (root / "linked.md").symlink_to(outside / "secret.md")

    load = items_from_directory(root, limits=ROOMY)

    assert [item.path for item in load.items] == ["note.md"]
    assert sorted(skip.source_path for skip in load.skipped) == ["linked-dir", "linked.md"]
    assert {skip.reason for skip in load.skipped} == {SYMLINK_REASON}


def test_directory_loader_leaves_out_vcs_folders_and_os_clutter(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("ref: x", encoding="utf-8")
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / ".DS_Store").write_text("clutter", encoding="utf-8")
    (tmp_path / "notes" / "keep.md").write_text("k", encoding="utf-8")

    load = items_from_directory(tmp_path, limits=ROOMY)

    assert [item.path for item in load.items] == ["notes/keep.md"]
    assert load.skipped == []


def test_directory_loader_does_not_read_files_the_source_does_not_want(tmp_path: Path) -> None:
    (tmp_path / "keep.md").write_text("k", encoding="utf-8")
    (tmp_path / "palaia.db").write_bytes(b"SQLite format 3\x00")

    load = items_from_directory(tmp_path, limits=ROOMY, wants=lambda path: path.endswith(".md"))

    assert [item.path for item in load.items] == ["keep.md"]
    assert load.skipped == []


def test_directory_loader_enforces_count_and_total_caps(tmp_path: Path) -> None:
    for index in range(4):
        (tmp_path / f"{index}.md").write_text("x", encoding="utf-8")
    with pytest.raises(ImportLimitError, match="more than 3 files"):
        items_from_directory(tmp_path, limits=SMALL)

    big = tmp_path / "big"
    big.mkdir()
    for index in range(2):
        (big / f"{index}.md").write_text("y" * 60, encoding="utf-8")
    with pytest.raises(ImportLimitError, match="100 bytes of file content"):
        items_from_directory(big, limits=SMALL)


# --------------------------------------------------------------------- zips


def test_zip_loader_refuses_traversal_absolute_and_link_entries() -> None:
    data = _zip(
        {
            "vault/ok.md": b"ok",
            "vault/../../evil.md": b"evil",
            "/etc/passwd.md": b"root",
            "vault/link.md": b"/etc/passwd",
        },
        symlinks=("vault/link.md",),
    )
    load = items_from_zip(data, limits=ROOMY)

    # The safe entries share the top folder "vault/", which is dropped.
    assert [item.path for item in load.items] == ["ok.md"]
    reasons = {skip.source_path: skip.reason for skip in load.skipped}
    assert reasons["vault/../../evil.md"] == UNSAFE_PATH_REASON
    assert reasons["/etc/passwd.md"] == UNSAFE_PATH_REASON
    assert reasons["link.md"] == SYMLINK_REASON


def test_zip_of_a_folder_gives_the_same_paths_as_the_folder() -> None:
    data = _zip(
        {"my-vault/a.md": b"a", "my-vault/sub/b.md": b"b", "__MACOSX/my-vault/._a.md": b"x"}
    )
    load = items_from_zip(data, limits=ROOMY)
    assert [item.path for item in load.items] == ["a.md", "sub/b.md"]
    # Zip times have no zone and two-second steps; read as UTC.
    assert load.items[0].mtime == datetime(2025, 3, 4, 5, 6, 8, tzinfo=UTC)


def test_zip_extended_timestamp_gives_the_exact_mtime() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        info = zipfile.ZipInfo("a.md", date_time=(2025, 1, 1, 0, 0, 0))
        info.extra = struct.pack("<HHBi", 0x5455, 5, 1, 1_700_000_000)
        archive.writestr(info, b"a")
    load = items_from_zip(buffer.getvalue(), limits=ROOMY)
    assert load.items[0].mtime == datetime.fromtimestamp(1_700_000_000, tz=UTC)


def test_zip_bomb_is_stopped_by_the_caps() -> None:
    # 1 MB of zeros compresses to ~1 KB: the declared size is what counts.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("bomb.md", b"a" * 1_000_000)
    load = items_from_zip(buffer.getvalue(), limits=ROOMY)
    assert load.items == []
    assert "per-file limit" in load.skipped[0].reason

    many = _zip({f"n{index}.md": b"x" for index in range(4)})
    with pytest.raises(ImportLimitError):
        items_from_zip(many, limits=SMALL)


def _unpack_probe(archive: str) -> Callable[[], tuple[list[str], list[list[str]]]]:
    """Runs in the measuring process (see ``peak_probe``): the zip is read
    from its file, the kept paths and the skipped entries go back."""
    data = Path(archive).read_bytes()

    def run() -> tuple[list[str], list[list[str]]]:
        load = items_from_zip(data, limits=ROOMY)
        return (
            [item.path for item in load.items],
            [[skip.source_path, skip.reason] for skip in load.skipped],
        )

    return run


@pytest.mark.parametrize("method", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_zip_entries_whose_unpacked_size_cannot_be_bounded_are_not_unpacked(
    tmp_path: Path, method: int
) -> None:
    """zipfile inflates a bzip2 or LZMA entry without an output limit and cuts
    it to the declared size only afterwards: a member a few KB long that
    claims 10 bytes unpacks to gigabytes in memory (rc14 review). Measured in
    a process of its own, so no other thread of the test process counts
    toward the peak."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("bomb.md", b"\0" * (16 * 1024 * 1024), compress_type=method)
        archive.writestr("ok.md", b"fine", compress_type=zipfile.ZIP_DEFLATED)
    data = bytearray(buffer.getvalue())
    # The bomb (the first entry) claims 10 NUL bytes in both of its headers.
    crc = zlib.crc32(b"\0" * 10)
    local = data.index(b"PK\x03\x04")
    struct.pack_into("<I", data, local + 14, crc)
    struct.pack_into("<I", data, local + 22, 10)
    central = data.index(b"PK\x01\x02")
    struct.pack_into("<I", data, central + 16, crc)
    struct.pack_into("<I", data, central + 24, 10)

    archive = tmp_path / "bomb.zip"
    archive.write_bytes(data)

    peak, (kept, skipped) = measure_peak(_unpack_probe, str(archive))

    assert peak < 4 * 1024 * 1024
    assert kept == ["ok.md"]
    assert skipped == [["bomb.md", COMPRESSION_REASON]]


def test_a_top_level_folder_is_dropped_only_when_it_is_alone_at_the_top() -> None:
    """A palaia v2 store zipped from its tier folders, warm and cold empty:
    the empty folders are only directory entries, but they are part of the
    top level, so ``hot/`` is no wrapper (rc14 review)."""
    store = _zip({"hot/": b"", "hot/a.md": b"a", "warm/": b"", "cold/": b""})
    assert [item.path for item in items_from_zip(store, limits=ROOMY).items] == ["hot/a.md"]

    # A zipped folder carries directory entries of its own; it is still dropped.
    folder = _zip(
        {
            "my-vault/": b"",
            "my-vault/sub/": b"",
            "my-vault/sub/b.md": b"b",
            "__MACOSX/": b"",
            "__MACOSX/my-vault/._b.md": b"x",
        }
    )
    assert [item.path for item in items_from_zip(folder, limits=ROOMY).items] == ["sub/b.md"]


def test_damaged_zip_entry_is_reported_and_the_rest_read() -> None:
    data = bytearray(_zip({"a.md": b"y" * 500, "b.md": b"fine"}))
    # Make the first entry claim 10 bytes (central and local header): the
    # read stops there and the CRC no longer matches.
    header = data.index(b"PK\x01\x02")
    struct.pack_into("<I", data, header + 24, 10)
    local = data.index(b"PK\x03\x04")
    struct.pack_into("<I", data, local + 22, 10)

    load = items_from_zip(bytes(data), limits=ROOMY)

    assert [item.path for item in load.items] == ["b.md"]
    assert load.skipped[0].source_path == "a.md"
    assert "cannot read this zip entry" in load.skipped[0].reason


def test_skipped_zip_entries_count_against_both_caps() -> None:
    """Issue #777: an entry skipped as binary still took its time to unpack,
    so a zip of nothing but binary entries ran past both caps unchecked."""
    binary = b"\x00\x01" * 30  # 60 bytes, no text, a suffix that does not say so
    many = _zip({f"blob{index}.dat": b"\x00" * 10 for index in range(4)})
    with pytest.raises(ImportLimitError, match="more than 3 files"):
        items_from_zip(many, limits=SMALL)
    heavy = _zip({"a.dat": binary, "b.dat": binary})
    with pytest.raises(ImportLimitError, match="of file content"):
        items_from_zip(heavy, limits=SMALL)
    # Under both caps the same entries are reported, as before.
    load = items_from_zip(_zip({"a.dat": binary, "n.md": b"note"}), limits=SMALL)
    assert [item.path for item in load.items] == ["n.md"]
    assert [(skip.source_path, skip.reason) for skip in load.skipped] == [
        ("a.dat", ATTACHMENT_REASON)
    ]


def test_zip_entries_named_as_binary_are_reported_without_unpacking() -> None:
    """Pictures and documents are never imported: they are skipped by name,
    so a large one neither costs time nor counts against the size cap."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("photo.JPG", b"\0" * 900)
        archive.writestr("notes/a.md", b"# A\n")
    tight = ImportLimits(max_items=10, max_item_bytes=1024, max_total_bytes=500)

    load = items_from_zip(buffer.getvalue(), limits=tight)

    assert [item.path for item in load.items] == ["notes/a.md"]
    assert [(skip.source_path, skip.reason) for skip in load.skipped] == [
        ("photo.JPG", ATTACHMENT_REASON)
    ]


def test_not_a_zip_is_a_clear_error() -> None:
    with pytest.raises(ImportLimitError, match="not a readable zip"):
        items_from_zip(b"definitely not a zip", limits=ROOMY)


# ------------------------------------------------------------ MCP batch (#739)


def test_batch_reads_like_the_other_loaders() -> None:
    when = datetime(2026, 3, 1, 9, 30, tzinfo=UTC)
    load = items_from_batch(
        [
            ("notes/b.md", b"# B\n", None),
            ("notes/a.md", b"# A\n", when),
            (".git/config", b"[core]\n", None),
            (".DS_Store", b"\0\0", None),
            ("../escape.md", b"x", None),
            ("pic.png", PNG, None),
        ],
        limits=ROOMY,
    )

    assert [(item.path, item.mtime) for item in load.items] == [
        ("notes/a.md", when),
        ("notes/b.md", None),
    ]
    assert {(skip.source_path, skip.reason) for skip in load.skipped} == {
        ("../escape.md", UNSAFE_PATH_REASON),
        ("pic.png", ATTACHMENT_REASON),
    }


def test_batch_cap_counts_every_file_sent() -> None:
    """The call already carried them all, ignored clutter included."""
    files = [("a.md", b"a", None), (".DS_Store", b"\0", None), ("b.md", b"b", None)]
    tight = ImportLimits(max_items=2, max_item_bytes=64, max_total_bytes=100)

    with pytest.raises(ImportLimitError, match="more than 2 files"):
        items_from_batch(files, limits=tight)
    with pytest.raises(ImportLimitError, match="split it"):
        items_from_batch([("a.md", b"a" * 60, None), ("b.md", b"b" * 60, None)], limits=SMALL)


def test_a_zip_inside_the_import_is_reported_as_an_archive_to_import_on_its_own(
    tmp_path: Path,
) -> None:
    """Notion splits a large export into Export-<id>-Part-<n>.zip files
    inside one outer zip; the reason says what to do with them."""
    inner = _zip({"Page 0123456789abcdef0123456789abcdef.md": b"# Page"})
    outer = items_from_zip(_zip({"Export-1-Part-1.zip": inner, "a.md": b"# A"}), limits=ROOMY)
    assert [item.path for item in outer.items] == ["a.md"]
    assert [(skip.source_path, skip.reason) for skip in outer.skipped] == [
        ("Export-1-Part-1.zip", NESTED_ARCHIVE_REASON)
    ]
    (tmp_path / "Export-1-Part-2.zip").write_bytes(inner)
    folder = items_from_directory(tmp_path, limits=ROOMY)
    assert [skip.reason for skip in folder.skipped] == [NESTED_ARCHIVE_REASON]
    assert "import this zip on its own" in NESTED_ARCHIVE_REASON


def test_one_file_loads_as_an_item_named_by_its_file_name(tmp_path: Path) -> None:
    export = tmp_path / "deep" / "Work.enex"
    export.parent.mkdir()
    export.write_bytes(b"<en-export/>")
    load = items_from_file(export, limits=ROOMY)
    [item] = load.items
    assert (item.path, item.content) == ("Work.enex", b"<en-export/>")
    assert item.mtime is not None and item.mtime.utcoffset() is not None

    assert (
        items_from_file(export, limits=ROOMY, wants=lambda path: path.endswith(".md")).items == []
    )
    big = tmp_path / "big.enex"
    big.write_bytes(b"x" * 2000)
    [skipped] = items_from_file(big, limits=ROOMY).skipped
    assert "over the per-file limit" in skipped.reason
    with pytest.raises(FileNotFoundError, match="does not exist"):
        items_from_file(tmp_path / "missing.enex", limits=ROOMY)


def _bad_crc_zip(entries: dict[str, bytes]) -> bytes:
    """A zip of deflated ``entries`` whose stored CRC-32s are all wrong."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
        infos = archive.infolist()
    data = bytearray(buffer.getvalue())
    central = 0
    for info in infos:
        wrong = (info.CRC ^ 0xFFFFFFFF) & 0xFFFFFFFF
        struct.pack_into("<I", data, info.header_offset + 14, wrong)
        central = data.index(b"PK\x01\x02", central)
        struct.pack_into("<I", data, central + 16, wrong)
        central += 4
    return bytes(data)


def test_entries_that_fail_their_crc_still_count_against_the_size_cap(tmp_path: Path) -> None:
    """rc16 review (#880): a CRC error is raised before the entry's last
    piece is returned, so four 900-byte entries passed a 1000-byte cap."""
    limits = ImportLimits(max_items=10, max_item_bytes=1000, max_total_bytes=1000)
    data = _bad_crc_zip({f"n{index}.md": b"a" * 900 for index in range(4)})
    with pytest.raises(ImportLimitError, match="more than"):
        items_from_zip(data, limits=limits)
    upload = tmp_path / "e.zip"
    upload.write_bytes(data)
    with pytest.raises(ImportLimitError, match="more than"):
        extract_zip(upload, tmp_path / "out", limits=limits)

    # One damaged entry within the cap is reported, the import goes on.
    one = _bad_crc_zip({"n.md": b"a" * 900})
    load = items_from_zip(one, limits=limits)
    assert not load.items and "cannot read this zip entry" in load.skipped[0].reason


def test_entries_a_source_leaves_out_count_against_the_file_cap(tmp_path: Path) -> None:
    """rc16 review (#880): the source's filter ran before the file count, so
    a zip of one wanted file and any number of others passed the cap."""
    limits = ImportLimits(max_items=1, max_item_bytes=1000, max_total_bytes=10_000)
    entries = {"CLAUDE.md": b"# Rules\n", **{f"other{index}.txt": b"x" for index in range(5)}}
    data = _zip(entries)

    def wants(path: str) -> bool:
        return path == "CLAUDE.md"

    with pytest.raises(ImportLimitError, match="more than 1 files"):
        items_from_zip(data, limits=limits, wants=wants)
    upload = tmp_path / "e.zip"
    upload.write_bytes(data)
    with pytest.raises(ImportLimitError, match="more than 1 files"):
        extract_zip(upload, tmp_path / "out", limits=limits, wants=wants)
