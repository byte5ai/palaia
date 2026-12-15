"""Backups that never stop on what they leave out, never block, never replace
an earlier one, and a check that agrees with what restore can unpack
(#963, #977, #982, #984).
"""

from __future__ import annotations

import errno
import io
import os
import tarfile
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from palaia_hub import backup, backup_check
from palaia_hub.backup import iter_archive_bytes, write_archive_file
from palaia_hub.backup_check import ArchiveDamaged, check_plain_stream
from palaia_hub.index.db import INDEX_RELATIVE_PATH
from palaia_hub.state.harness import Scenario, run_matrix


def _home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    (home / "vaults" / "work").mkdir(parents=True)
    (home / "vaults" / "work" / "note.md").write_text("# note\n", encoding="utf-8")
    (home / "config.yaml").write_text("mode: locked\n", encoding="utf-8")
    return home


def _members(data: bytes) -> list[str]:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        return tar.getnames()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every folder")
def test_an_unreadable_model_cache_stops_neither_the_backup_nor_its_check(
    tmp_path: Path,
) -> None:
    """#963: the backup leaves the model cache out, so it never looks into it."""
    home = _home(tmp_path)
    cache = home / "models" / "fastembed"
    (cache / "model").mkdir(parents=True)
    cache.chmod(0)
    try:
        names = _members(b"".join(iter_archive_bytes(home)))
        assert "vaults/work/note.md" in names
        assert not any(n.startswith("models/fastembed") for n in names)
        assert list(backup_check.unreadable(home)) == []
    finally:
        cache.chmod(0o700)


def test_the_check_leaves_out_what_the_backup_leaves_out() -> None:
    """The installer's copy of the check cannot import the hub: its list is
    held against the hub's here."""
    assert backup_check.LEFT_OUT_FOLDERS == backup._MODEL_CACHE_PATHS
    assert backup_check.LEFT_OUT_INDEX == INDEX_RELATIVE_PATH


def test_a_named_pipe_in_the_home_never_blocks_the_backup(tmp_path: Path) -> None:
    """#977: a pipe passes the readability check; the backup must not open it
    for reading (that waits for a writer forever)."""
    home = _home(tmp_path)
    os.mkfifo(home / "stray.fifo")
    result: list[bytes] = []
    worker = threading.Thread(target=lambda: result.append(b"".join(iter_archive_bytes(home))))
    worker.start()
    worker.join(timeout=30)
    assert not worker.is_alive(), "the backup blocked on the named pipe"
    names = _members(result[0])
    assert "stray.fifo" not in names
    assert "config.yaml" in names
    assert list(backup_check.unreadable(home)) == []


def _tar(entries: list[tuple[str, bool]]) -> bytes:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as tar:
        for name, is_dir in entries:
            info = tarfile.TarInfo(name)
            if is_dir:
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            else:
                info.size = 1
                tar.addfile(info, io.BytesIO(b"x"))
    return raw.getvalue()


@pytest.mark.parametrize(
    "entries",
    [
        [("notes", False), ("notes/a.md", False)],
        [("notes", False), ("notes/sub", True)],
        [("notes", True), ("notes", False)],
        [("notes", False), ("notes", True)],
        # #1049: the folder is made by unpacking what is below it.
        [("notes/a.md", False), ("notes", False)],
        [("notes/sub/a.md", False), ("notes/sub", False)],
    ],
)
def test_the_check_refuses_what_restore_cannot_unpack(
    tmp_path: Path, entries: list[tuple[str, bool]]
) -> None:
    """#982: the check accepted a file followed by an entry below it, and
    restore then ended in NotADirectoryError; #1049: a file after an entry
    below it (the folder already made), and restore ended in an OSError."""
    archive = _tar(entries)
    with pytest.raises(ArchiveDamaged):
        check_plain_stream(io.BytesIO(archive))
    # What restore itself does with it: it fails too, so the check agrees.
    target = tmp_path / "unpacked"
    target.mkdir()
    with pytest.raises((OSError, tarfile.TarError)):
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
            tar.extractall(target, filter="data")


def test_the_check_still_accepts_a_folder_and_what_is_in_it() -> None:
    archive = _tar([("notes", True), ("notes/a.md", False), ("notes/a.md", False)])
    assert check_plain_stream(io.BytesIO(archive)) == 3


