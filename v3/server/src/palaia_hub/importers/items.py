"""Source items: what every import transport hands to an import source.

A folder on disk, a zip upload, a batch an agent sends over MCP and a block
of pasted text all become one sequence of :class:`SourceItem` — a relative
path as the source names it, the raw bytes, and the file's modification
time when known. Sources never touch the filesystem or the transport
themselves (SPEC-111 "one import core"), so the same source code runs for
the CLI, the dashboard upload and a connected agent.

The loaders here are the only code that reads untrusted input:

- paths are normalised to ``/``-separated relative paths; absolute paths and
  ``..`` segments are refused (zip slip);
- symbolic links are never followed, neither on disk nor inside a zip;
- a file over the per-file cap, a binary file and a file that is not UTF-8
  text are reported as :class:`~.models.SkippedItem` with a reason instead
  of being read into memory; VCS folders and OS junk are left out silently;
- the item count and total size are capped (:class:`ImportLimits`); going
  over is an :class:`ImportLimitError` with a message that says how to split
  the import, never a silent truncation.

Every :class:`SourceItem` a loader returns is therefore UTF-8 text without
NUL bytes; :attr:`SourceItem.text` decodes it.
"""

from __future__ import annotations

import io
import os
import stat
import struct
import zipfile
import zlib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from .models import SkippedItem

#: A path filter: ``True`` keeps a file, ``False`` leaves it out silently
#: (it is not part of the source at all, e.g. a v2 store's ``palaia.db``).
PathFilter = Callable[[str], bool]

#: Folders that are never source content (version control) and files that
#: are operating-system clutter; both are left out without a report line.
IGNORED_FOLDERS = frozenset({".git", ".hg", ".svn", "__MACOSX"})
IGNORED_FILES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})

#: Suffixes of files that are meant to be text. A file with one of these
#: that is not UTF-8 is reported as undecodable; any other non-text file is
#: an attachment, which import does not take yet.
TEXT_SUFFIXES = frozenset(
    {
        ".md",
        ".markdown",
        ".mdx",
        ".mdc",
        ".txt",
        ".text",
        ".json",
        ".jsonl",
        ".ndjson",
        ".yaml",
        ".yml",
        ".toml",
        ".csv",
        ".tsv",
        ".edn",
        ".org",
        ".canvas",
        ".base",
        ".enex",
        ".xml",
        ".html",
        ".htm",
        ".log",
    }
)

#: Suffixes of binary formats (pictures, documents, media, archives,
#: databases, fonts). Inside a zip such an entry is reported as an
#: attachment without being unpacked: no import source reads one, and
#: unpacking it would cost time and count against the caps for nothing.
BINARY_SUFFIXES = frozenset(
    {
        *(".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".heif", ".avif"),
        *(".bmp", ".tif", ".tiff", ".ico", ".psd"),
        *(".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods"),
        *(".odp", ".epub", ".key", ".pages", ".numbers"),
        *(".mp3", ".m4a", ".wav", ".ogg", ".flac", ".aac", ".mp4", ".m4v", ".mov"),
        *(".avi", ".mkv", ".webm"),
        *(".zip", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".tar"),
        *(".db", ".sqlite", ".sqlite3", ".woff", ".woff2", ".ttf", ".otf"),
        *(".exe", ".dll", ".so", ".dylib", ".bin"),
    }
)

UNDECODABLE_REASON = "cannot decode file as UTF-8 text"
ATTACHMENT_REASON = "non-markdown attachment; v3 import does not ingest attachments yet"
SYMLINK_REASON = "symbolic link; import never follows links"
UNSAFE_PATH_REASON = "unsafe path (absolute, or leaves the import folder with '..'); not read"
#: A zip in the import: never opened (each archive level would multiply the
#: caps). Notion, for one, splits a large export into ``…-Part-<n>.zip``
#: files inside one outer zip.
NESTED_ARCHIVE_REASON = (
    "a zip archive inside the import; archives are not opened inside an import. "
    "Fix: import this zip on its own (or unzip it and import its folder)"
)

#: A zip entry compressed with a method other than stored or deflate:
#: zipfile unpacks bzip2 and LZMA with no limit on the output and cuts it to
#: the declared size only afterwards, so a few KB of such an entry can
#: unpack to gigabytes in memory.
COMPRESSION_REASON = (
    "zip entry compressed with a method import does not unpack (only stored and "
    "deflate, the default of every zip tool). Fix: zip the files again with "
    "standard compression"
)

_MIB = 1024 * 1024
#: How much of a zip entry is unpacked per read.
_READ_CHUNK = _MIB

#: The compression methods whose reads stay within the requested size:
#: zipfile inflates deflate in bounded steps, but bzip2 and LZMA in one go.
_BOUNDED_METHODS = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})

