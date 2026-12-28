---
id: SPEC-111
title: "Importers: palaia v2 and basic-memory"
phase: 1
depends_on: [SPEC-102]
model: sonnet-5
effort: medium
status: draft
---

# SPEC-111: Importers — palaia v2 and basic-memory

## Goal
Nobody starts from zero: read a palaia v2 store or a basic-memory vault and
write format-spec-valid v3 vault entries with preserved metadata. (Reading a
user's own files has no license implications — ADR-002.)

## Deliverables
1. `palaia import v2 <path>`: reads a v2 `.palaia/` store (SQLite backend
   AND legacy tier directories hot/warm/cold), maps entries (type, scope, tags,
   timestamps, body) to v3 notes; tier → decay-score seed; provenance noted.
2. `palaia import basic-memory <path>`: maps their frontmatter/observations/
   relations to ours per a documented mapping table (`docs/import-mappings.md`);
   unknown custom keys preserved as metadata.
3. **Cold-embed as a visible background job:** embedding an imported vault takes
   minutes to hours at realistic sizes (spike: ~437 ms/note) — imports must
   complete and be FTS-searchable immediately, with vector embedding running as
   a progress-visible background job (dashboard + `inbox_status`-style API).
4. Dry-run mode (report what would be created, collisions, unmappable items);
   idempotent re-run (stable IDs, no duplicates); import runs into a dedicated
   folder + git commit series for easy review/rollback.
5. Golden fixtures: a frozen mini v2 store and mini basic-memory vault under
   `server/tests/fixtures/import-<source>/` with expected v3 output checked in
   (convention below).
6. **One import core for every source and transport** (issue #739, owner's
   order of 2026-12-08 for 3.0.0-rc14) — the contract below. The v2 and
   basic-memory importers run on it; the Markdown profiles (#740), chat-app
   exports (#741), database/API exports (#742) and structured note exports
   (#743) plug into it.
7. **A migration guide for agents** (issue #744): one text,
   `server/src/palaia_hub/importers/migration_guide.md`, telling a connected
   agent what to ask, where each tool keeps its memory and how to get it out,
   which transport to take, and to preview before importing. It reaches an
   agent three ways: the per-memory resource `guide://<vault key>/
   migration_guide` next to `ai_assistant_guide` (a profile mounts it as
   `guide://<namespace>/<vault key>/migration_guide`), the read-only tool
   `<ns>_import_guide` (a model reaches tools in every client, resources
   only where the app hands them over), and the skill
   `clients/skills/palaia-migrate`. Since #742 the guide is a general part
   plus one page per source with its own export steps
   (`importers/guide_sources/<source>.md`): the resource serves all of it,
   the tool the general part and, with `source`, that source's page, and the
   skill's body is the general part verbatim, so it stays one loadable page. The
   server instructions carry a MIGRATION paragraph that names the tool and
   the resource in the words a user says it, in English and German ("bring
   my old memory into palaia", "Hol mein altes Gedächtnis nach palaia"); not
   on the curator profile. The docs page "Bring your existing memory"
   (`site/docs/src/content/docs/bring-your-memory.md`) lists the same
   sources with the same status. `server/tests/importers/test_migration_guide.py`
   holds them together: every registered source is `supported` in the guide
   and nothing else is, the chat-app prompts are the sources' own
   `export_prompt`, the export commands are the ones `docs/import-mappings.md`
   documents, the quoted limits are the core's, the skill equals the guide
   (`PALAIA_UPDATE_GUIDE=1` rewrites it) and the docs page carries the same
   (source, status) pairs. A new source updates the guide's table and the
   docs page in the same change. No MCP App (MASTERPLAN §4 rule 8): the guide
   is instructions the model reads; the dashboard's import screen is the
   visual surface.

## Import core (contract)

Package `server/src/palaia_hub/importers/`. One pipeline:
transport → `SourceItem`s → `ImportService` → source `map` → `ImportRunner`.

**Items** (`items.py`). `SourceItem(path: str, content: bytes, mtime:
datetime | None)` — frozen; `path` relative, `/`-separated, as the source
names it (it is the identity of path-based items, so every transport must
deliver the same path for the same file); `mtime` timezone-aware. Loaders:
`items_from_directory(root, limits=, wants=)`, `items_from_zip(data, limits=,
wants=, strip_common_root=True)`, `items_from_file(path, limits=, wants=)`
(one file that is a whole export, e.g. an Evernote `.enex`; its item path is
the file name), `make_item(path, content, mtime, limits=)`
(one file from an MCP batch), `item_from_text(...)` (pasted text). Every
loader returns a `LoadResult(items, skipped)`: absolute and `..` paths,
symbolic links (on disk and in zips), binary or non-UTF-8 files and files
over the per-file cap become `SkippedItem`s with a reason (a `.zip` inside
the import is one too: archives are never opened inside an import); VCS folders and
OS clutter are left out silently; a zip that is the zip of one folder gives
the same paths as that folder. Caps are `ImportLimits(max_items,
max_item_bytes, max_total_bytes, max_stream_bytes)` per transport
(`CLI_LIMITS`, `JOB_LIMITS`, `BATCH_LIMITS`, `UPLOAD_LIMITS`); over a count
or total cap is an `ImportLimitError` that says how to split the import —
never a silent cut.

*Streamed items* (issue #782). A file whose suffix is in `STREAM_SUFFIXES`
(`.enex`) and that is larger than `max_item_bytes` but within
`max_stream_bytes` is loaded as a file-backed item: `SourceItem.file` is its
path, `content` stays empty, `size` is its length, `open()` a binary handle
and `head(n)` its first bytes. A source reads such an item with `open()`
in bounded pieces; every other item keeps its content in memory as before.
`extract_zip(source, dest, limits=, wants=)` unpacks a zip to disk entry by
entry with the same rules as `items_from_zip` (the import jobs' staging).

**Sources** (`registry.py`). A source is an object satisfying
`ImportSource`: `name` (slug; also the `imported/<name>/` folder, the CLI
subcommand and the MCP `source` argument), `label`, `wants(path) -> bool`
(a file outside the source is not read; the report lists it as not imported,
the files of a hidden folder such as `.obsidian/` as one line), `detect(items) -> int`
(0 = not this source; ~100 a marker only this tool writes, ~50 strong but
shareable evidence, ~10 a generic fallback) and `map(items, options) ->
Iterable[MappedNote | SkippedItem]` (pure: no filesystem, network or vault
access). Registration: one line in `SOURCE_MODULES`; the module defines a
module-level `SOURCE`. Auto-detection (`source="auto"`) takes the single
highest score; a shared highest score raises `AmbiguousSourceError` naming
the candidates (the caller asks the user), and so does a winner that
would leave out Markdown notes of a note app's vault the files also are
(`note_vault = True` on that source); no score raises
`NoSourceDetectedError`.

**Mapped items** (`models.py`, `compose.py`, `timestamps.py`).
`MappedNote` carries `destination`: `"note"` (a finished note; its
permalink MUST be under `imported/<source>/`) or `"capture"` (an inbox
capture, format spec §7, for unreviewed claims such as chat-app memory
exports or machine-extracted facts; permalink MUST be under `inbox/`). A
source should build items with `build_item(...)`, which supplies:

- the permalink — `import_permalink(source, path, key=)`:
  `imported/<source>/<folder slugs>/<file slug>-<digest>`, the digest from
  the item's identity (`key`, default the path); `capture_permalink(source,
  key, subject)`: `inbox/<source>-<subject slug>-<digest>`. Both
  deterministic and volatility-free (§4.1);
- a writer-safe title (`safe_title`), the original kept as an
  `- [imported-title]` line;
- `import` provenance in frontmatter: `source`, `source_path`, `source_key`
  (when the identity is not the path), `exported` (the export date when the
  user gave one), plus source-specific keys, and `content_digest` (a digest
  of what the item says; links to other imported items count by their
  identity digest, and a source whose key is the item's normalised wording
  passes that instead of the body); the `MappedNote` carries the identity
  digest as `identity`;
- original times (`source_times`): created from frontmatter `created`/`date`
  → the tool's own field → a date in the file name → mtime; updated from
  `updated`/`modified` → tool field → file name → mtime; normalised to ISO
  8601 UTC; when the last change would predate the creation, a guessed
  creation time (file name, mtime) takes the stated last change's value
  (`import.created_from: updated`), otherwise the last change takes the
  creation time; the original text kept as `import.created_original` /
  `updated_original` when the conversion assumed a zone or time of day,
  `import.*_from` naming a guessed origin (file name, mtime), unreadable
  values under `import.unparsed_times`;
- for a capture, the §7 body: summary line, `[entity]`, `[why]`, `[raw]`
  (all lines kept), `[source]`.

`ImportOptions(exported_at, destination, extra)` carries the user's choices;
`destination` overrides a source's default where the source offers both.

**Runner** (`runner.py`). Per item: contract check (folder per
destination; a violation is `ImportContractError`, a code bug), the
writer's own name checks, a within-run duplicate check, the idempotence
check, then — unless dry run — the write. Notes are written in batches of
`BATCH_SIZE` (200) through `VaultEngine.create_notes`: each note is
created as `write_note(..., must_create=True)` would, and the batch is one
attributed commit (`origin: {client: palaia-import}`, every permalink a
trailer) and one catalog publish (issue #782; it was one commit per item).
A note the writer refuses is reported in its place; the rest of the batch
is written. The mapped notes are spilled to the run's `workdir` when one is
given, so a run's memory does not grow with the export. An optional
`ImportJournal` (`recorded()`, `pending()`, `begin(batch)`,
`commit(outcomes)`) makes a run resumable: items it has recorded are
reported as recorded and not planned again; a batch begun but not recorded
before a crash is committed (`commit_paths_if_dirty`) and counted as
created. The
original times become the note's `created`/`modified` (git records the
import time). A capture additionally gets `type: capture`, `status:
uncurated`, `inbox` in `tags` and `capture_id = "cap-" +
sha256(permalink)[:10]`. Idempotence (issue #769): an item is already
imported when its permalink resolves (also after a move) or when a note of
the same source and destination carries its identity digest at the end of
its permalink (the item was renamed or moved in the source since; links to
its new permalink are pointed at that note); a capture also when its path,
or a capture path with its identity digest, is in the vault's git history —
the curator deletes filed captures and a re-run must not bring them back.
An item found so whose `import.content_digest` differs from the earlier
import's is reported as skipped, naming the note to update, never written
again. Only a note in the vault is compared (issue #883): a note without a
digest (imported before it existed, rc15 and older) counts as unchanged,
and a capture found only in the history (the curator filed and deleted it)
is `already-imported` whatever the source says now. The user checks and
updates those notes by hand; the guide says so. Within one run a second item with the same identity is skipped
like a second item with the same permalink, and links to it are pointed at
the item kept (or at the earlier import, when there is one): where every
item lands is decided before anything is written. A dry run takes every step but
the write, so its outcomes equal the apply's.

**Service** (`service.py`). `ImportService(engine_for, limits=)` with
`preview(load, source=, vault=, options=, origin=)` and `apply(...)` (both
`run(..., dry_run=, progress=)`), used by every transport (CLI, MCP tools,
dashboard upload): checks the caps, resolves the source (name or `"auto"`),
filters by `wants`, opens the target memory through `engine_for(name)` (an
unknown memory fails before any write; a read-only one, format spec §1.1,
raises `ReadOnlyVaultError`, the preview too) and returns the `ImportReport` (`to_json()`: `source`, `source_path`,
`vault`, `detected`, `dry_run`, counts, every item with `destination` and
outcome, every skipped item with its reason). The CLI offers one
subcommand per registered source plus `auto`: `palaia import
<source>|auto <folder, .zip or one export file> --vault <root> [--dry-run] [--json]
[--exported-at <ISO 8601>] [--as note|capture] [--option KEY=VALUE]`.
`IMPORT_INPUT_ERRORS` lists every error `run` raises for the caller's input
(a cap, the source choice, a read-only memory), always before any write; a
transport shows its message as it is. `progress(done, total)` is awaited
after each written batch once the source has mapped the files (`total`
counts the items that reach the runner). `run` also takes `batch_size`,
`workdir` and `journal` for the runner. A source's `map` is consumed
lazily, in a worker thread.

**Jobs** (`jobs.py`, issue #782). `ImportJobManager(root, engine_for,
notify=)` runs an import as a job of the hub, independent of the browser or
chat that started it: `create(vault=, source=, transport=, origin=, upload_size=…)`
(checks the cap and the free disk space: the upload plus a margin),
`receive_chunk(id, offset, data)` (resumable: a chunk at the wrong offset
is refused with the job), `add_files(id, load)` (an MCP batch; a path sent
again replaces its copy), `preview(id, source=)`, `start_apply(id)` (checks
the free space: twice the staged files), `cancel(id)`, `get`, `list(vault)`,
`report(id, kind)`, `wait(id, timeout)`. A job lives in
`<palaia home>/import-jobs/<id>/` (`job.json`, the staged files, the
journal `items.jsonl` + `pending.json`, `preview.json`, `report.json`). Its
states: `open` → `previewing` → `open` → `queued` → `running` → `done` |
`failed` (`cancelled` by the user). `start()` at hub start resumes `queued`
and `running` jobs through the journal (no duplicates) and puts back a
preview that was running; one bad item is reported and never fails the
job; the end is a notification (`notify(title, body)`). Changes from
outside (`receive_chunk`, `add_files`, `preview`, `start_apply`, `cancel`)
run one at a time per job and to their end even when their caller goes
away, so a start reads exactly the files the job took before it and a file
sent while it starts is refused; `cancel` is refused while a preview or an
apply runs, but stops a live import that still reads its service. A state is shown only once `job.json` stores it: a failed
write, or a change refused half-way, puts the job back to its last
published state and raises; a worker that ends leaves its job at rest in
the hub even when that cannot be stored (that rest is then its published
state, and the stored state resumes it at the next start). A session batch
is written aside into `incoming/<n>/` and counts only once `job.json`
stores `batches = n`; it is then moved into the staged files before
anything reads them, and a batch never stored is removed, so an import
reads exactly the files the job counts. `start()` takes up each job on its
own: one whose folder cannot be read or cleaned up is logged and put at
rest, and the hub starts with the others. A job carries
`consolidation`, the user's answer to SPEC-702's consolidation question;
when the job ends, the hub starts the run it asks for (SPEC-702).

**Live import** (`live.py`, `connect.py`, `api_live.py`, issue #1301). A job
with `transport="live"` has no upload; `server` is the key of an upstream (an
MCP server, `readers()`: basic-memory, MemPalace's facts) or the address of a
service's own HTTP API (`api_readers()`: Hindsight, Honcho, Mem0, OpenViking,
Roam, Supermemory, Zep). Its preview first reads the whole service into the
staged files (`staged` turns true;
`done`/`total` count the items meanwhile), then runs as for a file, so
preview, apply, resume and report are the same, and an import from the
service and one from its export find each other's notes. A reader per kind
of service yields each item under the path the export would have. Rules:

- *Read-only*: a reader declares the tools it calls (`tool_sets`), all of
  them reading; `LiveServer.call` refuses any other. An API reader declares
  its `routes`, which `ApiService` holds it to in the same way.
- *Complete or not at all*: it lists through a tool that names every item,
  never through a search, checks each listing against the service's own
  count, and basic-memory is listed again after reading until nothing new
  turns up. The other listings go through `whole_listing`: one of more than
  one page is read again until a pass brings nothing new (an entry deleted
  meanwhile moves the ones behind it over a page's edge), at most
  `MAX_ROUNDS` times, and a page that repeats entries of the same pass ends
  the reading, because the service ignores the page asked for. A listing
  that cannot be read or does not add up, or a connection that stays down
  after three attempts, stages nothing; the job goes back to `open` with the
  reason and the next preview reads from the start, as after a hub restart.
- *One bad item is reported*: listed but not handed over, it is a skipped
  item with its reason. A page of many records the import cannot take
  (`LiveItem.required`) ends the reading instead, so an API reader
  splits records into files of about 4 MB (`record_items`; a Roam graph into
  `<graph>.part-001.json` …, which its source reads as one graph) and
  reports a single record over 15 MB as skipped. Paths and sizes pass
  `make_item` and the job limits.
- The server is an outside server of the hub (SPEC-302), with its stored
  credential or sign-in (SPEC-706); neither reaches the job, its files, the
  report or the log. The import page connects one without a profile, so no
  AI app gets its tools, and disconnects one it just connected that offers
  no sign-in or lacks the tools the reader needs.
- *An API's access key* is entered on the import page and kept in the secret
  store as `import-<job id>`, from creating the job until everything is read
  or the job is cancelled; a hub start removes the key of every job that is
  read or ended. It is never returned, logged or written to the
  job. Requests follow no redirect, except Roam's to its own peers; the
  message names the server a redirect points to.

**Transports** (issue #739, #782). Each only loads files and renders the report:

- *CLI* — `palaia import` as above, `CLI_LIMITS`, the run's `workdir` a
  temporary folder. In the Docker install it runs in the container
  (`deploy/README.md`).
- *MCP tools* — in every vault's tool family (`gateway/memory_tools.py`),
  all needing the write scope:
  - `import_preview` and `import_apply`: one batch, an import of its own.
    Arguments: `files: [{path, text | base64, modified}]` (`ImportFile`,
    exactly one of `text`/`base64`, `modified` ISO 8601 with a zone),
    `source` (default `"auto"`), `exported_at`, `destination`, `options`.
    The batch is loaded with `items_from_batch(files, limits=BATCH_LIMITS)` —
    the same item rules as the other loaders, every file counted against the
    cap, ignored paths dropped — and a bad entry fails the whole batch before
    any write. Idempotence per item makes a repeated batch harmless. The
    result is `ImportReportResult` (the report's JSON) plus a text summary
    that names the target memory and, for a preview, the apply tool.
  - The import session: `import_session_open` (`source`, `exported_at`,
    `destination`, `options`; answers the job), `import_session_add`
    (`session`, `files`, one `BATCH_LIMITS` batch staged into the job),
    `import_session_preview` (`session`; waits up to 50 s for the report,
    which lists every item not created and every skipped file, at most 200
    lines each), `import_session_apply` (`session`; starts the job) and
    `import_status` (`job`, or every job of the memory). All batches of a
    session are ONE import, so what a source reads across files (links,
    Notion databases and row pages, Logseq's config, Letta's indexes)
    resolves as in one CLI run.

  No MCP App (MASTERPLAN §4 rule 8): the result is text plus structured
  content, and the dashboard is the visual surface.
- *Dashboard* — `import_api.py`, a job per import: `GET
  /api/vaults/import-sources` (sources, `max_upload_bytes`, `chunk_bytes`);
  `POST /api/vaults/{key}/import/jobs` (`source`, `exported_at`,
  `destination`, `filename`, `size`); `PUT /api/import/jobs/{id}/upload?offset=`
  (`application/octet-stream`, at most `chunk_bytes` = 8 MB, 409 with the
  job at a wrong offset); `POST …/preview?source=`, `POST …/start`, `GET
  /api/import/jobs/{id}`, `GET /api/vaults/{key}/import/jobs`, `GET
  …/report?kind=preview|apply`, `DELETE …`. For a live import: `GET
  /api/import/live-servers?source=` (the connected servers that offer the
  reader's tools or wait for a sign-in) and `POST
  /api/vaults/{key}/import/live` (`source`, and `server` or `address` with
  `access_key`); a source in `import-sources` says with `live` whether it can
  and with `live_kind` (`server`, `api`) how. The upload is a zip (unpacked
  with `extract_zip`) or one export file; `JOB_LIMITS` (as `CLI_LIMITS`) and
  the free disk space bound it. Errors: 404 unknown memory or job, 413 over
  a cap, 507 no disk space, 400 any other input error; an ambiguous source
  leaves the job `open` with `candidates: [{name, label}]`. The screen is
  `web/src/routes/ImportMemories.tsx` (Memories › Import); it polls the
  job, so a closed and reopened browser shows its progress and result.

**Golden fixtures.** `server/tests/fixtures/import-<name>/source/` (the
export as the tool writes it), `expected/vault/` (every file the import
writes, byte for byte), `expected/report.json`, optional `fixture.json`
(`source`, `exported_at`, `destination`, `extra`). `test_golden.py` runs
each fixture with a frozen clock and pinned mtimes, compares byte for byte
and re-runs for idempotence; every registered source must have one.
Regenerate with `PALAIA_UPDATE_GOLDEN=1` and review the diff.

## Acceptance criteria
- [x] golden fixtures round-trip byte-stable (expected output committed)
- [ ] re-running an import creates zero new notes (idempotence test)
- [ ] dry-run report lists counts + every unmappable item with a reason
- [ ] imported notes pass the SPEC-103 conformance parser without warnings
- [ ] tier/decay seeding documented and tested

## Non-goals
Live sync with any source. Further sources (#740–#743) are their own work
items on top of the import core.
