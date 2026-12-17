"""Damage anywhere in a backup archive is found before anything is changed
(last-round finding H1).

Python's ``tarfile`` ends an archive without an error at the first damaged,
cut-off or empty header after the first member, and stops reading at the
end marker. ``palaia restore`` used to restore the members before such a
header, report success and replace the hub with them; the installer's fresh
start used to accept an archive whose gzip checksum was wrong and delete the
data. Both now run :mod:`palaia_hub.backup_check`, and these tests damage
every layer of the archive in turn: each TAR header, a size, a pax record,
the end marker, the bytes after it, the gzip checksum and length, the bytes
after the gzip stream, and the TAR inside an encrypted archive.

A good archive written by palaia itself, plain and encrypted, passes, so the
check never stands in the way of a real restore.
"""

from __future__ import annotations

import gzip
import io
import os
import tarfile
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from palaia_hub import backup_check, backup_crypto
from palaia_hub.backup import ArchivePlan, write_archive_file
from palaia_hub.backup_check import ArchiveDamaged, check_plain_archive, check_sealed_archive
from palaia_hub.restore import RestoreError, restore_archive

PASSWORD = "first backup password"  # noqa: S105 - test fixture


def _tar(*, long_name: bool = False) -> bytes:
    """A small TAR as palaia writes one: folders, files, one with a pax
    header (a long name), and its end marker padded to a full record."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as tar:
        folder = tarfile.TarInfo("vaults")
        folder.type = tarfile.DIRTYPE
        tar.addfile(folder)
        for index in range(5):
            data = f"# note {index}\n".encode() * (index * 40 + 1)
            info = tarfile.TarInfo(f"vaults/note-{index}.md")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        if long_name:
            data = b"control note\n"
            info = tarfile.TarInfo("vaults/" + "n" * 150 + ".md")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _offsets(raw: bytes) -> list[int]:
    """The header offset of every member, pax headers not counted."""
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r") as tar:
        return [member.offset for member in tar]


def _end_marker(raw: bytes) -> int:
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r") as tar:
        members = tar.getmembers()
    last = members[-1]
    return last.offset_data + -(-last.size // 512) * 512


def _flip(raw: bytes, at: int) -> bytes:
    changed = bytearray(raw)
    changed[at] ^= 0x01
    return bytes(changed)


def _header_checksum(index: int) -> Callable[[bytes], bytes]:
    def damage(raw: bytes) -> bytes:
        # A byte of the member's name: the header's checksum no longer fits.
        return _flip(raw, _offsets(raw)[index] + 10)

    damage.__name__ = f"header_{index}_checksum"
    return damage


def _size_field(raw: bytes) -> bytes:
    """The last file's size (three blocks of data) set to seven bytes, with a
    checksum that fits again: the reader loses its place in the archive."""
    at = _offsets(raw)[5]
    header = bytearray(raw[at : at + 512])
    header[124:136] = b"%011o\x00" % 7
    header[148:156] = b" " * 8
    header[148:156] = b"%06o\x00 " % sum(header)
    return raw[:at] + bytes(header) + raw[at + 512 :]


def _pax_record(raw: bytes) -> bytes:
    """A pax header whose record length is wrong, checksum fixed."""
    tar = _tar(long_name=True)
    start = next(
        at
        for at in range(0, len(tar), 512)
        if tar[at + 156] == ord("x") and tar[at + 257 : at + 262] == b"ustar"
    )
    header = bytearray(tar[start : start + 512])
    data = bytearray(tar[start + 512 : start + 1024])
    data[0:2] = b"99"
    header[148:156] = b" " * 8
    header[148:156] = b"%06o\x00 " % sum(header)
    return tar[:start] + bytes(header) + bytes(data) + tar[start + 1024 :]


def _refit(header: bytearray) -> bytes:
    """``header`` with a checksum that fits it again."""
    header[148:156] = b" " * 8
    header[148:156] = b"%06o\x00 " % sum(header)
    return bytes(header)


def _number_field(name: str, start: int, end: int) -> Callable[[bytes], bytes]:
    """The third member's number field ``name`` holds a letter, its
    checksum made to fit again (extra round J1.1): tarfile stops reading at
    such a header without an error, and the installer's own parser used to
    count every member and pass the archive."""

    def damage(raw: bytes) -> bytes:
        at = _offsets(raw)[2]
        header = bytearray(raw[at : at + 512])
        header[start:end] = b"0" * (end - start - 3) + b"x0\x00"
        return raw[:at] + _refit(header) + raw[at + 512 :]

    damage.__name__ = f"{name}_field"
    return damage


def _no_end_marker(raw: bytes) -> bytes:
    return raw[: _end_marker(raw)]


def _half_end_marker(raw: bytes) -> bytes:
    return raw[: _end_marker(raw) + 512]


def _cut_in_a_member(raw: bytes) -> bytes:
    return raw[: _offsets(raw)[4] + 512 + 100]


def _cut_in_a_header(raw: bytes) -> bytes:
    return raw[: _offsets(raw)[3] + 200]


def _data_after_the_end(raw: bytes) -> bytes:
    return _flip(raw, _end_marker(raw) + 1500)


def _empty_header_inside(raw: bytes) -> bytes:
    """A zero block where the third member's header was, its data after it."""
    at = _offsets(raw)[3]
    return raw[:at] + b"\x00" * 512 + raw[at + 512 :]