#: The DOS epoch zip writers store when they know no time; not a real mtime.
_ZIP_NO_TIME = (1980, 1, 1, 0, 0, 0)
#: Zip "extended timestamp" extra field (Info-ZIP, macOS): UTC unix mtime.
_ZIP_EXTENDED_TIMESTAMP = 0x5455


class ImportLimitError(ValueError):
    """An import input is over a cap (item count, total size, upload size)."""


class UnsafePathError(ValueError):
    """A source path that is absolute or leaves its root (``..``)."""


@dataclass(frozen=True, slots=True)
class ImportLimits:
    """Caps on one import call. Every transport passes its own."""

    #: Most source files one call may carry.
    max_items: int
    #: Largest single file; a bigger one is skipped with a reason.
    max_item_bytes: int
    #: Most bytes of file content in one call (uncompressed).
    max_total_bytes: int

    def describe(self) -> str:
        return (
            f"at most {self.max_items} files and {_size(self.max_total_bytes)} per call, "
            f"{_size(self.max_item_bytes)} per file"
        )


#: The CLI reads a folder or zip on the hub's own disk: generous caps.
CLI_LIMITS = ImportLimits(max_items=200_000, max_item_bytes=16 * _MIB, max_total_bytes=2048 * _MIB)
#: A connected agent's batch arrives inside one MCP tool call.
BATCH_LIMITS = ImportLimits(max_items=200, max_item_bytes=1 * _MIB, max_total_bytes=4 * _MIB)
#: A zip uploaded through the dashboard (uncompressed content).
UPLOAD_LIMITS = ImportLimits(max_items=20_000, max_item_bytes=8 * _MIB, max_total_bytes=256 * _MIB)


@dataclass(frozen=True, slots=True)
class SourceItem:
    """One file (or pasted text) of an import source.

    ``path`` is relative and ``/``-separated, exactly as the source names it
    (``memory/2026-12-08.md``, ``hot/<id>.md``); it is the item's identity
    for every path-based source, so the same file must arrive with the same
    path from every transport. ``mtime`` is timezone-aware when known.
    """

    path: str
    content: bytes
    mtime: datetime | None = None

    def __post_init__(self) -> None:
        if normalize_item_path(self.path) != self.path:
            raise UnsafePathError(
                f"source path {self.path!r} is not a normalised relative path. "
                f"Fix: build items through normalize_item_path()."
            )
        if self.mtime is not None and self.mtime.utcoffset() is None:
            raise ValueError(f"mtime of {self.path!r} must be timezone-aware")

    @property
    def text(self) -> str:
        """The content as text (loaders only return UTF-8 items)."""
        return self.content.decode("utf-8")

    @property
    def name(self) -> str:
        """The file name, without folders."""
        return self.path.rsplit("/", 1)[-1]

    @property
    def suffix(self) -> str:
        """The lower-case file suffix including the dot, or ``""``."""
        return PurePosixPath(self.name).suffix.lower()

    @property
    def parts(self) -> tuple[str, ...]:
        return tuple(self.path.split("/"))


@dataclass(slots=True)
class LoadResult:
    """What a loader read: the items, and the files it could not take."""

    items: list[SourceItem] = field(default_factory=list)
    skipped: list[SkippedItem] = field(default_factory=list)

    @property
    def total_bytes(self) -> int:
        return sum(len(item.content) for item in self.items)


