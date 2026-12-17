"""Checks of a palaia backup archive, and of the data one is made from, with
nothing but the Python standard library.

Two places use these checks and must agree on them:

* ``palaia restore`` (:mod:`palaia_hub.restore`) passes every byte it
  unpacks through :class:`TarCheck`, and moves nothing into the target
  folder unless the whole archive passed.
* The installer (``v3/deploy/get-palaia.sh``, ``PALAIA_FRESH=1``) runs this
  very file with the Python of the image it pulled, before it deletes any of
  the data of palaia::

      python3 -I -c "$FRESH_CHECK_PY" COMMAND [PATH]

  That image may be older than the installer, so the installer carries this
  file as text and a test keeps the two identical. Therefore this file holds
  no single quote character (the installer keeps it in single quotes) and
  imports nothing outside the standard library.

The commands, each exiting 0 only when all is well:

``duty HOME``
    Prints ``sealed`` when every archive of HOME must be encrypted and the
    backup key is there, ``no-key`` when one must be encrypted but the key
    file is missing (no archive may be written then), else ``plain``.
``writer``
    Whether the palaia in this Python writes encrypted archives (SPEC-705)
    and reads each one with :func:`read_archive` before encrypting it.
``readable HOME``
    Whether every folder and file under HOME can be read by whoever runs
    this; a backup would otherwise leave out what it cannot read.
``plain FILE`` / ``sealed FILE``
    Whether FILE is a complete, undamaged archive of that kind.

**One reader.** :func:`read_archive` is the only code that reads the
``tar.gz`` of a backup: ``palaia restore`` runs it to unpack, the installer
runs it (through ``plain``) before it releases the data for deletion, and
the backup itself runs it on every archive it writes, before the archive is
encrypted (:mod:`palaia_hub.backup`). An archive one of them accepts, the
others accept too.

Why a check of its own: Python ``tarfile`` ends an archive, without an
error, at the first header after the first member that is damaged, cut off
or empty (a wrong checksum, but also a number field such as the owner that
is not a number), and it stops reading at the end marker, so the gzip
checksum behind it is never read. GNU tar reports all of these.
:class:`TarCheck` reads the archive block by block to its required end:
every header checksum, every size, the two zero blocks that end an archive
and only zeros after them; the gzip layer is read to its very end, which
checks its CRC and length. :func:`read_archive` then holds what tarfile
read against what :class:`TarCheck` read, member by member: where each one
starts and how much data it has. A member tarfile stopped before, or read
differently, refuses the archive.
"""

from __future__ import annotations

import gzip
import os
import sqlite3
import sys
import tarfile
import weakref
import zipfile
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO, Protocol

#: Kept equal to :mod:`palaia_hub.backup_crypto` and the stores by a test.
KEY_FILE_NAME = "backup-key.json"
KEY_MEMBER = "key.age"
PAYLOAD_MEMBER = "backup.tar.gz.age"
CREDENTIALS_DB_NAME = "credentials.sqlite3"
CREDENTIALS_TABLE = "credentials"
SECRETS_DB_NAME = "secrets.sqlite3"
SECRETS_KEY_NAME = "secrets.key"
CREDENTIAL_VALUES_TABLE = "credential_values"
UPSTREAM_OAUTH_TABLE = "upstream_oauth"

#: The start of the name of every private folder ``palaia restore`` makes in
#: the folder it restores into (:mod:`palaia_hub.restore` uses this one).
#: One that an earlier restore left there can hold the hub files from before
#: that restore, credential stores and their key included.
RESTORE_FOLDER_PREFIX = ".palaia-restore-"
#: The lock file earlier builds of a restore held in that folder: no backup
#: holds it.
RESTORE_LOCK_NAME = ".palaia-restore.lock"
#: The files that, in a folder an earlier restore kept, oblige every archive
#: to be encrypted whatever they hold: the secret store (any secret, a
#: Telegram bot token too), the key that opens it, and the backup key of a
#: hub that had a backup password. The hub home itself is held to its
#: credential rows only (:func:`credential_holders`).
KEPT_SECRET_FILES = (SECRETS_DB_NAME, SECRETS_KEY_NAME, KEY_FILE_NAME)

