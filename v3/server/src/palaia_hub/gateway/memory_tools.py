"""Builds one vault's memory tool family as a mountable FastMCP server.

Deliverable #2 of SPEC-105: search / read / write / edit / move / delete /
list / recent_activity, mounted once per configured vault (see
:mod:`palaia_hub.gateway.build`). SPEC-107 adds two more tools to the same
server — ``capture`` and ``inbox_status`` (the inbox/capture contract,
``v3/docs/vault-format.md`` §7); their composition logic lives in
:mod:`palaia_hub.gateway.inbox`. SPEC-106 adds two more — ``recall`` and
``build_context`` — backed by :mod:`palaia_hub.recall`; both are read-only,
and both take the same ergonomics treatment as everything else here.
Issue #739 adds ``import_preview`` and ``import_apply``: a connected agent
sends another tool's exported files in batches, and the import core
(:mod:`palaia_hub.importers`, behind
:meth:`~palaia_hub.gateway.vault_protocol.VaultService.import_files`) maps
and writes them, exactly as for the CLI and the dashboard upload. Issue
#744 adds the guide an agent follows to get there: the ``migration_guide``
resource (the whole text, :func:`palaia_hub.importers.guide.migration_guide`)
and the ``import_guide`` tool (its general part, and with ``source`` that
source's own steps too, issue #742), and a pointer to it in the server
instructions (:func:`migration_pointer`).
Deliverable #4 (tool ergonomics) is implemented here directly on each tool:

- **Behavior annotations** (``readOnlyHint``/``destructiveHint``/
  ``idempotentHint``) on every tool.
- **Alias absorption**: ``search``'s ``query`` accepts ``q``/``text``;
  every ``folder`` parameter accepts ``dir``/``path``; ``ref`` accepts
  ``permalink``/``memory``/``uri``/``url`` and ``model`` accepts
  ``model_id``/``provider`` — via pydantic ``AliasChoices``. The
  published input schema still shows only the canonical name (verified in
  ``tests/gateway/test_memory_tools.py``); the aliases are absorbed
  silently, not documented as alternatives, so the schema an agent reads
  stays uncluttered.
- **Dual text/json output**: every tool returns a ``ToolResult`` with a
  human-readable ``content`` string and a ``structured_content`` payload
  (the underlying pydantic result model) side by side in the same
  response — not a client-selectable mode.
- **Leading purpose line**: every tool description starts with the vault's
  ``purpose`` string verbatim, so a client's tool picker always shows why
  this vault exists first (MASTERPLAN §5.2 disambiguation-from-the-tool-
  surface requirement).
- **IDENTITY instructions + `ai_assistant_guide` resource**: the server's
  ``instructions`` open with an ``IDENTITY:`` line naming the vault, and an
  ``ai_assistant_guide`` resource gives the model a short workflow guide
  (research/basic-memory.md §7).

Errors from the :class:`VaultService` (not-found, etc.) become
``ToolResult(is_error=True, ...)`` rather than an uncaught exception, per
MCP convention (isError, not a transport-level failure).

Issue #301 (Smart Nudges) adds one more thing to every *successful* result:
deterministic guidance, when there is any. Each success path goes through
:func:`_ok` instead of constructing its own ``ToolResult``, which runs the
detectors in :mod:`palaia_hub.nudges` over the result the call just produced
and attaches what the rate policy allows. Nothing extra is read or computed
to make that decision, and a call that trips no detector returns exactly the
``ToolResult`` it did before. The one exception is issue #187's similar-note
check on ``write``/``capture``: after the note is stored, the tool asks the
vault which existing notes it closely resembles (one query embedding, skipped
when no vectors are available), so the result can name a possible overlap or
contradiction. It never blocks or fails the write.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from fastmcp.apps import AppConfig
from fastmcp.tools.base import ToolResult
from mcp.types import ToolAnnotations
from pydantic import AliasChoices, BaseModel, Field

from ..auth.enforcement import missing_scope_error
from ..nudges import NudgeEngine
from ..recall import budget as recall_budget
from ..recall.models import ContextResult, RecallResult
from ..recall.service import DEFAULT_RECALL_LIMIT, recall_text, render_context
from ..recall.traversal import DEFAULT_DEPTH, MAX_DEPTH
from .apps.recall_app import RESOURCE_URI as RECALL_EXPLORER_URI
from .apps.review_app import RESOURCE_URI as REVIEW_QUEUE_URI
from .config import VaultMountConfig
from .guidance import current_session_key, nudged_result
from .inbox import missing_capture_fields, missing_fields_message
from .naming import compose_tool_name
from .vault_protocol import (
    CaptureResult,
    ConsolidateRunResult,
    ConsolidationQuestion,
    EffectiveSearchMode,
    ImportFile,
    ImportJobInfo,
    ImportReportResult,
    ImportSessionResult,
    ImportStatusResult,
    InboxStatusResult,
    NoteFindingHit,
    NoteRecord,
    NoteSummary,
    RequestedSearchMode,
    ReviewDecideResult,
    ReviewQueueResult,
    SearchHit,
    SimilarNoteHit,
    VaultService,
    VaultServiceError,
)

logger = logging.getLogger("palaia_hub.gateway.memory_tools")

# --- alias-absorbing parameter types ---------------------------------------
# SPEC-105 deliverable #4 names these two alias groups explicitly: a query
# parameter that also accepts q/text, and a folder parameter that also
# accepts dir/path. AliasChoices only affects *validation* (what an
# incoming call is allowed to name the field) — the tool's published input
# schema still shows just "query"/"folder" (see docstring above), so the
# canonical shape a well-behaved client sees stays clean while a client
# that guesses "q" or "path" still succeeds.
QueryParam = Annotated[
    str,
    Field(
        validation_alias=AliasChoices("query", "q", "text"),
        description="Search text.",
    ),
]
OptionalQueryParam = Annotated[
    str,
    Field(
        default="",
        validation_alias=AliasChoices("query", "q", "text"),
        description="What you are looking for, in your own words.",
    ),
]
FolderParam = Annotated[
    str,
    Field(
        default="",
        validation_alias=AliasChoices("folder", "dir", "path"),
        description=(
            "Vault folder, e.g. 'projects/api'. Empty means the vault root "
            "(write/move) or the whole vault (list); for list the match is "
            "exact, subfolders excluded."
        ),
    ),
]
PermalinkParam = Annotated[
    str,
    Field(description="The note's permalink (alias, exact title or path also work)."),
]
LimitParam = Annotated[
    int,
    Field(description="Maximum results to return, best or most recent first."),
]
# SPEC-106's own alias groups, same principle as the two above. A
# `memory://` reference is the parameter models most often misname (they
# reach for `permalink`, `memory`, `uri` or `url` — all of which mean the
# same thing here), and the calling model's identity arrives as `model`,
# `model_id` or `provider` depending on the client.
RefParam = Annotated[
    str,
    Field(
        default="",
        validation_alias=AliasChoices("ref", "permalink", "memory", "uri", "url"),
        description=(
            "A memory:// reference to start from: a permalink, alias, title, "
            "path, memory:// URL, or a glob like 'projects/api-*'."
        ),
    ),
]
ModelParam = Annotated[
    str,
    Field(
        default="",
        validation_alias=AliasChoices("model", "model_id", "provider"),
        description=(
            "The calling model, as 'provider/model' (e.g. 'anthropic/opus-5') "
            "or just 'provider'. Selects per-model observation variants; "
            "omitting it serves the default phrasing."
        ),
    ),
]


# Issue #739's import parameters, shared by import_preview and import_apply.
#: The batch size an agent is told up front. Kept in step with the import
#: core's ``BATCH_LIMITS`` by ``tests/gateway/test_import_tools.py`` (this
#: module does not import the core, see wiring.py's ``import_files``).
IMPORT_BATCH_HINT = "at most 200 files and 4 MB per call"
ImportFilesParam = Annotated[
    list[ImportFile],
    Field(description=f"This batch's files, {IMPORT_BATCH_HINT}."),
]
ImportSourceParam = Annotated[
    str,
    Field(
        description=(
            "The tool the files come from, as an import source name (e.g. 'v2', "
            "'basic-memory'), or 'auto' to detect it from the files. An unknown "
            "name is answered with the list of known ones."
        )
    ),
]
ExportedAtParam = Annotated[
    str,
    Field(
        description=(
            "When the user made the export, ISO 8601 (e.g. '2026-12-01'); "
            "recorded with every imported note. Empty if unknown."
        )
    ),
]
DestinationParam = Annotated[
    Literal["note", "capture"] | None,
    Field(
        description=(
            "Override where the items land, for sources that offer the choice: "
            "'note' (filed under imported/<source>/) or 'capture' (the inbox, "
            "for the curator to review). Omit to keep the source's default."
        )
    ),
]
ImportOptionsParam = Annotated[
    dict[str, str] | None,
    Field(description="Source-specific options; each source documents the keys it reads."),
]


ConsolidationParam = Annotated[
    Literal["off", "suggest", "auto"] | None,
    Field(
        description=(
            "The user's answer to the preview's question whether palaia tidies this "
            "memory up after the import: 'off', 'suggest' (proposals to approve) or "
            "'auto'. Ask the user; never answer for them. Required while the "
            "memory has no consolidation setting yet."
        )
    ),
]


ImportSessionParam = Annotated[
    str, Field(description="The import session's id, as import_session_open returned it.")
]

#: How long an import session's preview call waits for its report.
SESSION_PREVIEW_WAIT_SECONDS = 50.0


@dataclass(frozen=True)
class _SessionTools:
    add: str
    preview: str
    apply: str
    status: str


def import_job_line(job: ImportJobInfo) -> str:
    """One line about an import job: what it is and where it stands."""
    what = f"import {job.id} ({job.origin}, source {job.detected_source or job.source!r})"
    if job.state in ("queued", "running", "previewing"):
        progress = f", {job.done} of {job.total} items" if job.total else ""
        return f"{what}: {job.state}{progress}"
    if job.state == "done" and job.counts:
        counts = job.counts
        return (
            f"{what}: done — {counts['created']} created, {counts['already_imported']} "
            f"already there, {counts['unmappable'] + counts['not_written']} not imported"
        )
    if job.state == "failed":
        return f"{what}: stopped — {job.error}. Starting it again continues where it stopped."
    return f"{what}: {job.state}, {job.staged_files} file(s) staged"


def import_session_text(action: str, result: ImportSessionResult, tools: _SessionTools) -> str:
    """What an import-session tool tells the model: the job, and what to do next."""
    job = result.job
    lines = [import_job_line(job)]
    if action in ("import_session_open", "import_session_add"):
        lines.append(
            f"Send more files with {tools.add} (session {job.id!r}); when all are in, "
            f"call {tools.preview}."
        )
    elif action == "import_session_preview":
        if result.report is None:
            if job.error:
                lines.append(f"The preview failed: {job.error}")
            else:
                lines.append(
                    f"The preview is still running; call {tools.preview} again for its "
                    f"report ({tools.status} with job {job.id!r} shows how far it is)."
                )
        else:
            lines.append(import_report_text(result.report, apply_tool=tools.apply))
            if result.consolidation is not None:
                lines.append(consolidation_question_text(result.consolidation))
            lines.append(
                f"Created items are counted, not listed. To import, call {tools.apply} with "
                f"session {job.id!r} once the user agrees."
            )
    elif action == "import_session_cancel":
        lines.append("Its files are removed from the palaia server; the memory is unchanged.")
    elif action == "import_session_apply":
        lines.append(
            f"The palaia server imports it now, also if this chat ends; {tools.status} with "
            f"job {job.id!r} shows how far it is, and the user is notified when it ends."
        )
    return "\n".join(lines)


def import_status_text(result: ImportStatusResult) -> str:
    if not result.jobs:
        return "This memory has no import jobs."
    return "\n".join(f"- {import_job_line(job)}" for job in result.jobs)


def import_report_text(report: ImportReportResult, *, apply_tool: str) -> str:
    """The import report as the model reads it: what happened (or would),
    where, and every file that was not taken, each with its reason."""
    detected = ", detected from the files" if report.detected else ""
    notes = sum(1 for i in report.items if i.outcome == "created" and i.destination == "note")
    captures = sum(1 for i in report.items if i.outcome == "created" and i.destination == "capture")
    verb = "would create" if report.dry_run else "created"
    lines = [
        f"{'Import preview for' if report.dry_run else 'Import of'} {report.total} file(s) "
        f"from {report.source_path} (source {report.source!r}{detected}) into memory "
        f"{report.vault!r}:",
        f"- {verb}: {report.created} ({notes} note(s) under imported/{report.source}/, "
        f"{captures} inbox capture(s))",
        f"- already imported, skipped: {report.already_imported}",
        f"- cannot import: {report.unmappable}",
    ]
    not_written = [i for i in report.items if i.outcome == "skipped"]
    if report.skipped:
        lines.append("Cannot import:")
        lines.extend(f"- {skip.source_path}: {skip.reason}" for skip in report.skipped)
    if not_written:
        lines.append("Not written:")
        lines.extend(f"- {item.source_path}: {item.detail}" for item in not_written)
    if report.dry_run:
        lines.append(
            f"Nothing was written. To import, call {apply_tool} with the same "
            "arguments once the user agrees."
        )
        if report.consolidation is not None:
            lines.append(consolidation_question_text(report.consolidation))
    return "\n".join(lines)


def consolidation_question_text(question: ConsolidationQuestion) -> str:
    """SPEC-702's question as the model reads it: ask the user, never answer."""
    options = "; ".join(f"'{key}' = {text}" for key, text in question.options.items())
    if question.required:
        need = (
            "This memory has no consolidation setting yet: the import is refused without an answer."
        )
    else:
        need = (
            f"The memory's setting is {question.current!r}; without an answer the "
            "import follows it."
        )
    return (
        f"Before importing, ask the user, in their language: {question.question} "
        f"Options: {options}. {need} Pass the user's answer as consolidation. "
        "Never answer for the user."
    )