def normalize_item_path(raw: str) -> str:
    """Normalise a source path to relative ``a/b/c.md`` form.

    Backslashes become ``/``, empty and ``.`` segments go. An absolute path
    (``/x``, ``C:\\x``) or one with a ``..`` segment raises
    :class:`UnsafePathError`: a source path names a file *inside* the
    source and never leads out of it.
    """
    candidate = raw.replace("\\", "/")
    if candidate.startswith("/") or (len(candidate) > 1 and candidate[1] == ":"):
        raise UnsafePathError(f"absolute source path {raw!r}")
    parts = [part for part in candidate.split("/") if part not in ("", ".")]
    if not parts:
        raise UnsafePathError(f"empty source path {raw!r}")
    if any(part == ".." for part in parts):
        raise UnsafePathError(f"source path {raw!r} leaves the source folder ('..')")
    if any("\x00" in part for part in parts):
        raise UnsafePathError(f"source path {raw!r} contains a NUL byte")
    return "/".join(parts)


def path_sort_key(path: str) -> tuple[str, ...]:
    """Sort key matching :class:`pathlib.Path` ordering (part by part)."""
    return tuple(path.split("/"))


def is_ignored(path: str) -> bool:
    """True for VCS folders and OS clutter, which are never source content."""
    parts = path.split("/")
    return any(part in IGNORED_FOLDERS for part in parts[:-1]) or parts[-1] in IGNORED_FILES


def not_text_reason(path: str, content: bytes) -> str | None:
    """Why ``content`` cannot be a source item, or ``None`` when it is text."""
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return _non_text_reason(path)
    if b"\x00" in content:
        return _non_text_reason(path)
    return None


def _non_text_reason(path: str) -> str:
    suffix = PurePosixPath(path).suffix.lower()
    if suffix == ".zip":
        return NESTED_ARCHIVE_REASON
    return UNDECODABLE_REASON if suffix in TEXT_SUFFIXES else ATTACHMENT_REASON


def make_item(
    path: str,
    content: bytes,
    mtime: datetime | None = None,
    *,
    limits: ImportLimits,
) -> SourceItem | SkippedItem:
    """Validate one file into a :class:`SourceItem`, or say why it is skipped.

    The single check every transport runs on every file: path safety, the
    per-file cap, and "is it text". Raises nothing for bad content; an
    unsafe path is a skipped item too, named by its raw path.
    """
    try:
        normalized = normalize_item_path(path)
    except UnsafePathError:
        return SkippedItem(path, UNSAFE_PATH_REASON)
    if len(content) > limits.max_item_bytes:
        return SkippedItem(normalized, _too_large(len(content), limits))
    reason = not_text_reason(normalized, content)
    if reason is not None:
        return SkippedItem(normalized, reason)
    if mtime is not None and mtime.utcoffset() is None:
        mtime = mtime.replace(tzinfo=UTC)
    return SourceItem(path=normalized, content=content, mtime=mtime)


def item_from_text(
    path: str, text: str, mtime: datetime | None = None, *, limits: ImportLimits = BATCH_LIMITS
) -> SourceItem | SkippedItem:
    """A pasted block of text as a source item (e.g. a chat app's export)."""
    return make_item(path, text.encode("utf-8"), mtime, limits=limits)


def check_limits(load: LoadResult, limits: ImportLimits) -> None:
    """Raise :class:`ImportLimitError` when ``load`` is over ``limits``."""
    _check_count(len(load.items), limits)
    _check_total(load.total_bytes, limits)


def items_from_batch(
    files: Iterable[tuple[str, bytes, datetime | None]],
    *,
    limits: ImportLimits = BATCH_LIMITS,
) -> LoadResult:
    """A batch of ``(path, content, mtime)`` one call carried, as a :class:`LoadResult`.

    For transports that receive the files themselves (a connected agent's
    MCP batch): every file passes :func:`make_item`, and the count cap
    counts every file sent, readable or not, since the call already carried
    them all. Items come back sorted by path, like the other loaders'.
    """
    result = LoadResult()
    for count, (path, content, mtime) in enumerate(files, start=1):
        _check_count(count, limits)
        if _ignored_raw(path):
            continue
        outcome = make_item(path, content, mtime, limits=limits)
        if isinstance(outcome, SkippedItem):
            result.skipped.append(outcome)
        else:
            result.items.append(outcome)
    _check_total(result.total_bytes, limits)
    result.items.sort(key=lambda item: path_sort_key(item.path))
    return result


def _ignored_raw(path: str) -> bool:
    """:func:`is_ignored` for a path not normalised yet; an unsafe one is
    never ignored, so it is reported."""
    try:
        return is_ignored(normalize_item_path(path))
    except UnsafePathError:
        return False


