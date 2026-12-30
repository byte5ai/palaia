"""The vault engine: files are the only truth.

Every mutating call here is **synchronous write-through**: it returns only
after the note's bytes and its directory entry are on disk (tmp + fsync +
atomic rename, see :mod:`.atomic`) and the change is a git commit. There is
no accepted-but-unwritten state and no background materialization — the
explicit anti-goal from MASTERPLAN §5.1. The one failure between those two
steps — the files are written, the commit is refused (another git process
holds the index lock) — raises :class:`~.errors.UncommittedWriteError`, still
publishes the change events, and is committed by the next successful
operation or a retry of the same write (issue #333).

Identity lives in the permalink, never in the filename (format spec §3.1):
:meth:`VaultEngine.move_note` keeps a note's permalink, and only
:meth:`VaultEngine.rename_entity` mints a new one — atomically, with aliases
and vault-wide backlink rewriting in a single commit (§4.2).

Note *semantics* — observations, relations, embeds, the warning taxonomy —
are SPEC-103's. This module reads frontmatter as raw YAML for the identity
keys it owns and treats the body as opaque text, except for wikilink target
rewriting during a rename.
"""

from __future__ import annotations

import asyncio
import logging
import os
import stat
import uuid
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from itertools import pairwise
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, TypeVar, cast

from . import frontmatter as fm
from . import permalink as pl
from .atomic import (
    TEMP_SUFFIX,
    atomic_move,
    atomic_write_bytes,
    atomic_write_text,
    durable_unlink,
    sha256_bytes,
    sweep_temp_files,
)
from .errors import (
    _T,
    AmbiguousReferenceError,
    ChecksumConflictError,
    GitError,
    InvalidPathError,
    MalformedFrontmatterError,
    NoteAccessError,
    NoteEncodingError,
    NoteExistsError,
    NoteNotFoundError,
    PermalinkConflictError,
    UncommittedWriteError,
    VaultConfigError,
    VaultError,
    VaultFormatVersionError,
    VaultNotFoundError,
    VolatileNameError,
)
from .events import (
    ChangeEvent,
    EntityRenamed,
    EventBus,
    NoteCreated,
    NoteDeleted,
    NoteModified,
    NoteMoved,
)
from .gitlayer import DEFAULT_POLICY, GitPolicy, GitRepo, LockRecovery
from .links import iter_links, link_changes, path_forms, rewrite_targets, split_path_target
from .models import (
    ENGINE,
    HUMAN,
    IGNORED_DIRS,
    LIFECYCLE_EPHEMERAL,
    MANIFEST_PATH,
    NOTE_SUFFIX,
    RESERVED_DIRS,
    VAULT_FORMAT_VERSION,
    Attribution,
    CommitInfo,
    DirEntry,
    Note,
    Operation,
    RenameResult,
    VaultInfo,
    WriteResult,
    build_commit_message,
)

if TYPE_CHECKING:  # pragma: no cover - import cycle: doctor builds on the engine
    from .doctor import Finding, IndexView, ReindexSink

logger = logging.getLogger("palaia_hub.vault.engine")

T = TypeVar("T")

MEMORY_SCHEME = "memory://"

#: ``{path of a linking note: {link target as written: path it leads to}}``.
type _PathLinks = dict[str, dict[str, str]]

#: Marks a ``.gitignore`` that already carries the editor-state rules below
#: (issue #359). Once present, the file is the owner's: a rule they remove
#: on purpose is not re-added.
GITIGNORE_MARKER = "# palaia gitignore v2"

#: Editor state and editor trash are never vault content (``IGNORED_DIRS``)
#: and must not ride along in "external edits" commits either — Obsidian
#: rewrites ``.obsidian/workspace.json`` on nearly every interaction.
GITIGNORE_EDITOR_STATE = (
    "# editor state and editor trash: never vault content\n"
    ".obsidian/\n"
    ".trash/\n"
    f"{GITIGNORE_MARKER}\n"
)

GITIGNORE_BLOCK = (
    "# palaia engine-private storage: rebuildable index/state, never vault content\n"
    ".palaia/\n"
    "# in-flight atomic writes\n"
    f"*{TEMP_SUFFIX}\n"
) + GITIGNORE_EDITOR_STATE


#: Engine temp files are swept at ``open()`` only once they are this old —
#: anything younger may be another live process's in-flight write on the
#: same vault (issue #398). The doctor's explicit ``repair()`` still sweeps
#: everything: it is the owner asking for a clean-up, not a startup path.
OPEN_RESIDUE_MIN_AGE_SECONDS = 60.0

#: From this many files changed outside palaia on, the operation that found
#: them does not wait until all of them are indexed (issue #1425): after a
#: large copy into the vault that takes many seconds.
OUTSIDE_EVENTS_AWAITED = 20

#: The operations that update the links in other notes, and how far back
#: :meth:`VaultEngine.text_before_link_updates` looks for them.
_LINK_UPDATES = frozenset({"move", "rename"})
_LINK_UPDATE_DEPTH = 100


@dataclass(frozen=True, slots=True)
class NewNote:
    """One note for :meth:`VaultEngine.create_notes`: what
    :meth:`VaultEngine.write_note` takes with ``must_create=True``."""

    path: str
    body: str = ""
    title: str | None = None
    frontmatter: Mapping[str, Any] | None = None
    permalink: str | None = None


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    """The engine's in-memory record of one note file.

    This is *not* the SPEC-104 index — it is a disposable identity catalog
    (path, permalink, title, aliases, checksum) the engine needs to keep
    permalinks unique, resolve references and rewrite backlinks. It is
    rebuilt from files by :meth:`VaultEngine.refresh`.
    """

    path: str
    permalink: str | None
    title: str
    aliases: tuple[str, ...]
    checksum: str
    size: int
    mtime_ns: int
    #: True for the vault manifest and any other ``type: meta`` note (format
    #: spec §6): self-description, left out of what a person counts as notes.
    meta: bool = False
    #: True for a note an import brought in (:func:`is_imported`).
    imported: bool = False
    #: The note's own fields, so a memory of thousands of notes is listed
    #: without reading each file again.
    frontmatter: Mapping[str, Any] = field(default_factory=dict, compare=False)


class _Lookups:
    """Resolution tables over the catalog, maintained incrementally.

    Rebuilding these per write would make every write O(vault size) — the
    same shape of mistake as staging the whole git index per commit, so they
    are updated entry by entry instead.

    Title matches are tuples, never lists: a published
    :class:`_CatalogSnapshot` shares them with the writer's own copy, so
    nothing here is ever mutated in place once shared — :meth:`copy` can stay
    shallow for exactly that reason.
    """

    __slots__ = ("by_alias", "by_permalink", "by_title")

    def __init__(
        self,
        by_permalink: dict[str, str] | None = None,
        by_alias: dict[str, str] | None = None,
        by_title: dict[str, tuple[str, ...]] | None = None,
    ) -> None:
        self.by_permalink: dict[str, str] = {} if by_permalink is None else by_permalink
        self.by_alias: dict[str, str] = {} if by_alias is None else by_alias
        self.by_title: dict[str, tuple[str, ...]] = {} if by_title is None else by_title

    @property
    def permalinks(self) -> Mapping[str, str]:
        """Every claimed permalink, mapped to the path claiming it."""
        return self.by_permalink

    def copy(self) -> _Lookups:
        """An independent copy the writer may keep mutating."""
        return _Lookups(dict(self.by_permalink), dict(self.by_alias), dict(self.by_title))

    def add(self, entry: CatalogEntry) -> None:
        """Register one catalog entry. First claim of a key wins."""
        if entry.permalink:
            self.by_permalink.setdefault(entry.permalink, entry.path)
        for alias in entry.aliases:
            self.by_alias.setdefault(alias.lower(), entry.path)
        key = entry.title.lower()
        paths = self.by_title.get(key, ())
        if entry.path not in paths:
            self.by_title[key] = (*paths, entry.path)

    def remove(self, entry: CatalogEntry) -> None:
        """Unregister one catalog entry, keeping other notes' claims intact."""
        if entry.permalink and self.by_permalink.get(entry.permalink) == entry.path:
            del self.by_permalink[entry.permalink]
        for alias in entry.aliases:
            if self.by_alias.get(alias.lower()) == entry.path:
                del self.by_alias[alias.lower()]
        key = entry.title.lower()
        paths = self.by_title.get(key)
        if paths and entry.path in paths:
            remaining = tuple(path for path in paths if path != entry.path)
            if remaining:
                self.by_title[key] = remaining
            else:
                del self.by_title[key]


@dataclass(frozen=True, slots=True)
class _CatalogSnapshot:
    """What readers see of the catalog: one immutable, self-consistent view.

    The catalog is read from the event-loop thread (:meth:`VaultEngine.resolve`
    ahead of every edit, the gateway's listings, the dashboard) and from
    worker threads of their own (the doctor, the curator, an index rebuild)
    while *other* worker threads write it under the engine lock. Readers never
    touch the writer's dicts: they take the current snapshot — one attribute
    read, atomic under the interpreter — and work on that. A writer publishes
    a fresh snapshot once its operation is done, so a reader sees the state
    before an operation or the state after it, never a half-applied one, and
    iterating a snapshot can never raise "dictionary changed size during
    iteration" (issue #331).
    """

    entries: Mapping[str, CatalogEntry]
    lookups: _Lookups


_EMPTY_SNAPSHOT = _CatalogSnapshot(MappingProxyType({}), _Lookups())


@dataclass(frozen=True, slots=True)
class _Lifecycle:
    """What a new manifest says about the vault's lifetime (§1.2, issue #168)."""

    ephemeral: bool = False
    expires: datetime | None = None


