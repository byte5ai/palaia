"""SPEC-707: a change of several files is all or nothing, at every step.

The harness fails every disk step of the change once — as an error, as a
process end, and as a power cut — restarts, and requires the state before
or the state after, never a mix, and nothing left behind.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from palaia_hub.state import RecoveryFailed, StateDamaged, Transaction, recover
from palaia_hub.state.harness import Scenario, leftovers, run_matrix
from palaia_hub.state.txn import JOURNAL_DIR
from palaia_hub.vault.atomic import atomic_write_bytes

FILES = ("config.yaml", "data/generations.json", "data/new.json", "data/gone.json")


def _setup(root: Path) -> None:
    (root / "data").mkdir()
    (root / "config.yaml").write_bytes(b"profiles: [a]\n")
    (root / "data/generations.json").write_bytes(b'{"a": 1}')
    (root / "data/gone.json").write_bytes(b"old")


def _observe(root: Path) -> dict[str, bytes | None]:
    return {name: (root / name).read_bytes() if (root / name).exists() else None for name in FILES}


def _change(root: Path) -> None:
    with Transaction(root, "add profile b") as tx:
        tx.write(root / "config.yaml", b"profiles: [a, b]\n", what="config.yaml")
        tx.write(
            root / "data/generations.json",
            b'{"a": 1, "b": 2}',
            what="the generations",
            check=json.loads,
        )
        tx.write(root / "data/new.json", b"new", what="a new file")
        tx.delete(root / "data/gone.json", what="a removed file")


def test_every_step_of_a_change_leaves_before_or_after(tmp_path: Path) -> None:
    matrix = run_matrix(tmp_path, Scenario(setup=_setup, operation=_change, observe=_observe))

    assert matrix.before != matrix.after
    assert matrix.after["config.yaml"] == b"profiles: [a, b]\n"
    assert matrix.after["data/gone.json"] is None
    names = {step.name for step in matrix.steps}
    assert {"stage", "fsync", "verify", "keep-old", "publish", "fsync-dir", "commit"} <= names
    # The power cut after the last publish but before the commit point
    # undoes the change; once committed it stands.
    assert {o.state == matrix.before for o in matrix.outcomes} == {True, False}


def test_without_hard_links_every_step_still_leaves_before_or_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #1046: the copy that replaces a hard link never sits half-written
    under the name a rollback puts back over the intact original."""
    import errno
    import os

    def no_links(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.EPERM, "no hard links here")

    monkeypatch.setattr(os, "link", no_links)
    matrix = run_matrix(tmp_path, Scenario(setup=_setup, operation=_change, observe=_observe))

    assert matrix.after["config.yaml"] == b"profiles: [a, b]\n"
    assert any(step.name == "keep-old" for step in matrix.steps)


def test_a_folder_that_cannot_be_opened_for_its_sync_fails_the_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #1046: no file descriptor left is an error, not a durable commit."""
    import errno
    import os

    _setup(tmp_path)
    before = _observe(tmp_path)
    real_open = os.open

    def open_(path: str | Path, flags: int, *args: int, **kwargs: object) -> int:
        if Path(path).is_dir():
            raise OSError(errno.EMFILE, "too many open files")
        return real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "open", open_)
    with pytest.raises(OSError, match="too many open files"):
        _change(tmp_path)
    monkeypatch.undo()
    recover(tmp_path)
    assert _observe(tmp_path) == before
    assert not leftovers(tmp_path)


def _naive_change(root: Path) -> None:
    # What the hub did before SPEC-707: each file atomic on its own.
    atomic_write_bytes(root / "config.yaml", b"profiles: [a, b]\n")
    atomic_write_bytes(root / "data/generations.json", b'{"a": 1, "b": 2}')