def items_from_file(
    path: Path,
    *,
    limits: ImportLimits = CLI_LIMITS,
    wants: PathFilter | None = None,
) -> LoadResult:
    """One file that is a whole export by itself (an Evernote ``.enex``) as
    a :class:`LoadResult`; the item's path is the file name, so the same
    file gives the same item inside a folder's top level or a zip's.
    """
    if not path.is_file():
        raise FileNotFoundError(f"import source file {str(path)!r} does not exist")
    result = LoadResult()
    if is_ignored(path.name) or (wants is not None and not wants(path.name)):
        return result
    info = path.stat()
    if info.st_size > limits.max_item_bytes:
        result.skipped.append(SkippedItem(path.name, _too_large(info.st_size, limits)))
        return result
    mtime = datetime.fromtimestamp(info.st_mtime, tz=UTC).replace(microsecond=0)
    outcome = make_item(path.name, path.read_bytes(), mtime, limits=limits)
    if isinstance(outcome, SkippedItem):
        result.skipped.append(outcome)
    else:
        _check_total(len(outcome.content), limits)
        result.items.append(outcome)
    return result


def items_from_directory(
    root: Path,
    *,
    limits: ImportLimits = CLI_LIMITS,
    wants: PathFilter | None = None,
) -> LoadResult:
    """Read every file under ``root`` into a :class:`LoadResult`.

    Symbolic links (files and folders) are reported and never followed;
    files ``wants`` rejects are not read at all. Items come back sorted by
    path, part by part.
    """
    if not root.is_dir():
        raise FileNotFoundError(f"import source folder {str(root)!r} does not exist")
    result = LoadResult()
    total = 0
    for relative, absolute in _walk(root, result, wants):
        if is_ignored(relative):
            continue
        try:
            info = absolute.lstat()
        except OSError as exc:
            result.skipped.append(SkippedItem(relative, f"cannot read file: {exc.strerror}"))
            continue
        if info.st_size > limits.max_item_bytes:
            result.skipped.append(SkippedItem(relative, _too_large(info.st_size, limits)))
            continue
        try:
            content = absolute.read_bytes()
        except OSError as exc:
            result.skipped.append(SkippedItem(relative, f"cannot read file: {exc.strerror}"))
            continue
        mtime = datetime.fromtimestamp(info.st_mtime, tz=UTC).replace(microsecond=0)
        outcome = make_item(relative, content, mtime, limits=limits)
        if isinstance(outcome, SkippedItem):
            result.skipped.append(outcome)
            continue
        total += len(content)
        _check_total(total, limits)
        result.items.append(outcome)
        _check_count(len(result.items), limits)
    result.items.sort(key=lambda item: path_sort_key(item.path))
    result.skipped.sort(key=lambda item: path_sort_key(item.source_path))
    return result


def _walk(root: Path, result: LoadResult, wants: PathFilter | None) -> Iterable[tuple[str, Path]]:
    """Yield ``(relative, absolute)`` for every wanted regular file.

    No link is followed; a link is reported unless ``wants`` rejects it.
    """
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            children = sorted(os.scandir(current), key=lambda entry: entry.name)
        except OSError:
            continue
        for entry in children:
            absolute = Path(entry.path)
            relative = absolute.relative_to(root).as_posix()
            if entry.is_symlink():
                if not is_ignored(relative) and (wants is None or wants(relative)):
                    result.skipped.append(SkippedItem(relative, SYMLINK_REASON))
                continue
            if entry.is_dir(follow_symlinks=False):
                if entry.name not in IGNORED_FOLDERS:
                    stack.append(absolute)
                continue
            if entry.is_file(follow_symlinks=False) and (wants is None or wants(relative)):
                yield relative, absolute