def _iso_utc(moment: datetime) -> str:
    """``moment`` as an ISO 8601 UTC timestamp, seconds precision, ``Z`` suffix."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    text = moment.astimezone(UTC).replace(microsecond=0).isoformat()
    return text.replace("+00:00", "Z")


def _parse_expires(raw: Any, root: Path) -> str | None:
    """Normalize a manifest's ``expires`` to ISO 8601 UTC, or ``None``.

    A hand-edited manifest may carry an unquoted timestamp (YAML hands it
    back as a ``datetime``) or a bare date (a ``date``: read as midnight
    UTC). Anything unparseable is ignored with a warning — warn-first, a
    user file is never rejected — and the vault simply has no expiry.
    """
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return _iso_utc(raw)
    if isinstance(raw, date):
        return _iso_utc(datetime(raw.year, raw.month, raw.day, tzinfo=UTC))
    try:
        parsed = datetime.fromisoformat(fm.coerce_str(raw).strip())
    except ValueError:
        logger.warning("vault %s: manifest `expires: %r` is not a timestamp — ignored", root, raw)
        return None
    return _iso_utc(parsed)


class VaultEngine:
    """One vault: files, atomic writes, git history, identity.

    Args:
        root: the vault root directory.
        name: the vault's name (also its manifest ``name`` and tool-family
            name at the gateway).
        bus: optional event bus the engine publishes change events on.
        policy: git housekeeping policy (gc, stale-lock threshold).
        commit_external_edits: commit changes made outside the engine as
            their own ``human`` commit before the next engine write
            (format spec §10). Disable only in tests.
    """

    def __init__(
        self,
        root: Path,
        name: str = "default",
        *,
        bus: EventBus | None = None,
        policy: GitPolicy = DEFAULT_POLICY,
        commit_external_edits: bool = True,
    ) -> None:
        self.root = Path(root).expanduser()
        self.name = name
        self.bus = bus
        self.git = GitRepo(self.root, policy)
        self.commit_external_edits = commit_external_edits
        self._lock = asyncio.Lock()
        # The writer's copy of the catalog: touched only under `_lock`, on a
        # worker thread. Everyone else reads `_snapshot` (see _CatalogSnapshot).
        self._entries: dict[str, CatalogEntry] = {}
        self._tables = _Lookups()
        self._snapshot: _CatalogSnapshot = _EMPTY_SNAPSHOT
        self._deferring_publish = False
        #: Changes made outside palaia that an operation found before the
        #: watcher did (issue #1425); :meth:`_locked` publishes them.
        self._found_outside: list[ChangeEvent] = []
        self._publishing: set[asyncio.Task[None]] = set()
        #: Files the last sweep left out, to say so once and not per write.
        self._left_out: frozenset[str] = frozenset()
        # Writes that reached disk but whose commit failed (issue #333):
        # path -> (message, attribution), committed at the next opportunity.
        self._uncommitted: dict[str, tuple[str, Attribution]] = {}
        self._opened = False
        self._purpose: str | None = None
        self._ephemeral = False
        self._expires: str | None = None
        self._format_version = VAULT_FORMAT_VERSION
        self._writable = True
        #: The first commit, once read (:meth:`identity`).
        self._identity: str | None = None

    # ------------------------------------------------------------- properties

    @property
    def opened(self) -> bool:
        """True once :meth:`open` has run."""
        return self._opened

    @property
    def writable(self) -> bool:
        """False when the manifest declares an unknown format version (§1.1)."""
        return self._writable

    @property
    def engine_dir(self) -> Path:
        """The vault's engine-private directory (``.palaia/``)."""
        return self.root / ".palaia"

    def info(self) -> VaultInfo:
        """Return the vault's identity and size."""
        return VaultInfo(
            name=self.name,
            path=str(self.root),
            purpose=self._purpose,
            format_version=self._format_version,
            writable=self._writable,
            note_count=sum(1 for entry in self._snapshot.entries.values() if not entry.meta),
            ephemeral=self._ephemeral,
            expires=self._expires,
        )

    # ---------------------------------------------------------------- lifecycle

    async def open(
        self,
        *,
        purpose: str | None = None,
        create: bool = True,
        attribution: Attribution = ENGINE,
        ephemeral: bool = False,
        expires: datetime | None = None,
    ) -> VaultInfo:
        """Open (and, with ``create``, initialize) the vault.

        Startup does the crash recovery the SPEC-003 kill test proved
        necessary: sweep orphaned temp files and clear stale git locks before
        anything else touches the repository.

        ``ephemeral``/``expires`` only matter when ``create`` writes a new
        manifest: they become its ``lifecycle: ephemeral`` and ``expires``
        keys (format spec §1.2, issue #168). An existing manifest is never
        rewritten — it stays the truth.
        """
        if expires is not None and not ephemeral:
            raise VaultConfigError(_T("expire_needs_ephemeral"))
        lifecycle = _Lifecycle(ephemeral=ephemeral, expires=expires)
        async with self._lock:
            info = await asyncio.to_thread(self._open_sync, purpose, create, attribution, lifecycle)
        return info

    def _open_sync(
        self,
        purpose: str | None,
        create: bool,
        attribution: Attribution,
        lifecycle: _Lifecycle | None = None,
    ) -> VaultInfo:
        if not self.root.exists():
            if not create:
                raise VaultNotFoundError(
                    f"vault directory {self.root} does not exist. "
                    f"Fix: create it, or register the vault with create=True."
                )
            self.root.mkdir(parents=True, exist_ok=True)

        # Issue #398: a CLI import and the server can share one vault; a
        # temp file only seconds old may be the other process's in-flight
        # write, so only clear residue older than a minute here. (Git locks
        # keep the policy's threshold: a commit holds one for milliseconds,
        # and a lock left behind by a crash must not block the first write
        # after a quick restart.)
        swept = sweep_temp_files(self.root, min_age_seconds=OPEN_RESIDUE_MIN_AGE_SECONDS)
        if swept:
            logger.info("swept %d orphaned temp file(s) in %s", len(swept), self.root)

        if create:
            self.git.init()
            for reserved in RESERVED_DIRS:
                (self.root / reserved).mkdir(exist_ok=True)
            self.engine_dir.mkdir(exist_ok=True)
        elif not self.git.initialized:
            raise VaultNotFoundError(
                f"{self.root} is not a git-backed vault. Fix: open it with create=True."
            )

        recoveries = self.git.recover_stale_locks()
        for recovery in recoveries:
            if not recovery.removed:
                logger.warning(
                    "git lock %s in %s is only %.1fs old — left in place (may be a live "
                    "external git process)",
                    recovery.path,
                    self.root,
                    recovery.age_seconds,
                )

        if create:
            self._ensure_gitignore()
            self._ensure_manifest(purpose, lifecycle or _Lifecycle())

        self._refresh_sync()
        self._load_manifest()
        self._opened = True

        if create and self.git.head() is None:
            paths = [path for path in self.git.dirty_paths() if not self._unreadable(path)]
            if paths:
                # A random id in the first commit makes the vault's identity
                # (:meth:`identity`, that commit) its own: a vault created
                # anew under the same name, with the same manifest and in
                # the same second, still starts another history.
                self.git.commit_paths(
                    paths,
                    build_commit_message(
                        attribution,
                        f"initialize vault {self.name}",
                        operation="init",
                    )
                    + f"Palaia-Vault-Id: {uuid.uuid4().hex}\n",
                    attribution,
                )
        return self.info()

    def _ensure_gitignore(self) -> None:
        path = self.root / ".gitignore"
        if not path.exists():
            atomic_write_text(path, GITIGNORE_BLOCK)
            return
        current = path.read_text(encoding="utf-8")
        if ".palaia/" not in current:
            atomic_write_text(path, current.rstrip("\n") + "\n\n" + GITIGNORE_BLOCK)
        elif GITIGNORE_MARKER not in current:
            # A vault from before issue #359: add the editor-state rules once.
            atomic_write_text(path, current.rstrip("\n") + "\n\n" + GITIGNORE_EDITOR_STATE)

    def _ensure_manifest(self, purpose: str | None, lifecycle: _Lifecycle) -> None:
        path = self.root / MANIFEST_PATH
        if path.exists():
            return
        manifest: dict[str, Any] = {
            "title": "Vault",
            "permalink": "meta/vault",
            "type": "meta",
            "vault_format": VAULT_FORMAT_VERSION,
            "name": self.name,
            "purpose": purpose or f"palaia vault '{self.name}'.",
        }
        if lifecycle.ephemeral:
            manifest["lifecycle"] = LIFECYCLE_EPHEMERAL
            if lifecycle.expires is not None:
                manifest["expires"] = _iso_utc(lifecycle.expires)
        body = (
            f"{purpose or f'palaia vault {self.name}.'}\n\n"
            "This file is the vault manifest (format spec §1.2). `name` and "
            "`purpose` are what clients see when they connect.\n"
        )
        atomic_write_text(path, self._render(path.name, manifest, body))

    def _load_manifest(self) -> None:
        path = self.root / MANIFEST_PATH
        if not path.exists():
            self._writable = True
            return
        parsed = fm.parse(path.read_text(encoding="utf-8"))
        raw_version = parsed.frontmatter.get("vault_format", VAULT_FORMAT_VERSION)
        try:
            version = int(raw_version)
        except (TypeError, ValueError):
            version = VAULT_FORMAT_VERSION
        self._format_version = version
        self._writable = version <= VAULT_FORMAT_VERSION
        purpose, _ = fm.string_value(parsed.frontmatter, "purpose")
        self._purpose = purpose
        lifecycle, _ = fm.string_value(parsed.frontmatter, "lifecycle")
        self._ephemeral = (lifecycle or "").strip().lower() == LIFECYCLE_EPHEMERAL
        self._expires = _parse_expires(parsed.frontmatter.get("expires"), self.root)
        name, _ = fm.string_value(parsed.frontmatter, "name")
        if name and self.name == "default":
            self.name = name
        if not self._writable:
            logger.warning(
                "vault %s declares vault_format %s (this engine writes %s) — read-only",
                self.root,
                version,
                VAULT_FORMAT_VERSION,
            )

    async def close(self) -> None:
        """Release in-memory state. Files and git are already durable."""
        for task in self._publishing:
            task.cancel()  # the index reads the files again at its next start
        async with self._lock:
            self._entries = {}
            self._tables = _Lookups()
            self._snapshot = _EMPTY_SNAPSHOT
            self._opened = False

    # ------------------------------------------------------------------ catalog

    async def refresh(self) -> int:
        """Rebuild the identity catalog from files; return the note count.

        What changed outside palaia since is published: the watcher takes a
        file the catalog knows already for palaia's own write.
        """
        return await self._locked(lambda: (self._refresh_sync(), []))

    def read_note_at(self, relative: str) -> Note:
        """Blocking read of the note at an exact vault-relative path."""
        return self._read_note_sync(relative)

    def _refresh_sync(self) -> int:
        entries: dict[str, CatalogEntry] = {}
        tables = _Lookups()
        for path in self._iter_note_paths():
            entry = self._read_entry(path)
            if entry is not None:
                entries[entry.path] = entry
                tables.add(entry)
        known, self._entries = self._entries, entries
        self._tables = tables
        if self._opened:
            changed = [(known.get(path), entry) for path, entry in entries.items()]
            gone = [
                (entry, None)
                for path, entry in known.items()
                if path not in entries and not self._unreadable(path)
            ]
            self._note_outside_changes([*changed, *gone])
        self._publish_catalog()
        return len(entries)

    def _iter_note_paths(self) -> list[Path]:
        found: list[Path] = []
        stack = [self.root]
        while stack:
            current = stack.pop()
            try:
                entries = list(current.iterdir())
            except OSError:  # pragma: no cover - vanished under us
                continue
            for entry in entries:
                if os.path.islink(entry):
                    # Issue #398: a link pointing outside the vault made
                    # `_relative` raise for the whole open(); a link loop
                    # walked ~40 levels deep. Links are not vault content.
                    continue
                if os.path.isdir(entry):
                    if entry.name in IGNORED_DIRS:
                        continue
                    stack.append(entry)
                    continue
                if entry.name.endswith(TEMP_SUFFIX) or not entry.name.endswith(NOTE_SUFFIX):
                    continue
                found.append(entry)
        return sorted(found)

    def _unreadable(self, relative: str) -> bool:
        """Whether something is at ``relative`` that palaia has no access to
        (issue #1426), for example a file another user copied in. Not for a
        file that is gone, nor for a link, which git keeps as such."""
        path = self.root / relative
        try:
            mode = os.lstat(path).st_mode
            if stat.S_ISDIR(mode):
                return not os.access(path, os.R_OK | os.X_OK)
            if stat.S_ISREG(mode):
                with path.open("rb") as handle:
                    handle.read(1)
        except (FileNotFoundError, NotADirectoryError):
            return False
        except OSError:
            return True
        return False

    def unreadable_paths(self) -> list[str]:
        """The notes and folders palaia cannot read, and the other files whose
        changes it cannot record for that reason. Walks the whole vault."""
        found: set[str] = set()

        def denied(error: OSError) -> None:
            relative = os.path.relpath(error.filename, self.root)
            if self._unreadable(relative):
                found.add(relative)

        for folder, folders, files in os.walk(self.root, onerror=denied):
            folders[:] = [name for name in folders if name not in IGNORED_DIRS]
            for name in files:
                if name.endswith(NOTE_SUFFIX):
                    relative = os.path.relpath(os.path.join(folder, name), self.root)
                    if self._unreadable(relative):
                        found.add(relative)
        if self.git.initialized:
            found.update(path for path in self._outside_paths() if self._unreadable(path))
        return sorted(found)

    def _read_entry(self, path: Path) -> CatalogEntry | None:
        try:
            data = path.read_bytes()
            stat = path.stat()
        except OSError:  # pragma: no cover - vanished under us
            return None
        text = data.decode("utf-8", errors="replace")
        parsed = fm.parse(text)
        try:
            relative = self._relative(path)
        except ValueError:  # resolves outside the vault (a symlinked parent)
            return None
        title, _ = fm.string_value(parsed.frontmatter, "title")
        permalink, _ = fm.string_value(parsed.frontmatter, "permalink")
        return CatalogEntry(
            path=relative,
            permalink=permalink or None,
            title=title or _stem(relative),
            aliases=tuple(fm.string_list(parsed.frontmatter.get("aliases"))),
            checksum=sha256_bytes(data),
            size=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
            meta=_is_meta_type(parsed.frontmatter),
            imported=fm.is_imported(parsed.frontmatter),
            frontmatter=dict(parsed.frontmatter),
        )

    def _relative(self, path: Path) -> str:
        return path.resolve().relative_to(self.root.resolve()).as_posix()

    def path_for_permalink(self, permalink: str) -> str | None:
        """The vault-relative path of the note whose permalink is exactly
        ``permalink`` — no title or alias tiers, unlike :meth:`resolve`."""
        return self._snapshot.lookups.by_permalink.get(permalink)

    @property
    def catalog(self) -> Mapping[str, CatalogEntry]:
        """Read-only view of the identity catalog, keyed by vault-relative path.

        An immutable snapshot: safe to iterate from any thread while writes
        land, and never changed afterwards — read the property again for the
        current state.
        """
        return self._snapshot.entries

    def _publish_catalog(self) -> None:
        """Replace the readers' snapshot with the writer's current state.

        Every lock-holding operation ends with this. Inside
        :meth:`catalog_batch` the publish waits for the block's end, so a loop
        of updates copies the catalog once rather than once per entry.
        """
        if self._deferring_publish:
            return
        self._snapshot = _CatalogSnapshot(
            MappingProxyType(dict(self._entries)), self._tables.copy()
        )

    @contextmanager
    def catalog_batch(self) -> Iterator[None]:
        """Publish one snapshot for many catalog updates.

        For the lock holder only: the engine's own operations run inside one,
        and :class:`~palaia_hub.vault.watcher.VaultWatcher` wraps each batch of
        external changes it applies under :attr:`lock`. Readers keep the
        previous snapshot until the block ends — also when it ends with an
        exception, so what they see afterwards is exactly what the writer's
        copy holds.
        """
        if self._deferring_publish:
            yield
            return
        self._deferring_publish = True
        try:
            yield
        finally:
            self._deferring_publish = False
            self._publish_catalog()

    def _catalog_put(self, entry: CatalogEntry) -> None:
        previous = self._entries.get(entry.path)
        self._entries[entry.path] = entry
        if previous is not None:
            self._tables.remove(previous)
        self._tables.add(entry)

    def _catalog_drop(self, path: str) -> CatalogEntry | None:
        entry = self._entries.pop(path, None)
        if entry is not None:
            self._tables.remove(entry)
        return entry

    # --------------------------------------------------------------- resolution

    def normalize_path(self, raw: str) -> str:
        """Normalize a caller-supplied path to a vault-relative note path."""
        candidate = raw.strip()
        if candidate.startswith(MEMORY_SCHEME):
            candidate = candidate[len(MEMORY_SCHEME) :]
        candidate = candidate.replace("\\", "/").lstrip("/")
        if not candidate:
            raise InvalidPathError(_T("empty_path"))
        parts: list[str] = []
        for part in candidate.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                raise InvalidPathError(_T("path_escapes", raw=raw))
            parts.append(part)
        # At any depth, not only the first segment (issue #398): the walk
        # skips these directories wherever they are, so a note written into
        # one would be committed but never catalogued or indexed.
        private = next((part for part in parts if part in IGNORED_DIRS), None)
        if private is not None:
            raise InvalidPathError(_T("path_private", raw=raw, private=private))
        relative = "/".join(parts)
        if not relative.endswith(NOTE_SUFFIX):
            relative += NOTE_SUFFIX
        return relative

    def _linked_part(self, relative: str) -> str | None:
        """The first part of ``relative`` (below the vault root) that is a
        symbolic link on disk, or ``None``."""
        current = self.root
        for part in relative.split("/"):
            if not part:
                continue
            current = current / part
            if current.is_symlink():
                return current.relative_to(self.root).as_posix()
        return None

    def _note_file(self, relative: str) -> Path:
        """``root / relative`` for reading or changing it — refused when any
        part of it below the vault root is a symbolic link (issue #606).

        Links are not vault content (the scan never follows one, issue #398),
        and one can lead outside the vault: a write through it used to land
        the file outside and fail only afterwards, at git staging. Checked
        before every filesystem access, so a refused call leaves everything
        — inside the vault and outside — untouched.
        """
        linked = self._linked_part(relative)
        if linked is not None:
            raise InvalidPathError(_T("path_symlink", relative=relative, linked=linked))
        return self.root / relative

    def resolve(self, reference: str) -> CatalogEntry:
        """Resolve a reference to a note (format spec §3.2 resolution order).

        Order: exact permalink → alias → exact title (case-insensitive) →
        unique path suffix. Ambiguity raises with the candidates listed —
        never a silent pick.
        """
        candidate = reference.strip()
        if candidate.startswith(MEMORY_SCHEME):
            candidate = candidate[len(MEMORY_SCHEME) :]
        candidate = candidate.lstrip("/")
        if not candidate:
            raise NoteNotFoundError(_T("empty_reference"))

        entry = self._resolve_candidate(candidate)
        if entry is not None:
            return entry
        # `memory://<vault>/<permalink>` — strip a leading vault-name segment.
        prefix = f"{self.name}/"
        if candidate.startswith(prefix):
            entry = self._resolve_candidate(candidate[len(prefix) :])
            if entry is not None:
                return entry
        raise NoteNotFoundError(_T("no_note_matches", name=self.name, reference=reference))

    def _resolve_candidate(self, candidate: str) -> CatalogEntry | None:
        # One snapshot for the whole lookup: tables and entries agree with
        # each other even while a write is publishing a newer state.
        snapshot = self._snapshot
        path = self._resolve_in(candidate, snapshot.lookups, snapshot.entries)
        if path is None:
            return None
        return snapshot.entries.get(path)

    @classmethod
    def _resolve_in(
        cls, candidate: str, tables: _Lookups, entries: Mapping[str, CatalogEntry]
    ) -> str | None:
        """The path ``candidate`` names in ``entries`` (see :meth:`resolve`)."""
        path = tables.by_permalink.get(candidate)
        if path is None:
            path = tables.by_alias.get(candidate.lower())
        if path is None:
            titles = tables.by_title.get(candidate.lower())
            if titles:
                if len(titles) > 1:
                    raise AmbiguousReferenceError(
                        _T(
                            "ambiguous_title",
                            candidate=candidate,
                            count=len(titles),
                            matches=", ".join(sorted(titles)),
                        )
                    )
                path = titles[0]
        if path is None:
            path = cls._resolve_by_path(candidate, entries)
        return path

    @staticmethod
    def _resolve_by_path(candidate: str, catalog: Mapping[str, CatalogEntry]) -> str | None:
        normalized = candidate if candidate.endswith(NOTE_SUFFIX) else candidate + NOTE_SUFFIX
        normalized = normalized.lstrip("/")
        if normalized in catalog:
            return normalized
        matches = [
            path for path in catalog if path == normalized or path.endswith("/" + normalized)
        ]
        if len(matches) > 1:
            raise AmbiguousReferenceError(
                _T(
                    "ambiguous_path",
                    candidate=candidate,
                    count=len(matches),
                    matches=", ".join(sorted(matches)),
                )
            )
        return matches[0] if matches else None

    # -------------------------------------------------------------------- reads

    async def read_note(self, reference: str) -> Note:
        """Read a note by permalink, alias, title or path."""
        self._require_open()
        entry = self.resolve(reference)
        with self._naming_no_access():
            return await asyncio.to_thread(self._read_note_sync, entry.path)

    def _read_note_sync(self, relative: str) -> Note:
        return self._note_from_bytes(relative, self._read_note_bytes(relative))

    def _read_note_bytes(self, relative: str) -> bytes:
        path = self._note_file(relative)
        try:
            return path.read_bytes()
        except FileNotFoundError as exc:
            raise NoteNotFoundError(
                f"note {relative!r} vanished from {self.root}. Fix: run the doctor "
                f"(engine.verify()) to reconcile the catalog with the files."
            ) from exc

    def _note_from_bytes(self, relative: str, data: bytes) -> Note:
        try:
            text = data.decode("utf-8")
            undecodable = False
        except UnicodeDecodeError:
            # Still readable — with U+FFFD where the bytes were not UTF-8 —
            # but flagged, so no write path ever persists the replacement
            # characters over the original bytes (issue #355).
            text = data.decode("utf-8", errors="replace")
            undecodable = True
        parsed = fm.parse(text)
        title, _ = fm.string_value(parsed.frontmatter, "title")
        permalink, _ = fm.string_value(parsed.frontmatter, "permalink")
        return Note(
            path=relative,
            permalink=permalink or None,
            title=title or _stem(relative),
            frontmatter=dict(parsed.frontmatter),
            body=parsed.body,
            text=text,
            checksum=sha256_bytes(data),
            aliases=tuple(fm.string_list(parsed.frontmatter.get("aliases"))),
            malformed_frontmatter=parsed.malformed,
            undecodable=undecodable,
        )

    async def list_dir(self, relative: str = ".") -> list[DirEntry]:
        """List directories, notes and attachments directly under ``relative``."""
        self._require_open()
        return await asyncio.to_thread(self._list_dir_sync, relative)

    def _list_dir_sync(self, relative: str) -> list[DirEntry]:
        raw_parts = relative.replace("\\", "/").split("/")
        segments = [part for part in raw_parts if part not in ("", ".")]
        if any(part in IGNORED_DIRS for part in segments):
            # Issue #398: the children filter below hid these directories,
            # but listing one *as the base* still exposed its contents.
            raise NoteNotFoundError(_T("directory_private", relative=relative))
        base = self.root if not segments else self._note_file("/".join(segments))
        if not base.exists() or not base.is_dir():
            raise NoteNotFoundError(_T("directory_missing", relative=relative, name=self.name))
        catalog = self._snapshot.entries
        entries: list[DirEntry] = []
        for child in sorted(base.iterdir()):
            if child.name in IGNORED_DIRS or child.name.endswith(TEMP_SUFFIX):
                continue
            rel = self._relative(child)
            if child.is_dir():
                entries.append(DirEntry(path=rel, kind="dir"))
            elif child.name.endswith(NOTE_SUFFIX):
                catalog_entry = catalog.get(rel)
                entries.append(
                    DirEntry(
                        path=rel,
                        kind="note",
                        permalink=catalog_entry.permalink if catalog_entry else None,
                        title=catalog_entry.title if catalog_entry else _stem(rel),
                        size=child.stat().st_size,
                    )
                )
            else:
                entries.append(DirEntry(path=rel, kind="file", size=child.stat().st_size))
        return entries

    async def identity(self) -> str | None:
        """The vault's durable identity: its first commit. A vault closed and
        created anew under the same name is another vault with another
        identity. ``None`` while nothing is committed yet."""
        self._require_open()
        if self._identity is None:
            self._identity = await asyncio.to_thread(self.git.root_commit)
        return self._identity

    async def session_in_history(self, session: str) -> bool:
        """True when this vault's history holds a commit of ``session``
        (its ``Palaia-Session`` trailer): the session wrote in this vault,
        not in an earlier one of the same name."""
        self._require_open()
        return await asyncio.to_thread(self.git.session_in_history, session)

    async def file_matches_commit(self, reference: str, sha: str) -> bool:
        """True when the note's file is exactly what commit ``sha`` wrote
        for it — not edited since, also not by an edit not committed yet."""
        self._require_open()
        entry = self.resolve(reference)
        return await asyncio.to_thread(lambda: self.git.file_matches_commit(entry.path, sha))

    async def history(self, reference: str, *, limit: int = 50) -> list[CommitInfo]:
        """Return the git history of one note, following moves."""
        self._require_open()
        entry = self.resolve(reference)
        return await asyncio.to_thread(lambda: self.git.log(entry.path, limit=limit))

    async def text_before_link_updates(
        self, reference: str, checksum: str, *, version: str | None = None
    ) -> str | None:
        """The text the note had as ``checksum``, if since then only its links
        followed other notes that palaia moved or renamed (issue #1423).

        ``None`` when anything else changed, by whomever. ``version`` is the
        checksum to look back from instead of the note as it is now.
        """
        self._require_open()
        entry = self.resolve(reference)
        return await asyncio.to_thread(
            self._text_before_link_updates, entry.path, checksum, version
        )

    def _text_before_link_updates(
        self, path: str, checksum: str, version: str | None
    ) -> str | None:
        reached = version or sha256_bytes(self._read_note_bytes(path))
        versions = self.git.versions(path, limit=_LINK_UPDATE_DEPTH)
        for (commit, after), (_, before) in pairwise(versions):
            if after is None or before is None or sha256_bytes(after) != reached:
                continue
            if commit.trailers.get("operation") not in _LINK_UPDATES:
                continue
            text = before.decode("utf-8", errors="surrogateescape")
            # The texts decide, not the commit alone: an edit that slipped
            # into it stays a person's.
            if link_changes(text, after.decode("utf-8", errors="surrogateescape")) is None:
                continue
            reached = sha256_bytes(before)
            if reached == checksum:
                return text
        return None

    # ------------------------------------------------------------------- writes

    async def write_note(
        self,
        path: str,
        *,
        body: str = "",
        title: str | None = None,
        frontmatter: Mapping[str, Any] | None = None,
        permalink: str | None = None,
        attribution: Attribution = ENGINE,
        summary: str | None = None,
        expected_checksum: str | None = None,
        must_create: bool = False,
    ) -> WriteResult:
        """Create or replace a note at ``path`` and commit it.

        Returns only after the file is on disk (fsync'd) and committed.

        Args:
            path: vault-relative path; ``.md`` is appended if missing.
            body: the note body (Markdown, unparsed by this SPEC).
            title: frontmatter title; defaults to the existing one or the
                filename stem. Volatile titles are rejected (§4.1).
            frontmatter: extra frontmatter keys to set; a ``None`` value
                deletes the key. Unknown keys are preserved verbatim.
            permalink: force a permalink (must be canonical and free);
                by default an existing one is kept, otherwise one is minted.
            expected_checksum: optimistic concurrency — the write is refused
                with :class:`ChecksumConflictError` if the file's current
                checksum differs.
            must_create: refuse if the note already exists.
        """
        self._require_writable()
        return await self._locked(
            lambda: self._write_note_sync(
                path,
                body=body,
                title=title,
                extra=frontmatter,
                permalink=permalink,
                attribution=attribution,
                summary=summary,
                expected_checksum=expected_checksum,
                must_create=must_create,
                merge=False,
                operation="write",
            )
        )

    async def edit_note(
        self,
        reference: str,
        *,
        body: str | None = None,
        frontmatter: Mapping[str, Any] | None = None,
        title: str | None = None,
        expected_checksum: str,
        attribution: Attribution = ENGINE,
        summary: str | None = None,
    ) -> WriteResult:
        """Edit an existing note, preserving what the caller did not touch.

        ``expected_checksum`` is required: an edit is a read-modify-write, and
        a stale checksum means someone else wrote the note in between — that
        must fail loudly (:class:`ChecksumConflictError`), not overwrite.
        """
        self._require_writable()
        entry = self.resolve(reference)
        return await self._locked(
            lambda: self._write_note_sync(
                entry.path,
                body=body,
                title=title,
                extra=frontmatter,
                permalink=None,
                attribution=attribution,
                summary=summary,
                expected_checksum=expected_checksum,
                must_create=False,
                merge=True,
                operation="edit",
            )
        )

    async def restore_text(
        self,
        reference: str,
        text: str,
        *,
        expected_checksum: str,
        attribution: Attribution = ENGINE,
        summary: str | None = None,
    ) -> WriteResult:
        """Put a note's earlier full text back, byte for byte, and commit it.

        For an undo: the frontmatter is not parsed and rendered again, so its
        comments, key order and quoting come back exactly as they were. The
        text must keep the note's permalink (an undo restores a note, it
        never changes which note it is) and read back cleanly.

        Raises:
            ChecksumConflictError: the note changed since ``expected_checksum``.
            MalformedFrontmatterError: ``text`` would not read back.
            VaultConfigError: ``text`` names another permalink.
        """
        self._require_writable()
        entry = self.resolve(reference)
        return await self._locked(
            lambda: self._restore_text_sync(
                entry.path, text, expected_checksum, attribution, summary
            )
        )

    def _restore_text_sync(
        self,
        relative: str,
        text: str,
        expected_checksum: str,
        attribution: Attribution,
        summary: str | None,
    ) -> tuple[WriteResult, list[ChangeEvent]]:
        existing = self._read_note_sync(relative)
        self._refuse_undecodable(existing)
        if existing.checksum != expected_checksum:
            raise ChecksumConflictError(
                f"note {relative!r} changed since you read it "
                f"(expected {expected_checksum[:12]}…, on disk {existing.checksum[:12]}…). "
                f"Fix: re-read the note and decide again."
            )
        if text == existing.text:
            recovered = self._recover_uncommitted(only=relative)
            return WriteResult(note=existing, commit=recovered, operation="edit"), []
        restored = self._note_from_bytes(relative, text.encode("utf-8"))
        if restored.malformed_frontmatter:
            raise MalformedFrontmatterError(
                f"the text to restore for {relative!r} in vault {self.name!r} has "
                f"frontmatter that cannot be read; nothing was written."
            )
        if restored.permalink != existing.permalink:
            raise VaultConfigError(
                f"the text to restore for {relative!r} names the permalink "
                f"{restored.permalink!r}, not the note's own {existing.permalink!r}; "
                f"nothing was written."
            )
        self._sweep_external_edits()
        target = self._note_file(relative)
        data = atomic_write_text(target, text)
        note = self._note_from_bytes(relative, data)
        self._catalog_put(_entry_from_note(note, target))
        event: ChangeEvent = NoteModified(
            vault=self.name,
            path=relative,
            permalink=note.permalink,
            checksum=note.checksum,
            previous_checksum=existing.checksum,
            actor=attribution.actor,
        )
        sha = self._commit_changes(
            [relative],
            build_commit_message(
                attribution,
                summary or f"restore {note.permalink or relative}",
                operation="edit",
                permalinks=[note.permalink] if note.permalink else [],
            ),
            attribution,
            events=[event],
        )
        return WriteResult(note=note, commit=sha, operation="edit"), [event]

    async def links_by_path(self, text: str) -> dict[str, str]:
        """The links of ``text`` that name a note by its path: ``{target as
        written: permalink of the note}``. The permalink stays when the note
        is moved, so an undo can find it again (:meth:`follow_links`)."""
        snapshot = self._snapshot

        def run() -> dict[str, str]:
            found: dict[str, str] = {}
            for target in {link.target for link in iter_links(text)}:
                probe = split_path_target(target)[1]
                path = self._note_meant(probe, snapshot.lookups, snapshot.entries)
                if path is None or probe.lower() not in path_forms(path):
                    continue
                if permalink := snapshot.entries[path].permalink:
                    found[target] = permalink
            return found

        return await asyncio.to_thread(run)

    def path_targets(self, links: Mapping[str, str]) -> dict[str, str]:
        """``links`` (:meth:`links_by_path`) with each target written anew,
        by the path the note has now. Without the notes that are gone."""
        targets: dict[str, str] = {}
        for target, permalink in links.items():
            path = self.path_for_permalink(permalink)
            if path is None:
                # A rename keeps the old permalink as an alias.
                path = self._snapshot.lookups.by_alias.get(permalink.lower())
            if path is not None:
                before, _, after = split_path_target(target)
                targets[target] = f"{before}{path.removesuffix(NOTE_SUFFIX)}{after}"
        return targets

    async def follow_links(
        self,
        reference: str,
        links: Mapping[str, str],
        *,
        expected_checksum: str,
        attribution: Attribution = ENGINE,
        summary: str | None = None,
    ) -> WriteResult:
        """Point links of a note to where their notes are now, for an earlier
        text put back after those were moved. ``links`` maps a target as
        written to the one that leads there; a link that still does is left
        as its author wrote it."""
        self._require_writable()
        entry = self.resolve(reference)
        return await self._locked(
            lambda: self._follow_links_sync(
                entry.path, links, expected_checksum, attribution, summary
            )
        )

    def _follow_links_sync(
        self,
        relative: str,
        links: Mapping[str, str],
        expected_checksum: str,
        attribution: Attribution,
        summary: str | None,
    ) -> tuple[WriteResult, list[ChangeEvent]]:
        existing = self._read_note_sync(relative)
        self._refuse_undecodable(existing)
        if existing.checksum != expected_checksum:
            raise ChecksumConflictError(
                f"note {relative!r} changed since you read it. "
                f"Fix: re-read the note and decide again."
            )

        def leads_to(target: str) -> str | None:
            return self._note_meant(split_path_target(target)[1], self._tables, self._entries)

        def follow(target: str) -> str | None:
            new = links.get(target)
            if new is None or leads_to(new) in (None, leads_to(target)):
                return None
            return new

        text, count = rewrite_targets(existing.text, follow)
        if count == 0:
            return WriteResult(note=existing, commit=None, operation="move"), []
        self._sweep_external_edits()
        target = self._note_file(relative)
        note = self._note_from_bytes(relative, atomic_write_text(target, text))
        self._catalog_put(_entry_from_note(note, target))
        event: ChangeEvent = NoteModified(
            vault=self.name,
            path=relative,
            permalink=note.permalink,
            checksum=note.checksum,
            previous_checksum=existing.checksum,
            actor=attribution.actor,
        )
        sha = self._commit_changes(
            [relative],
            build_commit_message(
                attribution,
                summary or f"update links in {note.permalink or relative}",
                operation="move",
                permalinks=[note.permalink] if note.permalink else [],
            ),
            attribution,
            events=[event],
        )
        return WriteResult(note=note, commit=sha, operation="move"), [event]

    async def create_notes(
        self,
        notes: Sequence[NewNote],
        *,
        attribution: Attribution = ENGINE,
        summary: str,
    ) -> list[WriteResult | VaultError]:
        """Create many new notes as ONE commit (issue #782: large imports).

        Every note goes through exactly the checks of
        ``write_note(..., must_create=True)``; one that fails them (it
        exists, its permalink is taken or volatile) gets its error in its
        place in the result and the others are still written. External
        edits are swept once before the batch, the catalog is published
        once after it, and the files written are committed together — the
        three git processes per note of single writes are what made a large
        import slow. The returned results carry that one commit.
        """
        self._require_writable()

        def run() -> tuple[list[WriteResult | VaultError], list[ChangeEvent]]:
            self._sweep_external_edits()
            outcomes: list[WriteResult | VaultError] = []
            events: list[ChangeEvent] = []
            written: list[str] = []
            permalinks: list[str] = []
            for spec in notes:
                try:
                    result, note_events = self._write_note_sync(
                        spec.path,
                        body=spec.body,
                        title=spec.title,
                        extra=spec.frontmatter,
                        permalink=spec.permalink,
                        attribution=attribution,
                        summary=None,
                        expected_checksum=None,
                        must_create=True,
                        merge=False,
                        operation="write",
                        commit=False,
                    )
                except VaultError as exc:
                    outcomes.append(exc)
                    continue
                assert result.note is not None
                outcomes.append(result)
                events.extend(note_events)
                written.append(result.note.path)
                permalinks.append(result.note.permalink or result.note.path)
            if not written:
                return outcomes, events
            commit = self._commit_changes(
                written,
                build_commit_message(
                    attribution, summary, operation="write", permalinks=permalinks
                ),
                attribution,
                events=events,
            )
            return [
                replace(outcome, commit=commit) if isinstance(outcome, WriteResult) else outcome
                for outcome in outcomes
            ], events

        return await self._locked(run)

    async def commit_paths_if_dirty(
        self, paths: Sequence[str], *, attribution: Attribution, summary: str
    ) -> str | None:
        """Commit ``paths`` as ``attribution`` if they changed on disk since
        the last commit — notes a batch wrote before the process stopped
        between the write and its commit (an import resumed, issue #782).
        Paths that are not dirty are left alone; returns the commit, if any."""
        self._require_writable()

        def run() -> tuple[str | None, list[ChangeEvent]]:
            wanted = {self.normalize_path(path) for path in paths}
            dirty = [path for path in self.git.dirty_paths() if path in wanted]
            if not dirty:
                return None, []
            for path in dirty:
                candidate = self.root / path
                entry = self._read_entry(candidate) if candidate.exists() else None
                if entry is not None:
                    self._catalog_put(entry)
            message = build_commit_message(attribution, summary, operation="write")
            return self.git.commit_paths(dirty, message, attribution), []

        return await self._locked(run)

    def _write_note_sync(
        self,
        path: str,
        *,
        body: str | None,
        title: str | None,
        extra: Mapping[str, Any] | None,
        permalink: str | None,
        attribution: Attribution,
        summary: str | None,
        expected_checksum: str | None,
        must_create: bool,
        merge: bool,
        operation: Operation,
        commit: bool = True,
    ) -> tuple[WriteResult, list[ChangeEvent]]:
        """One write; with ``commit=False`` the caller sweeps external edits
        before and commits after (:meth:`create_notes`)."""
        relative = self.normalize_path(path)
        target = self._note_file(relative)
        exists = target.exists()
        existing: Note | None = self._read_note_sync(relative) if exists else None

        if existing is not None:
            self._refuse_malformed(existing)
            self._refuse_undecodable(existing)
        if must_create and exists:
            raise NoteExistsError(
                f"note {relative!r} already exists in vault {self.name!r}. "
                f"Fix: edit that note, or give this one another title or folder."
            )
        if expected_checksum is not None:
            if existing is None:
                raise NoteNotFoundError(_T("edit_missing", relative=relative))
            if existing.checksum != expected_checksum:
                raise ChecksumConflictError(
                    f"note {relative!r} changed since you read it "
                    f"(expected {expected_checksum[:12]}…, on disk {existing.checksum[:12]}…). "
                    f"Fix: re-read the note, re-apply your change, and write again."
                )

        merged: dict[str, Any] = dict(existing.frontmatter) if (existing and merge) else {}
        if existing and not merge:
            # A replace keeps the identity keys the engine owns; everything
            # else is the caller's to restate.
            for key in ("permalink", "created", "aliases"):
                if key in existing.frontmatter:
                    merged[key] = existing.frontmatter[key]
        for key, value in (extra or {}).items():
            if value is None:
                merged.pop(key, None)
            else:
                merged[key] = value

        resolved_title = (
            title
            or (fm.string_value(merged, "title")[0] if "title" in merged else None)
            or (existing.title if existing else _stem(relative))
        )
        # The rule binds names given here. A title a note already has, or
        # brings from the tool it is imported from, is its owner's (§4.1).
        if not fm.is_imported(merged) and not (existing and existing.title == resolved_title):
            self._reject_volatile("title", resolved_title)

        # Issue #398: `frontmatter={"permalink": X}` used to bypass the
        # canonical/uniqueness checks `permalink=X` gets — an identity the
        # caller is *introducing* (a new note, or a value that differs from
        # the note's own) is a request, and is checked as one.
        requested_permalink = permalink
        if requested_permalink is None and extra and "permalink" in extra:
            introduced, _ = fm.string_value(extra, "permalink")
            if introduced and not (existing and existing.permalink == introduced):
                requested_permalink = introduced
        resolved_permalink = self._resolve_write_permalink(
            relative=relative,
            requested=requested_permalink,
            merged=merged,
            title=resolved_title,
        )

        now = fm.utc_now_iso()
        merged["title"] = resolved_title
        merged["permalink"] = resolved_permalink
        merged.setdefault("type", "note")
        merged.setdefault("created", now)
        origin = attribution.frontmatter_origin()
        if origin:
            merged["origin"] = origin

        # `modified` is stamped only if something else actually changed —
        # otherwise a re-write of identical content would produce a commit
        # whose only diff is a timestamp, and `modified` would stop meaning
        # "when this note last changed". A caller that sets `modified`
        # explicitly keeps control of it.
        caller_set_modified = "modified" in (extra or {})
        if not caller_set_modified:
            merged["modified"] = (
                existing.frontmatter.get("modified", now) if existing is not None else now
            )

        resolved_body = body if body is not None else (existing.body if existing else "")
        text = self._render(relative, merged, resolved_body)
        if existing is not None and text == existing.text:
            # Nothing changed: no write, no empty commit — unless this very
            # content is still waiting for its commit (issue #333): then the
            # retry is what commits it.
            recovered = self._recover_uncommitted(only=relative)
            return (
                WriteResult(note=existing, commit=recovered, created=False, operation=operation),
                [],
            )
        if existing is not None and not caller_set_modified:
            merged["modified"] = now
            text = self._render(relative, merged, resolved_body)

        if commit:
            self._sweep_external_edits()
        data = atomic_write_text(target, text)
        note = self._note_from_bytes(relative, data)
        self._catalog_put(_entry_from_note(note, target))
        event: ChangeEvent = (
            NoteCreated(
                vault=self.name,
                path=relative,
                permalink=note.permalink,
                checksum=note.checksum,
                actor=attribution.actor,
            )
            if not exists
            else NoteModified(
                vault=self.name,
                path=relative,
                permalink=note.permalink,
                checksum=note.checksum,
                previous_checksum=existing.checksum if existing else None,
                actor=attribution.actor,
            )
        )
        sha = (
            self._commit_changes(
                [relative],
                build_commit_message(
                    attribution,
                    summary or f"{'write' if not exists else 'edit'} {resolved_permalink}",
                    operation=operation,
                    permalinks=[resolved_permalink],
                ),
                attribution,
                events=[event],
            )
            if commit
            else None
        )
        return (
            WriteResult(note=note, commit=sha, created=not exists, operation=operation),
            [event],
        )

    def _refuse_undecodable(self, note: Note) -> None:
        """Never write replacement characters over a note's original bytes
        (issue #355)."""
        if not note.undecodable:
            return
        raise NoteEncodingError(
            f"note {note.path!r} in vault {self.name!r} is not valid UTF-8, so the engine "
            f"refuses to rewrite it (the undecodable bytes would be replaced by U+FFFD for "
            f"good). Fix: convert the file to UTF-8 with your editor, or "
            f"`iconv -f latin1 -t utf-8`, then retry."
        )

    def _render(self, relative: str, frontmatter: Mapping[str, Any], body: str) -> str:
        """``fm.render``, refusing frontmatter the reader would mark unreadable
        (issues #928, #881): over its size or nesting limit, the note would be
        confirmed, then read back without its keys and permalink. Every write
        path renders through here, so nothing is written then."""
        try:
            return fm.render(frontmatter, body)
        except fm.UnreadableRenderError as exc:
            raise MalformedFrontmatterError(
                f"the frontmatter for {relative!r} in vault {self.name!r} would not read "
                f"back ({exc}); nothing was written. Fix: put long text in the body and "
                f"keep frontmatter values short, then retry."
            ) from exc

    def _refuse_malformed(self, note: Note) -> None:
        """Never rebuild frontmatter from an empty parse (issue #335).

        A fence that is present but unparseable parses to ``{}``; rendering
        that back would replace the user's YAML block — custom keys, a
        half-typed edit — with the engine's identity keys alone.
        """
        if not note.malformed_frontmatter:
            return
        raise MalformedFrontmatterError(
            f"note {note.path!r} in vault {self.name!r} has frontmatter that cannot be "
            f"read ({fm.UNREADABLE_CAUSES}), so the engine refuses to rewrite it (it "
            f"would lose the original block). Fix: repair or shorten the frontmatter "
            f"between the '---' fences in that file with your editor, then retry."
        )

    def _commit_changes(
        self,
        paths: Sequence[str],
        message: str,
        attribution: Attribution,
        *,
        events: Sequence[ChangeEvent],
    ) -> str | None:
        """Commit ``paths``; on failure remember them and raise (issue #333).

        The files are already on disk and in the catalog when this runs. A
        commit that fails (an ``index.lock`` held by another git process is
        the usual reason) must not turn into a silent divergence: the paths
        are queued with their message and attribution, and the next
        successful engine operation — or a retry of the same write — commits
        them first. The change events travel on the exception so
        :meth:`_locked` can still publish them: the index reflects disk.
        """
        try:
            return self.git.commit_paths(paths, message, attribution)
        except GitError as exc:
            for path in paths:
                self._uncommitted[path] = (message, attribution)
            raise UncommittedWriteError(
                f"{exc}. The change is on disk and will be committed by the next "
                f"successful write to this vault. Fix: release the git lock (close the "
                f"other git process or remove a stale .git/index.lock) and retry.",
                events=events,
            ) from exc

    def _recover_uncommitted(self, *, only: str | None = None) -> str | None:
        """Commit writes whose commit failed earlier; return the last sha.

        With ``only``, just that path (a retry of the same write); otherwise
        everything queued, grouped by the original message so history reads
        as if the commits had succeeded the first time.
        """
        if not self._uncommitted:
            return None
        if only is not None:
            pending = {only: self._uncommitted[only]} if only in self._uncommitted else {}
        else:
            # One that cannot be read right now keeps its place in the queue.
            pending = {
                path: key for path, key in self._uncommitted.items() if not self._unreadable(path)
            }
        groups: dict[tuple[str, Attribution], list[str]] = {}
        for path, key in pending.items():
            groups.setdefault(key, []).append(path)
        commit: str | None = None
        for (message, attribution), paths in groups.items():
            commit = self.git.commit_paths(paths, message, attribution)
            for path in paths:
                self._uncommitted.pop(path, None)
            logger.info("committed %d earlier write(s) whose commit had failed", len(paths))
        return commit

    def _resolve_write_permalink(
        self,
        *,
        relative: str,
        requested: str | None,
        merged: Mapping[str, Any],
        title: str,
    ) -> str:
        tables = self._tables
        current = self._entries.get(relative)
        own = {current.permalink} if current and current.permalink else set()

        if requested is not None:
            if not pl.is_canonical(requested):
                raise VaultError(
                    f"permalink {requested!r} is not canonical (allowed: lowercase "
                    f"[a-z0-9-] segments joined by '/'). Fix: pass a canonical "
                    f"permalink or omit it and let the engine mint one."
                )
            self._reject_volatile("permalink", requested)
            if requested in tables.permalinks and requested not in own:
                raise PermalinkConflictError(
                    f"permalink {requested!r} is already used by "
                    f"{tables.by_permalink[requested]!r}. Fix: choose another permalink."
                )
            return requested

        existing_permalink, _ = fm.string_value(merged, "permalink")
        if existing_permalink:
            # Identity never changes on write or move (§3.1) — keep it verbatim,
            # even when non-canonical (the doctor offers canonicalization).
            return existing_permalink

        minted = pl.mint(relative, title)
        self._reject_volatile("permalink", minted)
        return pl.make_unique(minted, tables.permalinks)

    def _reject_volatile(self, kind: str, value: str) -> None:
        violations = pl.volatility_violations(value)
        if violations:
            raise VolatileNameError(pl.describe_violations(kind, value, violations))

    async def move_note(
        self,
        reference: str,
        new_path: str,
        *,
        expected_checksum: str | None = None,
        expected_path: str | None = None,
        attribution: Attribution = ENGINE,
        summary: str | None = None,
    ) -> WriteResult:
        """Move/rename a note's *file*. The permalink does not change (§3.1).

        ``expected_checksum`` and ``expected_path`` (issue #1175): the note
        the caller checked, compared under the same lock as the move. A note
        edited or moved since is not moved (:class:`ChecksumConflictError`),
        so a caller never moves, and journals, a text it did not check.
        """
        self._require_writable()
        entry = self.resolve(reference)
        return await self._locked(
            lambda: self._move_note_sync(
                entry.path, new_path, attribution, summary, expected_checksum, expected_path
            )
        )

    def _move_note_sync(
        self,
        relative: str,
        new_path: str,
        attribution: Attribution,
        summary: str | None,
        expected_checksum: str | None = None,
        expected_path: str | None = None,
        *,
        commit: bool = True,
    ) -> tuple[WriteResult, list[ChangeEvent]]:
        if expected_path is not None and relative != expected_path:
            raise ChecksumConflictError(
                f"note {expected_path!r} was moved to {relative!r} since you read it; "
                f"it was not moved. Fix: re-read the note and decide again."
            )
        if expected_checksum is not None:
            existing = self._read_note_sync(relative)
            if existing.checksum != expected_checksum:
                raise ChecksumConflictError(
                    f"note {relative!r} changed since you read it "
                    f"(expected {expected_checksum[:12]}…, on disk {existing.checksum[:12]}…); "
                    f"it was not moved. Fix: re-read the note and decide again."
                )
        destination = self.normalize_path(new_path)
        if destination == relative:
            note = self._read_note_sync(relative)
            return WriteResult(note=note, commit=None, operation="move"), []
        source = self._note_file(relative)
        target = self._note_file(destination)
        if target.exists():
            raise NoteExistsError(
                f"cannot move {relative!r} to {destination!r}: a note already exists there. "
                f"Fix: choose another path or delete the existing note first."
            )
        # Read before the move: a file that is gone or cannot be read stays
        # where it is, instead of ending up moved but not recorded.
        note = self._note_from_bytes(destination, self._read_note_bytes(relative))
        inbound: _PathLinks = {}
        if commit:
            self._sweep_external_edits()
            inbound = self._path_links({relative})
        atomic_move(source, target)
        previous = self._catalog_drop(relative)
        entry = _entry_from_note(note, target)
        if entry.permalink is None and previous is not None:
            entry = replace(entry, permalink=previous.permalink)
        self._catalog_put(entry)
        event = NoteMoved(
            vault=self.name,
            path=destination,
            previous_path=relative,
            permalink=note.permalink,
            checksum=note.checksum,
            actor=attribution.actor,
        )
        if not commit:
            return WriteResult(note=note, commit=None, operation="move"), [event]
        events, rewritten = self._follow_moves(inbound, {relative: destination}, [event])
        if destination in rewritten:
            note = self._read_note_sync(destination)
        sha = self._commit_changes(
            [relative, destination, *rewritten],
            build_commit_message(
                attribution,
                summary or f"move {relative} -> {destination}",
                operation="move",
                permalinks=[note.permalink] if note.permalink else [],
            ),
            attribution,
            events=events,
        )
        return WriteResult(note=note, commit=sha, operation="move"), events

    # ---------------------------------------------------- links that name a path

    def _path_links(self, sources: Collection[str]) -> _PathLinks:
        """The links in the vault that lead to one of ``sources`` and could do
        so by its path (issue #1382): ``{path of the linking note: {link
        target as written: the source it leads to}}``. Asked before a move.
        """
        forms = {form for source in sources for form in path_forms(source)}
        entries, tables = self._entries, self._tables
        meant: dict[str, str | None] = {}

        def leads_to(target: str) -> str | None:
            _, probe, _ = split_path_target(target)
            if probe.lower() not in forms:
                return None
            if target not in meant:
                meant[target] = self._note_meant(probe, tables, entries)
            found = meant[target]
            return found if found in sources else None

        links: _PathLinks = {}
        for path in list(entries):
            try:
                if self._linked_part(path) is not None:
                    # A note behind a link is not vault content (issue #606).
                    continue
                raw = (self.root / path).read_bytes()
            except OSError:
                continue  # gone or not readable: nothing to rewrite there
            if b"[[" not in raw:
                continue
            for link in iter_links(raw.decode("utf-8", errors="surrogateescape")):
                source = leads_to(link.target)
                if source is not None:
                    links.setdefault(path, {})[link.target] = source
        return links

    @classmethod
    def _note_meant(
        cls, probe: str, tables: _Lookups, entries: Mapping[str, CatalogEntry]
    ) -> str | None:
        """The path a link target leads to, ``None`` for no or several notes.
        Obsidian does not tell upper from lower case in a full path."""
        try:
            path = cls._resolve_in(probe, tables, entries)
        except AmbiguousReferenceError:
            return None
        if path is not None:
            return path
        wanted = f"{probe}{NOTE_SUFFIX}".lower()
        matches = [path for path in entries if path.lower() == wanted]
        return matches[0] if len(matches) == 1 else None

    def _follow_moves(
        self, inbound: _PathLinks, moves: Mapping[str, str], events: Sequence[ChangeEvent]
    ) -> tuple[list[ChangeEvent], list[str]]:
        """Point the links found by :meth:`_path_links` to where the notes are
        now. Returns the events of the whole move and the notes rewritten.

        A link that still leads to its note, by title, permalink or alias, is
        left as its author wrote it.
        """
        entries, tables = self._entries, self._tables
        rewritten: dict[str, tuple[str, str]] = {}
        for linking, targets in inbound.items():
            path = moves.get(linking, linking)

            def moved(target: str, targets: Mapping[str, str] = targets) -> str | None:
                destination = moves.get(targets.get(target, ""))
                if destination is None:
                    return None
                before, probe, after = split_path_target(target)
                if self._note_meant(probe, tables, entries) == destination:
                    return None
                return f"{before}{destination.removesuffix(NOTE_SUFFIX)}{after}"

            file_path = self.root / path
            try:
                raw = file_path.read_bytes()
                # `surrogateescape`: every byte not rewritten stays as it is
                # (issue #355).
                text, count = rewrite_targets(raw.decode("utf-8", errors="surrogateescape"), moved)
                if count == 0:
                    continue
                data = text.encode("utf-8", errors="surrogateescape")
                atomic_write_bytes(file_path, data)
                note = self._note_from_bytes(path, data)
                known = entries.get(path)
                self._catalog_put(_entry_from_note(note, file_path))
            except OSError as exc:
                logger.warning("links in %s could not follow a move: %s", path, exc)
                continue
            rewritten[path] = (known.checksum if known else "", note.checksum)
        followed = [
            replace(event, checksum=rewritten[event.path][1])
            if isinstance(event, NoteMoved) and event.path in rewritten
            else event
            for event in events
        ]
        moved_to = set(moves.values())
        actor = events[0].actor if events else None
        for path, (previous, checksum) in rewritten.items():
            if path not in moved_to:
                followed.append(
                    NoteModified(
                        vault=self.name,
                        path=path,
                        permalink=entries[path].permalink,
                        checksum=checksum,
                        previous_checksum=previous or None,
                        actor=actor,
                    )
                )
        return followed, list(rewritten)

    async def move_notes(
        self, references: Sequence[str], folder: str, *, attribution: Attribution = ENGINE
    ) -> tuple[list[str], list[tuple[str, VaultError]]]:
        """Move many notes into ``folder`` as one commit.

        Returns the new paths, and each reference that was not moved (not
        there, not readable, or a file of that name is in the folder) with
        its error. One note's error never ends the run (issue #1348): what
        was moved is committed and published. A reference that is a note's
        path means that file, also when another one has the same address.
        """
        self._require_writable()
        folder = folder.strip("/")

        def run() -> tuple[tuple[list[str], list[tuple[str, VaultError]]], list[ChangeEvent]]:
            self._sweep_external_edits()
            moved: list[str] = []
            failed: list[tuple[str, VaultError]] = []
            events: list[ChangeEvent] = []
            moves: dict[str, str] = {}
            sources: dict[str, str] = {}
            for reference in references:
                try:
                    sources[reference] = self._path_of(reference)
                except VaultError as exc:
                    failed.append((reference, exc))
            inbound = self._path_links(set(sources.values()))
            for reference, source in sources.items():
                try:
                    name = source.rsplit("/", 1)[-1]
                    result, note_events = self._move_note_sync(
                        source,
                        f"{folder}/{name}" if folder else name,
                        attribution,
                        None,
                        commit=False,
                    )
                except (VaultError, OSError) as exc:
                    failed.append((reference, _as_vault_error(source, exc)))
                    events += self._note_if_gone(source) or []
                    continue
                assert result.note is not None
                moved.append(result.note.path)
                if note_events:
                    moves[source] = result.note.path
                    events += note_events
            if moves:
                events, rewritten = self._follow_moves(inbound, moves, events)
                self._commit_changes(
                    [*moves, *moves.values(), *rewritten],
                    build_commit_message(
                        attribution, f"move {len(moves)} note(s)", operation="move"
                    ),
                    attribution,
                    events=events,
                )
            return (moved, failed), events

        return await self._locked(run)

    async def delete_note(
        self,
        reference: str,
        *,
        attribution: Attribution = ENGINE,
        summary: str | None = None,
    ) -> WriteResult:
        """Delete a note and commit the removal."""
        self._require_writable()
        entry = self.resolve(reference)
        return await self._locked(lambda: self._delete_note_sync(entry.path, attribution, summary))

    def _delete_note_sync(
        self, relative: str, attribution: Attribution, summary: str | None, *, commit: bool = True
    ) -> tuple[WriteResult, list[ChangeEvent]]:
        target = self._note_file(relative)
        if not target.exists():
            raise NoteNotFoundError(_T("delete_missing", relative=relative, name=self.name))
        entry = self._entries.get(relative)
        if commit:
            self._sweep_external_edits()
        durable_unlink(target)
        self._catalog_drop(relative)
        event = NoteDeleted(
            vault=self.name,
            path=relative,
            permalink=entry.permalink if entry else None,
            actor=attribution.actor,
        )
        if not commit:
            return WriteResult(note=None, commit=None, operation="delete"), [event]
        sha = self._commit_changes(
            [relative],
            build_commit_message(
                attribution,
                summary or f"delete {entry.permalink if entry and entry.permalink else relative}",
                operation="delete",
                permalinks=[entry.permalink] if entry and entry.permalink else [],
            ),
            attribution,
            events=[event],
        )
        return WriteResult(note=None, commit=sha, operation="delete"), [event]

    async def delete_notes(
        self, references: Sequence[str], *, attribution: Attribution = ENGINE
    ) -> tuple[list[str], list[tuple[str, VaultError]]]:
        """Delete many notes as one commit.

        Returns the paths removed, and each reference that could not be
        deleted with its error. A note that is already gone is passed over.
        References and errors work as for :meth:`move_notes`.
        """
        self._require_writable()

        def run() -> tuple[tuple[list[str], list[tuple[str, VaultError]]], list[ChangeEvent]]:
            self._sweep_external_edits()
            removed: list[str] = []
            failed: list[tuple[str, VaultError]] = []
            events: list[ChangeEvent] = []
            for reference in references:
                try:
                    path = self._path_of(reference)
                except NoteNotFoundError:
                    continue
                except VaultError as exc:
                    failed.append((reference, exc))
                    continue
                try:
                    _, note_events = self._delete_note_sync(path, attribution, None, commit=False)
                except (VaultError, OSError) as exc:
                    gone = self._note_if_gone(path)
                    if gone is None:
                        failed.append((reference, _as_vault_error(path, exc)))
                    else:
                        events += gone
                    continue
                removed.append(path)
                events += note_events
            if removed:
                self._commit_changes(
                    removed,
                    build_commit_message(
                        attribution, f"delete {len(removed)} note(s)", operation="delete"
                    ),
                    attribution,
                    events=events,
                )
            return (removed, failed), events

        return await self._locked(run)

    def _path_of(self, reference: str) -> str:
        """The path of the note ``reference`` names. A path is taken as such
        first: it is the one name two notes never share (issue #1349)."""
        if reference in self._entries:
            return reference
        return self.resolve(reference).path

    def _note_if_gone(self, path: str) -> list[ChangeEvent] | None:
        """Forget the note at ``path`` if its file was deleted outside palaia:
        the event tells the search index, which would keep showing it. No
        event when the sweep noticed it first, ``None`` when it is there."""
        if os.path.lexists(self.root / path):
            return None
        known = self._catalog_drop(path)
        if known is None:
            return []
        return [NoteDeleted(vault=self.name, path=path, permalink=known.permalink, external=True)]

    # ---------------------------------------------------------- identity rename

    async def rename_entity(
        self,
        reference: str,
        new_title: str,
        *,
        new_permalink: str | None = None,
        rename_file: bool = False,
        attribution: Attribution = ENGINE,
        summary: str | None = None,
    ) -> RenameResult:
        """Rename a note's identity: new title/permalink, aliases, backlinks.

        Total and atomic per format spec §4.2: the new permalink is minted,
        the old title and permalink are appended to ``aliases`` (so existing
        ``memory://`` references keep resolving), **every** inbound wikilink
        in the vault is rewritten, and the whole operation is one commit.
        """
        self._require_writable()
        entry = self.resolve(reference)
        return await self._locked(
            lambda: self._rename_entity_sync(
                entry.path, new_title, new_permalink, rename_file, attribution, summary
            )
        )

    def _rename_entity_sync(
        self,
        relative: str,
        new_title: str,
        new_permalink: str | None,
        rename_file: bool,
        attribution: Attribution,
        summary: str | None,
    ) -> tuple[RenameResult, list[ChangeEvent]]:
        note = self._read_note_sync(relative)
        self._refuse_malformed(note)
        old_title = note.title
        old_permalink = note.permalink
        self._reject_volatile("title", new_title)

        tables = self._tables
        if new_permalink is not None:
            if not pl.is_canonical(new_permalink):
                raise VaultError(
                    f"permalink {new_permalink!r} is not canonical. Fix: use lowercase "
                    f"[a-z0-9-] segments joined by '/'."
                )
            self._reject_volatile("permalink", new_permalink)
            if new_permalink in tables.permalinks and new_permalink != old_permalink:
                raise PermalinkConflictError(
                    f"permalink {new_permalink!r} is already used by "
                    f"{tables.by_permalink[new_permalink]!r}. Fix: choose another permalink."
                )
            minted = new_permalink
        else:
            candidate = pl.mint(relative, new_title)
            self._reject_volatile("permalink", candidate)
            taken = set(tables.permalinks) - ({old_permalink} if old_permalink else set())
            minted = pl.make_unique(candidate, taken)

        self._sweep_external_edits()

        aliases = list(note.aliases)
        for value in (old_title, old_permalink):
            if value and value != new_title and value != minted and value not in aliases:
                aliases.append(value)

        renamed_frontmatter = dict(note.frontmatter)
        renamed_frontmatter["title"] = new_title
        renamed_frontmatter["permalink"] = minted
        renamed_frontmatter["aliases"] = aliases
        renamed_frontmatter["modified"] = fm.utc_now_iso()
        origin = attribution.frontmatter_origin()
        if origin:
            renamed_frontmatter["origin"] = origin

        target_relative = relative
        changed: list[str] = []
        if rename_file:
            folder = relative.rsplit("/", 1)[0] if "/" in relative else ""
            stem = pl.slugify(new_title) or _stem(relative)
            candidate_path = f"{folder}/{stem}{NOTE_SUFFIX}" if folder else f"{stem}{NOTE_SUFFIX}"
            if candidate_path != relative and not self._note_file(candidate_path).exists():
                atomic_move(self._note_file(relative), self._note_file(candidate_path))
                self._catalog_drop(relative)
                changed.append(relative)
                target_relative = candidate_path

        data = atomic_write_text(
            self._note_file(target_relative),
            self._render(target_relative, renamed_frontmatter, note.body),
        )
        changed.append(target_relative)
        renamed = self._note_from_bytes(target_relative, data)
        self._catalog_put(_entry_from_note(renamed, self.root / target_relative))

        rewritten = self._rewrite_backlinks(
            skip=target_relative,
            old_title=old_title,
            old_permalink=old_permalink,
            old_paths=(relative, target_relative),
            new_title=new_title,
            new_permalink=minted,
        )
        changed.extend(rewritten)

        result = RenameResult(
            note=renamed,
            commit=None,
            old_title=old_title,
            old_permalink=old_permalink,
            rewritten=rewritten,
        )
        events: list[ChangeEvent] = [
            EntityRenamed(
                vault=self.name,
                path=target_relative,
                permalink=minted,
                previous_permalink=old_permalink,
                title=new_title,
                previous_title=old_title,
                rewritten_links=result.rewritten_links,
                previous_path=relative if target_relative != relative else "",
                rewritten_paths=tuple(sorted(rewritten)),
            )
        ]
        commit = self._commit_changes(
            changed,
            build_commit_message(
                attribution,
                summary or f"rename {old_permalink or old_title} -> {minted}",
                operation="rename",
                permalinks=[minted],
            ),
            attribution,
            events=events,
        )
        return replace(result, commit=commit), events

    def _rewrite_backlinks(
        self,
        *,
        skip: str,
        old_title: str,
        old_permalink: str | None,
        old_paths: tuple[str, ...],
        new_title: str,
        new_permalink: str,
    ) -> dict[str, int]:
        """Rewrite every inbound wikilink; return ``{path: rewritten_count}``."""
        title_forms = {old_title.lower()}
        permalink_forms = {value.lower() for value in (old_permalink,) if value}
        for old_path in old_paths:
            if old_path.endswith(NOTE_SUFFIX):
                permalink_forms.add(old_path[: -len(NOTE_SUFFIX)].lower())
            permalink_forms.add(old_path.lower())
        # A path-shaped form must not shadow another note's permalink: if some
        # other entity owns that exact permalink, links using it mean *that*
        # note, not this one.
        claims = self._tables.by_permalink
        permalink_forms = {
            form for form in permalink_forms if claims.get(form) in (None, *old_paths)
        }

        def resolve(target: str) -> str | None:
            probe = target.strip()
            if probe.startswith(MEMORY_SCHEME):
                probe = probe[len(MEMORY_SCHEME) :]
            lowered = probe.lower()
            if lowered in title_forms:
                return new_title
            if lowered in permalink_forms:
                return new_permalink
            return None

        rewritten: dict[str, int] = {}
        for path in list(self._entries):
            if path == skip:
                continue
            file_path = self.root / path
            try:
                if self._linked_part(path) is not None:
                    # A note behind a link is not vault content (issue #606).
                    continue
                raw = file_path.read_bytes()
            except OSError:  # vanished under us, or not readable
                continue
            # `surrogateescape` round-trips bytes that are not UTF-8 exactly
            # (issue #355): a Latin-1 note's links are rewritten like any
            # other's, and every byte the rewrite did not touch is written
            # back unchanged — a strict decode used to abort the rename
            # half-way, after some backlinks were already on disk.
            text = raw.decode("utf-8", errors="surrogateescape")
            new_text, count = rewrite_targets(text, resolve)
            if count == 0:
                continue
            new_bytes = new_text.encode("utf-8", errors="surrogateescape")
            atomic_write_bytes(file_path, new_bytes)
            note = self._note_from_bytes(path, new_bytes)
            self._catalog_put(_entry_from_note(note, file_path))
            rewritten[path] = count
        return rewritten

    # -------------------------------------------------------- external activity

    def _sweep_external_edits(self) -> str | None:
        """Commit changes made outside the engine as their own human commit.

        Format spec §10: external edits become their own attributed commit on
        the next engine activity, so an engine commit never silently contains
        someone else's work. ``git status`` was measured cheap even at 10k
        notes (~20 ms, SPEC-003 Q3), which is what makes this affordable on
        the write path.
        """
        if not self.commit_external_edits or not self.git.initialized:
            return None
        # Engine writes whose commit failed earlier are committed first, with
        # their own message and attribution — they are not external edits.
        self._recover_uncommitted()
        outside = self._outside_paths()
        # `git add` refuses all paths over one it cannot read (issue #1426).
        # Such a file waits, as it is, and the doctor names it.
        left_out = frozenset(path for path in outside if self._unreadable(path))
        if left_out - self._left_out:
            logger.warning(
                "vault %s: %d path(s) cannot be read, so their changes are not recorded: %s",
                self.name,
                len(left_out),
                ", ".join(sorted(left_out)[:5]),
            )
        self._left_out = left_out
        dirty = [path for path in outside if path not in left_out]
        if not dirty:
            return None
        changes: list[tuple[CatalogEntry | None, CatalogEntry | None]] = []
        for path in dirty:
            if not path.endswith(NOTE_SUFFIX) or not IGNORED_DIRS.isdisjoint(path.split("/")):
                continue
            if self._linked_part(path) is not None:
                continue  # links are not vault content (issue #398)
            candidate = self.root / path
            if candidate.exists():
                entry = self._read_entry(candidate)
                if entry is not None:
                    changes.append((self._entries.get(path), entry))
                    self._catalog_put(entry)
            else:
                changes.append((self._catalog_drop(path), None))
        self._note_outside_changes(changes)
        commit = self.git.commit_paths(
            dirty,
            build_commit_message(
                HUMAN,
                f"external edits ({len(dirty)} path{'s' if len(dirty) != 1 else ''})",
                operation="external",
            ),
            HUMAN,
        )
        if commit:
            logger.info("committed %d external change(s) in %s", len(dirty), self.root)
        return commit

    def _outside_paths(self) -> list[str]:
        """The uncommitted paths that are vault content. Editor state
        (`.obsidian/`), editor trash and engine storage are not, whatever the
        vault's `.gitignore` says (issue #359)."""
        return [
            path for path in self.git.dirty_paths() if path.split("/", 1)[0] not in IGNORED_DIRS
        ]

    def _note_outside_changes(
        self, changes: Iterable[tuple[CatalogEntry | None, CatalogEntry | None]]
    ) -> None:
        """Queue the events of notes changed outside palaia, each given as
        ``(before, now)``, for :meth:`_locked` to publish (issue #1425).

        The catalog knows these files now, so the watcher takes its own
        report of them for an echo: without the events the search index would
        never hear of them. A file gone and one with the same content that
        appeared are one move, as the watcher sees it.
        """
        created: list[CatalogEntry] = []
        gone: dict[str, list[CatalogEntry]] = {}
        modified: list[ChangeEvent] = []
        for before, now in changes:
            if now is None:
                if before is not None:
                    gone.setdefault(before.checksum, []).append(before)
            elif before is None:
                created.append(now)
            elif before.checksum != now.checksum:
                modified.append(
                    NoteModified(
                        vault=self.name,
                        external=True,
                        path=now.path,
                        permalink=now.permalink,
                        checksum=now.checksum,
                        previous_checksum=before.checksum,
                    )
                )
        events: list[ChangeEvent] = []
        for entry in created:
            if sources := gone.get(entry.checksum):
                source = sources.pop(0)
                if entry.permalink is None and source.permalink is not None:
                    entry = replace(entry, permalink=source.permalink)
                    self._catalog_put(entry)
                events.append(
                    NoteMoved(
                        vault=self.name,
                        external=True,
                        path=entry.path,
                        previous_path=source.path,
                        permalink=entry.permalink,
                        checksum=entry.checksum,
                    )
                )
                continue
            events.append(
                NoteCreated(
                    vault=self.name,
                    external=True,
                    path=entry.path,
                    permalink=entry.permalink,
                    checksum=entry.checksum,
                )
            )
        events += modified
        events += [
            NoteDeleted(vault=self.name, external=True, path=entry.path, permalink=entry.permalink)
            for entries in gone.values()
            for entry in entries
        ]
        self._found_outside += events

    async def commit_external_changes(self) -> str | None:
        """Commit any external edits now, without writing anything else."""
        self._require_writable()
        return await self._locked(lambda: (self._sweep_external_edits(), []))

    @property
    def lock(self) -> asyncio.Lock:
        """The engine's write lock, for the one other component that mutates
        the catalog: :class:`~palaia_hub.vault.watcher.VaultWatcher` holds it
        while it applies a batch of external changes (in a worker thread,
        inside :meth:`catalog_batch`), so a batch never interleaves with an
        engine write and readers see it land as one snapshot (issue #331)."""
        return self._lock

    def known_entry(self, relative: str) -> CatalogEntry | None:
        """The writer's current record of ``relative`` — for the lock holder.

        Inside a :meth:`catalog_batch` this already reflects the batch's own
        earlier updates, which :attr:`catalog` (the readers' snapshot) does
        not show until the batch ends. The watcher needs exactly that view to
        tell a repeat report of a file it just catalogued from a real change.
        """
        return self._entries.get(relative)

    def observe_external_change(
        self, relative: str, *, deleted: bool = False, permalink: str | None = None
    ) -> CatalogEntry | None:
        """Update the catalog after an out-of-engine change (watcher callback).

        The caller holds :attr:`lock`. Outside a :meth:`catalog_batch` each
        call publishes on its own.
        """
        if deleted:
            dropped = self._catalog_drop(relative)
            self._publish_catalog()
            return dropped
        entry = self._read_entry(self.root / relative)
        if entry is None:
            return None
        if entry.permalink is None and permalink is not None:
            entry = replace(entry, permalink=permalink)
        self._catalog_put(entry)
        self._publish_catalog()
        return entry

    # ------------------------------------------------------------ housekeeping

    async def gc(self, *, aggressive: bool = False) -> None:
        """Run git housekeeping now (the scheduled part of the gc policy)."""
        async with self._lock:
            await asyncio.to_thread(lambda: self.git.gc(aggressive=aggressive))

    async def recover_locks(self, *, stale_after: float | None = None) -> list[LockRecovery]:
        """Detect and clear stale git locks (crash recovery)."""
        return await asyncio.to_thread(
            lambda: self.git.recover_stale_locks(stale_after=stale_after)
        )

    # ------------------------------------------------------------ doctor hooks

    async def verify(self, index: IndexView | None = None) -> list[Finding]:
        """Run the doctor's consistency checks (see :class:`~.doctor.VaultDoctor`).

        Pass the SPEC-104 index to include file↔index drift checks.
        """
        from .doctor import VaultDoctor

        return await VaultDoctor(self).verify(index)

    async def repair(self) -> list[Finding]:
        """Perform the doctor's safe repairs (stale locks, orphaned temp files)."""
        from .doctor import VaultDoctor

        return await VaultDoctor(self).repair()

    async def reindex(self, sink: ReindexSink, *, refresh: bool = True) -> int:
        """Feed every note to ``sink`` — the rebuild-from-files hook point."""
        from .doctor import VaultDoctor

        return await VaultDoctor(self).reindex(sink, refresh=refresh)

    async def assign_missing_permalinks(self, *, attribution: Attribution = ENGINE) -> list[str]:
        """Assign permalinks to notes that lack one, in one attributed commit.

        Format spec §3.1: files arriving without a permalink (imports,
        hand-created notes) get one at first index via a write-back commit.
        """
        self._require_writable()
        return await self._locked(lambda: self._assign_missing_permalinks_sync(attribution))

    def _assign_missing_permalinks_sync(
        self, attribution: Attribution
    ) -> tuple[list[str], list[ChangeEvent]]:
        missing = [entry for entry in self._entries.values() if not entry.permalink]
        if not missing:
            return [], []
        self._sweep_external_edits()
        taken = set(self._tables.permalinks)
        assigned: list[str] = []
        changed: list[str] = []
        events: list[ChangeEvent] = []
        for entry in missing:
            try:
                note = self._read_note_sync(entry.path)
            except (OSError, NoteNotFoundError) as exc:
                logger.warning("not assigning a permalink to %s: %s", entry.path, exc)
                continue
            if note.malformed_frontmatter:
                # Its permalink is "missing" only because the block did not
                # parse; rewriting it would destroy the block (issue #335).
                logger.warning(
                    "not assigning a permalink to %s: its frontmatter does not parse",
                    entry.path,
                )
                continue
            if note.undecodable:
                # Rewriting it would persist U+FFFD over its bytes (issue #355).
                logger.warning(
                    "not assigning a permalink to %s: the file is not valid UTF-8", entry.path
                )
                continue
            minted = pl.make_unique(pl.mint(entry.path, note.title), taken)
            taken.add(minted)
            updated = dict(note.frontmatter)
            updated["title"] = note.title
            updated["permalink"] = minted
            updated.setdefault("type", "note")
            updated.setdefault("created", fm.utc_now_iso())
            updated["modified"] = fm.utc_now_iso()
            try:
                text = self._render(entry.path, updated, note.body)
            except MalformedFrontmatterError as exc:
                logger.warning("not assigning a permalink to %s: %s", entry.path, exc)
                continue
            data = atomic_write_text(self._note_file(entry.path), text)
            rewritten = self._note_from_bytes(entry.path, data)
            self._catalog_put(_entry_from_note(rewritten, self.root / entry.path))
            assigned.append(minted)
            changed.append(entry.path)
            events.append(
                NoteModified(
                    vault=self.name,
                    path=entry.path,
                    permalink=minted,
                    checksum=rewritten.checksum,
                    previous_checksum=note.checksum,
                )
            )
        if not changed:
            return [], []
        self._commit_changes(
            changed,
            build_commit_message(
                attribution,
                f"assign permalinks to {len(assigned)} note(s)",
                operation="index",
                permalinks=assigned,
            ),
            attribution,
            events=events,
        )
        return assigned, events

    # ------------------------------------------------------------------ helpers

    def _require_open(self) -> None:
        if not self._opened:
            raise VaultError(f"vault {self.name!r} is not open. Fix: await engine.open() first.")

    def _require_writable(self) -> None:
        self._require_open()
        if not self._writable:
            raise VaultFormatVersionError(
                f"vault {self.root} declares vault_format {self._format_version}, but this "
                f"engine writes version {VAULT_FORMAT_VERSION}. Reads stay best-effort; "
                f"writes are refused. Fix: upgrade palaia, or migrate the vault."
            )

    @contextmanager
    def _naming_no_access(self) -> Iterator[None]:
        """Say which file or folder the system refused, in the vault's terms:
        its own message names the full path on the server."""
        try:
            yield
        except NoteAccessError:
            raise
        except PermissionError as exc:
            path = os.path.relpath(str(exc.filename or self.root), self.root)
            if path.endswith(TEMP_SUFFIX):  # no new file may be made there
                path = os.path.dirname(path)
            if path in ("", ".") or path.startswith(".."):
                path = "."
            raise NoteAccessError(_T("no_access", path=path, name=self.name)) from exc

    async def _locked(self, operation: Callable[[], tuple[T, list[ChangeEvent]]]) -> T:
        outside: list[ChangeEvent] = []

        def run() -> tuple[T, list[ChangeEvent]]:
            try:
                # One published snapshot per operation, whatever it touched.
                with self.catalog_batch(), self._naming_no_access():
                    return operation()
            finally:
                outside.extend(self._found_outside)
                self._found_outside = []

        try:
            async with self._lock:
                result, events = await asyncio.to_thread(run)
        except Exception as exc:
            # The files changed even though the operation or its commit did
            # not succeed (issues #333, #1425): subscribers — the index above
            # all — must learn about it.
            await self._publish_outside(outside)
            if self.bus is not None and isinstance(exc, UncommittedWriteError) and exc.events:
                await self.bus.publish_all(cast("list[ChangeEvent]", list(exc.events)))
            raise
        await self._publish_outside(outside)
        if self.bus is not None and events:
            await self.bus.publish_all(events)
        return result

    async def _publish_outside(self, events: list[ChangeEvent]) -> None:
        if self.bus is None or not events:
            return
        if len(events) <= OUTSIDE_EVENTS_AWAITED:
            await self.bus.publish_all(events)
            return
        task = asyncio.create_task(self.bus.publish_all(events))
        self._publishing.add(task)
        task.add_done_callback(self._publishing.discard)