AGE_HEADER = b"age-encryption.org/v1\n"

BLOCK = 512
_CHUNK = 1 << 16

#: The member types whose data follows their header, as tarfile and GNU tar
#: read them: regular files (and the contiguous ones, read as regular).
_DATA_TYPES = frozenset(b"0\x007")
#: Headers that describe the member after them: a pax header, a pax global
#: header, a GNU long name and a GNU long link name. Their data is read.
_META_TYPES = frozenset(b"xgLK")
#: Members without data: hard link, symlink, character and block device,
#: folder, FIFO.
_PLAIN_TYPES = frozenset(b"123456")
#: The most a header for the next member may carry; palaia writes a few
#: hundred bytes. A bound, so a damaged size cannot exhaust memory.
_META_LIMIT = 16 << 20


class ArchiveDamaged(Exception):  # noqa: N818 - reads as a sentence in a message
    """The archive is not complete or not undamaged. A plain sentence."""


def _number(field: bytes, what: str, offset: int) -> int:
    """A header number field, read the way tarfile and GNU tar read it:
    octal digits ended by NUL or space, or base-256 when the first byte has
    its top bit set."""
    if field[0] in (0o200, 0o377):
        value = 0
        for byte in field[1:]:
            value = value * 256 + byte
        if field[0] == 0o377:
            value = -(256 ** (len(field) - 1) - value)
        return value
    text = field.split(b"\x00", 1)[0].strip()
    if not text:
        return 0
    if any(byte not in b"01234567" for byte in text):
        raise ArchiveDamaged(f"the tar header at byte {offset} has a damaged {what} field")
    return int(text, 8)


def _checksum_ok(header: bytes, offset: int) -> bool:
    stored = _number(header[148:156], "checksum", offset)
    rest = header[:148] + b" " * 8 + header[156:]
    unsigned = sum(rest)
    signed = sum(byte - 256 if byte > 127 else byte for byte in rest)
    return stored in (unsigned, signed)


def _pax_size(data: bytes, offset: int) -> int | None:
    """The ``size`` a pax header sets for the next member, if any; every
    record must be whole and well formed."""
    size = None
    position = 0
    while position < len(data):
        space = data.find(b" ", position)
        if space < 0 or not data[position:space].isdigit():
            raise ArchiveDamaged(f"the pax header at byte {offset} is damaged")
        length = int(data[position:space])
        record = data[position : position + length]
        if length <= space - position or len(record) != length or not record.endswith(b"\n"):
            raise ArchiveDamaged(f"the pax header at byte {offset} is damaged")
        keyword, equals, value = record[space - position + 1 : -1].partition(b"=")
        if not equals or not keyword:
            raise ArchiveDamaged(f"the pax header at byte {offset} is damaged")
        if keyword == b"size":
            if not value.isdigit():
                raise ArchiveDamaged(f"the pax header at byte {offset} has a damaged size")
            size = int(value)
        position += length
    return size


