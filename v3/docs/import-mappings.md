# Import mappings

> Companion to [`vault-format.md`](vault-format.md) §11 (Interop notes) and
> [SPEC-111](../specs/SPEC-111-importers.md), whose "Import core" section is
> the contract every source follows (items, registry, destinations,
> provenance, timestamps, idempotence). Implemented in
> `server/src/palaia_hub/importers/`; each source's golden fixture is
> `server/tests/fixtures/import-<source>/` — the export in `source/`, the
> byte-exact vault output and report in `expected/` — exercised by
> `server/tests/importers/`.
>
> Agents learn these facts from the migration guide (SPEC-111 deliverable
> 7): its general part, `server/src/palaia_hub/importers/migration_guide.md`,
> holds the source table, and a source with export steps of its own keeps
> them in `importers/guide_sources/<source>.md`. People learn them from the
> docs page "Bring your existing memory". A new source updates both in the
> same change;
> `server/tests/importers/test_migration_guide.py` fails until it does, and
> checks the guide's export commands against the blocks on this page.

Sections: [palaia v2](#palaia-v2--v3), [basic-memory](#basic-memory--v3),
the [Markdown memories of other tools](#markdown-memories-from-other-tools-740)
(AI tools and note apps), the
[MemPalace knowledge graph](#mempalace-knowledge-graph--v3),
[Mem0](#mem0--v3), [OpenClaw's LanceDB memory](#openclaw-lancedb-memory--v3),
[OpenClaw's standing intents](#openclaw-standing-intents--v3), the
[memory services and graph databases](#memory-services-and-graph-databases-shared-rules-742)
([Zep](#zep--v3), [Graphiti](#graphiti--v3), [Supermemory](#supermemory--v3),
[Honcho](#honcho--v3), [Hindsight](#hindsight--v3), [OpenViking](#openviking--v3),
[Holographic](#holographic--v3)),
[Letta agent files](#letta-agent-files-af--v3), the
[chat apps](#chat-apps-claudeai-chatgpt-gemini-app--v3),
[Evernote](#evernote-enex--v3), [Roam Research](#roam-research-json--v3),
[Notion](#notion-markdown--csv--v3),
[Joplin JEX and RAW](#joplin-jex-and-raw--v3), [Bear](#bear-backup--v3),
[Apple Notes](#apple-notes--v3) and
[Logseq DB graphs](#logseq-db-graphs-markdown-mirror--v3).

The v2 and basic-memory importers are read-only clean-room
re-implementations of the source on-disk format: neither imports code from
the v2 `palaia/` package (the hard track-separation rule in
`CONTRIBUTING.md` forbids that regardless of license) nor from
basic-memory (AGPL-3.0, ADR-002 — this repository does not even vendor a
copy of it; the mapping below is built against the public concept dossier
in `research/basic-memory.md` and against v3's own grammar).

All importers:

- write only into a dedicated folder (`imported/<source>/`, e.g.
  `imported/v2/`; v2 `task`s, the captures of MemPalace, Mem0, OpenClaw's
  LanceDB memory and standing intents and the memory services, and chat-app
  memories go to `inbox/` instead — see below),
  so a review/rollback is "delete that folder and revert the commits", never
  a scan of the whole vault;
- mint every new permalink **deterministically from the source item's own
  stable identity** (v2 entry `id`; basic-memory's old `permalink`, or its
  file path if it never had one) — never from title or content, since those
  can be volatile or absent. Re-running an import with an unchanged source
  therefore proposes the exact same permalinks, which is what makes the
  re-run idempotent: every one of them already resolves in the vault, so
  the runner reports `already-imported` and writes nothing. In every source
  but v2 and basic-memory ([below](#recognising-v2-and-basic-memory-notes-1285)),
  the readable
  part of a permalink follows the item's name and folder, but its last part
  is a digest of the source plus that stable key (issue #769): an item
  renamed or moved in the source since (a Notion page, a Mem0 memory, a
  file whose title changed) is found by it and reported as
  `already-imported` with the note it was imported as, and links to it
  point at that note. `import.content_digest` keeps a digest of what the
  item said, and `import.properties_digest` one of its property values
  where a source has them (a Notion row's properties, without its times);
  when either differs on a re-run (edited in the source, or another
  file sent under a known path) the item is reported as not written,
  naming the note to update by hand, never imported a second time (import
  is not a sync). An item whose stable key is its path or file name (a
  Markdown note, an Evernote notebook) gets another key when it is moved or
  exported again under another name. It is then recognised by its title and
  `import.content_digest`: a note of the same source with both, which no other
  item of the run is recognised as, is the note it was imported as (issue
  #1339). A creation time the source states that differs from that note's
  makes it another note, which comes in (issue #1421). So do tags, when each
  side has one the other lacks. Tags that only one side has on top can have
  been added since, so they say nothing. When neither the time nor the tags
  tell, the item is reported as a possible duplicate and not written. Two notes that say the same and are both in the source both come in.
  A capture the curator filed and deleted is found the same
  way, in the vault's history, but its content is not compared: an edit in
  the source since is reported as `already-imported` too. Nor is an item
  imported before `content_digest` existed (rc15 and older). In both cases
  check the note it was filed or imported as and update it by hand;
- are written through `VaultEngine.create_notes`, in source order, one
  attributed git commit per batch of up to 200 notes: a reviewable,
  revertable commit series;
- record full source provenance under an `import` frontmatter key (an
  unknown key, format spec §2: preserved verbatim, searchable metadata) —
  never overloading the format spec's own `origin` schema, which has a
  fixed key set;
- keep the title the source has, character for character, with its dates and
  versions: the rule against them (format spec §4.1) binds names given in
  palaia, not the titles of imported notes. Only an item without a title gets
  one, `Imported <source> entry <hash>`. The *address* holds neither: there a
  date is spelled out (`Standup 2026-12-08` → `standup-8-december-2026`) and a
  version cut (`Release 3.1.0 notes` → `release-notes`);
- keep every folder of the source apart: a folder named by a date becomes
  folders of its own (`2026-11` → `2026/11`, `2026-11-20` → `2026/11/20`), a
  version keeps its numbers (`v1.2` → `version-1-2`), a date inside a longer
  name its month (`Sprint 2026-11` → `sprint-2026-november`), and a name
  without Latin letters or digits, or too long for a permalink, ends in a
  short digest. Notes imported before 3.1.0 keep the address they have; a
  re-import recognises them.

### Recognising v2 and basic-memory notes (#1285)

The permalinks of these two sources carry the title's slug (v2: and the
type's folder), so a new title gives a new permalink. Their items are
recognised by the provenance their notes have recorded since the first
importer (`importers/recognise.py`), compared for equality only; a similar
title or text recognises nothing. The rest is the same as for every source:
the outcomes, one note per source item, links to a retitled note rewritten to
the note already there (`[[New title]]` → `[[<permalink>|New title]]`).

| Source | Recognised by, strongest first |
|---|---|
| v2 | `import.source_id`, whatever the entry's title, type or tier is now |
| basic-memory | 1. `import.source_permalink` and `import.source_path`; 2. the permalink alone (the file was moved or renamed); 3. the path alone, when either side has no permalink (basic-memory added one since); 4. the path and `import.content_digest` (a new permalink, the same text); 5. `import.source_title` and `import.content_digest` (moved *and* a new permalink, as with basic-memory's `update_permalinks_on_move`). When two files of one import share a permalink, 2 asks for the same text too |

- A basic-memory permalink is unique within one project only. Files of one
  import that share one (the same note name in two projects) become a note
  each: the address then comes from the permalink and the path (issue #1308).
- A note moved or renamed in palaia is found through its permalink or alias;
  one that lost its `import` key through the end of its permalink, which
  comes from the v2 `id` or the basic-memory permalink.
- A v2 task's capture that was filed or removed since is found in the
  vault's history, by the part of the id at the end of its path. That needs
  an id as v2 mints it (a UUID): for a hand-made id only the same title is
  recognised.
- A note from before these sources recorded `content_digest` (3.0.0 release
  candidates) is compared by its text in palaia instead. When it differs, the
  item is reported as not written, with the note to compare: whether the old
  tool or palaia changed it is not known.
- **Not recognised**, so imported as a new note: a basic-memory note whose
  permalink changed together with its text, or together with its path and
  title; for a note imported by a release candidate, any new permalink with a
  new path or in place of another one. Its `external_id` is in basic-memory's
  database only, not in the files. The same path alone is not enough: another
  project has an `index.md` too.

## Ways to run an import

Several ways in (issues #739, #1301), all through the same import core: the same
notes, the same report, the same idempotence. A file imported one way is
`already-imported` the other ways, so a person can check in the dashboard
and an agent can finish the job, or the other way round.

| Way | Who uses it | How much at once |
|---|---|---|
| `palaia import <source\|auto> <path> --vault <root>` | someone with a shell on the hub's machine | an export folder, a zip, or one export file (an Evernote `.enex`, a Roam `.json`); `CLI_LIMITS` (200,000 files, 16 MB each, 8 GB, an `.enex` or a Roam `.json` up to 4 GB) |
| the MCP import session `<memory>_memory_import_session_open` / `_add` / `_preview` / `_apply` / `_cancel`, `import_status` | a connected agent | any number of batches of 200 files / 4 MB (`BATCH_LIMITS`), one import of up to `JOB_LIMITS` |
| the MCP tools `<memory>_memory_import_preview` / `_import_apply` | a connected agent | one batch of 200 files / 4 MB (`BATCH_LIMITS`), an import of its own |
| the dashboard, **Memories › Import** | a person in the browser | one zip or export file, uploaded in chunks, up to `JOB_LIMITS` (as the CLI) and the hub's free disk space |
| the dashboard, a tool's own page (over MCP: basic-memory, MemPalace's facts; through the service's API with an access key: Hindsight, Honcho, Mem0's hosted platform, OpenViking, Roam, Supermemory, Zep) | a person in the browser | everything a running service holds, read by the hub into the files the export would have, up to `JOB_LIMITS`; cut off on the way (an access key or sign-in that ran out, a lost connection, a restart of the hub), it goes on where it stopped when it is read again within a day (issue #1340) |

**The CLI** prints the report, or `--json`; `--dry-run` writes nothing. It
holds no file in memory before the source reads it: a zip is unpacked into
a temporary folder first (under the same rules as a dashboard upload, so an
`.enex` or Roam `.json` in a zip may be as large as on its own), and the files of a folder
are read where they are, so the folder must not change while the import
runs. In
the Docker install it runs inside the container; the steps (copy the zip
into the data volume, `docker exec palaia palaia import …`) are in
[`deploy/README.md`](../deploy/README.md#importing-memory-from-another-tool-issue-739).

**The MCP tools** belong to each memory's tool family and need the write
scope, the preview too: a read-only token never learns what an import
would write. Both take the same arguments:

| Argument | Meaning |
|---|---|
| `files` | the batch: `[{path, text \| base64, modified?}]`. `path` is the file's path inside the export (the source reads structure from it, e.g. v2's `hot/`), for the AI tools from a fixed folder ([below](#ai-tools)); it is the file's identity, so it stays the same in every batch; `text` for UTF-8 files, `base64` for anything else (a binary file is reported, not imported); `modified` the file's modification time, ISO 8601 with a time zone, which a source may use as the note's date |
| `source` | a registered source name, or `auto` (default) to detect it from the batch; the answer names the detected source, which the agent passes on in the following batches |
| `exported_at` | when the export was made, recorded in each note's provenance |
| `destination` | `note` or `capture`, for sources that offer the choice |
| `options` | source-specific options |
| `consolidation` | `import_apply` only: the user's answer whether palaia tidies the memory up afterwards (`off`, `suggest`, `auto`); required while the memory has no setting |

`import_preview` writes nothing and says which memory it would write into;
`import_apply` writes. Such a batch is a self-contained import: an export
larger than one batch is sent as several, and since idempotence is per item,
repeating a batch (after a timeout, say) only reports `already-imported`.
This holds because the sources map file by file (v2, basic-memory, and
Evernote and Roam, whose export is one file per notebook or graph) or, for
Mem0, memory by memory. MemPalace captures are per fact too, but a batch
should carry every page of one timeline listing: pages missing from the
batch are reported as missing, and MemPalace notes (`destination` `note`)
are written only from a complete listing. Notion needs the whole export at
once: its links, databases and row pages are resolved across files.
The Markdown profiles (#740) map file by file too, but read some things
across files (links between notes, Logseq's settings, Letta's indexes).
Such an export goes through an **import session** (issue #782):
`import_session_open` (source, `exported_at`, `destination`, `options`)
answers a session id; `import_session_add` stages one batch on the hub's
data volume, as many as the export takes (a path sent again replaces its
earlier copy); `import_session_preview` reads every staged file as ONE
import and answers the report (it waits up to 50 seconds; a larger preview
goes on and `import_status` says when it is done); `import_session_apply`
starts the import as a job of the hub, which survives the end of the chat
and a restart of the hub. `import_session_cancel` drops a session that is
not wanted any more, with its files. Across a session's batches, links, Notion
databases with their row pages and the Logseq or Letta files read across
the export resolve as in one CLI run.
No MCP App (MASTERPLAN §4 rule 8): the report is text plus structured
content, and the dashboard is the visual surface for people.

**The dashboard** runs an import as a job (issue #782): `POST
/api/vaults/{key}/import/jobs` (`source`, `filename`, `size`) creates it,
after checking the cap and the free disk space (413, 507); `PUT
/api/import/jobs/{id}/upload?offset=` takes the file in chunks of
`chunk_bytes` (8 MB, under nginx's `client_max_body_size`), and an
interrupted upload continues from the job's `upload_received` (a chunk at
the wrong offset answers 409 with the job). The hub records each chunk's
CRC-32 (`GET …/upload`), and the dashboard continues an upload only for a
file with the same name, size and `last_modified` whose bytes match every
recorded chunk; otherwise it starts a new job. An open import
stays until the person discards it or 14 days pass; the import page lists it. An upload is unpacked whole, so `POST …/preview?source=` can
still change its source after a preview (the pick when several sources
fit), and `&memory=` moves an import that wrote nothing yet to another
memory without reading it again; the report's `reason_kinds` sort its
reasons into the few kinds the dashboard words itself, and `reading` names
the note a direct connection reads; `POST …/preview` and `POST …/start` run the preview and the import on
the hub, `GET
/api/import/jobs/{id}` and `GET /api/vaults/{key}/import/jobs` show their
state and progress, `GET …/report?kind=preview|apply` the report, `DELETE`
cancels. `GET /api/vaults/import-sources` lists the sources for the picker,
the largest import and the chunk size.

**Import jobs** (`importers/jobs.py`, both the dashboard's and the MCP
sessions') live under `<palaia home>/import-jobs/<id>/`: `job.json` (state
`open` → `previewing` → `open` → `queued` → `running` → `done` or
`failed`), the staged files (a session batch waits in `incoming/<n>/`
until `job.json` stores it as taken over), `items.jsonl` (the outcome of every item
written), `pending.json` (the batch being committed) and the reports. The
runner writes one commit per batch of about 200 notes
(`VaultEngine.create_notes`) and records each batch in the journal; a job
interrupted by a restart or update is resumed when the hub starts, skips
what its journal holds, commits a batch written before the crash
(`commit_paths_if_dirty`) and continues: nothing is imported twice. One bad
item is reported and never stops the job. The free disk space is checked
before the upload (the file plus a margin) and before the import (twice the
staged files). The end, done or failed, is a notification. A job carries a
`consolidation` field: the user's answer to SPEC-702's question whether
palaia tidies the memory up after the import (`off`, `suggest` or `auto`).
Every transport asks it before anything is written and refuses while the
memory has no consolidation setting and no answer is given; when the job
ends, the hub starts the run the answer (or the memory's setting) asks
for.
In any zip (dashboard or CLI), only stored and deflated files are unpacked,
the compression every zip tool uses by default; a file packed with bzip2
or LZMA is reported with a fix, because Python unpacks those without a
size limit.

## palaia v2 → v3

Source: a v2 `.palaia/` store — `hot/`, `warm/`, `cold/` tier directories of
one Markdown-with-frontmatter file per entry (`palaia/entry.py`,
`palaia/store.py` in the v2 tree, read only as an on-disk format reference).
Whichever storage backend (`sqlite` or `postgres`, `palaia/backends/`) the
v2 store uses only affects its metadata index and embedding cache — entry
*content* always lives in these per-tier files, so reading the tier
directories covers both backends without touching either one's database.

| v2 field | v3 destination | Notes |
|---|---|---|
| `type: memory` | `type: note`, folder `imported/v2/notes/` | — |
| `type: process` | `type: process`, folder `imported/v2/processes/` | — |
| `type: task` | `type: capture`, folder `inbox/` | No v3 type matches a v2 task; routed through the inbox contract (format spec §7) so a curator files or discards it. Body becomes a capture's `[entity]`/`[why]`/`[raw]` shape; `status`/`priority`/`assignee` are folded into the `[raw]` text rather than invented v3 frontmatter keys. The capture gets its `capture_id` (without one the curator skips it). |
| other/unknown `type` | `type: note` + an `- [import-note]` body line naming the original type | Warn-first: an unexpected legacy type is imported, not rejected. |
| `tier` (`hot`/`warm`/`cold`) | `import.tier` + `import.decay_seed` (`1.0`/`0.5`/`0.1`) | A record only: recall's decay scoring does not read it. |
| `scope` (`team`/`private`/`public`) | v3 `scope` (`project`/`private`/`shared`) | Closest match to MASTERPLAN §5.1's three-scope model. |
| `tags` | `tags` | Copied through. |
| `title` | v3 `title` (or the sanitized fallback, see above) | Falls back to the first non-empty body line if absent. |
| `id`, `decay_score`, `access_count`, `created`, `project`, `agent` | `import.source_*` | Full provenance, never overwriting v3's own `created`/`modified` (engine-maintained). The `id` is the entry's identity on a re-run. |
| the text (for a task, with its `status`) | `import.content_digest` | Tells a changed entry on a re-run; `tier` and the decay values change by themselves and do not count. |

**Unmappable** (reported with a reason, nothing written): a file that
cannot be decoded as UTF-8; a file with no `id` field (no stable identity to
mint a permalink from); a file with an empty body (v2's own writer refuses
to create these, but a hand-edited store might contain one).

## basic-memory → v3

Source: a basic-memory vault — a flat-or-nested tree of Markdown entities,
each with `title`/`type`/`tags`/`permalink`/`schema`/`created`/`modified`
frontmatter and free-form custom keys (`research/basic-memory.md` §1).

| basic-memory field | v3 destination | Notes |
|---|---|---|
| `title` | v3 `title` (or the sanitized fallback) | — |
| `type` (default `note`) | v3 `type`, unchanged | Same taxonomy default. |
| `tags`, `schema` | copied through unchanged | Same key names in both formats. |
| `permalink` | becomes an alias; v3 mints its own (deterministic, from the old value) | Format spec §11: "permalinks are regenerated with an alias to the old value." |
| any other custom key | preserved verbatim | Same §2 "unknown keys" rule on both sides. |
| `created`, `modified` | `import.source_created` / `import.source_modified` | v3's own `created`/`modified` are engine-maintained, stamped at import time. |
| `permalink`, file path, `title`, text | `import.source_permalink`, `.source_path`, `.source_title`, `.content_digest` | What a re-run recognises the note by and tells a change from ([above](#recognising-v2-and-basic-memory-notes-1285)). |

Body grammar is close enough between the two formats (both are
`- [category] text #tags (context)` for observations, `- rel_type
[[Target]] (context)` for relations) that most lines need no rewriting at
all. Two specific gaps are bridged:

- basic-memory treats a **bare bullet with no `[category]`** as an implicit
  `Note`-category observation; v3's explicit-only rule (format spec §5.1)
  would otherwise silently downgrade the same line to inert prose. The
  importer rewrites it to `- [note] <text>` instead — matching format spec
  §11's "their implicit `Note`-category observations import as `[note]`
  observations."
- a basic-memory relation line carrying prose *after* the wikilink (basic-
  memory tolerates this; v3's stricter §5.2 grammar does not) is left
  untouched — it parses as plain prose with an implicit `links_to`, which is
  exactly "their relation lines with prose tails import as prose."

Left alone entirely: bullets already carrying an explicit `[category]`
(including checkbox task markers, which both formats already exclude —
format spec E1), bullets that already match v3's relation grammar, bare
`[[Target]]` wikilink bullets (already an explicit `links_to` on both
sides), and anything inside a fenced code block or a blockquote.

**Unmappable** (reported with a reason, nothing written): a non-Markdown
file (basic-memory indexes attachments as opaque entities; v3 import does
not ingest attachments in v1); a file whose frontmatter fence is present but
unparseable YAML; a file that cannot be decoded as UTF-8.

**From a running server** (issue #1301): the hub reads every project,
folder by folder, over basic-memory's own read tools and gets each file as
it is on disk, so the notes, their identity and the report are those of an
import of the folder. With several projects, each project's name is the top
folder. The modification time of a file is not handed over; `created` and
`modified` in the frontmatter are. Checked on 2026-12-27 against
basic-memory 0.22.0, 0.24.1 and 1.1.0: every note byte-identical to the
folder, and importing a zip of it afterwards creates nothing.

## Markdown memories from other tools (#740)

Most memories people bring along are Markdown files on disk, each tool with
its own dialect: folder layout, link syntax, metadata syntax, entry
delimiters, timestamps. One generic Markdown importer
(`importers/markdown.py`) does what they share; a **profile** per tool (one
registered source, `importers/<tool>_source.py`) knows its tool's layout and
dialect. Every format rule comes from the tool's own documentation or source
code, named in the profile's module docstring and in its fixture's
`README.md`; the tools' code is read as a format reference only, nothing of
it is copied or vendored.

### What every profile does

- **Where notes land**: `imported/<source>/<folders>/<slug>-<digest>`, the
  folders and slug from the source path (tool-specific parts such as the
  time prefix of Codex's rollout summaries or Dendron's dotted names
  cleaned up), the digest from the full source path, so two files never
  collide and a re-run proposes the same permalinks. A file split into several notes (Hermes entries,
  Codex threads, MemPalace drawers, Gemini's saved facts) gives each part a
  key of its own, recorded as `import.source_key`. Addresses are written in
  Latin letters: a file name without any (`会議.md`) gives `entry-<digest>`, a
  folder `folder-<mark>`. The note keeps the name as its title, and is found
  and linked by it.
- **Frontmatter**: `title`, `tags`/`tag`, `aliases`/`alias` and a `type`
  palaia knows (format spec §6) are read; any other `type` is kept as
  `import.source_type`. Keys palaia gives a meaning of its own —
  `permalink`, `origin`, `scope`, `status`, `capture_id`, `schema` — move
  to `import.source_<key>` and are never applied (a source's
  `scope: private` does not change who sees the note). Every other key is
  kept verbatim (format spec §2); YAML dates in them become ISO 8601
  strings. Frontmatter that cannot be read (broken YAML, a template's
  `{{date}}`, nesting or size over palaia's limits) does not cost a note
  app's note (Obsidian, Foam, Dendron, Joplin, a plain folder): its text is
  imported, a plain `title:` line is used, and the header stays as a `yaml`
  code block at the end. An AI tool's file is reported instead, unless its
  section says otherwise.
- **Dates**: frontmatter `created`/`date` and `updated`/`modified` → the
  tool's own field (Dendron's millisecond timestamps, Codex's `updated_at`,
  MemPalace's `filed_at`) → a date in the file name → the file's mtime,
  normalised to ISO 8601 UTC. The note's `created`/`modified` carry the
  result; `import.created_from`/`updated_from` mark a time taken from the
  file name or mtime, and `import.created_original`/`updated_original`
  keep the source's text when the conversion was ambiguous (a date without
  time or zone).
- **Titles**: as the profile says below, changed where the writer needs it
  as every importer does (top of this page): the daily note `2026-11-20`
  becomes `20 November 2026`, with `2026-11-20` as an alias. An empty
  `title:` counts as none.
- **Links**: a wikilink or Markdown link to another imported note becomes
  `[[<permalink>|<text as shown>]]` (`#heading` and `#^block` kept), an
  embed `![[<permalink>]]`; it resolves by exact permalink (format spec
  §3.2) and in Obsidian too. Markdown links become wikilinks because
  palaia's graph reads wikilinks only (§5). A name two notes share links to
  the one in the linking note's folder. Names compare without regard to how
  an accent is composed (a Mac may store `ü` as two characters). Links to anything that is not
  imported (attachments, pages the export does not have, URLs) stay as
  written; code is never touched; in a table row the shown text is dropped,
  since palaia's link grammar has no `\|`.
- **Inline `#tags`**: the note apps (Obsidian, Logseq, Foam, Dendron, a
  plain folder) count them as tags of the note, so they also go into
  `tags`; they stay in the text.
- **Skipped, with the reason in the report**: files that are not notes
  (attachments and other binaries — v3 import does not take attachments
  yet —, tool files such as canvases or schemas), empty files, an AI tool's
  file with broken YAML frontmatter. Files a profile does not read at all (a tool's settings,
  caches, session logs) are listed as not imported, the files of a hidden
  folder (`.obsidian`, `.trash`) as one line per folder; only version
  control folders (`.git`) and OS clutter (`.DS_Store`) are left out
  silently.
- **Destination**: notes, except MemPalace drawers, which land in the inbox
  as captures. `--as capture` (or `destination: capture`) sends any
  profile's items through the curator instead; `--as note` files MemPalace
  drawers as notes.

**One import or several batches.** The Markdown profiles map their notes
file by file, but some read one file to map another: links are rewritten
only to notes of the same import, Logseq reads `logseq/config.edn` for its
page names and resolves block references within the import, and Letta,
Claude Code and Cline tell memory from other files by their index and core
files. An agent's MCP batch is one import of its own, so across batches a
wikilink stays as written (it still resolves by title or alias), a Markdown
link stays a Markdown link, and a page or memory file may be named or
sorted differently. A note-app vault, or any export larger than one batch,
goes through an import session, the CLI or the dashboard, where the whole
export is one import.

### Auto-detection

`auto` scores every source and takes the single best; a tie is a question
to the user (`AmbiguousSourceError`), never a guess. So is a best source
that reads only some of the files while a note app (Obsidian, Logseq,
Foam, Dendron, Joplin, Joplin JEX, Notion, Bear, Apple Notes, basic-memory)
recognises the folder as its
vault and would import the Markdown notes the best source leaves out.
The levels:

| Source | Recognised by | Score |
|---|---|---|
| `v2` | an entry with an `id` in a `hot/`, `warm/` or `cold/` folder | 100 |
| `zep`, `graphiti` (#742) | the export script's JSON | 100 |
| `supermemory`, `honcho`, `hindsight`, `holographic` (#742) | that system's list answer (Holographic: its memory map) | 100 |
| `openviking` (#742) | an OVPack manifest (`openviking.ovpack`) | 100 |
| `letta-af` | an `.af` agent file; the same JSON under another name | 100; 60 |
| `joplin-jex` | Joplin's item files (`<32 hex digits>.md` with a `type_` line) | 100 |
| `bear` | a TextBundle whose `info.json` is Bear's | 100 |
| `apple-notes` | the export script's JSON files | 100 |
| `mempalace` (#742) | a `mempalace_kg_timeline` result (`.json`/`.jsonl`) | 100 |
| `mem0` (#742) | Mem0's CLI listing or `get_all` result; a bare list of Mem0 records | 100; 50 |
| `openclaw-lancedb` (#742) | a JSON array whose rows carry exactly `id`, `text`, `importance`, `category`, `createdAt` (`openclaw ltm list`) | 90 |
| `openclaw-intents` (#742) | the Gateway's answer to the `intent` tool's list action: intents with `id`, `description`, `triggerKeywords`, `status`, `createdAt` | 90 |
| `claude-ai`, `chatgpt`, `gemini-app` (#741) | a pasted export starting `palaia-export: <app>`; else one text in the strict memory-line shape (all three, so `auto` asks) | 100; 40 |
| `evernote`, `roam` (#743) | an `.enex` file; a Roam JSON export | 100 |
| `notion` (#743) | half the `.md`/`.csv` names or more ending in Notion's 32-hex-digit ID; some | 100; 30 |
| `logseq` | `logseq/config.edn`, or a DB graph's Markdown Mirror | 95 |
| `dendron` | `dendron.yml` or a `*.schema.yml`; else most notes with an `id` and a millisecond `updated` | 94; 54 |
| `mempalace-export` | a room file (`# wing / room` with `## <drawer>` sections) | 93 |
| `codex` | `raw_memories.md` starting `# Raw Memories`, `memory_summary.md`, or a rollout summary starting `thread_id:` | 92 |
| `hermes` | a `§` delimiter line in `MEMORY.md`/`USER.md`; else only those two files in a `memories/` folder | 91; 61 |
| `openclaw` | `SOUL.md` or `IDENTITY.md` next to `MEMORY.md`, `USER.md` or `memory/`; a memory-wiki `WIKI.md`; a Knowledge record (`format: knowledge-record-v1`) | 89 |
| `claude-code` | an auto-memory file with a memory `type` next to its `MEMORY.md` index; else `CLAUDE.md`, `CLAUDE.local.md`, `.claude/rules/` or a bare `memory/MEMORY.md` | 88; 40 |
| `gemini-cli` | `## Gemini Added Memories` in a `GEMINI.md`, or `tmp/<project>/memory/MEMORY.md`; else a `GEMINI.md` or a bare `memory/MEMORY.md` | 87; 40 |
| `letta` | a frontmatter-free `MEMORY.md` index next to files with exactly `name` and `description` (older format: `system/` files with a `description`) | 86 |
| `foam` | `.foam/` or a `.vscode/extensions.json` recommending `foam.foam-vscode` | 84 |
| `joplin` | Joplin's `YYYY-MM-DD HH:mm:ssZ` dates in frontmatter, or links into `../_resources/` | 52 |
| `basic-memory` | half the notes or more with a `permalink`; some | 50; 20 |
| `obsidian` | an `.obsidian/` folder next to notes | 45 |
| `cline` | a Memory Bank core file or Cline rules | 40 |
| `cursor` | a `.mdc` rule or `.cursorrules` | 40 |
| `markdown` | any Markdown file | 10 |

So a basic-memory vault opened in Obsidian is basic-memory, an Obsidian
vault with a few permalinks is Obsidian, a Logseq graph, Foam workspace,
Dendron vault, Joplin or Notion export opened in Obsidian is that tool's,
and an OpenClaw workspace with a `CLAUDE.md` is OpenClaw's. Project
instruction files share one level on purpose: a folder holding `CLAUDE.md`
and `GEMINI.md` (or a Memory Bank and `.cursor/rules/`) is a question, and
so is a bare `memory/MEMORY.md`, which Claude Code and Gemini CLI both
write. That level is below the note apps' own markers, since a notes vault
often holds such a file: an Obsidian or basic-memory vault with a
`CLAUDE.md`, a `GEMINI.md` or a note named `progress.md` is the vault, and
so is one whose notes carry `type: project` or `reference` (Claude Code's
memory types), which count for Claude Code only next to its `MEMORY.md`
index. The markers above the note apps' do not win over a vault by score
alone: a vault that also holds Claude Code's `MEMORY.md` with a typed
memory file, or a `GEMINI.md` with saved memories, next to other notes is
a question, since either tool reads only its own files and would leave the
vault's notes out; a memory folder opened in Obsidian, where every note is
a memory file, is the AI tool's.
`server/tests/importers/test_markdown_profiles.py` pins these cases.

### AI tools

**Paths.** A file's path is its identity in the import (it makes the
permalink), and the AI tools keep files of the same name in several
folders: `~/.claude/CLAUDE.md` and every project's `CLAUDE.md`, one OpenClaw
workspace or Letta agent next to the other. Imported relative to each
folder, two of them share a path, and the second is reported as already
imported and left out. So their files go in with paths from one fixed
folder, the same in every import: the home folder for Claude Code, Gemini
CLI, Cline and Cursor, whose files sit in the user folder and in each
project (`.claude/CLAUDE.md`, `.claude/projects/<project>/memory/…`,
`code/app/CLAUDE.md`, `code/app/.claude/rules/…`; a project outside the
home folder starts with `@root` and then its full path, so `/code/app/CLAUDE.md`
is `@root/code/app/CLAUDE.md` and never meets `~/code/app/CLAUDE.md`; its
title shows `/code/app`), the tool's own
folder for Codex, OpenClaw, Hermes and Letta (`memories/…` from `~/.codex`,
`workspace-ops/MEMORY.md` from `~/.openclaw`). A connected agent sends them
so, in as many batches as it needs, each folder's files in one batch (the
migration guide tells it how). For the CLI or the dashboard, copy them into
one folder under those paths and import that folder, or a zip of the folder
itself (a zip's single top folder is dropped, the paths below it stay).

**Claude Code** (`claude-code`; `~/.claude/` and projects). `CLAUDE.md`,
`.claude/CLAUDE.md`, `CLAUDE.local.md` (also in subfolders) become `rule`
notes titled "Claude Code instructions" (`… for <folder>`, "local"
instructions for `CLAUDE.local.md`); `.claude/rules/**/*.md` become `rule`
notes titled by their first heading, `paths` kept. Auto memory
(`projects/<project>/memory/`): each memory file is a note titled by its
`name` (else its file name); `feedback` memories (how to work) become
`rule`, the other kinds `note`, the kind kept as `memory_type`;
`modified` (top level, or nested under `metadata` as current Claude Code
writes it) is the note's time. `MEMORY.md` becomes "Claude Code memory
index for <project>", its links pointing at the imported memories.
*Lossy*: `@path` imports stay as written (they name project files, not
memory). *Skipped*: other files at the top of a folder that is not an
auto-memory folder; `settings.json`, `commands/`, session logs are not
read.

**OpenAI Codex** (`codex`; `~/.codex/memories/` or `memories_v2/`). One
note per thread of `raw_memories.md` (titled by the memory's
`description`, the header lines as `codex_*` keys, `updated_at` as its
time), one per rollout summary (titled by its heading), one per
`# Task Group:` of `MEMORY.md`, one for `memory_summary.md`. *Lossy*:
these files are generated state without a documented schema; the profile
reads the layout the current source writes. *Skipped*: `skills/` (the
memory agent's procedures); other files are not memory.

**Gemini CLI** (`gemini-cli`; `~/.gemini/` and projects). A `GEMINI.md` is
a `rule` note "Gemini CLI instructions" (`… for <folder>`); its
`## Gemini Added Memories` section (the old `save_memory` tool's facts)
becomes a note of its own, "Gemini added memories", each fact a
`- [memory] …` observation (a fact over several lines on one line; other
text in the section stays in the instructions note). The private project memory
(`tmp/<project>/memory/`) becomes notes, `MEMORY.md` titled "Gemini CLI
project memory". *Lossy*: `@file` imports stay as written; a context file
renamed through `context.fileName` (for example `AGENTS.md`) is not read
— import it with the `markdown` profile.

**Cline** (`cline`; a project). The six Memory Bank core files become
notes titled by their role ("Project brief", "Product context", "Active
context", "System patterns", "Tech context", "Progress"); other files in
`memory-bank/` are notes titled by their heading. `.clinerules/`,
`.cline/rules/` and an old single `.clinerules` file become `rule` notes.
Dates: file mtime (the files carry none). *Skipped*: other project files.

**Cursor** (`cursor`; a project). Each `.cursor/rules/**/*.mdc` rule is a
`rule` note titled by its file name, `description`, `globs`, `alwaysApply`
kept as keys; `.cursorrules` is the `rule` note "Cursor rules". A rule
whose frontmatter YAML rejects (an unquoted `globs: *.ts`, which Cursor
accepts) is read line by line. *Skipped*: `.md` files in `.cursor/rules/`
(Cursor ignores them). Cursor's own Memories feature was removed in 2.1;
nothing else to import.

**OpenClaw** (`openclaw`; `~/.openclaw/`). One import takes everything
OpenClaw keeps as Markdown, with paths from `~/.openclaw`: every agent's
workspace, every memory-wiki vault and every Knowledge vault. Format from
docs.openclaw.ai and openclaw/openclaw at `87c4681` (2026-12-11, release
2026.12.8); the fixture `import-openclaw-home` was made with OpenClaw
2026.12.8 itself (its README says which files are real output).

- *Workspaces.* The default agent's is `workspace/` (a named profile:
  `~/.openclaw-<profile>/workspace`), each other agent's
  `workspace-<agentId>/`, or `<agents.defaults.workspace>/<agentId>` when
  that root is configured; `openclaw agents list --json` names each
  agent's `workspace`. A workspace outside `~/.openclaw` is sent as
  `workspace-<agentId>/…`. `MEMORY.md` becomes "OpenClaw long-term memory
  (<workspace>)", `USER.md` the `person` note "OpenClaw user profile
  (<workspace>)", a personal `users/<profile-id>/USER.md` the `person` note
  "OpenClaw personal user profile <profile-id> (<workspace>)" with
  `import.profile`, each daily note `memory/YYYY-MM-DD[-<slug>].md` (the
  session-memory hook's `YYYY-MM-DD-<slug>.md` too) a note dated by its
  name and titled by its first heading, else its file name.
  Every workspace note carries `import.workspace`; from
  `workspace-<agentId>/` also `import.agent`. A `USER.md` shared through
  `sharedUserDir` (a folder outside any workspace) is sent like a workspace
  (`<folder name>/USER.md`).
- *memory-wiki* (`wiki/main/`, or `wiki/<agentId>/` per agent; `openclaw
  wiki status --agent <id> --json` names `vaultPath`). A folder with the
  `WIKI.md` that `openclaw wiki init` writes is a vault. Its pages in
  `entities/`, `concepts/`, `syntheses/`, `sources/` and the user's
  `inbox.md` become notes with `import.wiki_vault`; the frontmatter (claims,
  evidence, `confidence`, `questions`, …) is kept as written; `ingestedAt`
  and `updatedAt` are the times; an entity with `entityType: person` is a
  `person` note. Links between pages point at the imported notes.
- *Knowledge* (`knowledge/stores/<vaultId>/vault/`, permalinks under
  `imported/openclaw/knowledge/<vaultId>/…`). Every record with
  `lifecycle: active` (page, claim, relationship) becomes a note titled by
  its `title`, its `id` the identity (a renamed file is found again),
  `recorded_at`/`updated_at` the times, a `decision` claim a `decision`
  note, the rest of the frontmatter (evidence, entities, attribution) kept.

*Skipped, with the reason:* `AGENTS.md`, `SOUL.md`, `IDENTITY.md`,
`BOOT.md`, `BOOTSTRAP.md` (persona and instructions), `HEARTBEAT.md`,
`TOOLS.md` (retired), `DREAMS.md` and `memory/dreaming/` (generated
reports), `memory/imports/` (copies of other tools' memory: import those
tools' own files), a `USER.md` that is still OpenClaw's unfilled template;
the wiki's `WIKI.md`, `AGENTS.md`, `log.md`, every `index.md`, `reports/`
and `_views/` (generated), an `inbox.md` as created, and `sources/` pages
with `sourceType: memory-bridge`, `memory-bridge-events` or
`memory-unsafe-local` (copies of the memory files, which come from the
workspace); Knowledge records that are `superseded`, `withdrawn` or
`merged` (their history stays in OpenClaw); other workspace files (working
files, not memory). Hidden folders (`memory/.dreams/`,
`memory/.session-memory/`, `.openclaw-wiki/`, `.git/`) are left out.

*Lost, or not reachable from files:* the quarantine OpenClaw keeps on
`MEMORY.md`, `USER.md` and `users/<id>/USER.md` (memory provenance): it is
a trust record in OpenClaw's database, not in the file, so such a file
imports like any other; `openclaw doctor` lists them (check
`core/doctor/memory-provenance`) for the user to review first. Knowledge's
evidence files (`artifacts/`), journal and Git history; the wiki's compiled
digests (plugin state). Memory held outside Markdown by other plugins: see
"OpenClaw memory plugins" below.

**Hermes Agent** (`hermes`; `~/.hermes/memories/` or a profile's). Each
entry of `MEMORY.md` and `USER.md` — entries end at a line holding only
`§` — becomes one note titled by its first line; duplicates count once, as
in Hermes. An entry's identity is its file plus a hash of its text, so a
re-run after Hermes added entries imports only the new ones. Dates: the
file's mtime (entries carry none).

**Letta** (`letta`; an agent's memory repo
`~/.letta/agents/<id>/memory/`). Each memory file is a note titled by its
`name` (else its label); `human` is a `person` note, `persona` (the
agent's own instructions) a `rule`; `description`, `limit`, `read_only`
kept. Index files become "Letta memory index" notes linking to the
imported memories. *Lossy*: Letta keeps dates only in the repo's git
history, so the times are the files' mtimes. *Skipped*: a file in a folder
without its own `MEMORY.md` index (Letta does not load it); `skills/` is
not read.

**MemPalace export** (`mempalace-export`; the folder `mempalace export`
writes; the knowledge graph is the `mempalace` source, #742). One
inbox capture per drawer: `[entity]` the drawer's first line, `[raw]` its
text, `[source]` its wing, room, source file and filing time, `filed_at` as its time,
drawer id, wing, room and source file in `import`. `--as note` files
drawers as notes under `imported/mempalace-export/<wing>/<room>`. *Skipped*:
`index.md` (counts only).

### Note apps

**Obsidian** (`obsidian`; a vault). One note per `.md` file, titled by its
`title` or file name. Properties as above (`cssclasses` and other keys
kept), nested inline tags, `[[Note|Alias]]`, `[[Note#Heading]]`,
`[[Note#^block]]`, `[[Folder/Note]]`, embeds and URL-encoded Markdown
links all rewritten. Callouts, `%%comments%%` and block ids stay as
written. *Lossy*: embeds of attachments stay as written (attachments are
not imported). *Skipped*: `.canvas` and `.base` files (not notes),
attachments; `.obsidian/` and `.trash/` are not read.

**Logseq** (`logseq`; a file graph). One note per page and journal. A
page's name comes from its file name as `config.edn` says
(`:triple-lowbar`: `Orion___Release plan.md` is `Orion/Release plan`;
otherwise the legacy rule), or its `title::` property; a journal
`journals/2026_11_20.md` is dated by its name and keeps its Logseq title
("Nov 20th, 2026"). Several graphs below one folder are read one by one,
each with its own `config.edn` and links. The
first block's `key:: value` properties become frontmatter (`alias`,
`tags` as above). A block with an `id::` gets a palaia block anchor
(`^` and the uuid's 32 hex digits) instead of the `id::` line, and a
`((uuid))` reference becomes a link to that anchor, shown as the block's
text; one inside code (inline, a fenced block, a block opened by `- ````)
stays as written. `[[Page]]` and `#[[tag]]` references to imported pages become
permalink links. *Lossy*: the outline stays a Markdown list; a reference
to a page the graph has no file for stays as written. *Skipped*: Org-mode
pages, whiteboards, attachments, pages of empty bullets only (a journal
day that was just opened), the `logseq/` folder (`config.edn` is read). A
Logseq DB-version graph imports through its Markdown Mirror
([below](#logseq-db-graphs-markdown-mirror--v3)).

**Foam** (`foam`; a workspace). One note per file, titled by `title`,
else the first heading, else the file name (Foam's own order);
comma-separated `alias` read. The link reference definitions Foam appends
for its wikilinks are dropped (kept, every link would appear twice); a
definition the user wrote for a Markdown reference link stays.
`journal/YYYY-MM-DD.md` is dated by its name.

**Dendron** (`dendron`; a workspace or vault). The dotted name becomes
folders: `project.orion.release.md` lands at
`imported/dendron/<vault>/project/orion/release-…`. `title`, the
millisecond `created`/`updated`, `#tags` with dots; `id`, `desc` and other
keys kept. Alias-left wikilinks `[[shown|note.name]]` and cross-vault
`[[dendron://vault/note]]` are rewritten; a cross-vault link resolves in the
vault it names only (the vault names `dendron.yml` gives, else the vault
folders' names), and one to a vault the import does not hold stays as
written. *Skipped*: `*.schema.yml`; `dendron.yml` (read for the vault names).

**Joplin** (`joplin`; a "Markdown + Front Matter" or "Markdown" export).
Notebook folders stay folders; `title`, `tags`, `created`, `updated` (UTC)
read, `source`, `author`, location, `completed?`, `due` kept. Links to other
exported notes (relative paths) are rewritten. *Lossy*: links into
`_resources/` stay as written; a link to a note outside the export stays
`:/<id>`. *Skipped*: `_resources/` (attachments), HTML notes; `_folder.yml`
(a notebook icon) is not read. A "Markdown" export without frontmatter and
without resources looks like any Markdown folder: name `joplin`
explicitly. A folder with `.obsidian/` is an Obsidian vault, also when its
notes came from Joplin. A JEX or RAW export has its own importer,
[`joplin-jex`](#joplin-jex-and-raw--v3).

A **Notion** export has its own importer, [`notion`](#notion-markdown--csv--v3)
(#743).

**Any Markdown folder** (`markdown`; the fallback). Title from `title`,
else the first heading, else the file name; tags from YAML and inline
`#tags`; dates from frontmatter, a date in the file name, else the mtime;
wikilinks by file name and relative Markdown links rewritten. *Skipped*:
non-Markdown files, empty files.
## MemPalace knowledge graph → v3

Source name `mempalace`. MemPalace keeps its temporal knowledge graph in
SQLite (`knowledge_graph.sqlite3` in the palace, or
`~/.mempalace/knowledge_graph.sqlite3`); `mempalace export` writes the
drawers as Markdown (the Markdown importer's job) and leaves the graph out.
The importer reads what MemPalace's own MCP tool `mempalace_kg_timeline`
returns, never the database file. Format from MemPalace **v3.12.0** (tag
`v3.12.0`): `mempalace/mcp_server/tools_kg.py`, `mempalace/knowledge_graph.py`
(`timeline`), `mempalace/mcp_server/schemas.py`,
`mempalace/mcp_server/protocol.py`. The golden fixtures were produced by
that release (`server/tests/fixtures/import-mempalace/README.md`).

**Getting the export.** Either route gives `.json`/`.jsonl` files; put them
in one folder (or a .zip of it) and nothing else of MemPalace's.

- *An agent connected to MemPalace* calls `mempalace_kg_timeline` without
  `entity`, with `limit` 100 and `offset` 0, 100, 200, … until `offset`
  reaches the `total` in the answer, and saves each answer's text unchanged
  as its own file (`kg-timeline-000.json`, `kg-timeline-100.json`, …).
- *A shell* on the machine with MemPalace runs one stdio session of its MCP
  server (no network listener); the loop asks for up to 10,000 facts, raise
  the `9900` for a bigger graph:

  ```bash
  mkdir -p mempalace-kg
  {
    echo '{"jsonrpc":"2.0","id":0,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"palaia-export","version":"1"}}}'
    for offset in $(seq 0 100 9900); do
      echo "{\"jsonrpc\":\"2.0\",\"id\":$((offset + 1)),\"method\":\"tools/call\",\"params\":{\"name\":\"mempalace_kg_timeline\",\"arguments\":{\"limit\":100,\"offset\":$offset}}}"
    done
  } | python -m mempalace.mcp_server > mempalace-kg/kg-timeline.jsonl
  ```

  `python` is the interpreter MemPalace is installed in; add `--palace
  <path>` after `mempalace.mcp_server` for a palace other than the default.

Then `palaia import mempalace mempalace-kg --vault <root> --dry-run`, and
without `--dry-run` once the counts look right.

| MemPalace (timeline entry) | v3 | Notes |
|---|---|---|
| one fact (`subject`, `predicate`, `object`) | one inbox capture (default) | Machine-extracted, so it waits for the curator (issue #742). `[entity]` is the subject; `[raw]` is `subject predicate object` plus a line saying since when it holds. |
| `valid_to` set (`current: false`) | a capture worded as history | "Valid from … until …; no longer true. History, not a current fact." Never presented as a current fact. |
| `valid_from`, `valid_to`, the three names | `import.valid_from`, `import.valid_to`, `import.subject`/`predicate`/`object`, `import.current` | — |
| `--as note` | one note per subject under `imported/mempalace/` | Current facts become relation lines (`- works_on [[Vega]] (since 2026-03-02)`; a predicate outside `[a-z_]` is quoted, `- "reports-to" [[Kai]]`); a name a link cannot carry (`#`, `|`, brackets, or a date/version token such as `gpt-5.6`) becomes `- [fact] uses_model gpt-5.6 (since …)`; ended facts become `- [history] works_on Orion (2025-06-01 to 2026-03-01)`, never relations. |
| created / modified | the export file's date (file name, else its time) | The timeline records no time a fact was written down; `valid_from` is when it became true, so it stays provenance. |

Identity: subject, predicate, object and validity window, with names in
MemPalace's canonical form (NFC, lower case, whitespace collapsed) — the
same rule `mempalace kg import-legacy` uses. A re-run finds every fact
again; a fact that ended since the last import, or a new fact, is new. A
fact listed on two overlapping pages is imported once. With `--as note` an
entity note is one item: a re-run does not add facts learned since to a
note already imported (import is not a sync; the re-run reports the note as
changed since instead). So a note is written only
when the export holds every fact of its subject — a complete listing of
the whole graph, or of that entity (`entity` set to its name), in which
every entry about that subject can be read (an entry without a subject
counts against every subject of its listing); otherwise the report names
the subject and the fix instead of writing a note that would stay
incomplete for good.

**Lost on the way** (the timeline does not carry them): the triple id,
`confidence`, `source_closet`, `source_file`, `source_drawer_id`,
`extracted_at`, and entity types and properties.

**Reported, not imported:** pages missing from the export (the report
names the positions to fetch); a timeline entry without subject, predicate
or object; an error answer of the server or the tool; any file that is not
a timeline page.

## Mem0 → v3

Source name `mem0`. Mem0 keeps memories in a vector store (open source) or
behind its platform API. The export runs on the user's machine, where the
API key or the store is, and writes what Mem0's own listing returns into
JSON; only those files reach the hub, never a key. Mem0's platform "memory
export" (`/v1/exports/`) reshapes data through a model and is not used.
Format from **mem0ai 2.2.1** (tag `v2.2.1`: `mem0/memory/main.py`
`get_all`, `mem0/client/main.py` `get_all`, `docs/openapi.json` `POST
/v3/memories/`) and **mem0-cli 0.2.13** (commit `50d6f44` on `main`:
`cli/python/src/mem0_cli/commands/memory.py` `cmd_list`,
`cli/python/src/mem0_cli/output.py`). The open-source fixture was produced
by mem0ai 2.2.1 itself (`server/tests/fixtures/import-mem0/README.md`).

**Getting the export.** Put the files in one folder (or a .zip of it).

- *Open source* (`from mem0 import Memory`), with the same config the app
  uses; `top_k` defaults to 20, so pass more than the store holds, and
  `show_expired=True` only if expired memories should be offered too:

  ```python
  import json
  from mem0 import Memory

  m = Memory.from_config(config)  # the config your app uses
  for user in ["alice"]:  # every user_id (or agent_id / run_id) to bring
      result = m.get_all(filters={"user_id": user}, top_k=100000)
      with open(f"mem0-export/{user}.json", "w", encoding="utf-8") as f:
          json.dump(result, f, ensure_ascii=False, indent=2)
  ```

- *Platform*, Python SDK (the key comes from `MEM0_API_KEY` on that
  machine); each page is one file:

  ```python
  import json
  from mem0 import MemoryClient

  client = MemoryClient()
  page = 1
  while True:
      result = client.get_all(filters={"user_id": "alice"}, page=page, page_size=100)
      with open(f"mem0-export/alice-{page:03d}.json", "w", encoding="utf-8") as f:
          json.dump(result, f, ensure_ascii=False, indent=2)
      if not result.get("next"):
          break
      page += 1
  ```

- *Platform*, Mem0 CLI: `mem0 list --user-id alice --page 1 --page-size 100
  --output json > mem0-export/alice-001.json`, then page 2, … until a page
  holds fewer than 100. The CLI keeps only `id`, `memory`, `created_at`,
  `categories` and `expiration_date` of each memory; the SDK route keeps
  more (`updated_at`, `metadata`, the owner ids).

Then `palaia import mem0 mem0-export --vault <root> --dry-run`, and without
`--dry-run` once the counts look right.

| Mem0 record | v3 | Notes |
|---|---|---|
| one memory (`id`, `memory`) | one inbox capture (default); `--as note`: a note under `imported/mem0/users/<user_id>/` (or `agents/`, `apps/`, `runs/`; top level when no owner is named) | Mem0 extracts memories with a model, so they wait for the curator. `[entity]`/title is the memory's first line (cut at 80 characters), `[raw]` the whole memory. |
| `id` | `import.source_key` | The identity: a re-run finds the memory again whatever its position or file. |
| `created_at`, `updated_at` | `created`, `modified` | — |
| `categories` | `tags` (slugified) | Platform and CLI only. |
| `user_id`, `agent_id`, `app_id`, `run_id`/`session_id` | `import.*`, named in `[why]`/`[source]` | The CLI envelope's `scope` fills them for its records. |
| `metadata`, `role`, `actor_id`, `attributed_to`, `immutable`, `synthesized`, `expiration_date`, `replaced_by` | `import.*` | Kept as they are. `hash`, `structured_attributes` (values Mem0 derives itself) are not kept. |
| `replaced_by` set | skipped as superseded | `--option superseded=include` imports it, with "Mem0 replaced this memory with …". |
| `expiration_date` before the export day | skipped as expired | The export day is `--exported-at`, else the file's time. Mem0's own rule: a memory still holds on its expiration day. `--option expired=include` imports it, with "Mem0 expired this memory on …". |

Options (`--option KEY=VALUE` on the command line, `options` in the MCP
tools; the dashboard takes none): `expired` and `superseded`, each `skip`
(default) or `include`; any other value is reported and the default kept.

**Reported, not imported:** a record without `id` or `memory`; a memory
with empty text; a CLI error envelope (with its message); a file that is
not one of the shapes above. A memory that appears in several files (say
one per user and one per run) is imported once.

## Memory services and graph databases: shared rules (#742)

Zep, Graphiti, Supermemory, Honcho and Hindsight keep memory in a database
or behind an API. As for Mem0, an export step runs on the user's machine,
where the key or the database is, and writes JSON files; only those files
reach the hub, never a key. Their sources share these rules
(`importers/api_export.py`):

- every record is a machine-extracted claim, so it lands as an inbox
  capture (`[entity]`/title: the first line, cut at 80 characters; `[raw]`:
  the whole text plus the lines named below); `--as note` writes notes
  under `imported/<source>/<owner>/` instead;
- the record's id in its system is `import.source_key`, so a re-run finds
  it again whatever file or position it comes from, and a record that
  several files carry is imported once;
- a record the system replaced or marked as no longer current is skipped
  as superseded, one whose validity ended before the export day (the day
  of `--exported-at`, else the file's time) as expired; `--option
  superseded=include` and `--option expired=include` bring them, with a
  line that says so. Any other value of these options is reported and the
  default kept. The dashboard takes no options.

## Zep → v3

Source name `zep`. Zep keeps each user's memory as a temporal knowledge
graph behind its API. Format from **zep-cloud 4.2.0** (getzep/zep-python
commit `eb82880`, 2026-11-24: `src/zep_cloud/types/edge.py`, `node.py`,
`observation.py`, `thread_summary.py`, `episode.py`; the listings
`client.graph.{edge,node,observation,thread_summary,episode}.list` page
with an opaque cursor, and iterating the pager reads every page). The
fixture `import-zep` is built from those types (synthetic: a real export
needs a Zep account).

**Getting the export.** On the computer that holds `ZEP_API_KEY`, with
`pip install zep-cloud`, one file per user:

```python
import json
from pathlib import Path

from zep_cloud import Zep

client = Zep()  # reads ZEP_API_KEY
Path("zep-export").mkdir(exist_ok=True)
for user_id in ["alice"]:  # every Zep user to bring
    graph = client.user.lookup(user_id=user_id).graph_uuid
    export = {"zep_export": 1, "user_id": user_id, "graph_uuid": graph}
    for kind, lister in {
        "edges": client.graph.edge.list,
        "nodes": client.graph.node.list,
        "observations": client.graph.observation.list,
        "thread_summaries": client.graph.thread_summary.list,
        "episodes": client.graph.episode.list,
    }.items():
        export[kind] = [item.dict() for item in lister(graph, page_size=100)]
    with open(f"zep-export/{user_id}.json", "w", encoding="utf-8") as f:
        json.dump(export, f, ensure_ascii=False, indent=2)
```

For a graph that belongs to no user, set `graph` to the graph's UUID and
`user_id` to a name for it. Then `palaia import zep zep-export --vault
<root> --dry-run`.

| Zep record | v3 | Notes |
|---|---|---|
| edge (`fact`) | one capture; `--as note`: `imported/zep/<user>/facts/` | `[raw]` adds `<source> → <RELATION> → <target>` and the validity window ("Holds from … until …"). Tag: the relation, slugified. |
| edge `expired_at` set | skipped as superseded | Zep set it when a newer fact replaced the edge. |
| edge `invalid_at` before the export day | skipped as expired | The fact stopped being true. |
| node, observation with a `summary` | one capture of the summary, titled by `name`; `--as note`: `entities/` | Tags: the labels without `Entity`. A node without a summary is counted in one report line, not imported: its facts name it. |
| thread summary | one capture, "Summary of thread …"; `--as note`: `summaries/` | `last_summarized_at` is its last change. |
| episode | counted in one report line, not imported | The conversations and documents the graph was built from. `--option episodes=include` imports each as a note under `episodes/` (with `--as note` or without). |
| `uuid` | `import.source_key` | |
| `created_at` | `created`; `modified`: `expired_at`, `last_summarized_at`, else `created_at` | |
| `user_id`, `graph_uuid`, relation, both node uuids and names, `valid_at`, `invalid_at`, `expired_at`, `episode_uuids`, `attributes`, `labels` | `import.*` | `score`, `relevance` (search-only values) are not kept. |

**Lost:** hyperedges and document summaries (not listed by the script),
node `degree`.

## Graphiti → v3

Source name `graphiti`. Graphiti is the open-source engine under Zep, a
library over the user's own graph database (Neo4j, FalkorDB, Neptune); it
has no export command. Its read route is the `graphiti.edges` and
`graphiti.nodes` namespaces, whose `get_by_group_ids(group_ids, limit=,
uuid_cursor=)` page a group's records by uuid, newest uuid first. Format
from **graphiti-core 0.32.1** (tag `v0.32.1`, commit `b22ae9e`:
`graphiti_core/edges.py` `EntityEdge`, `graphiti_core/nodes.py`,
`graphiti_core/namespaces/`). The fixtures `import-graphiti*` were written
by graphiti-core 0.32.1 itself (see their README).

**Getting the export.** Where the app runs, with the same connection and
environment the app uses, one file per `group_id`:

```python
import asyncio
import json
from pathlib import Path

from graphiti_core import Graphiti


async def main() -> None:
    graphiti = Graphiti("bolt://localhost:7687", "neo4j", "password")  # connect as your app does
    Path("graphiti-export").mkdir(exist_ok=True)
    for group in ["alice"]:  # every group_id to bring
        export = {"graphiti_export": 1, "group_id": group}
        for kind, namespace in {
            "entity_edges": graphiti.edges.entity,
            "entity_nodes": graphiti.nodes.entity,
            "episodes": graphiti.nodes.episode,
            "communities": graphiti.nodes.community,
        }.items():
            records, cursor = [], None
            while True:
                page = await namespace.get_by_group_ids([group], limit=100, uuid_cursor=cursor)
                records += page
                if len(page) < 100:
                    break
                cursor = page[-1].uuid
            export[kind] = [
                record.model_dump(mode="json", exclude={"name_embedding", "fact_embedding"})
                for record in records
            ]
        with open(f"graphiti-export/{group}.json", "w", encoding="utf-8") as f:
            json.dump(export, f, ensure_ascii=False, indent=2)
    await graphiti.close()


asyncio.run(main())
```

Then `palaia import graphiti graphiti-export --vault <root> --dry-run`.

The mapping is Zep's (same rules, `imported/graphiti/<group_id>/`): an
entity edge is a fact (`expired_at` — "when Graphiti marked the edge as
invalidated" — skips it as superseded, `invalid_at` before the export day
as expired), an entity node or community with a summary is a capture of
that summary, episodic nodes are counted and imported only with
`episodes=include`. Edge names (`source_node_name`) are not part of a
Graphiti edge, so the names come from the file's `entity_nodes`.
`group_id`, `episodes`, `attributes`, `reference_time` are kept under
`import.*`.

**Lost:** saga nodes, embeddings (left out by the script).

## Supermemory → v3

Source name `supermemory`. Supermemory keeps memories behind its API. Its
v3/v4 API is deprecated and **shuts down on 2026-12-31** (Supermemory's own
docs, `apps/docs/api-reference/memories.mdx` at commit `a5026ae`,
2026-12-11), so the export reads the **v5** API only: `POST
/ns/{namespace}/list/memories` (OpenAPI `https://api.supermemory.ai/v5/openapi`,
version 5.0.0, fetched 2026-12-11). Each page is `{"documents": [],
"chunks": [], "memories": [...], "pagination": {..., "nextCursor"}}`. The
fixture is built from that schema (synthetic: a real page needs an
account).

**Getting the export.** On the computer that holds `SUPERMEMORY_API_KEY`,
with Python 3 only, one file per page:

```python
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

key = os.environ["SUPERMEMORY_API_KEY"]
os.makedirs("supermemory-export", exist_ok=True)
for namespace in ["user_alex"]:  # every namespace (container tag) to bring
    cursor, page = None, 1
    while True:
        query = urllib.parse.urlencode({"limit": 100, **({"cursor": cursor} if cursor else {})})
        request = urllib.request.Request(
            f"https://api.supermemory.ai/ns/{namespace}/list/memories?{query}",
            data=b"{}",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.load(response)
        except (urllib.error.URLError, TimeoutError) as error:
            sys.exit(f"Supermemory did not answer page {page} ({error}); run this script again.")
        with open(f"supermemory-export/{namespace}-{page:03d}.json", "w", encoding="utf-8") as f:
            json.dump({"namespace": namespace, **result}, f, ensure_ascii=False, indent=2)
        cursor = result["pagination"].get("nextCursor")
        if not cursor:
            break
        page += 1
```

The script adds `namespace` to each page (the answer does not name it).
To bring forgotten and expired memories too, send
`data=b'{"include": {"forgotten": true}}'` and import with `--option
expired=include`. Then `palaia import supermemory supermemory-export
--vault <root> --dry-run`.

| Supermemory memory | v3 | Notes |
|---|---|---|
| one memory (`id`, `memory`) | one capture; `--as note`: `imported/supermemory/<namespace>/` | |
| `isLatest: false` | skipped as superseded | An older version of a memory chain; the newest version comes in. |
| `isForgotten: true` | skipped as expired | Listed only when the export asked for it. |
| `isInference: true` | imported, with "Supermemory inferred this memory; it was not stated." | |
| `isStatic: true` | tag `profile` | The stable profile section. |
| `system.createdAt`, `system.updatedAt` | `created`, `modified` | |
| `namespace`, `metadata`, `isStatic`, `isInference`, `isLatest`, `isForgotten`, `version` | `import.*` (snake case) | |

**Not imported:** documents and chunks (the sources the memories were
extracted from); the script lists memories only.

## Honcho → v3

Source name `honcho`. Honcho (Plastic Labs; hosted or self-hosted) is a
Hermes Agent memory provider. What it knows about a peer are its
*conclusions* and a *peer card*. Read routes: `POST
/v3/workspaces/{workspace_id}/conclusions/list?page=&size=` (at most 100 a
page) and `GET /v3/workspaces/{workspace_id}/peers/{peer_id}/card?target=`.
Format from Honcho's OpenAPI `docs/v3/openapi.json` (API 3.8.0) at commit
`c67c1eb` (2026-12-11). `honcho conclusion list --json` (honcho-cli 0.7.0)
reads one page only, so the export is a short script. The fixture
`import-honcho` is built from the schema (synthetic). `import-openclaw-honcho`
is real: a self-hosted Honcho (`ghcr.io/plastic-labs/honcho:latest` pulled
2026-12-11, its compose file and settings from the repository at `50cc834`;
Postgres with pgvector, its deriver on a local model through Ollama, no paid
key) filled by OpenClaw's Honcho plugin, exported with the script below. A
peer card Honcho has not written yet exports as `"peer_card": null` and is
reported.

**Getting the export.** Where the key is (cloud), or with the URL of the
self-hosted server; for Hermes, workspace and peers are in `honcho.json`
(`workspace`, `aiPeer`, `peerName`):

```python
import json
import os
import sys
import urllib.error
import urllib.request

base = os.environ.get("HONCHO_URL", "https://api.honcho.dev")  # self-hosted: its URL
key = os.environ.get("HONCHO_API_KEY")  # not needed by a self-hosted Honcho without auth
workspace = "hermes"
cards = [("hermes", "alex")]  # (observer peer, observed peer) for each peer card to bring


def call(method, path, body=None):
    request = urllib.request.Request(
        base + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {key}"} if key else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except (urllib.error.URLError, TimeoutError) as error:
        sys.exit(f"Honcho did not answer {path} ({error}); run this script again.")


os.makedirs(f"honcho-export/{workspace}", exist_ok=True)
page = 1
while True:
    result = call("POST", f"/v3/workspaces/{workspace}/conclusions/list?page={page}&size=100", {})
    with open(f"honcho-export/{workspace}/conclusions-{page:03d}.json", "w", encoding="utf-8") as f:
        json.dump({"workspace": workspace, **result}, f, ensure_ascii=False, indent=2)
    if page >= result.get("pages", 1):
        break
    page += 1
for observer, target in cards:
    card = call("GET", f"/v3/workspaces/{workspace}/peers/{observer}/card?target={target}")
    with open(
        f"honcho-export/{workspace}/card-{observer}-{target}.json", "w", encoding="utf-8"
    ) as f:
        json.dump(
            {"workspace": workspace, "observer": observer, "target": target, **card},
            f,
            ensure_ascii=False,
            indent=2,
        )
```

The script adds `workspace` (and for a card `observer`, `target`) to each
answer. Then `palaia import honcho honcho-export --vault <root> --dry-run`.

| Honcho record | v3 | Notes |
|---|---|---|
| conclusion (`id`, `content`) | one capture; `--as note`: `imported/honcho/<workspace>/<observed peer>/` | Tag: its `level` (`explicit`, `deductive`, `inductive`, `contradiction`). |
| `created_at` | `created`, `modified` | |
| `observer_id`, `observed_id`, `session_id`, `level`, `source_ids`, `source_message_ids`, `times_derived` | `import.*`, observer and observed named in `[why]` | |
| peer card (`peer_card` lines) | one capture "Peer card: <target> (as <observer> sees them)", one line per card line | Key: workspace, observer and target. Times: the file's. |

Honcho deletes the conclusions it drops, so nothing is skipped as
superseded. **Not imported:** messages, sessions, session summaries and
the representation (Honcho composes it from the conclusions).

## Hindsight → v3

Source name `hindsight`. Hindsight (vectorize-io; cloud, or a local
server, also the one Hermes embeds) is a Hermes Agent memory provider that
keeps memory units in a bank. Read route: `GET
/v1/default/banks/{bank_id}/memories/list?limit=&offset=` (`limit` trimmed
to 1000), printed by `hindsight memory list <bank> -o json -l <limit> -s
<offset>` (hindsight-cli 1.3.2). Format from
`hindsight-clients/go/api/openapi.yaml` (API 1.3.2) at commit `fe2a6dd`
(2026-12-11): `ListMemoryUnitsResponse` (`items`, `total`, `limit`,
`offset`) of `MemoryUnitListItem`. The fixture is built from that schema
(synthetic: retaining memories needs a model key).

**Getting the export.** With the Hindsight CLI pointed at the bank's
server (`hindsight configure`; for Hermes, the bank is `bank_id` in
`$HERMES_HOME/hindsight/config.json`, `hermes` by default):

```bash
bank=hermes
mkdir -p "hindsight-export/$bank"
offset=0
while :; do
  file="hindsight-export/$bank/memories-$offset.json"
  hindsight memory list "$bank" -o json -l 1000 -s "$offset" > "$file"
  python3 -c 'import json, sys; sys.exit(len(json.load(open(sys.argv[1]))["items"]) < 1000)' "$file" || break
  offset=$((offset + 1000))
done
```

The answer does not name the bank: the folder `hindsight-export/<bank>/`
does, so keep it. Then `palaia import hindsight hindsight-export --vault
<root> --dry-run`.

| Hindsight memory unit | v3 | Notes |
|---|---|---|
| one unit (`id`, `text`) | one capture; `--as note`: `imported/hindsight/<bank>/` | `[raw]` adds `Context: …` and "Happened from … until …" when known. Tags: `fact_type` (`world`, `experience`, `observation`) and `tags`, slugified. |
| `state: invalidated` | skipped as superseded | With its `invalidation_reason`. |
| `mentioned_at`, else `date` | `created` | |
| `updated_at` | `modified` | |
| `entities`, `context`, `date`, `occurred_start`, `occurred_end`, `document_id`, `chunk_id`, `proof_count`, `metadata`, `state`, `invalidation_reason`, `invalidated_at`, `source_memory_ids` | `import.*` | `consolidated_at`, `edited_at` are not kept. |

**Not imported:** documents, chunks, mental models and directives.

## Letta agent files (`.af`) → v3

Source name `letta-af`. An agent file is Letta's JSON export of one or more
agents (letta-ai/agent-file, commit `78212eb`, 2026-03-24). Current Letta
keeps memory as files (source `letta`); `.af` is the older route and the
way agents are shared. Exported in Letta's ADE (Export) or with the SDK's
`client.agents.export_file(agent_id=…)`. Two schemas are read:
`AgentFileSchema` (`agents` with `block_ids`, top-level `blocks`, every
example since agent-file `6b406bf`, 2025-10-31; block ids are local to the
file and blocks carry no times) and the older `AgentSchema` (`core_memory`
blocks with `created_at`/`updated_at`, agent-file `11b649a`). A file that
holds the JSON as a JSON string (as some published ones do) is read
through. The fixture `import-letta-af` holds two real files from
agent-file.

| Agent file | v3 | Notes |
|---|---|---|
| memory block (`label`, `value`) | one note `imported/letta-af/<agent>/<label>.md`, titled `<agent>: <label>`; `--as capture`: an inbox capture | `human` is a `person` note, `persona` a `rule`, others `note` (as for `letta`). |
| agent `name` + block `label` | `import.source_key` | Block ids change with every export, so they are not the identity. |
| block `created_at`/`updated_at` (old schema); else the file's `created_at` | `created`, `modified` | |
| `description`, `limit`, `read_only`, `metadata` | `import.*` | |
| a block no agent lists | under the agent "shared blocks" | |
| messages | one report line per agent, not imported | Chat history is not memory. |

**Not imported:** system prompt, tools, tool rules, model settings,
sources and files.

## OpenViking → v3

Source name `openviking`. OpenViking (volcengine; AGPL-3.0, self-hosted) is
a context database and a Hermes Agent memory provider. It keeps the
memories it extracts as Markdown files under
`viking://user/<user>/memories/`: `profile.md`, `preferences/<user>/<topic>.md`,
`entities/<category>/<name>.md`, `events/<y>/<m>/<d>/<event>.md`, `cases/`,
`experiences/`, `trajectories/`, `tools/`, `skills/`; a peer's under
`viking://user/<user>/peers/<peer>/memories/`
(`docs/en/api/16-memory.md` and the templates in
`openviking/system_assets/memory/memory_templates/builtin/`). Each file ends
in a `<!-- MEMORY_FIELDS {json} -->` comment holding its fields
(`openviking/session/memory/utils/memory_fields.py`,
`memory_file_utils.py`). The way out is an OVPack v3 package: a zip with one
root folder, `files/` (the files under their paths, plus generated
`.abstract.md`/`.overview.md` per folder) and `_ovpack/` (`manifest.json`
with `kind: openviking.ovpack` and `root.uri`, `index_records.jsonl`)
(`docs/en/guides/09-ovpack.md`). All read at commit `435740b` (2026-12-11);
no OpenViking code is used. The fixture `import-openviking` is built from
these (synthetic: extracting memories needs OpenViking's extraction and
embedding models).

**Getting the export.** With the `ov` CLI pointed at the server (for
Hermes, the OpenViking the provider uses), one package per user:

```bash
ov export viking://user/alice/memories ./alice-memories.ovpack
```

Then `palaia import openviking alice-memories.ovpack --vault <root>
--dry-run` (the CLI and the dashboard read the zip as it is, the import
tools its unzipped files).

| OpenViking | v3 | Notes |
|---|---|---|
| one memory file | one capture; `--as note`: `imported/openviking/<user>/<folders>/` | Text: the file without its fields comment. |
| `profile.md` | "Profile of <user>" | |
| preference (`user`, `topic`) | "Preference of <user>: <topic>" | |
| entity (`category`, `name`) | titled by `name` | |
| event (`event_name`, `summary`) | titled by `summary`, else `event_name` | The body keeps its `ChatLog` lines. `created`: the day in its path. |
| other types (`cases`, `experiences`, ...) | titled by `name`, else the file name | |
| link to another memory file (`[text](<path relative to the file>)` or `[text](viking://…)`, as OpenViking writes it) | `[[<permalink>\|text]]` | Points at the item that file becomes, capture or note. A link to anything the import does not bring (`soul.md`, another user's memories) and a link in code stay as written. |
| file URI (`root.uri` + path) | `import.source_key`, `import.uri` | |
| fields (`version`, `links`, `ranges`, ...) | `import.*` | |
| `created_at`, `updated_at` fields, if present | `created`, `modified` | Otherwise the file's time in the zip: a package carries no other. |

**Not imported:** the generated folder summaries (counted in one report
line), `soul.md` and `identity.md` (the agent's instructions), content
outside `memories/` (sessions, resources), the package metadata,
embeddings. **Lost:** creation and change times, which the package does
not carry.

## Holographic → v3

Source name `holographic`. Holographic (itpartypattaya/hermes-plugin-holographic,
MIT) is a Hermes Agent memory provider: a local SQLite fact store,
`$HERMES_HOME/memory_store.db` for a profile, with versions, trust scores
and the names a fact links. Its read-only way out is the memory map
(`docs/memory-map.md` and `memory_map.py` at commit `0516b88`, 2026-12-11,
plugin 0.50.2; the doc marks it experimental, `schema_version` 1). The
fixture `import-holographic` is the map of a store the plugin itself wrote
(see its README).

**Getting the export.** Where Hermes runs, with Hermes' own Python, one
file per profile (the map names the store only as `memory_store.db`, so
the file name says whose it is):

```bash
mkdir -p holographic-export
python "$HERMES_HOME/plugins/holographic/memory_map.py" --store "$HERMES_HOME/memory_store.db" --max-facts 0 --max-entities 0 --json > holographic-export/default.json
```

For another profile, its `memory_store.db` under `~/.hermes/profiles/<name>/`
into `holographic-export/<name>.json`. Then `palaia import holographic
holographic-export --vault <root> --dry-run`.

| Holographic memory map | v3 | Notes |
|---|---|---|
| fact (`FACTS[]`: `id`, `text`) | one capture; `--as note`: `imported/holographic/<file name>/` | `[raw]` adds its days ("Holds from … until …"), the names it links (`ents` resolved through `ENT`), "inferred" when `origin` says so, and the facts Holographic sees it contradict (`CONFLICTS`). Tag: `cat`. |
| file name + `id` | `import.source_key` (`<file name>/<id>`) | |
| `first`, `rec` | `created`, `modified` | Days only. |
| `status: ended`, `to` before the export day | skipped as expired | `expired=include` brings it. |
| a `changed` version's text | skipped as superseded | `superseded=include` brings it as its own entry (`<file name>/<id>/v<seq>`). |
| `cat`, `origin`, `trust`, `trust_level`, `from`, `to`, `via`, `chat`, `by`, `conf`, `recalls`, `helpful`, `weak`, merged ids | `import.*` | |

**Not imported:** names (`ENT`) on their own, corrected versions (they never
held and have no text), forgotten facts (`TOMBS`: number and day only) and
facts its screen keeps out of answers (`HIDDEN`: no text), each reported;
pending questions, the week's feed and the nightly review's files. A map
cut by the default size limit (`SNAP.limits`) is reported with the fix.

## OpenClaw LanceDB memory → v3

Source name `openclaw-lancedb`. OpenClaw's `memory-lancedb` plugin (npm
`@openclaw/memory-lancedb`; source `extensions/memory-lancedb` in
openclaw/openclaw at `87c4681`, release 2026.12.8) keeps memories in one
LanceDB table `memories` under `~/.openclaw/memory/lancedb` (the state
directory's `memory/lancedb`, or the plugin's `dbPath`, which may be S3
storage), one row per memory with `id`, `text`, `vector`, `importance`,
`category`, `createdAt` (epoch milliseconds) and the owning `agentId`. The
table is binary and needs the plugin to read; the export runs on the
user's machine with OpenClaw's own CLI, so neither the store nor an
embedding key reaches the hub. The fixture `import-openclaw-lancedb` is the
real output of OpenClaw 2026.12.8 (its README says how it was made).

**Getting the export.** `openclaw config get plugins.slots.memory` says
`memory-lancedb` when the plugin is the active memory (its rows stay after
a switch back, and `openclaw ltm` works as long as the plugin is
installed). `openclaw agents list --json` lists the agents; then, for each
agent id:

```bash
mkdir -p openclaw-ltm
openclaw ltm list --agent main > openclaw-ltm/main.json
```

`ltm list` without `--limit` prints every memory of that agent as a JSON
array on stdout (logs go to stderr). The file name is the agent: the
listing does not repeat it. `--agent` is required as soon as several agents
are configured; without it, or when the store cannot be opened, the CLI
prints `{"ok": false, "error": {…}}`, which the import reports with its
message. An agent id OpenClaw does not know lists `[]`.

Then `palaia import openclaw-lancedb openclaw-ltm --vault <root> --dry-run`,
and without `--dry-run` once the counts look right.

| LanceDB row | v3 | Notes |
|---|---|---|
| one memory (`id`, `text`) | one inbox capture (default); `--as note`: a note under `imported/openclaw-lancedb/agents/<agentId>/` | The plugin captures memories automatically or on the agent's `memory_store`, so they wait for the curator. Title: the first line (cut at 80 characters); `[raw]` the whole text. |
| `id` | `import.source_key` | The identity: a re-run, a renamed file or the same row in two files finds it again. |
| `createdAt` | `created`, `modified` | Epoch milliseconds; the plugin never changes a row, so there is no other time. |
| `category` | `import.category`, and a tag | `preference`, `fact`, `decision`, `entity`, `other`. |
| `importance` | `import.importance` | 0–1, as stored. |
| the agent | `import.agent`, named in `[why]`/`[source]` | From the file name; `--option agent=<id>` sets it when the name does not. |
| `vector` | — | Not exported; palaia embeds the text itself. |

**Reported, not imported:** a CLI error (with its message); an empty
listing; a row without `id` or `text`, or with empty text; a file that is
no `ltm list` output. Rows from before per-agent ownership are listed only
after `openclaw doctor --fix` assigned them to the default agent (the
plugin refuses to read them before). Old rows the plugin's doctor flags as
holding chat envelope text (`memory-lancedb-legacy-envelope-rows`) import
as they are; `openclaw doctor --fix` removes them first if wanted.

### OpenClaw memory plugins

Checked against openclaw/openclaw at `87c4681` and the plugins' docs
(docs.openclaw.ai/concepts/memory, /plugins/*), 2026-12-11:

| Plugin | Where its content is | Route |
|---|---|---|
| `memory-core` (default) | Workspace Markdown; SQLite holds only the search index and dreaming state derived from it | `openclaw` |
| `memory-wiki` (bundled) | A Markdown vault, `~/.openclaw/wiki/…` | `openclaw` |
| `knowledge` (bundled) | A Markdown vault per store, `~/.openclaw/knowledge/stores/<vaultId>/vault/`; journal and history in `state.sqlite` | `openclaw` (active records; history stays) |
| `memory-lancedb` (npm) | LanceDB table | `openclaw-lancedb` |
| Honcho (npm `@honcho-ai/openclaw-honcho`, 1.8.0) | A Honcho server (hosted or self-hosted): workspace `workspaceId` (default `openclaw`), the owner peer `peerName` (default `owner`), one peer per agent, `agent-<agentId>` (an older install's default agent: `openclaw`), mapped in the workspace metadata `agentPeerMap` | `honcho` (see [Honcho](#honcho--v3)) with those values; `openclaw honcho status` names the workspace and each agent's peer. Run end to end on 2026-12-11: OpenClaw 2026.12.8 uploaded `USER.md` and `MEMORY.md` with `openclaw honcho setup` to a self-hosted Honcho (`ghcr.io/plastic-labs/honcho:latest` as pulled that day) whose deriver ran on a local model, and the Honcho export script with workspace `openclaw` and card `("agent-main", "owner")` gave the fixture `import-openclaw-honcho`. |
| Standing intents (core) | The agent's `openclaw-agent.sqlite`, table `standing_intents`; no CLI command, the owner-only `intent` tool lists them | `openclaw-intents` (see [OpenClaw standing intents](#openclaw-standing-intents--v3)) |
| `active-memory` | Nothing of its own (a recall sub-agent) | — |
| `logbook` | Screen frames and a timeline in SQLite (a work journal, not memory) | Not imported. |

## OpenClaw standing intents → v3

Source name `openclaw-intents`. A standing intent is an event-conditioned
instruction ("when someone mentions the launch checklist, remind me to
confirm the rollback owner"). OpenClaw's bundled `memory-core` keeps them in
each agent's `agents/<agentId>/agent/openclaw-agent.sqlite`, table
`standing_intents`, and nowhere else: no Markdown, no sidecar file
(docs.openclaw.ai/concepts/standing-intents; openclaw/openclaw
`extensions/memory-core/src/standing-intents*.ts` at `6347a17`, 2026-12-11).
There is no CLI command for them. The owner-only `intent` tool lists them,
and the Gateway's documented Tools invoke API
(docs.openclaw.ai/gateway/tools-invoke-http-api) runs it without a model.
Shared-secret auth admits the caller as the owner; `openclaw gateway call
tools.invoke` does not (it answered "Tool not available: intent" in the
test), so the export uses HTTP on the user's machine, once per agent:

```bash
mkdir -p openclaw-intents
token="${OPENCLAW_GATEWAY_TOKEN:-$(node -p 'require(require("os").homedir() + "/.openclaw/openclaw.json").gateway?.auth?.token ?? ""')}"
for agent in main; do
  printf 'Authorization: Bearer %s\n' "$token" |
    curl -sS --connect-timeout 10 --max-time 120 -X POST \
      "http://127.0.0.1:${OPENCLAW_GATEWAY_PORT:-18789}/tools/invoke" \
      -H @- -H "Content-Type: application/json" \
      -d "{\"tool\": \"intent\", \"args\": {\"action\": \"list\"}, \"agentId\": \"$agent\"}" \
      > "openclaw-intents/$agent.json" ||
    { echo "export of agent $agent failed: start the Gateway, then run these lines again" >&2; break; }
done
```

The answer is `{"ok": true, "result": {"content": [{"type": "text", "text":
"<the listing as JSON>"}], "details": {"intents": [...]}}}`. Errors come as
`{"ok": false, "error": {"type": "invalid_request", "message": "Unknown agent
id \"…\""}}` or `{"error": {"message": "Unauthorized", …}}` and are
reported with their message. The fixture `import-openclaw-intents` is that
answer from OpenClaw 2026.12.8 for two agents; its intents were created
through the plugin's own `intent` tool executor with a channel and sender
identity (creating one needs an authenticated channel turn, which needs a
model and a messaging account).

| Intent field | v3 | Notes |
|---|---|---|
| one intent with status `pending`, `armed` or `fired` | one inbox capture (default); `--as note`: a note under `imported/openclaw-intents/agents/<agentId>/` | Title: the description's first line. Body: the description, "When: …" (the trigger keywords), "Where: …" (its channel, one conversation, or anywhere), "Limits: …" (fire budget and count, cooldown, expiry). Tag `standing-intent`. |
| `id` | `import.source_key` | The identity: a re-run or a renamed file finds it again. |
| `createdAt` | `created`, `modified` | Epoch milliseconds. |
| `triggerKeywords` | `import.triggers` | As listed. |
| `status`, `scope`, `expiresAt` | `import.status`, `import.scope`, `import.expires` | |
| the agent | `import.agent` | From the file name; `--option agent=<id>` sets it. |
| `channelScope`, `senderScope`, `creatorSender`, `sourceSessionId`, `lastFiredAt`, `triggerEmbedding` | — | Channel and sender identities of the user's messaging accounts: they mean nothing outside that OpenClaw. |

**Reported, not imported:** an intent that is `done`, `cancelled` or
`expired` (it no longer acts); one without `id` or description; a Gateway
error (with its message); an empty listing; a file that is no such answer.
palaia does not fire intents: they arrive as entries for the curator, who
files them where the user keeps such rules.

## Chat apps: claude.ai, ChatGPT, Gemini app → v3

Sources `claude-ai`, `chatgpt` and `gemini-app` (`importers/chat_memory.py`,
issue #741). These apps keep a memory of their user but give no file palaia
can read. The way out is an **export prompt**: the user pastes it into a new
chat in the app, and the app writes its memory out as one code block in a
fixed line format. The answer, pasted as text, is the import's one source
item. Each memory becomes an **inbox capture** (format spec §7), not a
finished note: these are unreviewed claims about the user, often terse or
outdated, and the curator files, merges or drops them.

### What each app offers (checked 2026-12-08)

| App | Official way to see the memory | Official file export | palaia route |
|---|---|---|---|
| claude.ai | Settings > Your Claude > "Manage" next to Your memory (older layout: Settings > Memory): the memory as topics, each readable, editable, deletable. Each project has its own memory. Anthropic's help also suggests asking Claude "Write out your memories of me verbatim, exactly as they appear in your memory." | Settings > Privacy > Export data. Anthropic's help says the saved memory is included in data exports; the layout of that file is not documented, and palaia does not read it. | the `claude-ai` prompt, once in a chat outside any project and once in a chat inside each project whose memory should come along |
| ChatGPT | Settings > Personalization > Memory: saved memories (the legacy list) and the memory summary (improved memory), to view, correct or delete. | Settings > Data controls > Export data: the help names chat history "and other relevant account data", not memories. Whether memories are in it is unverified. | the `chatgpt` prompt. The export itself (`chat.html` beside `conversations.json`) is refused with a message that names this way. |
| Gemini app | Settings > Personal Intelligence > Instructions for Gemini: your instructions, to view, edit or delete. For facts Gemini remembers from chats the help describes no list, only corrections in chat. | Google Takeout: "Gemini" holds Gems, My Activity > "Gemini Apps" holds chats. Memory and instructions are not named; whether they are in it is unverified. | the `gemini-app` prompt |
| GitHub Copilot memory | Copilot settings > Memory: user-level preferences to view and delete. | None, and no API. | **No way out**: palaia cannot import it. |
| Windsurf / Devin Desktop memories | Cascade's Customizations panel: memories to view and edit, per workspace. | None described. (Windsurf *rules* are Markdown files on disk: a Markdown folder import.) | **No way out** for memories. |

Sources: [claude.ai memory import and export](https://support.claude.com/en/articles/12123587),
[claude.ai memory and chat search](https://support.claude.com/en/articles/11817273),
[claude.ai data export](https://support.claude.com/en/articles/9450526),
[ChatGPT memory](https://help.openai.com/en/articles/8590148),
[ChatGPT data export](https://help.openai.com/en/articles/7260999),
[Gemini memory and instructions](https://support.google.com/gemini/answer/16598625),
[Gemini data download](https://support.google.com/gemini/answer/16920332),
[Copilot memory](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/copilot-memory/manage-for-yourself),
[Windsurf memories](https://docs.devin.ai/windsurf/plugins/cascade/memories).

**Unverified**: the prompts below have not been run against real claude.ai,
ChatGPT or Gemini accounts yet. The test exports follow the format the
prompts ask for, plus the deviations chat apps are known to make; the
parser reads both.

### The export prompts

Paste the prompt for the app into a new chat there, then import the answer,
all of it or only the code block, one of the [ways to run an
import](#ways-to-run-an-import):

- *a connected AI tool* sends it as one file of a batch,
  `files: [{"path": "chatgpt-memory.txt", "text": <the answer>}]`, to
  `import_preview` and, with the user's go, `import_apply`;
- *the dashboard* takes it as a `.txt` file, on its own or in a zip
  (Memories › Import);
- *the CLI* reads it from a `.txt` file in an empty folder: `palaia import
  chatgpt <folder> --vault <root> --dry-run`, then again without
  `--dry-run`.

With source `auto`, palaia recognises the app by the block's first line,
`palaia-export: <app>`; without that line the three sources match equally
and the import asks which app the text came from. The prompts are served
by the sources themselves (`ChatMemorySource.export_prompt`); a test keeps
this page in step with them.

claude.ai (`claude-ai`):

```text
I'm moving my memory to palaia and need a complete export. Write out every memory you have about me verbatim, exactly as it appears in your memory, topic by topic, including the lines kept under a History heading, plus every instruction I have given you about how to respond. Preserve my words verbatim where possible. Do not summarize, merge or leave out any entry.

Output everything in one single code block, in exactly this format:

palaia-export: claude-ai
## Category
[YYYY-MM-DD] - memory

Rules for the code block:
- The first line is exactly "palaia-export: claude-ai".
- Use the name of each memory topic as a heading on its own line starting with "## ". Put the lines a topic keeps under History below a line "### History" under that topic.
- One memory per line. Never wrap a memory onto a second line, never nest lists, no blank lines between memories.
- Start each memory line with the date it was saved, in square brackets as YYYY-MM-DD, or [unknown] when you do not know it, then " - ", then the memory.
- Keep every memory in the language it was saved in.

After the code block, say whether this is the complete set or whether any entries remain.
```

ChatGPT (`chatgpt`):

```text
I'm moving my memory to palaia and need a complete export. List every saved memory you have stored about me, everything you have learned about me from past conversations, and my custom instructions. Preserve my words verbatim where possible. Do not summarize, merge or leave out any entry.

Output everything in one single code block, in exactly this format:

palaia-export: chatgpt
## Category
[YYYY-MM-DD] - memory

Rules for the code block:
- The first line is exactly "palaia-export: chatgpt".
- Group the memories under these headings, each on its own line starting with "## ": Instructions (how I want you to respond: tone, format, style, "always do X", "never do Y"), Personal details (name, location, job, family, interests), Projects and goals (including recurring topics), Tools and languages (including frameworks), Preferences and corrections (what I corrected in your behaviour), Other. Leave out a heading that has nothing under it.
- One memory per line. Never wrap a memory onto a second line, never nest lists, no blank lines between memories.
- Start each memory line with the date it was saved, in square brackets as YYYY-MM-DD, or [unknown] when you do not know it, then " - ", then the memory.
- Keep every memory in the language it was saved in.

After the code block, say whether this is the complete set or whether any entries remain.
```

Gemini app (`gemini-app`):

```text
I'm moving my memory to palaia and need a complete export. List everything you remember about me: every fact I asked you to remember or you learned from our past chats, and all of my instructions for Gemini. Preserve my words verbatim where possible. Do not summarize, merge or leave out any entry.

Output everything in one single code block, in exactly this format:

palaia-export: gemini-app
## Category
[YYYY-MM-DD] - memory

Rules for the code block:
- The first line is exactly "palaia-export: gemini-app".
- Group the memories under these headings, each on its own line starting with "## ": Instructions (how I want you to respond: tone, format, style, "always do X", "never do Y"), Personal details (name, location, job, family, interests), Projects and goals (including recurring topics), Tools and languages (including frameworks), Preferences and corrections (what I corrected in your behaviour), Other. Leave out a heading that has nothing under it.
- One memory per line. Never wrap a memory onto a second line, never nest lists, no blank lines between memories.
- Start each memory line with the date it was saved, in square brackets as YYYY-MM-DD, or [unknown] when you do not know it, then " - ", then the memory.
- Keep every memory in the language it was saved in.

After the code block, say whether this is the complete set or whether any entries remain.
```

### Mapping

| Export | v3 destination | Notes |
|---|---|---|
| one memory line | one capture at `inbox/<app>-<slug>-<digest>`: `type: capture`, `status: uncurated`, `inbox` tag, `capture_id` | `--as note` (or `destination: note`) files it as a note at `imported/<app>/<heading slugs>/<slug>-<digest>` instead. |
| the memory's text | title and `[entity]` | At most 80 characters, cut at a word with `...`. |
| the original line | `[raw]`, verbatim | Continuation lines follow, indented. A misread date or heading never loses text. |
| the app | `import.source`, the permalink prefix, `[why]`, `[source]` | |
| the headings above the line | `import.category` (`Work / History`), named in `[why]` | |
| the line number | `import.line`, named in `[source]` | |
| the date | `created` and `modified` | The app names one date, so both get it. A bare date is read as midnight UTC, the date as written kept in `import.created_original`. A date in another form (`14.03.2025`, `March 14, 2025`) keeps the app's text in `import.saved`; an unreadable one (`Q3 2025`) goes to `import.unparsed_times`. Without a date: the file's time (`import.created_from: mtime`), else the import time. |
| `--exported-at` | `import.exported`, named in `[source]` | |
| identity | `import.source_key`: a digest of the memory's wording | Case, spacing, emphasis and trailing punctuation do not count. The same answer imported again, under any file name, or exported again with other dates or headings, is reported as already imported; a capture the curator has filed and deleted is not brought back. |

### What the parser reads

**Strictly**: the prompts' format. The header `palaia-export: <app>`, `## `
and `### ` headings, and memory lines `[YYYY-MM-DD] - memory` or
`[unknown] - memory`.

**Besides**, because chat apps deviate:

- *Code blocks*: when the text has one, only lines inside a block can be
  memories; an unclosed block runs to the end. Without a block every line
  counts.
- *Remarks*: lines outside the code block, and without a block the lines
  before the first and after the last list item or dated line that open
  like an app's remark ("Here's everything…", "Let me know if you'd like
  me to…", "Das ist alles…"). In the middle of an export a line is a memory,
  whatever its first words.
- *Headings*: `#` to `######`, a line that is bold as a whole, a short line
  ending in a colon (up to 6 words). Nested headings form a path.
- *Memory lines*: plain lines; bullets `-`, `*`, `+`, `•`, `–`; numbers `1.`,
  `1)`, `(1)`; checkboxes `[ ]`, `[x]`. A list item ending in a colon with
  indented items below heads those items. An indented line right below a
  memory continues it.
- *Dates*, in `[…]`, `(…)`, `**…**` or bare before ` - `, `:` or `|`: ISO
  dates and times, `2025-03`, `2025`, `14.03.2025`, `14. März 2025`, `March
  14, 2025`, `14 March 2025`, `Mar 2025`, `3/14/2025` (day and month told
  apart only when one is over 12). `unknown`, `unbekannt`, `n/a` or the
  prompt's own placeholder mean no date. A bracketed word that is no date,
  `[Work] - …`, is a heading for that line.
- *Header*: anywhere, in spellings such as `ChatGPT`, `claude.ai`,
  `chatgpt-4o`, `Gemini`.
- *File name*: `.txt`, `.text`, `.md`, `.markdown`, or none (pasted text).

**Unmappable** (reported with the line, its number and the reason; nothing
written): a remark; a line outside the code block; a placeholder for an
empty category (`(none)`, `- Keine`); a question; an introduction ending in
a colon; a heading with no memory under it; a memory repeated in the same
export, compared whole with its continuation lines (the reason names the
line it repeats, on each of its lines); a date without text; an
export whose header names another app (the reason names the source to use);
a text without a single memory line.

**Detection**: a header naming the app scores 100 (only these prompts write
it). Without a header, one text whose lines are at least half, and at least
two, in the strict shape scores 40 for all three sources, so `auto` asks
which app it came from. Several files count only when every one carries
the same app's header; an ordinary folder of notes never matches.

## Evernote (ENEX) → v3

Source: one `.enex` file per exported notebook (or note selection), from
the Evernote desktop app: select a notebook or notes, **Export…**, format
ENEX (Evernote Help, "Export Notes and Notebooks as ENEX or HTML"; up to
100 selected notes or whole notebooks per export). The CLI takes the
`.enex` file itself, a folder of them, or a zip; the notebook is the file
name. Source: `evernote`, module `importers/evernote_source.py`.

| ENEX | v3 destination | Notes |
|---|---|---|
| `<note>` | one note in `imported/evernote/<notebook>/` | Identity: file path, `<created>` and title (plus a counter for exact repeats), so an edited note keeps its permalink and two notes with one title get two. |
| `<title>` | `title` (or the sanitized fallback) | — |
| `<content>` (ENML) | body, converted to Markdown | See below. |
| `<created>`, `<updated>` | `created` / `modified` | `yyyymmddThhmmssZ`, UTC. An unreadable value is kept under `import.unparsed_times`. The file's own time is never used: it is the export time. |
| `<tag>` | `tags` | Spaces become `-`. |
| `<note-attributes>` (author, source-url, latitude, reminder-order, …) | `evernote.<attribute>` frontmatter, plus `evernote.notebook` | Kept as text. |
| `<task>` (Evernote 10 tasks) | `- [ ]` / `- [x]` lines where its task group sits, `(due … UTC)` when set | A task outside any group goes to the end of the note. Reminders, flags and assignees are not kept. |
| `<resource>` (attachments, images) | a line `(attachment not imported: name, type, size)` where the note shows it, or at the end | Each attachment is also reported as not imported, named `<file>#<note>/<attachment>`; it stays in the export and in Evernote. |

ENML conversion (`importers/enml.py`): a small converter on the standard
library's `html.parser`, because no HTML-to-Markdown library is in the
dependency tree and the candidates are GPL (html2text) or bring their own
parser stack (markdownify on BeautifulSoup); ENML is a closed element list.
Lines (`div`), paragraphs, headings, bold/italic/strikethrough (tags or
inline styles), links, lists (nested, numbered with their start),
checklists (`--en-todo` lists and `en-todo` boxes), tables (GitHub tables,
`|` escaped, line breaks as `<br>`), code blocks (`-en-codeblock`, fenced
with a fence longer than any backtick run inside), inline code, highlights
(`==text==`), and horizontal rules are kept. Colours, fonts and sizes are
dropped. The note's text stays text: characters Markdown would read as
syntax are escaped as turndown (the Obsidian importer's converter) does it
(`\*`, `\[`, `\_` outside a word, `\-` or `1\.` at a line start), and so
are `<` before a tag and `&` before an entity, so `&lt;em&gt;` stays the
text `<em>`; code is kept verbatim. A space at the start or end of an
inline element stays (`see<a> link</a>` is `see [link](…)`). An
encrypted block (`en-crypt`) is kept as its hint plus the ciphertext in a
code block: palaia cannot decrypt it. An inline image
(`data:` URL) becomes a line naming it. A note link (`evernote:///view/…`)
becomes `[[permalink|text]]` when exactly one imported note carries that
title (an ENEX file holds no note ids, so the title is the only key);
otherwise it stays as written.

ENEX is XML from a file the user hands in, so it is parsed with the
standard library's expat configured like defusedxml (no defusedxml in the
tree): a document type declaration with an internal subset, any entity
declaration and any external entity are refused before anything is
expanded, so neither an entity-expansion bomb nor an external entity can
run; the `DOCTYPE … SYSTEM "…evernote-export4.dtd"` Evernote writes is
never fetched.

**Unmappable** (reported with a reason): a file that is not well-formed
XML or has no `<en-export>` root; a file with a refused declaration; a
file without notes; every attachment. The CLI and the dashboard read an
`.enex` as a stream (issue #782), one `<note>` at a time with the same
parser settings, so an export of several GB imports with bounded memory:
a first pass reads only each note's title and creation time (for the
duplicate titles), the second maps note by note; an attachment's data is
reduced to its size and MD5 on the way and never held whole. An `.enex`
is taken up to 4 GB (`max_stream_bytes`); an MCP file is limited to 1 MB.

## Roam Research (JSON) → v3

Source: Roam's **Export All → JSON**, a zip with one `<graph>.json`; the
CLI takes the zip, the `.json` file, or a folder holding it. Source:
`roam`, module `importers/roam_source.py`. The shape (pages with `title`,
`uid`, `create-time`/`edit-time` in milliseconds and a tree of blocks with
`string`, `uid`, `heading`, `children`) and the markup rules follow the
Obsidian importer's model and its recorded excerpt of Roam's public Help
graph (sources in the module docstring and the fixture README).

| Roam | v3 destination | Notes |
|---|---|---|
| a page with text | one note in `imported/roam/<graph>/`; a namespace `A/B` becomes folders | Identity: graph file and page `uid`. |
| `create-time`, newest `edit-time` of the page and its blocks | `created` / `modified` | — |
| the block tree | a nested Markdown list, two spaces per level | A block of several lines continues under its bullet; an empty block's children move up a level; a top-level `heading` block is a Markdown heading with its children below it. |
| `[[Page]]`, `#Page`, `#[[Page]]`, `[alias]([[Page]])` | `[[permalink\|Page]]` / `[[permalink\|alias]]` | A page without text is not imported, so links to it stay `[[Page]]`. A bare `#Page` starts the text or follows a space and runs to the next space or punctuation (`/` and `-` belong to it); `#2024` and a CSS class `#.rm-hide` stay as written. |
| `((uid))` block reference | `![[permalink#^uid]]`, an embed of that block, which gets the anchor `^uid` at the end of its line | A uid that is no valid anchor id gets a stable `r<hash>` anchor; a reference to a block of several lines links to its page instead; an unknown uid stays as written. A reference to a block of the same page shows that block too (format spec §5.3). |
| `[alias](((uid)))` | `[[permalink#^uid\|alias]]` | — |
| `{{embed: ((uid))}}`, `{{[[embed]]: [[Page]]}}` | `![[permalink#^uid]]` / `![[permalink]]` | — |
| `{{[[TODO]]}}` / `{{[[DONE]]}}` | `[ ]` / `[x]` | — |
| `attribute:: value` | observation `- [attribute] value` | Only when the name is a valid category (format spec §5.1) and a value follows; otherwise the text stays. |
| `__italic__`, `^^highlight^^` | `*italic*`, `==highlight==` | Not inside code. |
| other `{{…}}` components (queries, tables, videos) | kept as written | — |

A graph has no size limit of its own (issue #1308): the CLI and the
dashboard take a `.json` up to 4 GB and read it page by page, twice (what the
references need, then the notes), so memory never holds the graph. **Connect
directly** stages a large graph as `<graph>.json`, `<graph>.part-002.json` and
so on; files named like that are one graph, with the notes its single export
file gives. Only a page that is larger than 16 MB by itself is left out when
read directly, with a line in the report.

**Unmappable** (reported with a reason): a file that is not JSON (or is
damaged further on: then nothing of it is imported) or not a Roam graph; pages without any text (one line listing them: Roam keeps a
page for every reference and every daily note); entries without a title
or repeating an earlier page's uid. Block-level times, the users who
edited, and the `:block/refs` index are not kept.

## Notion (Markdown & CSV) → v3

Source: Notion's **Export → Markdown & CSV** (Notion Help, "Export your
content"), as the zip it downloads or its unzipped folder. Source: `notion`,
module `importers/notion_source.py`. Shapes follow real exports of 2024 and
2026 (sources in the module docstring and the fixture READMEs). A large
export that Notion splits into `Export-…-Part-<n>.zip` files inside one zip
is read as one export (issue #1386): a zip that holds nothing but zips is
opened one level deep, all parts together within the limits of one import. A
zip next to other files is reported as an archive to import on its own. Notion puts every file of an export into one folder
`Export-<uuid>/`; it is dropped from the permalinks wherever it sits (the
zip's top folder, or one level further in after "Extract all" into a folder
of the zip's name), so an export imports to the same notes however it was
unpacked.

| Notion | v3 destination | Notes |
|---|---|---|
| `<title> <32 hex id>.md` | one note in `imported/notion/<folders>/`, the ids stripped from every name | Identity: the Notion id (`notion:<id>`), so the permalink is the same for the 2024 layout (ids on folders) and the 2026 one. |
| the first `# ` line | `title` | Without one, the file name without the id. |
| a relative link `[text](Other%20Page%20<id>.md)`, a `notion.so/…-<id>` link | `[[permalink\|text]]` when the target is in the export | Resolved by path, then by id (Notion leaves `&` and parentheses unencoded); a link to a page outside the export stays as written. |
| a database: `<name> <id>_all.csv` (every row) beside `<name> <id>.csv` (the exported view) | one note with the database's rows as a table and a link list to its row pages; in the 2026 layout the database's own page takes the table in place of its link to the CSV | The view CSV is reported as a filtered view; a database with only one CSV uses that one. |
| a row page (`<name>/<row> <id>.md`): `# title`, then `Property: value` lines | frontmatter `properties` (searchable as `properties.<name>`), a `part_of` relation to the database | Only a first paragraph whose lines are all `Key: value`, with at least one key a column of the database, is read as properties; anything else stays body text. |
| a relation property `Title (path.md), …` | the titles in `properties`, plus one relation line per target: `- <property> [[permalink\|Title]]` | The property name becomes the relation type (`Is Blocking` → `is_blocking`; a name that cannot be one is quoted). |
| a `Tags` / `Tag` property | `tags` | Split at commas; spaces become `-`. |
| `Created` / `Created time` / `Date Created` / …, `Last edited time` / `Updated` / … | `created` / `modified` | Notion writes `September 17, 2024 1:52 PM` without a time zone: read as UTC, the original kept as `import.created_original`. Name another property with `--option created_property=<name>` / `--option updated_property=<name>`. Without one, the note carries the import time: every file in a Notion export carries the export time, which is no page's time. |
| `![caption](<file>)`, an image of the export | the caption and `(attachment not imported: <file>)` | The file is reported as not imported. An image on the web stays as written. |
| callouts (`<aside>`), links to other files | kept as written in the body | A file link still points at the export's file; the file itself is reported as not imported. |
| `index.html` at the top or in `Export-<uuid>/` | left out, listed as not imported | The export's table of contents. |

**Unmappable** (reported with a reason): every attachment (images, PDFs,
text files); a filtered-view CSV; an `.html` file (Notion's HTML export:
export again as Markdown & CSV); a zip inside the zip; a CSV that cannot be
read or that the loader left out (over the per-file cap), and the
database's own page with it (2026 layout), which is not written without
its rows. Notion's own database views, formulas and
rollups are exported as their values only.

## Joplin JEX and RAW → v3

Source: a JEX file (Joplin's "Joplin Export File", a tar archive) unpacked
into a folder, `mkdir notes && tar -xf notes.jex -C notes`, or Joplin's RAW
export, which writes the same files into a folder (desktop: File → Export
all → RAW - Joplin Export Directory; terminal app: `export --format raw
<folder>`). The import core opens zips only, so a JEX is unpacked first
(zip the folder for the dashboard). Source: `joplin-jex`, module
`importers/joplin_jex_source.py`; format rules from Joplin's own source
(`BaseItem.serialize`/`unserialize`, the RAW and JEX exporters; commit in
the module docstring). The golden fixture is a real export of the Joplin
terminal app 3.7.1.

| Joplin item | v3 destination | Notes |
|---|---|---|
| `<id>.md`, `type_: 1` (note) | one note in `imported/joplin-jex/<notebook path>/` | Identity: the Joplin id, so a note renamed or moved to another notebook keeps its palaia note. Title from the first line, body from the third. |
| `type_: 2` (notebook) | folders | Nested notebooks by `parent_id`. |
| `type_: 5` (tag) + `type_: 6` (note–tag link) | `tags` | Lower-cased, spaces become `-`. |
| `user_created_time` / `user_updated_time` | `created` / `modified` | The times the user sees in Joplin (`created_time`/`updated_time` are sync times, the fallback). |
| `[text](:/<id>)` to another exported note | `[[permalink\|text]]` | Also `:/<id>#anchor`. A link to an item outside the export stays as written; one inside code too. |
| `![name](:/<id>)` / `[name](:/<id>)` to a resource (`type_: 4`) | a line `(attachment not imported: name, type, size)` where the note shows it | The file in `resources/` is reported as not imported. |
| `markup_language: 2` (HTML note, the web clipper's) | body converted to Markdown | With the ENML converter's HTML rules (below). |
| `source_url`, `author`, to-do state (`is_todo`, `todo_due`, `todo_completed`), location | `joplin.*` frontmatter | Kept as text, times as ISO 8601. |

**Unmappable** (reported with a reason): notes encrypted with Joplin's
end-to-end encryption (`encryption_applied: 1`; export from an app that
holds the master password), notes in the trash (`deleted_time`), conflict
copies (`is_conflict: 1`), item files without a `type_` line, other item
types, every attachment. Notebooks, tags and note–tag links are read into
the notes and not listed on their own.

## Bear (backup) → v3

Source: Bear's backup (Bear FAQ, "Backup and Restore Your Notes in Bear":
on a Mac File → Backup Notes…, on iPhone or iPad the sidebar's more menu →
Backup all notes): one `.bear2bk` file, a zip with one TextBundle per note
(`<title>.textbundle/text.md`, `info.json`, `assets/`). The CLI takes the
file as it is, and so does the dashboard (both read any zip, whatever its
name); its unzipped folder works everywhere. Source: `bear`, module
`importers/bear_source.py`. The shape follows the TextBundle spec and the
real backups in the Obsidian importer's tests (sources in the module
docstring); the golden fixture is synthetic, built in that shape. A Bear
Markdown export imports with `markdown`, but without Bear's dates.

| Bear | v3 destination | Notes |
|---|---|---|
| a TextBundle | one note in `imported/bear/` (archived notes in `imported/bear/archive/`) | Identity: `uniqueIdentifier`, so a renamed note keeps its palaia note. |
| the first `# ` heading | `title` | An empty heading: the first line of text, as Bear lists the note. The heading stays in the body. |
| `creationDate`, `modificationDate` | `created` / `modified` | ISO 8601 UTC. The file's own time is the backup time, never used. |
| inline `#tag`, `#nested/tag`, `#multi word tag#` | `tags` | Outside code; a tag ends at punctuation; `#2024`, a hex colour and `\#` are no tags. Lower-cased, spaces become `-`; the body keeps them as written. |
| `[[Title]]`, `[text](bear://x-callback-url/open-note?id=…)` | `[[permalink\|text]]` | A link to a note the backup does not hold stays as written. |
| `![](assets/<file>)` | a line `(attachment not imported: <file>)` | Bear's size comment after it is dropped; the file is reported as not imported. |
| `archived`, `pinned` | `bear.archived`, `bear.pinned` | — |

**Unmappable** (reported with a reason): locked notes (`encrypted: 1`; the
backup holds only their ciphertext), notes in Bear's trash, bundles
without a text file, `tags.json` and `backup.json` (Bear's lists, read
from the notes instead), attachments. An iPhone/iPad "Application Data"
export (a SQLite database) is not read: make a backup instead.

## Apple Notes → v3

Apple Notes exports one note at a time (macOS 26 / iOS 26: Markdown or PDF;
Apple's "Export or print notes on iPhone"), without folders or dates. The
route is palaia's export script, which the user (or their agent) runs on
the Mac; it reads every note through Notes' scripting interface (JavaScript
for Automation), changes nothing in Notes, and writes a folder the hub
imports. Source: `apple-notes`, module `importers/apple_notes_source.py`.

```bash
curl -fsSLo apple-notes-export.js https://raw.githubusercontent.com/byte5ai/palaia/main/v3/clients/apple-notes/apple-notes-export.js
osascript -l JavaScript apple-notes-export.js apple-notes-export
```

The script is [`clients/apple-notes/apple-notes-export.js`](../clients/apple-notes/apple-notes-export.js),
fetched from this repository's `main`; each file it writes names its format
version, and a hub older than the script reports a newer version instead of
misreading it. It writes only into a new or empty folder (an earlier export
in the same folder would leave notes renamed or deleted since beside the
new ones, and the older copy could win), and it stops at the first folder,
note or picture it cannot write; both times it names the path and prints
the command that exports into a fresh folder.

The folder holds `notes/<account>/<folder>/…/<title> <key>.json` (one per
note: `format: palaia-apple-notes`, `version: 1`, `id`, `title`, `account`,
`folder`, `created`, `modified`, `locked`, `shared`, `html`,
`attachments`), the pictures as `attachments/<key>/image-<n>.<ext>`, and
`palaia-apple-notes.json` (the export date and counts). The golden fixture
is the script's own output, run once under Node with a stand-in for Notes'
scripting objects: it shows what the script writes, not what Notes hands
out. **UNVERIFIED on a Mac**: the scripting terms (`notes`, `id`, `name`,
`body`, `creationDate`, `modificationDate`, `passwordProtected`, `shared`,
`container`, `attachments`) follow published JXA readers of Notes; whether
`body` carries pictures as `data:` URLs, how checklists and other
attachments (scans, PDFs, drawings) appear, and whether "Recently Deleted"
is listed are not yet checked on a real library.

| Apple Notes | v3 destination | Notes |
|---|---|---|
| a note | one note in `imported/apple-notes/<account>/<folders>/` | Identity: the Notes id (`x-coredata://…/ICNote/p…`), so a note renamed or moved keeps its palaia note. |
| `body` (HTML) | body, converted to Markdown | The ENML converter's HTML rules (headings, lists, tables, links, bold/italic). |
| `creationDate`, `modificationDate` | `created` / `modified` | — |
| pictures in the body | saved as files by the script; a line `(attachment not imported: image-<n>.<ext>)` in the note | The files are reported as not imported. |
| other attachments | a list `(attachment not imported: <name>)` at the end of the note | Only their names come along. |
| account, folders, shared | `apple_notes.*` frontmatter | — |

**Unmappable** (reported with a reason): locked notes (Notes does not hand
out their text; remove the lock and export again), files of a newer export
version, files that are not the script's, the summary file, attachments.

## Logseq DB graphs (Markdown Mirror) → v3

Logseq 2.x DB graphs keep pages in a database. The desktop app's Markdown
Mirror (from Beta 2.0.3; Settings → Markdown Mirror, then "Regenerate full
mirror", which writes every page) keeps a Markdown copy in the graph's
`mirror/markdown/` folder (`~/logseq/graphs/<graph>/mirror/markdown/`);
import that folder, or the graph folder holding it, with `logseq` (Logseq
ADR 0016 and `docs/logseq-markdown-syntax.md`; commit in the module
docstring). The golden fixture is synthetic, built from that syntax
document.

| Mirror | v3 destination | Notes |
|---|---|---|
| `pages/<title>.md`, `journals/<yyyy_MM_dd>.md` | one note per page in `imported/logseq/pages/` / `journals/` | Identity: the page id from the file's first line `id:: <uuid>` (removed from the body), so a page renamed in Logseq keeps its note. |
| `* key:: value` before the first block (page properties) | frontmatter; `tags`, `alias`, `title` as for file graphs | An open value written as blocks under an empty `* key::` stays in the body. |
| blocks (`-`, two spaces per level), `* key:: value` under a block | body as written | — |
| `[[Page]]`, `#tag`, `#[[multi word]]` | as for file graphs | The mirror writes node values as `[[title]]`; two pages of one title are ambiguous there too. |
| `.index.edn` | not imported | Logseq's own index of the mirror. |

The title is the mirror's file name, which Logseq normalises (`/` and
other unsafe characters replaced, a second page of one title gets ` (2)`);
built-in and property pages are not mirrored. The EDN export remains the
only lossless export; palaia does not read it. Logseq's "Export as
standard Markdown" also works with `markdown`, without page ids,
timestamps or properties.

## Embedding after an import

Import **never blocks on embedding**: notes land on disk via the same
synchronous write-through path as any other engine write, and are
FTS-searchable at once. Each write publishes a change event on the
engine's bus; the vault's `VaultIndex` (opened by the running hub for every
vault it serves, and by the `import` CLI subcommand for a bare import)
inserts the note's chunks as *pending* and its background worker embeds
them. `embed_status` / `embed_progress` are the live progress read. The
importer keeps no queue of its own — the `.palaia/import-embed-queue.jsonl`
file an earlier version appended to was inert bookkeeping from before the
index existed and was removed (issue #398); an old vault may still carry
the file, which nothing reads.

Idempotence: a source item whose mapped permalink already exists in the
vault is skipped as `already-imported`, and so is one whose identity digest
a note of the same source carries, or, for v2 and basic-memory, whose
[recorded id](#recognising-v2-and-basic-memory-notes-1285) a note carries. An inbox
capture (a v2 task) also counts as imported once its path is in the
vault's git history: the curator deletes a capture after filing it, and a
re-run must not bring it back. Titles and
aliases do not count (issue #398 — a pre-existing note merely *titled* like
an import permalink used to cause a silent skip). Note that the v2 mapping's
`hash8` suffix is `slugify(source_id)[:12]`, which folds case and
underscore differences between ids; two v2 ids differing only in those
would map to one permalink and the second would be skipped.