class SearchResult(BaseModel):
    query: str
    hits: list[SearchHit]

    mode: RequestedSearchMode = "hybrid"
    """The search mode that was asked for."""

    effective_mode: EffectiveSearchMode = "hybrid"
    """The mode that actually ran — ``fts`` when a hybrid query had no
    vectors to work with, ``scan`` when no index was open at all."""

    degraded: bool = False
    degraded_reason: str = ""
    """SPEC-104's honesty signal, passed through so an agent can weigh the
    hits accordingly: a hybrid query answered from full-text alone says so
    (and each hit's ``matched`` names the channel that found it)."""

    pick_tool: str = ""
    """SPEC-208: this vault's mounted ``recall_pick`` tool name — see
    ``vault_protocol.ReviewQueueResult``'s docstring for why the
    recall-explorer app's "add to context" action learns its callback name
    from here rather than the mount namespace directly."""


class RecallPickResult(BaseModel):
    """What one ``recall_pick`` call answers: the full content of exactly
    the refs the caller (the recall-explorer app, on the user's behalf)
    asked for — SPEC-208's selective-context mechanism."""

    notes: list[NoteRecord]


class ListResult(BaseModel):
    folder: str
    notes: list[NoteSummary]


class RecentActivityResult(BaseModel):
    notes: list[NoteSummary]