def items_from_zip(
    source: bytes | Path | BinaryIO,
    *,
    limits: ImportLimits = UPLOAD_LIMITS,
    wants: PathFilter | None = None,
    strip_common_root: bool = True,
) -> LoadResult:
    """Read a zip archive into a :class:`LoadResult`, safely.

    Entries with absolute or ``..`` paths and symbolic-link entries are
    reported, never extracted (nothing is written to disk at all). Only
    stored and deflated entries are unpacked, and each entry's size is
    checked against the declared size *and* while reading, so a zip bomb
    cannot exhaust memory. Every entry looked at counts against the file
    cap and every unpacked byte against the size cap, skipped or kept, and
    an entry whose suffix names a binary format is not unpacked at all, so
    neither a pile of tiny entries nor one of binary ones runs for long.
    When the archive's top level is one folder and
    nothing else (the usual "zip of a folder"), that folder is dropped from
    the paths, so a zip and the same folder on disk give the same item
    paths; an empty folder next to it, a directory entry only, counts too.
    """
    raw: BinaryIO = io.BytesIO(source) if isinstance(source, bytes) else _open_binary(source)
    try:
        archive = zipfile.ZipFile(raw)
    except zipfile.BadZipFile as exc:
        raise ImportLimitError(f"the upload is not a readable zip file ({exc})") from exc
    result = LoadResult()
    with archive:
        entries: list[tuple[str, zipfile.ZipInfo]] = []
        folders: list[str] = []
        for info in archive.infolist():
            try:
                relative = normalize_item_path(info.filename)
            except UnsafePathError:
                if not info.is_dir():
                    result.skipped.append(SkippedItem(info.filename, UNSAFE_PATH_REASON))
                continue
            if info.is_dir():
                folders.append(relative)
            elif not is_ignored(relative):
                entries.append((relative, info))
        files = [relative for relative, _ in entries]
        prefix = _common_root(files, folders) if strip_common_root else ""
        # Both caps count what the loader does, not only what it keeps
        # (issue #777): every entry it looks at counts as a file, every byte
        # it inflates counts as content, before the content is checked. A
        # zip of binary or broken entries is otherwise unpacked whole only to
        # be skipped, however much it inflates to.
        total = 0
        count = 0
        for relative, info in entries:
            path = relative[len(prefix) :] if prefix else relative
            if wants is not None and not wants(path):
                continue
            count += 1
            _check_count(count, limits)
            if _zip_is_symlink(info):
                result.skipped.append(SkippedItem(path, SYMLINK_REASON))
                continue
            if info.flag_bits & 0x1:
                result.skipped.append(SkippedItem(path, "encrypted zip entry; cannot read it"))
                continue
            if info.compress_type not in _BOUNDED_METHODS:
                result.skipped.append(SkippedItem(path, COMPRESSION_REASON))
                continue
            if info.file_size > limits.max_item_bytes:
                result.skipped.append(SkippedItem(path, _too_large(info.file_size, limits)))
                continue
            binary = _binary_reason(path)
            if binary is not None:
                # Its name says it is no text: reported without unpacking it.
                result.skipped.append(SkippedItem(path, binary))
                continue
            content, inflated, error = _inflate(archive, info, limits.max_item_bytes)
            total += inflated
            _check_total(total, limits)
            if error is not None:
                # A damaged entry (bad CRC, sizes that do not match), an
                # unsupported compression method: report it, read the rest.
                result.skipped.append(SkippedItem(path, f"cannot read this zip entry ({error})"))
                continue
            if len(content) > limits.max_item_bytes:
                result.skipped.append(SkippedItem(path, _too_large(len(content), limits)))
                continue
            outcome = make_item(path, content, _zip_mtime(info), limits=limits)
            if isinstance(outcome, SkippedItem):
                result.skipped.append(outcome)
                continue
            result.items.append(outcome)
    result.items.sort(key=lambda item: path_sort_key(item.path))
    result.skipped.sort(key=lambda item: path_sort_key(item.source_path))
    return result


def _open_binary(source: Path | BinaryIO) -> BinaryIO:
    if isinstance(source, Path):
        return io.BytesIO(source.read_bytes())
    return source


def _common_root(files: Sequence[str], folders: Sequence[str]) -> str:
    """``"top/"`` when the archive's top level is that one folder, else ``""``.

    ``folders`` are the directory entries: an empty folder is nothing else,
    and a top-level one means the files' shared folder is no wrapper (a v2
    store's ``hot/`` next to an empty ``warm/``). VCS and OS folders do not count.
    """
    if not files or any("/" not in path for path in files):
        return ""
    tops = {path.split("/", 1)[0] for path in (*files, *folders)} - IGNORED_FOLDERS
    return f"{tops.pop()}/" if len(tops) == 1 else ""