def test_a_backup_never_replaces_one_from_the_same_second(tmp_path: Path) -> None:
    """#984: both archives stay; the second gets the next free name."""
    home = _home(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    target = out / "palaia-backup-20261215T010000Z.tar.gz"
    target.write_bytes(b"the earlier backup")
    final, written = write_archive_file(home, target, mode=0o600)
    assert final == out / "palaia-backup-20261215T010000Z-2.tar.gz"
    assert final.stat().st_size == written
    assert target.read_bytes() == b"the earlier backup"
    third, _ = write_archive_file(home, target, mode=0o600)
    assert third.name == "palaia-backup-20261215T010000Z-3.tar.gz"
    assert sorted(p.name for p in out.iterdir()) == [
        "palaia-backup-20261215T010000Z-2.tar.gz",
        "palaia-backup-20261215T010000Z-3.tar.gz",
        "palaia-backup-20261215T010000Z.tar.gz",
    ]


# ------------------------------------------- SPEC-707 harness: every step

EARLIER = b"the earlier backup"
STAMP = "palaia-backup-20261215T010000Z"


def _archives(root: Path) -> tuple[tuple[str, object], ...]:
    """The archives a restore would offer: every file under a finished name,
    with what it holds. A file still named ``….part`` is never offered."""
    found: list[tuple[str, object]] = []
    for path in sorted((root / "out").iterdir()):
        if path.name.endswith(backup.PARTIAL_SUFFIX):
            continue
        data = path.read_bytes()
        if data == EARLIER:
            found.append((path.name, "earlier"))
            continue
        try:
            found.append((path.name, tuple(_members(data))))
        except (tarfile.TarError, EOFError, OSError):
            found.append((path.name, "damaged"))
    return tuple(found)


def _archive_setup(*, earlier: bool) -> Callable[[Path], None]:
    def setup(root: Path) -> None:
        _home(root)
        (root / "out").mkdir()
        if earlier:
            (root / "out" / f"{STAMP}.tar.gz").write_bytes(EARLIER)

    return setup


def _write(*, overwrite: bool) -> Callable[[Path], None]:
    def operation(root: Path) -> None:
        write_archive_file(
            root / "home", root / "out" / f"{STAMP}.tar.gz", mode=0o600, overwrite=overwrite
        )

    return operation


@pytest.mark.parametrize(
    ("earlier", "overwrite", "published"),
    [
        (False, False, f"{STAMP}.tar.gz"),
        (True, False, f"{STAMP}-2.tar.gz"),
        (True, True, f"{STAMP}.tar.gz"),
    ],
    ids=["new-name", "name-taken", "overwrite"],
)
@pytest.mark.parametrize("links", [True, False], ids=["hard-links", "no-hard-links"])
def test_an_archive_is_there_whole_or_not_at_all_at_every_step(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    earlier: bool,
    overwrite: bool,
    published: str,
    links: bool,
) -> None:
    """#840, #984 under the shared harness: an error, a crash or a power cut
    at every disk step leaves the archives as they were, or the new one
    whole under its final name — never a cut-off file under a finished
    name, never the earlier archive replaced unless asked. Also on a file
    system without hard links (#1046: no empty file under the final name)."""
    if not links:

        def no_links(*_args: object, **_kwargs: object) -> None:
            raise OSError(errno.EPERM, "no hard links here")

        monkeypatch.setattr(os, "link", no_links)
    matrix = run_matrix(
        tmp_path / "runs",
        Scenario(
            setup=_archive_setup(earlier=earlier),
            operation=_write(overwrite=overwrite),
            observe=_archives,
        ),
    )
    old = ((f"{STAMP}.tar.gz", "earlier"),) if earlier else ()
    assert matrix.before == old
    new = dict(matrix.after)
    members = new[published]
    assert isinstance(members, tuple) and "vaults/work/note.md" in members
    if earlier and not overwrite:
        assert new[f"{STAMP}.tar.gz"] == "earlier"
    assert {"write", "fsync", "commit", "publish", "fsync-dir"} <= {s.name for s in matrix.steps}