class DeleteResult(BaseModel):
    permalink: str
    deleted: bool


def _error_result(exc: VaultServiceError) -> ToolResult:
    return ToolResult(content=str(exc), is_error=True)


def _note_text(verb: str, note: NoteRecord) -> str:
    return f"{verb}: {note.title!r} ({note.permalink})"


def vault_identity_block(vault: VaultMountConfig, purpose: str | None = None) -> str:
    """The IDENTITY line for one vault: its name and purpose.

    Used both for that vault's own tool server's ``instructions`` (a client
    that connects to the vault server directly — e.g. in tests — sees this)
    and, once per vault a profile mounts, for that profile's own
    ``instructions`` (what a real client connecting to ``/mcp/<profile>``
    actually receives at ``initialize`` — ``mount()`` does not propagate a
    mounted server's ``instructions`` to its parent, so the profile builder
    in ``build.py`` composes this explicitly rather than leaving real
    clients with no IDENTITY line at all). How to use a memory is the same
    for every vault, so it comes once per profile:
    :func:`memory_habits_block`.

    ``purpose`` stands in for the vault's own when the profile has to
    shorten it to keep its rules within a client's limit (issue #1091).
    """
    text = vault.purpose if purpose is None else purpose
    return f"IDENTITY: this is the {vault.name!r} memory vault. {text}".rstrip()


#: Issue #1061: the habits the ``palaia-memory`` skill teaches, for every
#: connected agent, also one without the skill installed. The skill's "In
#: short" section says the same, line for line
#: (``tests/gateway/test_server_instructions.py`` keeps the two in step).
MEMORY_HABITS: tuple[str, ...] = (
    "Before you answer about the person's own work (their projects, conventions, a name "
    "you cannot place), recall what memory knows; build_context picks up where an "
    "earlier session left off.",
    "Something you learned this session (a decision with its reason, a convention, a "
    "correction, a detail that was costly to find out) goes in with capture in the same "
    "turn, without asking first; palaia files it. Not the chat itself, and nothing you "
    "can look up in seconds.",
    "Write or edit a note only when the person asks for one: search first, and edit the "
    "note that matches instead of writing a second one.",
    "Already in memory and unchanged: save nothing. Now wrong: capture the correction "
    "and say what it replaces.",
    "Use the memory whose purpose covers the subject, save to exactly one, and never copy "
    "a note into another memory.",
    "When you cannot place a name or tell which memory something belongs in, look it up, "
    "then ask the person rather than guess.",
)


def memory_habits_block() -> str:
    """How to use palaia's memory (issue #1061), once per set of instructions:
    the habits, then where the whole workflow is."""
    lines = "\n".join(f"- {habit}" for habit in MEMORY_HABITS)
    return (
        f"HABITS:\n{lines}\n"
        "Read the ai_assistant_guide resource for the full tool-by-tool workflow."
    )


#: Issue #744: the name of each memory's migration guide, as a resource
#: (``guide://<vault key>/migration_guide`` on the vault server; a profile
#: mounts it as ``guide://<namespace>/<vault key>/migration_guide``) and,
#: for clients whose model cannot read resources on its own, as the
#: ``import_guide`` tool. MCP leaves reading a resource to the host
#: application; a tool is the one thing every client's model can call.
MIGRATION_GUIDE_RESOURCE = "migration_guide"
IMPORT_GUIDE_TOOL = "import_guide"


def migration_pointer(vaults: Sequence[VaultMountConfig]) -> str:
    """The server-instructions paragraph that sends a migration request to
    the guide (issue #744), once per profile whatever its vault count.

    Names the request in the words a user says it, in each language of the
    dashboard (the sentence the setup skill and the dashboard tell people to
    say, issues #745, #718), so an agent with no skill installed still finds
    the guide.
    """
    example = compose_tool_name(vaults[0].namespace, IMPORT_GUIDE_TOOL) if vaults else ""
    return (
        "MIGRATION: when the user wants to bring, import, migrate or move a "
        "memory or notes from another tool or app into palaia (for example "
        '"bring my old memory into palaia", "Hol mein altes Gedächtnis nach '
        'palaia", "trae mi memoria antigua a palaia", "rapatrie mon ancienne '
        'mémoire dans palaia", "porta la mia vecchia memoria in palaia", '
        '"import my ChatGPT memory", "move my Obsidian notes over"), '
        f"first call the {IMPORT_GUIDE_TOOL} tool of the memory it should go "
        f"into (e.g. {example}) and follow it; the {MIGRATION_GUIDE_RESOURCE} "
        "resource holds the same text. It says what to ask, where each tool "
        "keeps its data, how to get it out, and to preview before importing."
    )


def _guide_header(vault: VaultMountConfig) -> str:
    preview = compose_tool_name(vault.namespace, "import_preview")
    apply = compose_tool_name(vault.namespace, "import_apply")
    return (
        f"> Served by the palaia memory {vault.name!r}. Its import tools are "
        f"`{preview}` and `{apply}`; every memory has its own.\n\n"
    )


def migration_guide_for(vault: VaultMountConfig) -> str:
    """The whole migration guide as one memory serves it (the resource): a
    line naming this memory's own import tools, then the guide."""
    # Imported here, not at module level: the import core's runner uses this
    # package's `inbox` module, so a module-level import would be circular
    # (same as wiring.EngineVaultService.import_files).
    from ..importers.guide import migration_guide

    return _guide_header(vault) + migration_guide()


def import_guide_for(vault: VaultMountConfig, source: str | None = None) -> str:
    """What ``import_guide`` answers: the header line and the general part,
    then, with ``source``, that source's own steps (issue #742). Without
    ``source``, the names that have steps close the answer; a name without
    steps says so instead of failing, since its table row is all there is."""
    from ..importers.guide import general_guide, source_page, source_pages

    text = _guide_header(vault) + general_guide().rstrip() + "\n"
    name = (source or "").strip()
    if not name:
        names = ", ".join(f"`{n}`" for n in source_pages())
        return f"{text}\nSources with their own steps: {names}.\n"
    page = source_page(name)
    if page is None:
        return (
            f"{text}\nNo steps of its own for `{name}`: its row in the Sources table "
            "says what to send. Check the name against the table's `source` column.\n"
        )
    return f"{text}\n{page}"


class ImportGuideResult(BaseModel):
    """What ``import_guide`` answers besides the guide text itself: which
    memory served it and the names of that memory's import tools."""

    memory: str
    preview_tool: str
    apply_tool: str


