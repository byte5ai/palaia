"""Vault registry: many vaults, physically isolated.

MASTERPLAN §5.1: "one vault or many — the user's choice … isolation between
vaults is physical, not conventional". This registry enforces exactly that.
Each vault is a self-contained directory with its own notes, its own git
history and its own ``.palaia/`` engine storage; the registry only records
*where* they are (``vaults.yaml`` under the hub's home directory) and refuses
registrations that would let two vaults share storage — duplicate paths and
nested vault roots.

Names and purposes are read from each vault's own manifest (§1.2), so the
registry file stays a pointer list and the vault itself remains the truth.
"""

from __future__ import annotations

import asyncio
import ctypes
import errno
import json
import logging
import os
import re
import secrets
import shutil
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from ..config import palaia_home
from ..state import faults, fs
from ..state.errors import StateError
from ..state.startup import register_undo
from ..state.txn import JOURNAL_DIR
from .atomic import atomic_write_text
from .engine import VaultEngine
from .errors import _T, VaultConfigError, VaultNotFoundError
from .events import EventBus
from .gitlayer import DEFAULT_POLICY, GitPolicy
from .models import ENGINE_DIR, MANIFEST_PATH, Attribution, VaultInfo

logger = logging.getLogger("palaia_hub.vault.registry")

REGISTRY_FILE = "vaults.yaml"
#: The journaled part a memory creation records before it registers (SPEC-707).
UNDO_CREATE = "vault-create"
#: Names the creation that made a vault's folder (issue #1046): an undo
#: removes only a registration and a folder that carry its own operation id.
CREATION_MARK = f"{ENGINE_DIR}/created-by.json"

#: Where closed vaults are kept, relative to the hub home (issue #168).
ARCHIVE_DIR = Path("archive") / "vaults"

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")

_HEADER = (
    "# palaia vault registry — which vaults this hub serves and where they live.\n"
    "# Each vault is physically isolated: its own files, git history and index.\n"
    "# Names and purposes live in each vault's meta/vault.md manifest.\n"
)


@dataclass(frozen=True, slots=True)
class VaultRecord:
    """One registry row: a vault's name and its root directory.

    ``creation`` is the id of the memory creation that registered it
    (issue #1091): an undo of that creation takes back exactly this row,
    wherever its folder is or was, and never a row another creation made.
    ``None`` for a vault registered any other way, or before rc19.
    """

    name: str
    path: Path
    creation: str | None = None

    def as_dict(self) -> dict[str, str]:
        """Serialize for ``vaults.yaml``."""
        row = {"name": self.name, "path": str(self.path)}
        if self.creation is not None:
            row["creation"] = self.creation
        return row