def _zip_is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0xFFFF
    return stat.S_ISLNK(mode)


def _binary_reason(path: str) -> str | None:
    """The skip reason of a file whose suffix names a binary format, else ``None``."""
    suffix = PurePosixPath(path).suffix.lower()
    if suffix not in BINARY_SUFFIXES:
        return None
    return NESTED_ARCHIVE_REASON if suffix == ".zip" else ATTACHMENT_REASON


def _inflate(
    archive: zipfile.ZipFile, info: zipfile.ZipInfo, cap: int
) -> tuple[bytes, int, Exception | None]:
    """Unpack one entry, at most ``cap + 1`` bytes of it.

    Returns the content, the number of bytes inflated (also when the read
    failed half way, so they still count against the total) and the error
    that stopped the read, if any.
    """
    chunks: list[bytes] = []
    inflated = 0
    try:
        with archive.open(info) as handle:
            while inflated <= cap:
                chunk = handle.read(min(_READ_CHUNK, cap + 1 - inflated))
                if not chunk:
                    break
                chunks.append(chunk)
                inflated += len(chunk)
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, EOFError) as exc:
        return b"", inflated, exc
    return b"".join(chunks), inflated, None


def _zip_mtime(info: zipfile.ZipInfo) -> datetime | None:
    """The entry's mtime: exact from the extended-timestamp field when present.

    Without it, a zip stores only the zipping machine's local wall-clock
    time, with no zone; it is read as UTC (off by that machine's offset —
    acceptable for the last-resort date of the timestamp order).
    """
    extra = info.extra
    offset = 0
    while offset + 4 <= len(extra):
        header_id, size = struct.unpack_from("<HH", extra, offset)
        body = extra[offset + 4 : offset + 4 + size]
        if header_id == _ZIP_EXTENDED_TIMESTAMP and len(body) >= 5 and body[0] & 0x1:
            (seconds,) = struct.unpack_from("<i", body, 1)
            return datetime.fromtimestamp(seconds, tz=UTC)
        offset += 4 + size
    if tuple(info.date_time) == _ZIP_NO_TIME:
        return None
    try:
        return datetime(*info.date_time, tzinfo=UTC)
    except ValueError:
        return None


def _too_large(size: int, limits: ImportLimits) -> str:
    return (
        f"file is {_size(size)}, over the per-file limit of {_size(limits.max_item_bytes)}; "
        f"not imported"
    )


def _check_count(count: int, limits: ImportLimits) -> None:
    if count > limits.max_items:
        raise ImportLimitError(
            f"this import has more than {limits.max_items} files, the limit per call "
            f"({limits.describe()}). Fix: split it into several calls; sending a file "
            f"again that was already imported is safe, it is reported as already imported."
        )


def _check_total(total: int, limits: ImportLimits) -> None:
    if total > limits.max_total_bytes:
        raise ImportLimitError(
            f"this import holds more than {_size(limits.max_total_bytes)} of file content, "
            f"the limit per call ({limits.describe()}). Fix: split it into several calls; "
            f"sending a file again that was already imported is safe."
        )


def _size(count: int) -> str:
    if count >= _MIB:
        return f"{count / _MIB:.1f} MB".replace(".0 MB", " MB")
    if count >= 1024:
        return f"{count / 1024:.0f} KB"
    return f"{count} bytes"


__all__ = [
    "ATTACHMENT_REASON",
    "BATCH_LIMITS",
    "BINARY_SUFFIXES",
    "CLI_LIMITS",
    "COMPRESSION_REASON",
    "IGNORED_FILES",
    "IGNORED_FOLDERS",
    "NESTED_ARCHIVE_REASON",
    "SYMLINK_REASON",
    "TEXT_SUFFIXES",
    "UNDECODABLE_REASON",
    "UNSAFE_PATH_REASON",
    "UPLOAD_LIMITS",
    "ImportLimitError",
    "ImportLimits",
    "LoadResult",
    "PathFilter",
    "SourceItem",
    "UnsafePathError",
    "check_limits",
    "is_ignored",
    "item_from_text",
    "items_from_batch",
    "items_from_directory",
    "items_from_file",
    "items_from_zip",
    "make_item",
    "normalize_item_path",
    "not_text_reason",
    "path_sort_key",
]