def build_vault_server(
    vault: VaultMountConfig,
    service: VaultService,
    *,
    nudges: NudgeEngine | None = None,
) -> FastMCP:
    """Build the memory tool family for one vault, backed by ``service``.

    The returned server's tools are named exactly the eight base action
    names (``search``, ``read``, ...) — callers mount it with
    ``namespace=vault.namespace`` (see :mod:`palaia_hub.gateway.build`),
    which is what actually produces the vault-identity-carrying final name
    (``work_memory_search``). Building the tool names here without any
    namespace baked in keeps this function reusable across profiles: the
    same server object mounts into every profile that includes this vault.

    ``nudges`` is this vault's Smart Nudge engine (issue #301), created here
    by default and injectable for tests. One engine per vault server is the
    right granularity: the same server object is what mounts into every
    profile carrying this vault, so its rate-limit state follows the vault
    rather than fragmenting per profile, and a nudge about *this* vault's
    inbox is never suppressed by one about another's.
    """
    purpose = vault.purpose
    server = FastMCP(
        name=f"palaia-vault-{vault.key}",
        instructions=(
            f"{vault_identity_block(vault)}\n\n{memory_habits_block()}\n\n"
            f"{migration_pointer([vault])}"
        ),
    )
    engine = nudges if nudges is not None else NudgeEngine(session_key=current_session_key)

    def desc(detail: str) -> str:
        return f"{purpose}\n\n{detail}"

    def _ok(
        action: str,
        text: str,
        payload: BaseModel,
        *,
        similar_notes: Sequence[SimilarNoteHit] = (),
        note_findings: Sequence[NoteFindingHit] = (),
    ) -> ToolResult:
        """A successful result for ``action``, plus any guidance it earned."""
        return nudged_result(
            engine,
            action=action,
            text=text,
            payload=payload,
            vault_key=vault.key,
            similar_notes=similar_notes,
            note_findings=note_findings,
        )

    async def _similar_to(title: str, body: str, *, exclude: str) -> list[SimilarNoteHit]:
        """Issue #187: existing notes the one just stored closely resembles.

        Asked only after the write succeeded, and never allowed to undo that:
        a :class:`VaultService` is supposed to swallow its own failures here,
        and this guard covers one that does not.
        """
        try:
            return await service.similar_notes(title, body, exclude=exclude)
        except Exception:  # noqa: BLE001 - advice must never fail a write
            logger.warning("similar-note check raised; write result sent without it", exc_info=True)
            return []

    async def _findings_of(reference: str, expected: str) -> list[NoteFindingHit]:
        """Issue #440: what the vault doctor found about the note just read.

        Guarded like :func:`_similar_to`: the read already succeeded, and an
        implementation that breaks its own "never raise" promise must not
        turn it into an error.
        """
        try:
            return await service.note_findings(reference, expected=expected)
        except Exception:  # noqa: BLE001 - advice must never fail a read
            logger.warning(
                "note-findings lookup raised; read result sent without it", exc_info=True
            )
            return []

    def _note_ok(action: str, verb: str, note: NoteRecord) -> ToolResult:
        return _ok(action, _note_text(verb, note), note)

    def scope_error(action: str) -> ToolResult | None:
        """``None`` if this call's token (if any) covers ``action``; else a
        ready-to-return ``ToolResult(is_error=True)`` naming the missing
        scope (SPEC-108 — see :func:`palaia_hub.auth.enforcement.
        missing_scope_error` for what "if any" means here).
        """
        message = missing_scope_error(vault.key, action)
        return ToolResult(content=message, is_error=True) if message else None

    # SPEC-208: this vault's own mounted names for the two MCP-Apps backend
    # actions, computed once here (not per-call) since `vault.namespace` is
    # fixed at construction time. Neither `recall_pick` nor `review_decide`
    # is in MEMORY_TOOL_ACTIONS, so neither is renameable via
    # `tool_renames` (same as `recall`/`build_context`/`capture`/
    # `inbox_status` before them) — the mounted name is always exactly the
    # namespace-composed one.
    recall_pick_tool_name = compose_tool_name(vault.namespace, "recall_pick")
    review_decide_tool_name = compose_tool_name(vault.namespace, "review_decide")
    import_apply_tool_name = compose_tool_name(vault.namespace, "import_apply")
    import_preview_tool_name = compose_tool_name(vault.namespace, "import_preview")
    import_guide_tool_name = compose_tool_name(vault.namespace, IMPORT_GUIDE_TOOL)
    session_add_tool = compose_tool_name(vault.namespace, "import_session_add")
    session_preview_tool = compose_tool_name(vault.namespace, "import_session_preview")
    session_apply_tool = compose_tool_name(vault.namespace, "import_session_apply")
    import_status_tool = compose_tool_name(vault.namespace, "import_status")

    @server.tool(
        name="search",
        description=desc(
            "Search this vault's notes. Returns best matches first. Each hit "
            "reports which retrieval channel found it ('text' = full-text/BM25, "
            "'meaning' = semantic/vector, both = found by both) plus that "
            "channel's rank; the result reports the search mode that actually "
            "ran and whether it was degraded (e.g. semantic search unavailable, "
            "answered from full-text alone) — weigh the hits accordingly."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
        app=AppConfig(resource_uri=RECALL_EXPLORER_URI),
    )
    async def search(query: QueryParam, limit: LimitParam = 10) -> ToolResult:
        if (err := scope_error("search")) is not None:
            return err
        response = await service.search(query, limit=limit)
        hits = response.hits
        text = (
            f"{len(hits)} match(es) for {query!r}: "
            + ", ".join(
                f"{h.title!r} ({h.permalink}, via {'+'.join(h.matched) or 'unknown'})" for h in hits
            )
            if hits
            else f"no matches for {query!r}"
        )
        # The degraded note rides in the human-readable half too: a model
        # that only reads `content` should not have to infer that this
        # answer came from full-text alone.
        if response.degraded:
            text += (
                f"\n[degraded: {response.mode} search ran as "
                f"{response.effective_mode} — {response.degraded_reason}]"
            )
        result = SearchResult(
            query=query,
            hits=hits,
            mode=response.mode,
            effective_mode=response.effective_mode,
            degraded=response.degraded,
            degraded_reason=response.degraded_reason,
            pick_tool=recall_pick_tool_name,
        )
        return _ok("search", text, result)

    @server.tool(
        name="read",
        description=desc(
            "Read one note in full. `permalink` also accepts the note's alias, "
            "exact title or vault path; an unknown or ambiguous reference is an "
            "error. The text result shows value references resolved to their "
            "current values; structured_content.body is the note as written — "
            "use that as the base for edit."
        ),
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True),
    )
    async def read(permalink: PermalinkParam) -> ToolResult:
        if (err := scope_error("read")) is not None:
            return err
        try:
            note = await service.read(permalink)
        except VaultServiceError as exc:
            return _error_result(exc)
        # The human-readable half shows value references resolved to their
        # current source values (format spec §5.3): a model reading a note
        # should see what the rate limit *is*, not that there is an embed
        # pointing at it. `structured_content.body` stays the note as
        # written, for anything about to edit it.
        return _ok(
            "read",
            note.resolved_body or note.body,
            note,
            # The reference the agent read by, not `note.permalink`: a note
            # without a permalink reports its path there, and a permalink two
            # notes share would land on the wrong one (issue #440).
            note_findings=await _findings_of(permalink, note.permalink),
        )

    @server.tool(
        name="write",
        description=desc(
            "Create a new note the user asked for, at `<folder>/<slugified "
            "title>.md`. If a note already exists at that path the call fails "
            "rather than overwriting — search first and edit the existing note "
            "instead. Knowledge you picked up yourself goes through capture."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False
        ),
    )
    async def write(
        title: Annotated[
            str, Field(description="Note title; also sets the file name (slugified).")
        ],
        body: Annotated[str, Field(description="Markdown body.")],
        folder: FolderParam = "",
        type: Annotated[  # noqa: A002 - matches the vault-format field name
            str,
            Field(
                description=(
                    "Frontmatter type. Default 'note'; 'meta' notes are hidden "
                    "from search, list and recent_activity."
                )
            ),
        ] = "note",
        tags: Annotated[list[str] | None, Field(description="Tags to set. Omit for none.")] = None,
    ) -> ToolResult:
        if (err := scope_error("write")) is not None:
            return err
        try:
            note = await service.write(title, body, folder=folder, type=type, tags=tags)
        except VaultServiceError as exc:
            return _error_result(exc)
        similar = await _similar_to(title, body, exclude=note.permalink)
        return _ok("write", _note_text("created", note), note, similar_notes=similar)

    @server.tool(
        name="edit",
        description=desc(
            "Update an existing note. `body` replaces the whole body; `append` "
            "adds text on a new line after the (possibly replaced) body; `tags` "
            "replaces the full tag list. Omitted fields keep their current value."
        ),
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False),
    )
    async def edit(
        permalink: PermalinkParam,
        body: Annotated[
            str | None, Field(description="New body, replacing the current one.")
        ] = None,
        append: Annotated[
            str | None, Field(description="Text appended on a new line after the body.")
        ] = None,
        tags: Annotated[
            list[str] | None, Field(description="New tags, replacing the whole list.")
        ] = None,
    ) -> ToolResult:
        if (err := scope_error("edit")) is not None:
            return err
        try:
            note = await service.edit(permalink, body=body, append=append, tags=tags)
        except VaultServiceError as exc:
            return _error_result(exc)
        return _note_ok("edit", "updated", note)

    @server.tool(
        name="move",
        description=desc("Move a note to a different folder. Its permalink never changes."),
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True),
    )
    async def move(permalink: PermalinkParam, folder: FolderParam = "") -> ToolResult:
        if (err := scope_error("move")) is not None:
            return err
        try:
            note = await service.move(permalink, folder)
        except VaultServiceError as exc:
            return _error_result(exc)
        return _note_ok("move", "moved", note)

    @server.tool(
        name="delete",
        description=desc(
            "Delete a note by permalink. Irreversible outside git history. A "
            "reference that matches no note returns deleted=false, not an error."
        ),
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True),
    )
    async def delete(permalink: PermalinkParam) -> ToolResult:
        if (err := scope_error("delete")) is not None:
            return err
        deleted = await service.delete(permalink)
        text = f"deleted {permalink!r}" if deleted else f"nothing to delete at {permalink!r}"
        return _ok("delete", text, DeleteResult(permalink=permalink, deleted=deleted))

    @server.tool(
        name="list",
        description=desc(
            "List note summaries (permalink, title, type, tags, folder, modified "
            "— no bodies), sorted by permalink. With `folder`, only notes "
            "directly in that folder are listed (subfolders are not included). "
            "`meta` notes are excluded."
        ),
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True),
    )
    async def list_notes(folder: FolderParam = "") -> ToolResult:
        if (err := scope_error("list")) is not None:
            return err
        notes = await service.list_notes(folder=folder)
        text = f"{len(notes)} note(s)" + (f" in {folder!r}" if folder else "")
        return _ok("list", text, ListResult(folder=folder, notes=notes))

    @server.tool(
        name="recent_activity",
        description=desc(
            "The most recently modified notes, most recent first, up to "
            "`limit`. Summaries only (no bodies); `meta` notes are excluded."
        ),
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True),
    )
    async def recent_activity(limit: LimitParam = 10) -> ToolResult:
        if (err := scope_error("recent_activity")) is not None:
            return err
        notes = await service.recent_activity(limit=limit)
        text = f"{len(notes)} recently modified note(s)"
        return _ok("recent_activity", text, RecentActivityResult(notes=notes))

    @server.tool(
        name="recall",
        description=desc(
            "Recall what matters about a topic or a specific note. Prefer "
            "this over search when you want to *use* what the vault knows: "
            "results are ranked by relevance plus recency, how often they "
            "are used, and how load-bearing they are; shared values are "
            "resolved to their current source; and rules phrased per model "
            "family arrive already narrowed to yours. Pass a query, or a ref "
            "(permalink/title/memory:// URL/glob) when you know the address."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
        app=AppConfig(resource_uri=RECALL_EXPLORER_URI),
    )
    async def recall(
        query: OptionalQueryParam = "",
        ref: RefParam = "",
        limit: Annotated[
            int, Field(description="How many results to return, best first.")
        ] = DEFAULT_RECALL_LIMIT,
        model: ModelParam = "",
    ) -> ToolResult:
        if (err := scope_error("recall")) is not None:
            return err
        try:
            result = await service.recall(query=query, ref=ref, limit=limit, model=model)
        except VaultServiceError as exc:
            return _error_result(exc)
        result = result.model_copy(update={"pick_tool": recall_pick_tool_name})
        return _ok("recall", recall_text(result), result)

    @server.tool(
        name="build_context",
        description=desc(
            "Assemble the context around a starting point: resolve it, walk "
            "its relations to `depth` hops, and return one deduplicated, "
            "token-budgeted package. This is the 'continue where we left "
            "off' tool — it follows the links the notes actually declare "
            "instead of re-searching. Notes that do not fit `max_tokens` are "
            "shortened to their title plus key facts, never cut mid-note. "
            f"`depth` is capped at {MAX_DEPTH}; `timeframe` ('30d', '2w', or "
            "an ISO date) keeps the walk to what is still current."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def build_context(
        ref: RefParam = "",
        query: OptionalQueryParam = "",
        depth: Annotated[
            int,
            Field(
                description=(
                    f"Relation hops to walk from the starting point, 0-{MAX_DEPTH}. "
                    "1 is 'this note and what it names'."
                )
            ),
        ] = DEFAULT_DEPTH,
        timeframe: Annotated[
            str,
            Field(
                description=(
                    "Only include notes at least this recent: '30d', '2w', '12h', "
                    "or an ISO date. Empty means no time limit."
                )
            ),
        ] = "",
        max_tokens: Annotated[
            int,
            Field(
                description=(
                    "Token budget for the whole package. Notes that do not fit "
                    "are summarized, then named — never cut mid-note."
                )
            ),
        ] = recall_budget.DEFAULT_MAX_TOKENS,
        model: ModelParam = "",
    ) -> ToolResult:
        if (err := scope_error("build_context")) is not None:
            return err
        try:
            result = await service.build_context(
                ref=ref,
                query=query,
                depth=depth,
                timeframe=timeframe,
                max_tokens=max_tokens,
                model=model,
            )
        except VaultServiceError as exc:
            return _error_result(exc)
        return _ok("build_context", render_context(result), result)

    @server.tool(
        name="capture",
        description=desc(
            "Save something you (the assistant) learned this session — a "
            "decision, a preference, a correction, a fact worth keeping — as an "
            "uncurated inbox/ note (format spec §7). No placement decision is "
            "needed; the curator later files, deduplicates and structures it. "
            "An identical capture still waiting in the inbox is acknowledged "
            "with duplicate=true and not written again. For notes the user "
            "explicitly asked for, use write/edit instead."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False
        ),
    )
    async def capture(
        what_it_concerns: Annotated[
            str | None,
            Field(
                description=(
                    "Required. The topic or entity this is about; becomes the "
                    "note title, e.g. 'API Gateway'."
                )
            ),
        ] = None,
        why_keep: Annotated[
            str | None,
            Field(
                description=(
                    "Required. Why it is worth keeping — what goes wrong if it is forgotten."
                )
            ),
        ] = None,
        content: Annotated[
            str | None,
            Field(
                description=(
                    "Required. The knowledge itself, understandable without this conversation."
                )
            ),
        ] = None,
        source: Annotated[
            str | None,
            Field(description="Where this came from. Defaults to 'agent capture, <date>'."),
        ] = None,
    ) -> ToolResult:
        if (err := scope_error("capture")) is not None:
            return err
        missing = missing_capture_fields(
            what_it_concerns=what_it_concerns, why_keep=why_keep, content=content
        )
        if missing:
            return ToolResult(content=missing_fields_message(missing), is_error=True)
        assert what_it_concerns is not None
        assert why_keep is not None
        assert content is not None
        try:
            result = await service.capture(
                what_it_concerns=what_it_concerns,
                why_keep=why_keep,
                content=content,
                source=source,
            )
        except VaultServiceError as exc:
            return _error_result(exc)
        text = (
            f"already captured as {result.permalink!r} (capture_id {result.capture_id}) "
            "— duplicate acknowledged, nothing new written"
            if result.duplicate
            else f"captured to {result.permalink!r} (capture_id {result.capture_id})"
        )
        # A deduplicated capture wrote nothing, so there is nothing new to
        # compare — `capture.duplicate` already points at the original.
        similar = (
            []
            if result.duplicate
            else await _similar_to(what_it_concerns, content, exclude=result.permalink)
        )
        return _ok("capture", text, result, similar_notes=similar)

    @server.tool(
        name="inbox_status",
        description=desc(
            "Inbox health: how many uncurated captures are waiting, the "
            "oldest entry's age, and the most recent capture."
        ),
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True),
    )
    async def inbox_status() -> ToolResult:
        if (err := scope_error("inbox_status")) is not None:
            return err
        status = await service.inbox_status()
        text = f"{status.count} uncurated capture(s)"
        if status.oldest_age_seconds is not None:
            text += f", oldest {status.oldest_age_seconds:.0f}s old"
        if status.last_capture_id:
            text += f", last capture {status.last_capture_id!r}"
        return _ok("inbox_status", text, status)

    @server.tool(
        name="review_queue",
        description=desc(
            "List every curator maintenance proposal awaiting review "
            "(format spec §8) — the review-queue app's data source. Each "
            "proposal is a card: title, status, and its full body (a "
            "human-readable explanation, sometimes with a diff/plan)."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
        app=AppConfig(resource_uri=REVIEW_QUEUE_URI),
    )
    async def review_queue() -> ToolResult:
        if (err := scope_error("review_queue")) is not None:
            return err
        result = await service.review_queue()
        result = result.model_copy(update={"decide_tool": review_decide_tool_name})
        text = f"{len(result.proposals)} proposal(s) awaiting review"
        return _ok("review_queue", text, result)

    @server.tool(
        name="review_decide",
        description=desc(
            "App-only action for the review-queue UI: approve or reject one "
            "curator proposal, flipping its frontmatter `status` (format "
            "spec §8) — the exact same effect as doing so in the dashboard "
            "or by editing the note directly. Only valid on a proposal "
            "whose status is currently 'proposed'."
        ),
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False),
    )
    async def review_decide(
        permalink: Annotated[
            str, Field(description="Permalink of a proposal whose status is 'proposed'.")
        ],
        decision: Annotated[
            Literal["approved", "rejected"], Field(description="'approved' or 'rejected'.")
        ],
    ) -> ToolResult:
        if (err := scope_error("review_decide")) is not None:
            return err
        try:
            result = await service.review_decide(permalink, decision)
        except VaultServiceError as exc:
            return _error_result(exc)
        return _ok("review_decide", f"{permalink!r} marked {decision}", result)

    @server.tool(
        name="recall_pick",
        description=desc(
            "App-only helper for the recall-explorer UI: fetch the full "
            "content of one or more search/recall results the user "
            "selected, so only those enter the model's context — "
            "SPEC-208's selective-context mechanism, not a general-purpose "
            "batch-read tool."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def recall_pick(
        refs: Annotated[
            list[str],
            Field(
                description=(
                    "References of the notes to load; the call fails on the "
                    "first one that does not resolve."
                )
            ),
        ],
    ) -> ToolResult:
        if (err := scope_error("recall_pick")) is not None:
            return err
        notes: list[NoteRecord] = []
        for ref in refs:
            try:
                notes.append(await service.read(ref))
            except VaultServiceError as exc:
                return _error_result(exc)
        text = f"picked {len(notes)} note(s) for context"
        return _ok("recall_pick", text, RecallPickResult(notes=notes))

    # Issue #739: bring another tool's memory in through the import core.
    # MASTERPLAN §4 rule 8 (MCP App?): not for now. The preview is a report
    # the model reads to the user before asking for a go — counts plus a
    # list of what cannot be taken — and that reads fine as text with
    # structured content beside it. The dashboard's import screen is the
    # visual surface for people; an app would duplicate it.
    async def _import(
        action: str,
        *,
        files: list[ImportFile],
        source: str,
        exported_at: str,
        destination: Literal["note", "capture"] | None,
        options: dict[str, str] | None,
        consolidation: str | None = None,
    ) -> ToolResult:
        if (err := scope_error(action)) is not None:
            return err
        try:
            report = await service.import_files(
                files,
                source=source.strip() or "auto",
                dry_run=action == "import_preview",
                exported_at=exported_at.strip() or None,
                destination=destination,
                options=options or {},
                consolidation=consolidation,
            )
        except VaultServiceError as exc:
            return _error_result(exc)
        return _ok(action, import_report_text(report, apply_tool=import_apply_tool_name), report)

    @server.tool(
        name="import_preview",
        description=desc(
            "Preview importing memory exported from another tool (a palaia v2 "
            "store, a basic-memory vault, ...) into this memory: which notes and "
            "inbox captures an import would create, which files were imported "
            "before, and every file it cannot take, with the reason. Writes "
            "nothing. Send the export's files in batches of "
            f"{IMPORT_BATCH_HINT}; with source 'auto' the answer names the "
            "detected source, so pass that name in the following batches. Show "
            "the user the preview and import only with their go. The preview "
            "also asks whether palaia should tidy the memory up after the "
            "import: ask the user, never answer for them. Before the "
            f"first import, call {import_guide_tool_name}: it says where each "
            "tool keeps its data and how to get it out."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def import_preview(
        files: ImportFilesParam,
        source: ImportSourceParam = "auto",
        exported_at: ExportedAtParam = "",
        destination: DestinationParam = None,
        options: ImportOptionsParam = None,
    ) -> ToolResult:
        return await _import(
            "import_preview",
            files=files,
            source=source,
            exported_at=exported_at,
            destination=destination,
            options=options,
        )

    @server.tool(
        name="import_apply",
        description=desc(
            "Import memory exported from another tool into this memory, after "
            "the user saw the preview and agreed. Notes the user wrote land under "
            "imported/<source>/, unreviewed claims (a chat app's remembered "
            "facts) as inbox captures for the curator; nothing already in this "
            "memory is changed. One commit per file. A file imported before is "
            "reported as already imported and not written again, so repeating a "
            "batch is safe. Same arguments as the preview; batches of "
            f"{IMPORT_BATCH_HINT}. Pass the user's answer to the preview's "
            "tidy-up question as consolidation."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def import_apply(
        files: ImportFilesParam,
        source: ImportSourceParam = "auto",
        exported_at: ExportedAtParam = "",
        destination: DestinationParam = None,
        options: ImportOptionsParam = None,
        consolidation: ConsolidationParam = None,
    ) -> ToolResult:
        return await _import(
            "import_apply",
            files=files,
            source=source,
            exported_at=exported_at,
            destination=destination,
            options=options,
            consolidation=consolidation,
        )

    # Issue #782: an import session — open it, send any number of batches,
    # preview, apply — is ONE import the hub runs as a job: links between
    # notes in different batches resolve, a Notion database meets its row
    # pages, and the apply goes on after the chat ends or the hub restarts.
    # MASTERPLAN §4 rule 8 (MCP App?): no, for the reasons of `_import`
    # above; the job's progress and report are text plus structured
    # content, and the dashboard shows the same job to people.
    async def _session(action: str, call: Any) -> ToolResult:
        if (err := scope_error(action)) is not None:
            return err
        try:
            result = await call()
        except VaultServiceError as exc:
            return _error_result(exc)
        tools = _SessionTools(
            add=session_add_tool,
            preview=session_preview_tool,
            apply=session_apply_tool,
            status=import_status_tool,
        )
        return _ok(action, import_session_text(action, result, tools), result)

    @server.tool(
        name="import_session_open",
        description=desc(
            "Open an import session into this memory, for an export too large for "
            "one call or one that must be read as a whole (a Notion export with its "
            "databases, a large Obsidian or Logseq vault, a Letta export, an "
            "Evernote export of several notebooks). Send its files with "
            f"{session_add_tool} in any number of batches ({IMPORT_BATCH_HINT} "
            f"each), then {session_preview_tool} and, with the user's go, "
            f"{session_apply_tool}. All batches are ONE import: links between files "
            "of different batches resolve. Nothing is written until the apply."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
        ),
    )
    async def import_session_open(
        source: ImportSourceParam = "auto",
        exported_at: ExportedAtParam = "",
        destination: DestinationParam = None,
        options: ImportOptionsParam = None,
    ) -> ToolResult:
        return await _session(
            "import_session_open",
            lambda: service.import_session_open(
                source=source.strip() or "auto",
                exported_at=exported_at.strip() or None,
                destination=destination,
                options=options or {},
            ),
        )

    @server.tool(
        name="import_session_add",
        description=desc(
            "Add one batch of an export's files to an open import session "
            f"({IMPORT_BATCH_HINT}). Writes nothing to the memory: the files wait "
            "on the palaia server until the session is applied. Sending a file "
            "again replaces it."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def import_session_add(
        session: ImportSessionParam,
        files: ImportFilesParam,
    ) -> ToolResult:
        return await _session(
            "import_session_add", lambda: service.import_session_add(session, files)
        )

    @server.tool(
        name="import_session_preview",
        description=desc(
            "Preview an import session as a whole: how many notes and inbox "
            "captures it would create, how many were imported before, and every "
            "file it cannot take, with the reason. Writes nothing. A large session "
            "may still be previewing when this returns; then call it again for the "
            f"report ({import_status_tool} shows how far it is). Show "
            "the user the preview and apply only with their go."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def import_session_preview(session: ImportSessionParam) -> ToolResult:
        return await _session(
            "import_session_preview",
            lambda: service.import_session_preview(
                session, wait_seconds=SESSION_PREVIEW_WAIT_SECONDS
            ),
        )

    @server.tool(
        name="import_session_apply",
        description=desc(
            "Import an import session's files into this memory, after the user saw "
            "the preview and agreed. The palaia server runs it as a job: it goes on "
            "when this chat ends, and continues after a restart without importing "
            "anything twice. Returns at once; "
            f"{import_status_tool} shows progress and the result, and the user is "
            "notified when it ends. Pass the user's answer to the preview's "
            "tidy-up question as consolidation."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
        ),
    )
    async def import_session_apply(
        session: ImportSessionParam, consolidation: ConsolidationParam = None
    ) -> ToolResult:
        return await _session(
            "import_session_apply",
            lambda: service.import_session_apply(session, consolidation=consolidation),
        )

    @server.tool(
        name="import_session_cancel",
        description=desc(
            "Cancel an import session the user does not want to import after all: "
            "its files are removed from the palaia server. Not for an import that is "
            "already running, and never to undo a finished one. Notes in the memory "
            "are not touched. A session nobody touches for 14 days is cancelled "
            "by itself."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False
        ),
    )
    async def import_session_cancel(session: ImportSessionParam) -> ToolResult:
        return await _session(
            "import_session_cancel", lambda: service.import_session_cancel(session)
        )

    @server.tool(
        name="import_status",
        description=desc(
            "The import jobs of this memory, newest first, or the one named: its "
            "state, progress and, once it ended, how many notes it created and "
            "how many it could not import. Covers import sessions and uploads "
            "from the dashboard. Writes nothing."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def import_status(
        job: Annotated[
            str, Field(description="An import job's or session's id; empty for all of them.")
        ] = "",
    ) -> ToolResult:
        if (err := scope_error("import_status")) is not None:
            return err
        try:
            result = await service.import_status(job)
        except VaultServiceError as exc:
            return _error_result(exc)
        return _ok("import_status", import_status_text(result), result)

    # SPEC-702: tidy this memory up now. MASTERPLAN §4 rule 8 (MCP App?):
    # no; the run goes on in the background and its journal is a note, and
    # the dashboard's Memories > Tidying up screen is the place to look at and undo it.
    @server.tool(
        name="consolidate_run",
        description=desc(
            "Tidy this memory up now: palaia merges duplicate notes, files "
            "imported notes where they belong and marks outdated ones as "
            "superseded, in the memory's consolidation mode — 'suggest' puts "
            "proposals in the review queue, 'auto' applies them. Nothing is "
            "deleted and every change can be undone in the dashboard. Runs in "
            "the background; refused while the memory's consolidation is off "
            "or not set (the user sets it in the dashboard). Only when the user "
            "asks for it."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
        ),
    )
    async def consolidate_run() -> ToolResult:
        if (err := scope_error("consolidate_run")) is not None:
            return err
        try:
            result = await service.consolidate_run()
        except VaultServiceError as exc:
            return _error_result(exc)
        text = (
            f"Consolidation run {result.run} started ({result.mode}). It goes on in the "
            f"background; its journal is the note meta/consolidation/{result.run}.md"
            + (", its proposals are in the review queue." if result.mode == "suggest" else ".")
        )
        return _ok("consolidate_run", text, result)

    # Issue #744: the migration guide, as a tool and as a resource with the
    # same text. MASTERPLAN §4 rule 8 (MCP App?): no. The guide is
    # instructions the model reads, not something the user looks at; the
    # preview it leads to is text too (see `_import` above), and the
    # dashboard's import screen is the visual surface for people.
    @server.tool(
        name=IMPORT_GUIDE_TOOL,
        description=desc(
            "How to bring the user's existing memory from another tool or app "
            "into palaia (Claude Code, ChatGPT, claude.ai, Obsidian, Notion, "
            "Mem0, a palaia v2 store and more): what to ask first, where each "
            "tool keeps its data and how to get it out, which way to import it "
            "and what gets lost. Call it before the first import, whenever the "
            "user wants to move, import or bring along an old memory or notes; "
            "call it again with `source` for a source's own export steps, "
            "script or chat-app prompt. Writes nothing."
        ),
        annotations=ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
        ),
    )
    async def import_guide(
        source: Annotated[
            str,
            Field(
                default="",
                description=(
                    "The source's name from the guide's table (such as `mem0`, "
                    "`chatgpt`, `zep`) to get its own export steps, script or "
                    "prompt as well. Leave empty for the guide itself."
                ),
            ),
        ] = "",
    ) -> ToolResult:
        if (err := scope_error(IMPORT_GUIDE_TOOL)) is not None:
            return err
        return _ok(
            IMPORT_GUIDE_TOOL,
            import_guide_for(vault, source),
            ImportGuideResult(
                memory=vault.name,
                preview_tool=import_preview_tool_name,
                apply_tool=import_apply_tool_name,
            ),
        )

    @server.resource(
        f"guide://{vault.key}/{MIGRATION_GUIDE_RESOURCE}",
        name=MIGRATION_GUIDE_RESOURCE,
        mime_type="text/markdown",
    )
    def migration_guide_resource() -> str:
        return migration_guide_for(vault)

    @server.resource(
        f"guide://{vault.key}/ai_assistant_guide",
        name="ai_assistant_guide",
        mime_type="text/markdown",
    )
    def ai_assistant_guide() -> str:
        return (
            f"# {vault.name} memory vault — assistant guide\n\n"
            f"{purpose}\n\n"
            "## Workflow\n"
            "0. **recall** when you want to *use* what this vault knows — it "
            "ranks by relevance plus recency/usage/significance, resolves "
            "shared values to their current source, and narrows per-model "
            "rules to yours. **build_context** when resuming work: give it a "
            "starting note (or a query that finds one) and it walks the "
            "relations around it into one token-budgeted package.\n"
            "1. **capture** anything YOU learned along the way — a decision, "
            "a preference, a correction, a fact worth keeping. Do it the "
            "moment it appears, before answering; no search, no placement "
            "decision — the curator files it. **inbox_status** shows how "
            "much is waiting.\n"
            "2. When the USER asks for a note: **search** first — check "
            "whether it already exists before writing.\n"
            "3. **read** a hit's full body before deciding to edit vs. write new.\n"
            "4. **write** a new note when nothing matches; **edit** (replace or "
            "append) when something does. Both are for notes the user asked "
            "for — knowledge you picked up yourself goes in with capture "
            "(step 1), even when a related note exists.\n"
            "5. **list** / **recent_activity** to browse or catch up without a "
            "specific query.\n"
            "6. **move** relocates a note without changing its identity "
            "(permalink); **delete** removes it.\n"
            "7. **review_queue** lists curator proposals awaiting a human "
            "decision (format spec §8); **review_decide** and **recall_pick** "
            "are app-only helpers for the review-queue and recall-explorer "
            "MCP Apps, not something you would normally call directly.\n"
            "8. **import_preview** / **import_apply** bring in memory the user "
            "exported from another tool (a palaia v2 store, a basic-memory "
            "vault, ...): send the files in batches, show the user the "
            "preview, and apply only with their go. Repeating a batch is "
            "safe; what was imported before is skipped. **import_guide** says "
            "what to ask first and how to get each tool's data out (with "
            "`source`, that source's own steps; the migration_guide resource "
            "holds all of it): read it before the first import.\n\n"
            "## What palaia can do\n"
            "**about_palaia** on this connection answers from palaia's own docs "
            "for the running version: without a topic one line per page (memory, "
            "automations, add-ons, Telegram, backups, ...), with a topic that "
            "whole page; pass the user's `language` (de, es, fr, it) for the "
            "docs in it. Use it when the user asks what palaia can do or how a "
            "feature works.\n\n"
            "## Reading a search result\n"
            "`search` tells you *how* every hit was found, so you can weigh "
            "it: each hit's `matched` lists its retrieval channel(s) — "
            "`text` (full-text/BM25, the words are literally there) and/or "
            "`meaning` (semantic/vector, related without sharing the words) — "
            "and `fts_rank`/`vector_rank` give its rank within each channel "
            "(1-based, so 1 = that channel's best answer; unset means the "
            "channel did not produce this hit). A hit "
            "matched by both channels is the strongest signal there is.\n"
            "The result as a whole reports `mode` (asked for) vs. "
            "`effective_mode` (what ran: `hybrid`, `fts`, `vector`, or "
            "`scan` when no index is open) plus `degraded` and "
            "`degraded_reason`. `degraded: true` means you got less than you "
            "asked for — typically semantic search unavailable or still "
            "embedding, answered from full-text alone. Then a *missing* note "
            "is not evidence it does not exist: rephrase in the words the "
            "note would use, or try `recall`, before concluding anything.\n\n"
            "## Parameter notes\n"
            "`search`'s query, every `folder` parameter, and recall's `ref` / "
            "`model` accept a few common misnamings (e.g. `q`, `dir`, `path`, "
            "`permalink`, `provider`) — use the documented name shown in the "
            "tool schema when in doubt.\n"
            "`ref` takes any address form: a permalink, an alias, an exact "
            "title, a path, a `memory://` URL, a glob (`projects/api-*`), a "
            "block (`note#^anchor`) or a search result's sub-note ref. If two "
            "notes answer to the same name you get an error listing both — "
            "pick one by permalink rather than guessing."
        )

    return server


__all__ = [
    "IMPORT_GUIDE_TOOL",
    "MEMORY_HABITS",
    "MIGRATION_GUIDE_RESOURCE",
    "build_vault_server",
    "import_report_text",
    "import_guide_for",
    "migration_guide_for",
    "memory_habits_block",
    "migration_pointer",
    "vault_identity_block",
]

# Re-exported for callers that want the result-model shapes without reaching
# into this module's internals (e.g. tests asserting structured_content).
_RESULT_MODELS: dict[str, type[Any]] = {
    "search": SearchResult,
    "list": ListResult,
    "recent_activity": RecentActivityResult,
    "delete": DeleteResult,
    "capture": CaptureResult,
    "inbox_status": InboxStatusResult,
    "recall": RecallResult,
    "build_context": ContextResult,
    "review_queue": ReviewQueueResult,
    "review_decide": ReviewDecideResult,
    "recall_pick": RecallPickResult,
    "import_preview": ImportReportResult,
    "import_apply": ImportReportResult,
    "import_guide": ImportGuideResult,
    "import_session_open": ImportSessionResult,
    "import_session_add": ImportSessionResult,
    "import_session_preview": ImportSessionResult,
    "import_session_apply": ImportSessionResult,
    "import_session_cancel": ImportSessionResult,
    "import_status": ImportStatusResult,
    "consolidate_run": ConsolidateRunResult,
}