class VaultRegistry:
    """Tracks the hub's vaults and hands out opened engines.

    Args:
        home: directory holding ``vaults.yaml``. Defaults to the hub's data
            directory (``PALAIA_HOME`` or the platform data dir), so the
            registry lands next to ``config.yaml`` without extra wiring.
        bus: event bus handed to every engine this registry opens.
        policy: git housekeeping policy for every vault.
    """

    def __init__(
        self,
        home: Path | None = None,
        *,
        bus: EventBus | None = None,
        policy: GitPolicy = DEFAULT_POLICY,
    ) -> None:
        # Issue #1178: absolute, because every memory's default folder is
        # built from it and a relative one is refused.
        self.home = Path(home).expanduser().absolute() if home is not None else palaia_home()
        self.bus = bus
        self.policy = policy
        self._records: dict[str, VaultRecord] = {}
        self._engines: dict[str, VaultEngine] = {}
        self._open_locks: dict[str, asyncio.Lock] = {}
        #: Names and folders held by a creation under way, by name: its id
        #: and its folder, resolved (issue #1091).
        self._reserved: dict[str, tuple[str, Path]] = {}
        self._load()

    # ------------------------------------------------------------- persistence

    @property
    def registry_path(self) -> Path:
        """Path to ``vaults.yaml``."""
        return self.home / REGISTRY_FILE

    def _load(self) -> None:
        path = self.registry_path
        if not path.exists():
            return
        try:
            raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise VaultConfigError(
                f"{path}: could not parse YAML ({exc}). Fix: correct the syntax, or "
                f"delete the file to start with no registered vaults."
            ) from exc
        if not raw:
            return
        if not isinstance(raw, Mapping) or not isinstance(raw.get("vaults"), list):
            raise VaultConfigError(
                f"{path}: expected a 'vaults:' list of {{name, path}} entries. "
                f"Fix: correct the file, or delete it to start over."
            )
        for item in raw["vaults"]:
            if not isinstance(item, Mapping) or "name" not in item or "path" not in item:
                raise VaultConfigError(
                    f"{path}: every vault entry needs a 'name' and a 'path'. "
                    f"Offending entry: {item!r}."
                )
            name = str(item["name"])
            self._validate_name(name)
            creation = item.get("creation")
            self._records[name] = VaultRecord(
                name=name,
                path=Path(str(item["path"])),
                creation=creation if isinstance(creation, str) else None,
            )

    def _save(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        payload = {"vaults": [record.as_dict() for record in self._records.values()]}
        text = _HEADER + yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
        atomic_write_text(self.registry_path, text)

    def _save_or_restore(
        self, records: dict[str, VaultRecord], engines: dict[str, VaultEngine]
    ) -> None:
        """Save ``vaults.yaml``; if that fails, put the in-memory registry
        back to ``records``/``engines`` (issue #1046), so the process never
        serves a registration the file does not hold."""
        try:
            self._save()
        except BaseException:
            self._records = records
            self._engines = engines
            raise

    # -------------------------------------------------------------- validation

    @staticmethod
    def _validate_name(name: str) -> None:
        if not NAME_RE.match(name):
            raise VaultConfigError(_T("invalid_name", name=name))

    def _validate_isolation(self, name: str, path: Path) -> None:
        resolved = path.expanduser().resolve()
        for record in self._records.values():
            if record.name == name:
                continue
            other = record.path.expanduser().resolve()
            if other == resolved:
                raise VaultConfigError(
                    _T("shared_directory", name=name, other=record.name, path=resolved)
                )
            if _is_relative_to(resolved, other) or _is_relative_to(other, resolved):
                raise VaultConfigError(
                    _T(
                        "nested_directory",
                        name=name,
                        path=resolved,
                        other=record.name,
                        other_path=other,
                    )
                )

    # ----------------------------------------------------------------- queries

    def records(self) -> list[VaultRecord]:
        """Every registered vault, in registration order."""
        return list(self._records.values())

    def names(self) -> list[str]:
        """The names of every registered vault."""
        return list(self._records)

    def __contains__(self, name: object) -> bool:
        return name in self._records

    def __iter__(self) -> Iterator[VaultRecord]:
        return iter(self._records.values())

    def __len__(self) -> int:
        return len(self._records)

    # ------------------------------------------------------------- mutations

    def check_new(self, name: str, path: Path, *, creation: str | None = None) -> None:
        """Refuse, before anything is written, what :meth:`create` would refuse.

        Raises :class:`VaultConfigError` for an invalid or taken name, for
        a directory that would overlap another vault's, and for a name or
        directory another creation holds (:meth:`reserve`) — ``creation``'s
        own hold excepted.
        """
        self._validate_name(name)
        if name in self._records:
            raise VaultConfigError(
                _T("already_registered", name=name, path=self._records[name].path)
            )
        resolved = path.expanduser().resolve()
        for other, (holder, folder) in self._reserved.items():
            if holder == creation:
                continue
            if (
                other == name
                or _is_relative_to(resolved, folder)
                or _is_relative_to(folder, resolved)
            ):
                raise VaultConfigError(_T("being_created", name=name, path=resolved))
        self._validate_isolation(name, path.expanduser())

    def reserve(self, name: str, path: Path, creation: str) -> None:
        """Hold ``name`` and the folder ``path`` for the creation ``creation``.

        Checked like :meth:`check_new` and held until :meth:`release`: a
        second creation of the same name or folder is refused while the
        first one opens its engine, so it can never touch the first one's
        mark or take back its registration (issue #1091).
        """
        self.check_new(name, path, creation=creation)
        self._reserved[name] = (creation, path.expanduser().resolve())

    def release(self, name: str, creation: str) -> None:
        """Give up the hold :meth:`reserve` took for ``creation``."""
        held = self._reserved.get(name)
        if held is not None and held[0] == creation:
            del self._reserved[name]

    async def create(
        self,
        name: str,
        path: Path,
        *,
        purpose: str | None = None,
        attribution: Attribution | None = None,
        ephemeral: bool = False,
        expires: datetime | None = None,
        creation: str | None = None,
    ) -> VaultEngine:
        """Register a new vault and initialize it on disk.

        ``ephemeral``/``expires`` mark a task-bound vault in its new manifest
        (format spec §1.2, issue #168); see :meth:`archive` for its end.
        ``creation`` is the id of the journaled creation this is part of:
        its hold (:meth:`reserve`) is this call's, and the registration
        records it.
        """
        return await self._add(
            name,
            path,
            purpose=purpose,
            create=True,
            attribution=attribution,
            lifecycle=(ephemeral, expires),
            creation=creation,
        )

    async def register(self, name: str, path: Path) -> VaultEngine:
        """Register an existing vault directory without initializing it."""
        return await self._add(name, path, purpose=None, create=False, attribution=None)

    async def _add(
        self,
        name: str,
        path: Path,
        *,
        purpose: str | None,
        create: bool,
        attribution: Attribution | None,
        lifecycle: tuple[bool, datetime | None] = (False, None),
        creation: str | None = None,
    ) -> VaultEngine:
        held = self._reserved.get(name)
        own_hold = creation is not None and held is not None and held[0] == creation
        hold = creation if creation is not None else f"add-{secrets.token_hex(8)}"
        if own_hold:
            self.check_new(name, path, creation=creation)
        else:
            # Held while the engine opens, so a second call for the same
            # name or folder cannot pass the check in between.
            self.reserve(name, path, hold)
        try:
            resolved = path.expanduser()
            engine = VaultEngine(resolved, name, bus=self.bus, policy=self.policy)
            ephemeral, expires = lifecycle
            if attribution is None:
                await engine.open(
                    purpose=purpose, create=create, ephemeral=ephemeral, expires=expires
                )
            else:
                await engine.open(
                    purpose=purpose,
                    create=create,
                    attribution=attribution,
                    ephemeral=ephemeral,
                    expires=expires,
                )
            records, engines = dict(self._records), dict(self._engines)
            self._records[name] = VaultRecord(name=name, path=resolved, creation=creation)
            self._engines[name] = engine
            try:
                self._save_or_restore(records, engines)
            except BaseException:
                await engine.close()
                raise
        finally:
            if not own_hold:
                self.release(name, hold)
        logger.info("registered vault %s at %s", name, resolved)
        return engine

    async def get(self, name: str) -> VaultEngine:
        """Return the opened engine for ``name``, opening it on first use.

        Two concurrent first-time callers used to open two engines with
        independent locks for one vault (issue #398); the per-name lock
        makes the second caller wait for, and receive, the first's engine.
        """
        engine = self._engines.get(name)
        if engine is not None:
            return engine
        record = self._records.get(name)
        if record is None:
            known = ", ".join(sorted(self._records)) or "none"
            raise VaultNotFoundError(_T("unknown_vault_known", name=name, known=known))
        async with self._open_locks.setdefault(name, asyncio.Lock()):
            engine = self._engines.get(name)
            if engine is not None:
                return engine
            await asyncio.to_thread(_finish_reset, record.path.expanduser())
            engine = VaultEngine(record.path, name, bus=self.bus, policy=self.policy)
            await engine.open(create=False)
            self._engines[name] = engine
            return engine

    def unregister(self, name: str) -> VaultRecord:
        """Forget a vault. Its files are never touched."""
        records, engines = dict(self._records), dict(self._engines)
        record = self._records.pop(name, None)
        if record is None:
            raise VaultNotFoundError(_T("unknown_vault", name=name))
        self._engines.pop(name, None)
        self._save_or_restore(records, engines)
        logger.info("unregistered vault %s (files at %s were kept)", name, record.path)
        return record

    async def discard(self, name: str) -> None:
        """Take back a registration whose creation failed (SPEC-707, #1003):
        the engine closes and the vault leaves ``vaults.yaml``. Its files
        are the caller's to remove."""
        engine = self._engines.get(name)
        if name in self._records:
            # First: if vaults.yaml cannot be saved, the vault stays
            # registered and open, as the file says (issue #1091).
            self.unregister(name)
        if engine is not None:
            await engine.close()

    async def discard_creation(self, data: Mapping[str, Any], *, made_dir: bool) -> None:
        """Undo, in this process, the memory creation journaled as ``data``.

        Only what provably belongs to it goes (issues #1046, #1091): its
        registration if the row records its id, and the folder if this
        creation made it (``made_dir``) and marked it. A registration of the
        same name by another creation, and its folder, are left alone.
        """
        record = self._records.get(str(data["key"]))
        if record is not None and _registered_by(self.home, data, record):
            await self.discard(record.name)
        if made_dir:
            await asyncio.to_thread(_remove_created_folder, self.home, data)

    @property
    def archive_dir(self) -> Path:
        """Where :meth:`archive` moves a closed vault's directory."""
        return self.home / ARCHIVE_DIR

    async def archive(self, name: str, *, now: datetime | None = None) -> Path:
        """Close a vault for good: unregister it and move its files aside.

        The end of an ephemeral vault's life (issue #168). Nothing is
        deleted: the whole directory — notes, git history, engine storage —
        moves to ``<home>/archive/vaults/<name>-<UTC timestamp>/``, where the
        owner can look back at it, re-register it, or delete it by hand.
        Moving it out of the way (rather than only unregistering) frees the
        name: a later :meth:`create` under the same name starts empty
        instead of re-serving the old notes.

        The caller must have released everything else holding the vault's
        files first — its index, its watcher, any gateway mount — because a
        move across filesystems is a copy plus delete.

        The vault stays registered until its files are safely in the
        archive (issue #609): when the move fails, the directory is where it
        was, a half-made copy is removed, the registration (live and in
        ``vaults.yaml``) is untouched and the next :meth:`get` reopens the
        engine. The caller re-attaches whatever it released.

        Returns:
            the archived directory.
        """
        record = self._records.get(name)
        if record is None:
            raise VaultNotFoundError(_T("unknown_vault", name=name))
        # Dropped, not only closed: if the move fails, get() opens it afresh.
        engine = self._engines.pop(name, None)
        if engine is not None:
            await engine.close()
        moment = (now or datetime.now(tz=UTC)).astimezone(UTC)
        target = self.archive_dir / f"{name}-{moment.strftime('%Y%m%dT%H%M%SZ')}"
        suffix = 1
        while target.exists():
            suffix += 1
            target = target.with_name(f"{name}-{moment.strftime('%Y%m%dT%H%M%SZ')}-{suffix}")
        source = record.path.expanduser()
        copied = False
        if source.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            copied = await asyncio.to_thread(_move_or_copy_tree, source, target)
        self.unregister(name)
        if copied:
            # The archive is complete; the original is now only a duplicate.
            try:
                await asyncio.to_thread(shutil.rmtree, source)
            except OSError as exc:
                logger.warning(
                    "archived vault %s to %s, but could not remove the original at %s: %s "
                    "— delete it by hand",
                    name,
                    target,
                    source,
                    exc,
                )
        logger.info("archived vault %s: %s -> %s", name, source, target)
        return target

    async def reset(self, name: str) -> None:
        """Empty a vault for good and start it anew under the same name.

        Every file in its folder goes: notes, git history, and the engine
        storage with the search index and its vectors. Name, folder and
        manifest (purpose, lifecycle) stay, over a new git history. The
        caller has released index, watcher and mounts, and opens the vault
        again with :meth:`get`.

        The notes go first and the history is swapped last. A stop in
        between leaves a vault that opens, with what was not deleted yet, and
        a second call finishes it. Once the old history is out of the way,
        the next :meth:`get` finishes the swap itself.

        A :meth:`get` meanwhile waits, so nothing opens a half-emptied vault
        (issue #1347).
        """
        record = self._records.get(name)
        if record is None:
            raise VaultNotFoundError(_T("unknown_vault", name=name))
        async with self._open_locks.setdefault(name, asyncio.Lock()):
            engine = self._engines.pop(name, None)
            if engine is not None:
                await engine.close()
            root = record.path.expanduser()
            await asyncio.to_thread(_empty_vault, root)
            fresh = VaultEngine(root / _FRESH_DIR, name, policy=self.policy)
            await fresh.open(create=True)
            await fresh.close()
            await asyncio.to_thread(_take_fresh, root)
        logger.info("emptied vault %s at %s", name, root)

    async def info(self) -> list[VaultInfo]:
        """Return the manifest-backed info of every registered vault."""
        out: list[VaultInfo] = []
        for name in list(self._records):
            engine = await self.get(name)
            out.append(engine.info())
        return out

    async def aclose(self) -> None:
        """Close every opened engine."""
        for engine in list(self._engines.values()):
            await engine.close()
        self._engines.clear()


#: Where :meth:`VaultRegistry.reset` prepares the new git history.
_FRESH_DIR = f"{ENGINE_DIR}/fresh"
#: Where it puts the old one until the new one is in place.
_OLD_GIT = f"{ENGINE_DIR}/old-git"


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def _empty_vault(root: Path) -> None:
    """Delete everything but the git history and the manifest, and lay the
    manifest ready for the new history."""
    manifest = root / MANIFEST_PATH
    for entry in list(root.iterdir()):
        if entry.name == ".git":
            continue
        if entry == manifest.parent:
            for inner in list(entry.iterdir()):
                if inner != manifest:
                    _remove(inner)
            continue
        _remove(entry)
    fresh = root / _FRESH_DIR
    (fresh / MANIFEST_PATH).parent.mkdir(parents=True)
    if manifest.is_file():
        shutil.copyfile(manifest, fresh / MANIFEST_PATH)


def _take_fresh(root: Path) -> None:
    """Put the new history, and what it holds, in place of the old one."""
    fresh = root / _FRESH_DIR
    for entry in list(fresh.iterdir()):
        if entry.name in (".git", ENGINE_DIR, "meta"):
            continue
        entry.rename(root / entry.name)
    (root / "meta").mkdir(exist_ok=True)
    os.replace(fresh / MANIFEST_PATH, root / MANIFEST_PATH)
    if (root / ".git").exists():
        (root / ".git").rename(root / _OLD_GIT)
    _finish_reset(root)


def _finish_reset(root: Path) -> None:
    """The end of :func:`_take_fresh`, also after a stop within it.

    The old history being set aside is what tells that everything before was
    done. Without it there is nothing to finish, or :meth:`VaultRegistry.reset`
    has to start over.
    """
    fresh, old = root / _FRESH_DIR, root / _OLD_GIT
    if not (root / ".git").exists():
        if not (fresh / ".git").exists():
            return
        (fresh / ".git").rename(root / ".git")
    elif not old.exists():
        return
    for leftover in (fresh, old):
        if leftover.exists():
            shutil.rmtree(leftover)


def _move_or_copy_tree(source: Path, target: Path) -> bool:
    """Put ``source`` at ``target`` so that a failure leaves ``source`` whole.

    A rename on the same filesystem is atomic: done or not done. Across
    filesystems it becomes a full copy, and only a *complete* copy counts —
    a failure removes the partial one and leaves ``source`` as it was.
    Unlike :func:`shutil.move`, the original is not deleted here: returns
    ``True`` when ``source`` was copied and still has to be removed, once the
    caller has committed to the archive.
    """
    try:
        os.rename(source, target)
        return False
    except OSError as exc:
        if exc.errno != errno.EXDEV:
            raise
    try:
        shutil.copytree(source, target, symlinks=True)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return True


def _is_relative_to(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
    except ValueError:
        return False
    return True


def creation_intent(home: Path, key: str, path: Path, op: str) -> dict[str, Any]:
    """What the journal records before the memory ``key`` is created at ``path``.

    ``op`` is the creation's own id (its transaction's). A folder under the
    hub home is named relative to it, so an undo at the start acts in the
    home it runs for — never in the home a backup was taken from. ``path``
    must be absolute (issue #1091): a relative one would name one folder
    here and another wherever the engine runs.
    """
    folder = path.expanduser()
    if not folder.is_absolute():
        raise ValueError(f"the memory folder {folder} is not a full path")
    try:
        stored = folder.relative_to(home).as_posix()
    except ValueError:
        stored = str(folder)
    return {"key": key, "path": stored, "op": op, "created": not os.path.lexists(folder)}


def _intent_folder(home: Path, data: Mapping[str, Any]) -> tuple[Path, bool]:
    """The folder a creation intent names, and whether it is under ``home``."""
    stored = Path(str(data["path"]))
    if stored.is_absolute():
        return stored, _is_relative_to(stored, home)
    if ".." in stored.parts:
        raise ValueError(f"the memory folder {stored} is not under {home}")
    return home / stored, True


def _creation_id(data: Mapping[str, Any]) -> str | None:
    """The creation id an intent records, if it is one palaia writes."""
    op = data.get("op")
    return op if isinstance(op, str) and op.isalnum() else None


def _new_folder(folder: Path, op: str) -> Path:
    """The folder the creation ``op`` builds and marks before it gets
    ``folder``'s name: named after the creation, so it is provably that
    creation's and may be removed automatically (issue #1091)."""
    return folder.with_name(f".{folder.name}.{op}.palaia-new")


def mark_creation(home: Path, data: Mapping[str, Any]) -> None:
    """Make the folder a creation intent names (if it is new) and mark it.

    The mark carries the creation's id and the hub home, so an undo can
    prove a folder is its own. A new folder is made under a name of the
    creation's own, marked there, and only then gets its name — a name
    nothing else holds, never replacing anything (issue #1091): a process
    end at any point leaves either that creation's own folder or the marked
    one, and the undo never has to guess about an unmarked folder. Raises
    :class:`VaultConfigError` if the folder appeared since the intent was
    recorded (another creation got there first), or if an existing folder
    carries the mark of another creation that has not finished.
    """
    folder, _in_home = _intent_folder(home, data)
    op = _creation_id(data)
    if op is None:
        raise ValueError(f"the creation id {data.get('op')!r} is not one palaia writes")
    mark = json.dumps({"op": op, "home": str(home.resolve())}, sort_keys=True).encode("utf-8")
    if data["created"] is not True:
        running = _read_mark(folder)
        other = None if running is None else running.get("op")
        if isinstance(other, str) and other != op and _unfinished(home, other):
            raise VaultConfigError(_T("being_created", name=str(data["key"]), path=folder))
        fs.write_file(folder / CREATION_MARK, mark, what="the memory's creation mark", strict=True)
        return
    # Missing parents are made durably, the new entry is synced below.
    fs.ensure_dir(folder.parent)
    new = _new_folder(folder, op)
    try:
        faults.point("mkdir", new)
        new.mkdir()
        fs.write_file(new / CREATION_MARK, mark, what="the memory's creation mark", strict=True)
        try:
            _rename_no_replace(new, folder)
        except FileExistsError:
            raise VaultConfigError(
                f"{folder} was created by something else a moment ago. Fix: try again, "
                f"or pick another name or folder."
            ) from None
        fs.fsync_dir(folder.parent)
    except BaseException:
        faults.quietly(_remove_created_folder, home, data)
        raise


#: ``renameat2``'s flag that refuses to replace an existing entry (Linux).
_RENAME_NOREPLACE = 1
#: ``renamex_np``'s flag for the same (macOS).
_RENAME_EXCL = 0x4
_AT_FDCWD = -100


def _rename_no_replace(source: Path, target: Path) -> None:
    """Give the folder ``source`` the name ``target`` unless something has it.

    A plain rename replaces an empty folder at ``target``; this one raises
    :class:`FileExistsError` instead. Where the system offers no such
    rename, the name is claimed with an exclusive ``mkdir`` first and the
    folder renamed over that empty claim: a process end between the two
    leaves an empty, unmarked folder, which is kept.
    """
    faults.point("publish", target)
    if os.name == "nt":
        os.rename(source, target)  # never replaces anything on Windows
        return
    src, dst = os.fsencode(source), os.fsencode(target)
    libc = ctypes.CDLL(None, use_errno=True)
    renameat2 = getattr(libc, "renameat2", None)
    renamex_np = getattr(libc, "renamex_np", None)
    result: int | None = None
    if renameat2 is not None:
        result = renameat2(_AT_FDCWD, src, _AT_FDCWD, dst, _RENAME_NOREPLACE)
    elif renamex_np is not None:
        result = renamex_np(src, dst, _RENAME_EXCL)
    if result is not None:
        if result == 0:
            return
        err = ctypes.get_errno()
        if err not in (errno.ENOSYS, errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP):
            raise OSError(err, os.strerror(err), str(target))
    os.mkdir(target)
    os.rename(source, target)


def _read_mark(folder: Path) -> dict[str, Any] | None:
    """The creation mark in ``folder``, or ``None`` if it has none palaia wrote."""
    try:
        raw = fs.read_bytes(folder.expanduser() / CREATION_MARK, "the memory's creation mark")
        mark = json.loads(raw.decode("utf-8")) if raw is not None else None
    except (OSError, StateError, UnicodeDecodeError, ValueError):
        return None
    return mark if isinstance(mark, dict) else None


def _unfinished(home: Path, op: str) -> bool:
    """Whether the change ``op`` is still journaled in ``home``: running, or
    cut off and not yet undone."""
    return op.isalnum() and (home / JOURNAL_DIR / f"{op}.json").exists()


def _marked_by(home: Path, data: Mapping[str, Any], folder: Path, *, same_home: bool) -> bool:
    """Whether ``folder`` carries the mark of the creation ``data`` names.

    ``same_home`` also requires the mark to name ``home``: for a folder
    outside the home, which a second home restored from a backup would
    otherwise share with the home the backup came from.
    """
    op = _creation_id(data)
    mark = _read_mark(folder)
    if op is None or mark is None or mark.get("op") != op:
        return False
    return not same_home or mark.get("home") == str(home.resolve())


def _registered_by(home: Path, data: Mapping[str, Any], record: VaultRecord) -> bool:
    """Whether the creation ``data`` names made the registration ``record``.

    A row records its creation's id (issue #1091). A row from before that
    counts as the creation's if the folder it names carries the creation's
    mark, or — the home restored on another host, where that path is gone —
    if the creation's folder in this home carries the mark and the row
    names that same folder in the home the mark was made in.
    """
    op = _creation_id(data)
    if op is None:
        return False
    if record.creation is not None:
        return record.creation == op
    if _marked_by(home, data, record.path, same_home=False):
        return True
    folder, in_home = _intent_folder(home, data)
    mark = _read_mark(folder) if in_home else None
    if mark is None or mark.get("op") != op or not isinstance(mark.get("home"), str):
        return False
    return record.path.expanduser() == Path(mark["home"]) / folder.relative_to(home)


def _remove_created_folder(home: Path, data: Mapping[str, Any]) -> None:
    """Remove the folder a creation made, if it provably is that folder.

    The folder named after the creation (:func:`_new_folder`) goes, and
    the folder itself if it carries the creation's mark — under the home,
    or outside it when the mark names this home. An unmarked folder always
    stays, empty or not (issue #1091): something else may have made it.
    """
    if data.get("created") is not True:
        return
    op = _creation_id(data)
    if op is None:
        return
    folder, in_home = _intent_folder(home, data)
    new = _new_folder(folder, op)
    if fs.kind_of(new) == "a folder":
        fs.remove_tree(new)
    if fs.kind_of(folder) == "a folder" and _marked_by(home, data, folder, same_home=not in_home):
        fs.remove_tree(folder)


def _undo_create(home: Path, data: Mapping[str, Any]) -> None:
    """Undo a memory creation a process end interrupted (SPEC-707, #1003).

    Run by :func:`palaia_hub.state.recover` at the next start. Only what
    provably belongs to that creation goes (issues #1046, #1091): its
    registration in this home's ``vaults.yaml``, and its folder in this
    home. Repeating it is harmless.
    """
    name = str(data["key"])
    registry = VaultRegistry(home)
    record = next((r for r in registry if r.name == name), None)
    if "op" not in data:
        # Written by rc17, before the creation mark existed: only a
        # registration of the very folder recorded, and a folder under this
        # home, are its.
        legacy = Path(str(data["path"]))
        if record is not None and record.path.expanduser() == legacy:
            if data.get("created") is True:
                registry.unregister(name)
            else:
                # rc17 journaled before its duplicate check: this may be a
                # second request for a memory that already existed, whose
                # registration is healthy. Kept (issue #1091).
                logger.warning(
                    "a creation of the memory %r was cut off by a process end, and palaia "
                    "cannot tell whether it registered the memory at %s or found it already "
                    "there. The memory is kept. If you did not want it, close it on the "
                    "Memories page.",
                    name,
                    legacy,
                )
        if (
            data.get("created") is True
            and _is_relative_to(legacy, home)
            and fs.kind_of(legacy) == "a folder"
        ):
            shutil.rmtree(legacy)
        return
    if record is not None and _registered_by(home, data, record):
        registry.unregister(name)
    _remove_created_folder(home, data)


register_undo(UNDO_CREATE, _undo_create)