class TarCheck:
    """Reads a tar stream block by block and raises :class:`ArchiveDamaged`
    at the first thing that is not right. Feed it every byte of the
    uncompressed archive, in order, then call :meth:`finish`."""

    def __init__(self) -> None:
        self._pending = bytearray()
        self._offset = 0
        self._skip = 0
        self._meta: bytearray | None = None
        self._meta_type = 0
        self._meta_size = 0
        self._meta_at = 0
        self._next_size: int | None = None
        self._describes_next = False
        self._ended_at: int | None = None
        self._zeros_after = 0
        self._starts_at: int | None = None
        self.members = 0
        #: Every member as (where its first header starts, its data size),
        #: the way tarfile reports them as ``offset`` and ``size``.
        self.layout: list[tuple[int, int]] = []

    def feed(self, data: bytes) -> None:
        if self._ended_at is not None:
            self._after_end(data)
            return
        self._pending.extend(data)
        while True:
            if self._skip:
                take = min(self._skip, len(self._pending))
                if not take:
                    return
                if self._meta is not None and len(self._meta) < self._meta_size:
                    want = self._meta_size - len(self._meta)
                    self._meta.extend(self._pending[: min(take, want)])
                del self._pending[:take]
                self._offset += take
                self._skip -= take
                if not self._skip and self._meta is not None:
                    self._end_meta()
                continue
            if len(self._pending) < BLOCK:
                return
            header = bytes(self._pending[:BLOCK])
            del self._pending[:BLOCK]
            at = self._offset
            self._offset += BLOCK
            if not any(header):
                if self._describes_next:
                    raise ArchiveDamaged(
                        f"the archive ends at byte {at} right after a header for a next member"
                    )
                self._ended_at = at
                rest = bytes(self._pending)
                self._pending.clear()
                self._after_end(rest)
                return
            self._header(header, at)

    def _header(self, header: bytes, at: int) -> None:
        if not _checksum_ok(header, at):
            raise ArchiveDamaged(f"the tar header at byte {at} is damaged (its checksum is wrong)")
        size = _number(header[124:136], "size", at)
        if size < 0:
            raise ArchiveDamaged(f"the tar header at byte {at} has a damaged size field")
        kind = header[156]
        if kind in _META_TYPES:
            if size > _META_LIMIT:
                raise ArchiveDamaged(f"the tar header at byte {at} is damaged (a header too long)")
            if kind != ord("g") and self._starts_at is None:
                self._starts_at = at
            self._meta = bytearray()
            self._meta_type = kind
            self._meta_size = size
            self._meta_at = at
            self._describes_next = kind != ord("g")
            self._skip = -(-size // BLOCK) * BLOCK
            if not self._skip:
                self._end_meta()
            return
        if kind in _DATA_TYPES:
            if self._next_size is not None:
                size = self._next_size
            self._skip = -(-size // BLOCK) * BLOCK
        elif kind in _PLAIN_TYPES:
            if size or self._next_size:
                raise ArchiveDamaged(
                    f"the tar header at byte {at} gives data to a member that has none"
                )
        else:
            raise ArchiveDamaged(
                f"the tar header at byte {at} is damaged (an unknown member type {chr(kind)!r})"
            )
        self.layout.append((at if self._starts_at is None else self._starts_at, size))
        self._starts_at = None
        self._next_size = None
        self._describes_next = False
        self.members += 1

    def _end_meta(self) -> None:
        data = bytes(self._meta or b"")
        self._meta = None
        if self._meta_type == ord("x"):
            size = _pax_size(data, self._meta_at)
            if size is not None:
                self._next_size = size
        elif self._meta_type == ord("g"):
            _pax_size(data, self._meta_at)

    def _after_end(self, data: bytes) -> None:
        if any(data):
            raise ArchiveDamaged(
                f"the archive holds data after its end marker at byte {self._ended_at}"
            )
        self._zeros_after += len(data)

    def finish(self) -> int:
        """How many members the archive holds; raises unless it reached its
        required end: a zero block, a second one, and only zeros after."""
        if self._ended_at is None:
            raise ArchiveDamaged(
                f"the archive is cut off: it ends at byte {self._offset + len(self._pending)} "
                "without its end marker"
            )
        if self._zeros_after < BLOCK:
            raise ArchiveDamaged("the archive is cut off: its end marker is not complete")
        return self.members


class Readable(Protocol):
    def read(self, size: int = -1, /) -> bytes: ...


class CheckedReader:
    """A file object that hands every byte it reads to a :class:`TarCheck`,
    for a reader (tarfile) that would not look at every byte itself."""

    def __init__(self, source: Readable, check: TarCheck) -> None:
        self._source = source
        self._check = check

    def read(self, size: int = -1) -> bytes:
        data = self._source.read(size)
        self._check.feed(data)
        return data


#: Every error the gzip layer raises for a damaged or cut off stream.
GZIP_ERRORS = (OSError, EOFError, zlib.error)

#: What :func:`read_archive` does with each member tarfile read: unpack it
#: (``palaia restore``) or only check it (:func:`check_member`).
Extract = Callable[[tarfile.TarFile, tarfile.TarInfo], None]

#: Where :func:`check_member` pretends to unpack: never created or written.
_NOWHERE = "/nonexistent/palaia-restore-check"


#: The kind of each path the members read so far unpack, per archive
#: (``True`` for a folder), for the check below.
_KINDS: weakref.WeakKeyDictionary[tarfile.TarFile, dict[str, bool]] = weakref.WeakKeyDictionary()


def check_member(tar: tarfile.TarFile, member: tarfile.TarInfo) -> None:
    """Refuse a member ``palaia restore`` would refuse to unpack, without
    unpacking it: what the ``data`` filter refuses (an absolute path, a path
    or a link out of the folder, a device file), a hard link to a member
    that is not before it, and a member that cannot be unpacked where the
    members before it put something else: below a file, or a file where a
    folder is or the other way round (#982)."""
    data_filter = getattr(tarfile, "data_filter", None)
    if data_filter is None:
        raise ArchiveDamaged("this Python cannot check what an archive would unpack")
    try:
        data_filter(member, _NOWHERE)
    except tarfile.FilterError as exc:
        raise ArchiveDamaged(f"the archive holds a member that is not restored ({exc})") from exc
    kinds = _KINDS.setdefault(tar, {})
    name = os.path.normpath(member.name)
    parts = name.split("/")
    for depth in range(1, len(parts)):
        above = "/".join(parts[:depth])
        if kinds.get(above) is False:
            raise ArchiveDamaged(
                f"the archive holds {member.name} below {above}, which it holds as a file"
            )
        # Unpacking the member makes every folder above it (#1049): a file
        # of that name after it can no longer be unpacked.
        kinds.setdefault(above, True)
    earlier = kinds.get(name)
    if earlier is not None and earlier != member.isdir():
        raise ArchiveDamaged(f"the archive holds {member.name} as a file and as a folder")
    kinds[name] = member.isdir()
    if member.islnk():
        target = os.path.normpath(member.linkname)
        members = tar.members  # type: ignore[attr-defined]  # every member read so far
        earlier = members[: members.index(member)]
        if not any(os.path.normpath(m.name) == target and m.isreg() for m in earlier):
            raise ArchiveDamaged(
                f"the archive links {member.name} to {member.linkname}, which is not before it"
            )


def read_archive(raw: Readable, extract: Extract = check_member) -> int:
    """Read the ``tar.gz`` stream ``raw`` to its very end, with tarfile, and
    hand every member to ``extract``; how many members it holds.

    Every byte tarfile reads passes through :class:`TarCheck`; the gzip
    layer is read to its end (CRC, length), and what tarfile read is held
    against what :class:`TarCheck` read, member by member. Raises
    :class:`ArchiveDamaged` for any damage; what ``extract`` raises (a full
    disk while unpacking, say) comes out as it is.
    """
    check = TarCheck()
    read: list[tuple[int, int]] = []
    try:
        with gzip.GzipFile(fileobj=raw, mode="rb") as unzipped:  # type: ignore[call-overload]
            checked = CheckedReader(unzipped, check)
            tar = tarfile.open(  # type: ignore[call-overload]  # noqa: SIM115 - closed below
                fileobj=checked, mode="r|", encoding="utf-8", errors="surrogateescape"
            )
            try:
                while (member := tar.next()) is not None:
                    read.append((member.offset, member.size))
                    extract(tar, member)
            finally:
                tar.close()
            while checked.read(_CHUNK):
                pass
    except tarfile.TarError as exc:
        raise ArchiveDamaged(f"the archive is damaged ({exc})") from exc
    except ArchiveDamaged:
        raise
    except GZIP_ERRORS as exc:
        if isinstance(exc, OSError) and exc.errno is not None:
            raise
        raise ArchiveDamaged(f"the compressed archive is damaged or cut off ({exc})") from exc
    held = check.finish()
    if read != check.layout:
        raise ArchiveDamaged(
            f"the archive holds {held} members, but only {len(read)} could be read"
            if len(read) != held
            else "the archive reads differently than it is laid out"
        )
    return held


def check_plain_stream(raw: IO[bytes]) -> int:
    """Whether the ``tar.gz`` stream ``raw`` restores: :func:`read_archive`,
    every member checked and none unpacked. How many members it holds."""
    return read_archive(raw)


def check_plain_archive(path: Path) -> int:
    with path.open("rb") as raw:
        return check_plain_stream(raw)


def check_sealed_archive(path: Path) -> None:
    """The encrypted archive (SPEC-705): a zip holding the encrypted key and
    the encrypted payload, every member read back against its CRC. The
    payload itself opens only with the password; age checks it then."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            if not {KEY_MEMBER, PAYLOAD_MEMBER} <= names:
                raise ArchiveDamaged("this is not an encrypted palaia backup")
            bad = archive.testzip()
            if bad is not None:
                raise ArchiveDamaged(f"the member {bad} of the archive is damaged")
            for member in (KEY_MEMBER, PAYLOAD_MEMBER):
                with archive.open(member) as handle:
                    if handle.read(len(AGE_HEADER)) != AGE_HEADER:
                        raise ArchiveDamaged(f"the member {member} is not encrypted")
    except (zipfile.BadZipFile, *GZIP_ERRORS) as exc:
        raise ArchiveDamaged(f"the archive is damaged or cut off ({exc})") from exc


def _holds_rows(path: Path, table: str) -> bool:
    """Whether ``table`` in the database ``path`` holds a row. A table that
    does not exist holds none; anything else that cannot be read counts as
    holding one, so a damaged file never lets a plain archive through."""
    if not path.exists():
        return False
    try:
        # Not read only: a WAL database whose -shm is gone cannot be opened
        # read only, and would then count as holding a row on every hub.
        conn = sqlite3.connect(path)
        try:
            return conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None  # noqa: S608 - fixed names
        finally:
            conn.close()
    except sqlite3.OperationalError as exc:
        return "no such table" not in str(exc)
    except sqlite3.Error:
        return True


def _stores_credentials(folder: Path) -> bool:
    return (
        _holds_rows(folder / SECRETS_DB_NAME, CREDENTIAL_VALUES_TABLE)
        or _holds_rows(folder / SECRETS_DB_NAME, UPSTREAM_OAUTH_TABLE)
        or _holds_rows(folder / CREDENTIALS_DB_NAME, CREDENTIALS_TABLE)
    )


def _keeps_secrets(folder: Path) -> bool:
    """Whether a folder an earlier restore kept holds a secret store, its
    key or a backup key (:data:`KEPT_SECRET_FILES`), or a credential."""
    return any(os.path.lexists(folder / name) for name in KEPT_SECRET_FILES) or _stores_credentials(
        folder
    )


def credential_holders(home: Path) -> list[Path]:
    """The folders that put a credential into an archive of ``home``:
    ``home`` itself when it stores one, and every folder an earlier restore
    left in it (:data:`RESTORE_FOLDER_PREFIX`) that holds a secret store, its
    key, a backup key or a credential (:func:`_keeps_secrets`): such a
    folder is a whole hub home from before that restore, maybe one that had
    a backup password. A restore moves aside everything in its target, the
    folders an earlier one left included, so these are looked for inside
    each other too. A folder that cannot be listed counts as holding one."""
    holders = [home] if _stores_credentials(home) else []
    pending = [home]
    while pending:
        parent = pending.pop(0)
        try:
            children = sorted(parent.iterdir()) if parent.is_dir() else []
        except OSError:
            if parent not in holders:
                holders.append(parent)
            continue
        for child in children:
            if (
                child.name.startswith(RESTORE_FOLDER_PREFIX)
                and not child.is_symlink()
                and child.is_dir()
            ):
                if _keeps_secrets(child):
                    holders.append(child)
                pending.append(child)
    return holders


def credentials_stored(home: Path) -> bool:
    """Whether an archive of the hub at ``home`` would carry a credential:
    its shape in the credential store or its value in the secret store
    (SPEC-705), or a sign-in to an outside server with its tokens or client
    secret (SPEC-706), in the hub itself or in a folder an earlier restore
    left in it (:func:`credential_holders`). Once one exists every archive
    must be encrypted, key file or not."""
    return bool(credential_holders(home))


def encryption_duty(home: Path) -> str:
    """``sealed``, ``no-key`` or ``plain``: see the module docstring."""
    if (home / KEY_FILE_NAME).exists():
        return "sealed"
    if credentials_stored(home):
        return "no-key"
    return "plain"


def writer_encrypts() -> bool:
    """Whether the palaia installed next to this Python writes an encrypted
    archive whenever a backup password is set (SPEC-705), and reads the
    inside of each with :func:`read_archive` before it encrypts it: nobody
    can check that inside later without the password."""
    try:
        from palaia_hub import backup, backup_crypto  # noqa: PLC0415 - only in the image
    except ImportError:
        return False
    return (
        hasattr(backup, "ArchivePlan")
        and hasattr(backup_crypto, "write_sealed_archive")
        and getattr(backup, "ARCHIVE_READ_BACK", False) is True
    )


#: What a backup leaves out, relative to the home: the downloaded models
#: and the search index of each memory (``palaia_hub.backup`` holds the same, a
#: test keeps them equal). A folder of them is never looked into (#963).
LEFT_OUT_FOLDERS = ("models/fastembed", "models/huggingface")
LEFT_OUT_INDEX = ".palaia/index.sqlite3"


def _left_out(rel: str) -> bool:
    if any(rel == f or rel.startswith(f + "/") for f in LEFT_OUT_FOLDERS):
        return True
    for suffix in ("", "-wal", "-shm", "-journal"):
        if rel.endswith(LEFT_OUT_INDEX + suffix):
            return True
    return False


def unreadable(home: Path) -> Iterator[str]:
    """Every folder under ``home`` that cannot be listed and every file that
    cannot be opened for reading, but for what a backup leaves out anyway.
    Symlinks are not followed, as the backup never follows or stores them."""
    errors: list[OSError] = []
    for dirpath, dirnames, filenames in os.walk(home, onerror=errors.append, followlinks=False):
        dirnames[:] = [
            d for d in dirnames if not _left_out(os.path.relpath(os.path.join(dirpath, d), home))
        ]
        while errors:
            error = errors.pop(0)
            yield f"{error.filename}: {error.strerror}"
        for name in filenames:
            path = os.path.join(dirpath, name)
            if _left_out(os.path.relpath(path, home)):
                continue
            try:
                if os.path.islink(path):
                    continue
                flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
                os.close(os.open(path, flags))
            except OSError as exc:
                yield f"{path}: {exc.strerror}"
    while errors:
        error = errors.pop(0)
        yield f"{error.filename}: {error.strerror}"


def main(argv: list[str]) -> int:
    os.umask(0o077)
    command, args = (argv[0], argv[1:]) if argv else ("", [])
    try:
        if command == "duty" and len(args) == 1:
            print(encryption_duty(Path(args[0])))
        elif command == "writer" and not args:
            if not writer_encrypts():
                print("this palaia cannot write an encrypted backup", file=sys.stderr)
                return 1
        elif command == "readable" and len(args) == 1:
            problems = list(unreadable(Path(args[0])))
            if problems:
                print("\n".join(problems), file=sys.stderr)
                return 1
        elif command == "plain" and len(args) == 1:
            check_plain_archive(Path(args[0]))
        elif command == "sealed" and len(args) == 1:
            check_sealed_archive(Path(args[0]))
        else:
            print("usage: duty HOME | writer | readable HOME | plain FILE | sealed FILE")
            return 2
    except ArchiveDamaged as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"{exc.filename}: {exc.strerror}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