TAR_DAMAGE: list[Callable[[bytes], bytes]] = [
    _header_checksum(1),
    _header_checksum(2),
    _header_checksum(5),
    _size_field,
    _pax_record,
    _no_end_marker,
    _half_end_marker,
    _cut_in_a_member,
    _cut_in_a_header,
    _data_after_the_end,
    _empty_header_inside,
    _number_field("mode", 100, 108),
    _number_field("uid", 108, 116),
    _number_field("gid", 116, 124),
    _number_field("mtime", 136, 148),
    _number_field("devmajor", 329, 337),
    _number_field("devminor", 337, 345),
]


def _gzip_crc(raw: bytes) -> bytes:
    data = bytearray(gzip.compress(raw))
    data[-8] ^= 0xFF
    return bytes(data)


def _gzip_length(raw: bytes) -> bytes:
    data = bytearray(gzip.compress(raw))
    data[-4] ^= 0x01
    return bytes(data)


def _gzip_cut(raw: bytes) -> bytes:
    return gzip.compress(raw)[:-6]


def _gzip_trailing_garbage(raw: bytes) -> bytes:
    return gzip.compress(raw) + b"not gzip"


def _gzip_deflate_data(raw: bytes) -> bytes:
    data = bytearray(gzip.compress(raw))
    data[len(data) // 2] ^= 0xFF
    return bytes(data)


GZIP_DAMAGE: list[Callable[[bytes], bytes]] = [
    _gzip_crc,
    _gzip_length,
    _gzip_cut,
    _gzip_trailing_garbage,
    _gzip_deflate_data,
]


def _every_damage() -> list[tuple[str, Callable[[bytes], bytes]]]:
    cases = [(d.__name__, lambda raw, d=d: gzip.compress(d(raw))) for d in TAR_DAMAGE]
    return cases + [(d.__name__, d) for d in GZIP_DAMAGE]


DAMAGE = _every_damage()
IDS = [name for name, _ in DAMAGE]


def _live_hub(tmp_path: Path) -> Path:
    into = tmp_path / "data"
    (into / "vaults").mkdir(parents=True)
    (into / "config.yaml").write_text("mode: cloud\n", encoding="utf-8")
    (into / "vaults" / "control.md").write_text("the control note\n", encoding="utf-8")
    return into


def _tree(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def test_every_damage_case_really_damages_the_archive() -> None:
    """The damage functions themselves: GNU tar would refuse each archive,
    and none equals the good one."""
    good = gzip.compress(_tar())
    for name, damage in DAMAGE:
        assert damage(_tar()) != good, name


def test_a_good_archive_passes_with_every_member_counted(tmp_path: Path) -> None:
    for long_name in (False, True):
        raw = _tar(long_name=long_name)
        path = tmp_path / f"good-{long_name}.tar.gz"
        path.write_bytes(gzip.compress(raw))
        assert check_plain_archive(path) == len(_offsets(raw))


@pytest.mark.parametrize(("name", "damage"), DAMAGE, ids=IDS)
def test_the_check_finds_damage_anywhere_in_a_plain_archive(
    tmp_path: Path, name: str, damage: Callable[[bytes], bytes]
) -> None:
    path = tmp_path / "damaged.tar.gz"
    path.write_bytes(damage(_tar(long_name=True)))
    with pytest.raises(ArchiveDamaged):
        check_plain_archive(path)


@pytest.mark.parametrize(("name", "damage"), DAMAGE, ids=IDS)
def test_restore_changes_nothing_for_damage_anywhere(
    tmp_path: Path, name: str, damage: Callable[[bytes], bytes]
) -> None:
    """The reported case is ``header_1_checksum``: a valid gzip whose second
    TAR header is damaged restored one member, said so, and replaced the
    hub, its control note gone."""
    path = tmp_path / "damaged.tar.gz"
    path.write_bytes(damage(_tar(long_name=True)))
    into = _live_hub(tmp_path)
    before = _tree(into)

    with pytest.raises(RestoreError, match="Nothing in"):
        restore_archive(path, into, password=lambda: "", replace=True)

    assert _tree(into) == before
    assert sorted(p.name for p in into.iterdir()) == ["config.yaml", "vaults"]


def _with(*members: tuple[tarfile.TarInfo, bytes | None]) -> bytes:
    """A TAR of one note and then ``members``, each written as given."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.PAX_FORMAT) as tar:
        note = tarfile.TarInfo("note.md")
        note.size = 5
        tar.addfile(note, io.BytesIO(b"note\n"))
        for info, data in members:
            if data is None:
                tar.addfile(info)
            else:
                # addfile copies `size` bytes whatever the member's type.
                tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _member(name: str, kind: bytes, *, linkname: str = "", size: int = 0) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = linkname
    info.size = size
    return info


#: Archives with a sound layout whose members ``palaia restore`` refuses to
#: unpack; the installer's check must refuse them too (extra round J1).
REFUSED: dict[str, bytes] = {
    # What palaia wrote for a SQLite file with a second name (J1.2).
    "hard_link_with_data": _with(
        (_member("copy.sqlite3", tarfile.LNKTYPE, linkname="note.md", size=7), b"sqlite!")
    ),
    "hard_link_to_nothing": _with((_member("copy.md", tarfile.LNKTYPE, linkname="gone.md"), None)),
    "hard_link_to_a_later_member": _with(
        (_member("first.md", tarfile.LNKTYPE, linkname="later.md"), None),
        (_member("later.md", tarfile.REGTYPE, size=2), b"x\n"),
    ),
    "link_to_an_absolute_path": _with(
        (_member("vaults/outside", tarfile.SYMTYPE, linkname="/srv/notes"), None)
    ),
    "link_out_of_the_folder": _with(
        (_member("vaults/up", tarfile.SYMTYPE, linkname="../../etc"), None)
    ),
    "name_out_of_the_folder": _with((_member("../palaia.md", tarfile.REGTYPE, size=2), b"x\n")),
    "device_file": _with((_member("vaults/null", tarfile.CHRTYPE), None)),
}


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_what_restore_refuses_the_check_refuses(tmp_path: Path, name: str) -> None:
    """One reader: the check and restore agree on every archive."""
    path = tmp_path / "refused.tar.gz"
    path.write_bytes(gzip.compress(REFUSED[name]))
    into = _live_hub(tmp_path)
    before = _tree(into)
    with pytest.raises(RestoreError, match="Nothing in"):
        restore_archive(path, into, password=lambda: "", replace=True)
    assert _tree(into) == before
    with pytest.raises(ArchiveDamaged):
        check_plain_archive(path)
    # The command the installer runs; it sets the umask, so the test's is
    # put back for the tests after it.
    umask = os.umask(0o022)
    try:
        assert backup_check.main(["plain", str(path)]) == 1
    finally:
        os.umask(umask)


def test_a_hard_link_to_an_earlier_file_restores_and_passes(tmp_path: Path) -> None:
    """What older palaia versions wrote for a plain file with a second name:
    a link without data to the member before it. Both still read it."""
    path = tmp_path / "linked.tar.gz"
    path.write_bytes(
        gzip.compress(_with((_member("copy.md", tarfile.LNKTYPE, linkname="note.md"), None)))
    )
    assert check_plain_archive(path) == 2
    restore_archive(path, tmp_path / "r", password=lambda: "")
    assert (tmp_path / "r" / "copy.md").read_bytes() == b"note\n"


def test_the_check_and_restore_read_the_same_members(tmp_path: Path) -> None:
    """The reported case of J1.1, by number: the installer's parser counted
    every member, restore's tarfile stopped after the second."""
    raw = _number_field("uid", 108, 116)(_tar())
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|") as tar:
        assert len(list(tar)) == 2
    check = backup_check.TarCheck()
    check.feed(raw)
    assert check.finish() == len(_offsets(_tar()))
    path = tmp_path / "uid.tar.gz"
    path.write_bytes(gzip.compress(raw))
    with pytest.raises(ArchiveDamaged, match="only 2 could be read"):
        check_plain_archive(path)


def _sealed_home(tmp_path: Path) -> Path:
    home = tmp_path / "source"
    (home / "vaults").mkdir(parents=True)
    (home / "vaults" / "note.md").write_text("# note\n", encoding="utf-8")
    backup_crypto.set_password(home, PASSWORD)
    return home


def _sealed_around(home: Path, payload: bytes, target: Path) -> Path:
    sealing = backup_crypto.load_sealing(home)
    assert sealing is not None
    with target.open("wb") as out:
        backup_crypto.write_sealed_archive(iter([payload]), sealing, out)
    return target


@pytest.mark.parametrize(
    "damage", [_header_checksum(1), _no_end_marker, _data_after_the_end], ids=lambda d: d.__name__
)
def test_restore_finds_tar_damage_inside_an_encrypted_archive(
    tmp_path: Path, damage: Callable[[bytes], bytes]
) -> None:
    """age authenticates what it was given; a TAR damaged before it was
    encrypted decrypts fine and must still be refused."""
    home = _sealed_home(tmp_path)
    archive = _sealed_around(home, gzip.compress(damage(_tar())), tmp_path / "damaged.zip")
    into = _live_hub(tmp_path)
    before = _tree(into)

    with pytest.raises(RestoreError, match="Nothing in"):
        restore_archive(archive, into, password=lambda: PASSWORD, replace=True)

    assert _tree(into) == before


def test_palaias_own_archives_pass_the_check_and_restore(tmp_path: Path) -> None:
    home = tmp_path / "hub"
    (home / "vaults" / "main").mkdir(parents=True)
    (home / "config.yaml").write_text("mode: locked\n", encoding="utf-8")
    (home / "vaults" / "main" / ("long-" + "x" * 140 + ".md")).write_text("x\n", encoding="utf-8")
    for index in range(30):
        (home / "vaults" / "main" / f"n{index}.md").write_text("t " * 3000, encoding="utf-8")
    plain = tmp_path / "plain.tar.gz"
    write_archive_file(home, plain, mode=0o600, plan=ArchivePlan(home))
    assert check_plain_archive(plain) > 30
    assert restore_archive(plain, tmp_path / "r1", password=lambda: "").members > 30

    backup_crypto.set_password(home, PASSWORD)
    sealed = tmp_path / "sealed.zip"
    write_archive_file(home, sealed, mode=0o600, plan=ArchivePlan(home))
    check_sealed_archive(sealed)
    report = restore_archive(sealed, tmp_path / "r2", password=lambda: PASSWORD)
    assert report.encrypted and report.members > 30
    assert _tree(tmp_path / "r2")["config.yaml"] == b"mode: locked\n"


def _rewrite_zip(source: Path, target: Path, change: Callable[[str, bytes], bytes]) -> Path:
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(target, "w") as new:
        for info in old.infolist():
            new.writestr(info, change(info.filename, old.read(info)))
    return target


def test_the_sealed_check_finds_damage_in_every_member(tmp_path: Path) -> None:
    home = _sealed_home(tmp_path)
    good = tmp_path / "good.zip"
    write_archive_file(home, good, mode=0o600, plan=ArchivePlan(home))
    check_sealed_archive(good)
    data = good.read_bytes()

    # One byte of the stored payload changed: its zip CRC no longer fits.
    at = data.index(b"age-encryption.org/v1", data.index(b"backup.tar.gz.age")) + 200
    (tmp_path / "flipped.zip").write_bytes(_flip(data, at))
    # Cut off: the central directory at the end is gone.
    (tmp_path / "cut.zip").write_bytes(data[: len(data) - 30])
    # A payload that is not encrypted, CRCs right.
    _rewrite_zip(
        good,
        tmp_path / "plain-payload.zip",
        lambda n, d: gzip.compress(_tar()) if n == backup_crypto.PAYLOAD_MEMBER else d,
    )
    # No key.
    with zipfile.ZipFile(good) as old, zipfile.ZipFile(tmp_path / "no-key.zip", "w") as new:
        for info in old.infolist():
            if info.filename != backup_crypto.KEY_MEMBER:
                new.writestr(info, old.read(info))
    for name in ("flipped.zip", "cut.zip", "plain-payload.zip", "no-key.zip"):
        with pytest.raises(ArchiveDamaged):
            check_sealed_archive(tmp_path / name)


def test_the_installer_carries_this_check_word_for_word() -> None:
    """The installer runs the check with the Python of the image it pulled,
    which may be older than the installer: it carries the file as text."""
    import re

    script = Path(__file__).resolve().parents[3] / "deploy" / "get-palaia.sh"
    match = re.search(r"^FRESH_CHECK_PY='(.*?)'$", script.read_text(encoding="utf-8"), re.S | re.M)
    assert match is not None
    source = Path(backup_check.__file__).read_text(encoding="utf-8")
    assert match.group(1) == source
    assert "'" not in source


def test_the_check_names_the_same_files_as_the_hub() -> None:
    from palaia_hub.credentials.store import DB_NAME
    from palaia_hub.upstream.secrets import (
        CREDENTIAL_VALUES_TABLE,
        SECRETS_DB_NAME,
        SECRETS_KEY_NAME,
        UPSTREAM_OAUTH_TABLE,
    )

    assert backup_check.KEY_FILE_NAME == backup_crypto.KEY_FILE_NAME
    assert backup_check.KEY_MEMBER == backup_crypto.KEY_MEMBER
    assert backup_check.PAYLOAD_MEMBER == backup_crypto.PAYLOAD_MEMBER
    assert backup_check.CREDENTIALS_DB_NAME == DB_NAME
    assert backup_check.SECRETS_DB_NAME == SECRETS_DB_NAME
    assert backup_check.SECRETS_KEY_NAME == SECRETS_KEY_NAME
    assert backup_check.CREDENTIAL_VALUES_TABLE == CREDENTIAL_VALUES_TABLE
    assert backup_check.UPSTREAM_OAUTH_TABLE == UPSTREAM_OAUTH_TABLE
