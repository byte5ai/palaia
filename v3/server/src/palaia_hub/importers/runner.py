"""Drive mapped items through the vault engine — dry-run or apply.

Every source reduces to the same shape: an iterable of
:class:`~.models.MappedNote` / :class:`~.models.SkippedItem`.
:class:`ImportRunner` is the one place that talks to
:class:`~palaia_hub.vault.engine.VaultEngine`, so idempotence, dry-run and
both destinations are implemented once:

- a ``note`` lands at its permalink under ``imported/<source>/``;
- a ``capture`` lands in ``inbox/`` with the §7 frontmatter
  (``type: capture``, ``status: uncurated``, ``tags`` with ``inbox``, a
  ``capture_id`` derived from the permalink), so the curator picks it up;
- both get the item's original times as ``created`` / ``modified``
  (git records the import time) and one attributed commit each.

Idempotence: a note is already imported when its permalink resolves in
the vault — also after it was moved. A capture is already imported when
its path is in the vault or in its git history: the curator deletes a
capture once it has filed it, and a re-run must not bring it back
(format spec §7 uses a capture path once per vault).

Dry-run goes through exactly the same checks and stops short of the write,
so its outcomes are the ones an apply would report.

Every written note reaches the SPEC-104 embed backlog through the engine's
own change events (a :class:`~palaia_hub.index.VaultIndex` on the same bus
inserts its chunks as pending); the importer keeps no bookkeeping of its
own (issue #398).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from palaia_hub.gateway import inbox as inbox_shape
from palaia_hub.vault import permalink as pl
from palaia_hub.vault.engine import VaultEngine
from palaia_hub.vault.errors import NoteExistsError, PermalinkConflictError, VolatileNameError
from palaia_hub.vault.models import Attribution

from .compose import IMPORTED_ROOT, INBOX_ROOT
from .models import ImportedItem, ImportReport, MappedNote, SkippedItem

#: The attribution every import commit carries (vault-format.md §2.1 origin).
IMPORT_ATTRIBUTION = Attribution(client="palaia-import")

#: Told ``(done, total)`` after each mapped item, so a transport can show
#: how far a long apply is (the dashboard streams it, issue #739).
ProgressHook = Callable[[int, int], Awaitable[None]]


class ImportContractError(ValueError):
    """A source mapped an item against the import contract (a code bug):
    a note outside ``imported/<source>/``, a capture outside ``inbox/``."""


class ImportRunner:
    """Runs a mapped-item iterable against one open :class:`VaultEngine`."""

    def __init__(self, engine: VaultEngine) -> None:
        self.engine = engine

    async def run(
        self,
        source_name: str,
        source_path: str,
        mapped: Iterable[MappedNote | SkippedItem],
        *,
        dry_run: bool,
        vault: str | None = None,
        progress: ProgressHook | None = None,
    ) -> ImportReport:
        report = ImportReport(
            source=source_name, source_path=source_path, dry_run=dry_run, vault=vault
        )
        entries = list(mapped)
        total = sum(1 for entry in entries if not isinstance(entry, SkippedItem))
        seen: dict[str, str] = {}
        for item in entries:
            if isinstance(item, SkippedItem):
                report.skipped.append(item)
                continue
            _check_contract(item, source_name)
            report.items.append(await self._one(item, seen, dry_run=dry_run))
            if progress is not None:
                await progress(len(report.items), total)
        return report

    async def _one(self, note: MappedNote, seen: dict[str, str], *, dry_run: bool) -> ImportedItem:
        def outcome(kind: Any, detail: str, commit: str | None = None) -> ImportedItem:
            return ImportedItem(
                source_path=note.source_path,
                permalink=note.permalink,
                outcome=kind,
                detail=detail,
                commit=commit,
                destination=note.destination,
            )

        first = seen.get(note.permalink)
        if first is not None:
            return outcome(
                "skipped",
                f"maps to the same permalink as {first!r} in this import; only the first is kept",
            )
        seen[note.permalink] = note.source_path

        problem = _name_problem(note)
        if problem is not None:
            return outcome("skipped", problem)
        already = await self._already_imported(note)
        if already is not None:
            return outcome("already-imported", already)
        if dry_run:
            return outcome("created", f"would create: {note.describe}")
        try:
            result = await self.engine.write_note(
                note.permalink,
                body=note.body,
                title=note.title,
                frontmatter=_frontmatter(note),
                permalink=note.permalink,
                attribution=IMPORT_ATTRIBUTION,
                summary=f"import: {note.describe}",
                must_create=True,
            )
        except (NoteExistsError, PermalinkConflictError, VolatileNameError) as exc:
            # A concurrent write between the idempotence check and this call
            # — surface it as skipped rather than failing the whole run.
            return outcome("skipped", str(exc))
        return outcome("created", note.describe, result.commit)

    async def _already_imported(self, note: MappedNote) -> str | None:
        # Exact permalink only (issue #398): the full resolver's title/alias
        # tiers made a pre-existing note titled like an import permalink
        # silently skip the source item.
        if self.engine.path_for_permalink(note.permalink) is not None:
            return "permalink already exists in the vault (idempotent skip)"
        if note.destination == "capture":
            path = f"{note.permalink}.md"
            if await asyncio.to_thread(self.engine.git.path_in_history, path):
                return (
                    "imported before; the capture was curated or removed since "
                    "(idempotent skip, the inbox never reuses a capture path)"
                )
        return None


def _check_contract(note: MappedNote, source_name: str) -> None:
    if note.destination == "capture":
        if not note.permalink.startswith(f"{INBOX_ROOT}/"):
            raise ImportContractError(
                f"capture {note.permalink!r} from {note.source_path!r} is not under inbox/"
            )
        return
    folder = f"{IMPORTED_ROOT}/{source_name}/"
    if not note.permalink.startswith(folder):
        raise ImportContractError(
            f"note {note.permalink!r} from {note.source_path!r} is not under {folder}"
        )


def _name_problem(note: MappedNote) -> str | None:
    """The writer's own name checks, run before the write so a dry run
    reports what the apply would refuse."""
    if not pl.is_canonical(note.permalink):
        return f"permalink {note.permalink!r} is not canonical; not imported"
    for kind, value in (("permalink", note.permalink), ("title", note.title)):
        violations = pl.volatility_violations(value)
        if violations:
            return pl.describe_violations(kind, value, violations)
    return None


def _frontmatter(note: MappedNote) -> dict[str, Any]:
    frontmatter = dict(note.frontmatter)
    if note.created is not None:
        frontmatter["created"] = note.created.value
    if note.updated is not None or note.created is not None:
        moment = note.updated or note.created
        assert moment is not None
        frontmatter["modified"] = moment.value
    if note.destination == "capture":
        frontmatter["type"] = "capture"
        frontmatter.setdefault("status", "uncurated")
        tags = frontmatter.get("tags")
        tag_list = list(tags) if isinstance(tags, list | tuple) else []
        if "inbox" not in tag_list:
            tag_list.insert(0, "inbox")
        frontmatter["tags"] = tag_list
        frontmatter.setdefault("capture_id", inbox_shape.capture_id_for(note.permalink))
    return frontmatter


__all__ = ["IMPORT_ATTRIBUTION", "ImportContractError", "ImportRunner", "ProgressHook"]