def resolve_among(
    reference: str, entries: Iterable[CatalogEntry], *, vault: str | None = None
) -> str | None:
    """The path ``reference`` leads to among ``entries`` — exactly the way
    :meth:`VaultEngine.resolve` resolves it over a vault's catalog (same
    order, exact path before a path suffix, a leading vault name stripped),
    for a catalog that is not a vault's yet: a plan's simulated outcome.

    ``None`` when nothing matches.

    Raises:
        AmbiguousReferenceError: the reference matches several notes.
    """
    candidate = reference.strip()
    if candidate.startswith(MEMORY_SCHEME):
        candidate = candidate[len(MEMORY_SCHEME) :]
    candidate = candidate.lstrip("/")
    if not candidate:
        return None
    catalog = {entry.path: entry for entry in entries}
    tables = _Lookups()
    for entry in catalog.values():
        tables.add(entry)
    path = VaultEngine._resolve_in(candidate, tables, catalog)
    if path is None and vault is not None and candidate.startswith(f"{vault}/"):
        path = VaultEngine._resolve_in(candidate[len(vault) + 1 :], tables, catalog)
    return path


def _as_vault_error(path: str, exc: VaultError | OSError) -> VaultError:
    if isinstance(exc, VaultError):
        return exc
    return VaultError(f"{path!r}: {exc.strerror or exc}")


def _entry_from_note(note: Note, path: Path) -> CatalogEntry:
    stat = path.stat()
    return CatalogEntry(
        path=note.path,
        permalink=note.permalink,
        title=note.title,
        aliases=note.aliases,
        checksum=note.checksum,
        size=stat.st_size,
        mtime_ns=stat.st_mtime_ns,
        meta=_is_meta_type(note.frontmatter),
        imported=fm.is_imported(note.frontmatter),
        frontmatter=note.frontmatter,
    )


def _is_meta_type(frontmatter: Mapping[str, Any]) -> bool:
    """True when a note's frontmatter declares ``type: meta`` (format spec §6)."""
    return str(frontmatter.get("type", "note")) == "meta"


def _stem(relative: str) -> str:
    name = relative.rsplit("/", 1)[-1]
    return name[: -len(NOTE_SUFFIX)] if name.endswith(NOTE_SUFFIX) else name