def test_the_harness_catches_files_written_one_by_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not circular: the same matrix fails a change that is not all or nothing."""
    import os

    from palaia_hub.state import faults

    real_replace = os.replace

    def replace(src: str | Path, dst: str | Path) -> None:
        faults.point("publish", Path(dst))
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(AssertionError, match="inconsistent state"):
        run_matrix(
            tmp_path,
            Scenario(setup=_setup, operation=_naive_change, observe=_observe),
            modes=("error",),
        )


def test_a_cancellation_rolls_back_every_part(tmp_path: Path) -> None:
    _setup(tmp_path)
    before = _observe(tmp_path)
    undone: list[str] = []

    async def change() -> None:
        with Transaction(tmp_path, "cancelled") as tx:
            tx.write(tmp_path / "config.yaml", b"profiles: []\n", what="config.yaml")
            tx.on_rollback(lambda: undone.append("memory"))
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(change())
    assert _observe(tmp_path) == before
    assert undone == ["memory"]
    assert not leftovers(tmp_path)


def test_a_link_where_a_state_file_belongs_is_refused_and_its_target_kept(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.write_bytes(b"not palaia's")
    root = tmp_path / "home"
    root.mkdir()
    (root / "config.yaml").symlink_to(outside)

    with pytest.raises(StateDamaged, match="link"), Transaction(root, "via a link") as tx:
        tx.write(root / "config.yaml", b"x", what="config.yaml")

    assert outside.read_bytes() == b"not palaia's"
    assert (root / "config.yaml").is_symlink()


def test_a_part_that_does_not_parse_back_aborts_the_change(tmp_path: Path) -> None:
    _setup(tmp_path)
    before = _observe(tmp_path)
    with (
        pytest.raises(StateDamaged, match="does not read back"),
        Transaction(tmp_path, "bad") as tx,
    ):
        tx.write(tmp_path / "config.yaml", b"profiles: []\n", what="config.yaml")
        tx.write(tmp_path / "data/generations.json", b"{", what="the generations", check=json.loads)
    assert _observe(tmp_path) == before
    assert not leftovers(tmp_path)


def test_recovery_undoes_a_recorded_non_file_part(tmp_path: Path) -> None:
    undone: list[dict[str, object]] = []
    tx = Transaction(tmp_path, "register audience")
    tx.intent("oauth-audience", {"path": "b"})
    # The process ends here: the journal names the part, nothing else ran.
    assert recover(tmp_path, {"oauth-audience": undone.append}) == ["register audience"]
    assert undone == [{"path": "b"}]
    assert not leftovers(tmp_path)


def test_recovery_without_an_undo_for_a_part_keeps_the_journal(tmp_path: Path) -> None:
    tx = Transaction(tmp_path, "register audience")
    tx.intent("oauth-audience", {"path": "b"})
    with pytest.raises(RecoveryFailed, match="no undo"):
        recover(tmp_path, {})
    assert list((tmp_path / JOURNAL_DIR).iterdir())


@pytest.mark.parametrize(
    "body",
    [
        b"{",
        b"\xff\xfe",
        json.dumps(
            {
                "version": 1,
                "id": "abc",
                "label": "x",
                "state": "prepared",
                "parts": [{"path": "../etc/passwd", "existed": True}],
                "intents": [],
            }
        ).encode(),
    ],
)
def test_a_damaged_journal_stops_the_recovery_with_a_plain_message(
    tmp_path: Path, body: bytes
) -> None:
    folder = tmp_path / JOURNAL_DIR
    folder.mkdir(parents=True)
    (folder / "abc.json").write_bytes(body)
    with pytest.raises(StateDamaged, match="change journal"):
        recover(tmp_path)


def test_the_power_cut_model_keeps_only_what_was_synced(tmp_path: Path) -> None:
    """The model the power-cut mode relies on, checked on its own."""
    from palaia_hub.state import faults, fs
    from palaia_hub.state.harness import PowerCut

    (tmp_path / "kept.json").write_bytes(b"old")
    cut = PowerCut(tmp_path, fail_at=None)
    with faults.installed(cut):
        fs.write_new(tmp_path / "unsynced-entry", b"a")  # content synced, folder not
        fs.write_new(tmp_path / ".new", b"new")
        fs.publish(tmp_path / ".new", tmp_path / "kept.json")  # rename, folder not synced
        fs.write_new(tmp_path / "durable", b"d")
        fs.fsync_dir(tmp_path)  # makes every entry above durable...
        fs.write_new(tmp_path / ".newer", b"newer")
        fs.publish(tmp_path / ".newer", tmp_path / "kept.json")  # ...but not this rename
    cut.cut()
    assert (tmp_path / "kept.json").read_bytes() == b"new"
    assert (tmp_path / "durable").read_bytes() == b"d"
    assert (tmp_path / "unsynced-entry").read_bytes() == b"a"
    assert not (tmp_path / ".newer").exists()


def _update_change(root: Path) -> None:
    from palaia_hub.state import lock_for

    with Transaction(root, "add profile b, keep the rest") as tx:
        tx.update(
            root / "config.yaml",
            lambda current: (current or b"") + b"telegram: on\n",
            what="config.yaml",
            lock=lock_for("test:config"),
        )
        tx.write(root / "data/generations.json", b'{"a": 1, "b": 2}', what="the generations")


def test_a_part_made_at_the_commit_is_all_or_nothing_too(tmp_path: Path) -> None:
    """Issue #1048: :meth:`Transaction.update` reads the file at the commit,
    and the change still leaves the state before or after at every step."""
    matrix = run_matrix(
        tmp_path, Scenario(setup=_setup, operation=_update_change, observe=_observe)
    )

    assert matrix.after["config.yaml"] == b"profiles: [a]\ntelegram: on\n"
    assert matrix.after["data/generations.json"] == b'{"a": 1, "b": 2}'
    assert {o.state == matrix.before for o in matrix.outcomes} == {True, False}


def test_a_failing_update_rolls_back_and_frees_its_lock(tmp_path: Path) -> None:
    from palaia_hub.state import lock_for

    _setup(tmp_path)
    before = _observe(tmp_path)
    lock = lock_for("test:failing-update")

    def refuse(_current: bytes | None) -> bytes:
        assert lock.locked()
        raise StateDamaged(tmp_path / "config.yaml", "config.yaml", "refused")

    with pytest.raises(StateDamaged), Transaction(tmp_path, "refused") as tx:
        tx.write(tmp_path / "data/new.json", b"new", what="a new file")
        tx.update(tmp_path / "config.yaml", refuse, what="config.yaml", lock=lock)

    assert not lock.locked()
    assert _observe(tmp_path) == before
    assert leftovers(tmp_path) == []
