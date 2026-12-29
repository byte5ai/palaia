---
name: palaia-migrate
description: Bring a person's existing memory or notes from another AI tool or app into palaia, their shared memory. Use it when they want to move, import, migrate or bring along an old memory ("bring my old memory into palaia", "Hol mein altes Gedächtnis nach palaia") or name where it is now (Claude Code, Codex, Gemini CLI, Cursor, Cline, OpenClaw, Hermes, Letta, claude.ai, ChatGPT, Gemini, Obsidian, Logseq, Notion, Evernote, Roam, Bear, Apple Notes, Mem0, MemPalace, basic-memory, palaia v2 or a folder of Markdown files). It says what to ask, where each tool keeps its data and how to get it out, previews before anything is written, and never changes the source.
license: MIT
---

# Bring an existing memory into palaia

For an AI assistant connected to palaia. Follow it when the user wants to
move, import or bring along a memory or notes from another tool or app
(`bring my old memory into palaia`, `Hol mein altes Gedächtnis nach palaia`,
`trae mi memoria antigua a palaia`, `rapatrie mon ancienne mémoire dans palaia`,
`porta la mia vecchia memoria in palaia`, `import my ChatGPT memory`) or names
one of the sources below.

## Rules

- Ask first (step 1). Several sources are normal: take them one at a time.
- `import_preview` writes nothing. Call `import_apply` only after the user
  has seen the preview and said yes.
- The preview also asks whether palaia should tidy the memory up after the
  import (`off`, `suggest` or `auto`). Ask the user in their language and
  pass their answer as `consolidation`; never answer for them. While the
  memory has no setting yet, the import is refused without it.
- Never delete, move or change anything in the source.
- Never ask for, paste or send a password, API key or token, and never send
  files that hold one (`.env`, `auth.json`, `settings.json`, credentials).
  A source that needs a key is exported on the user's own computer, so only
  the exported files reach palaia, or the user enters the key themselves in
  the palaia dashboard (step 2, **Memories › Import**).
- An import only adds. Notes land under `imported/<source>/` in the chosen
  memory; what a chat app or a memory database claimed about the user lands
  in `inbox/` as entries for review, which palaia files or drops later.
  Running an import again is safe: what came in before is skipped, and what
  changed in the old tool since is listed with the note to update by hand.
- If palaia cannot import a source, say so plainly and name the closest
  route from the table. Never copy content in by hand without telling the
  user what gets lost.

## 1. Ask first

In one message, in the user's language:

1. Which tools or apps held the memory? Several are normal, for example
   Claude Code plus ChatGPT plus an Obsidian library.
2. On which computer is it, and in which folder, if they know?
3. Which palaia memory should it go into? `memory_status` lists the
   memories you are connected to and whether you may write to them.

## 2. Pick the route

Look each source up in the table below, then take the first route that
fits:

- **You can read files on the computer that holds the source** (Claude
  Code, Codex, Gemini CLI, a desktop app with file access): read what the
  table names and send it (step 3). Ask before reading outside the project.
- **palaia can read the source itself**, when the palaia server can reach
  it: the user opens the palaia dashboard, **Memories › Import**, and chooses the
  tool. basic-memory and MemPalace (its facts), as a server the user's AI
  app may already use: they enter its address (a connected one is listed
  first) and sign in there. Hindsight, Honcho, Mem0 (hosted), OpenViking, Roam,
  Supermemory and Zep: they enter an access key, which palaia removes after
  reading. palaia reads everything without an export and shows the same
  preview. Prefer this to copying notes through the chat.
- **You can only chat** (claude.ai, ChatGPT, Gemini on the web or phone):
  for a chat app's memory, give the user its export prompt (its steps); they
  paste it into a new chat in that app and paste the answer back to you
  to send (step 3).
  For files, the user uploads the export (a zip of the folder or the one
  export file) in the palaia dashboard under **Memories › Import**, which
  shows the same preview and imports on their go (one zip or export file
  up to 8 GB, as long as the palaia server has the disk space; at most
  16 MB per file in a zip, an Evernote .enex or a Roam graph up to 4 GB) on
  its own.
- **The user has a shell on the machine that runs palaia**: `palaia import
  <source> <folder or zip> --vault <memory folder> --dry-run`, then without
  `--dry-run`. In the Docker install it runs in the container (`docker exec
  palaia palaia import ...`, steps in palaia's `deploy/README.md`).

A file over 1 MB (a large .enex, a Roam graph): dashboard or shell.

## 3. Send the files

Each memory has its own import tools (`work_memory_import_session_open`
for the memory `work`). Open an import session with
`import_session_open` (`source`, `exported_at`, `destination`, `options`);
send the export with `import_session_add` (`session`, `files`), in as many
calls as it takes. All batches of a session are ONE import: links between
notes, Notion databases and their pages, Joplin's notebooks and tags, the
settings and index files of Logseq, Claude Code, Cline and Letta resolve
across batches.

- `files`: at most 200 files and 4 MB per call, 1 MB per file, each
  `{"path": "<path inside the export>", "text": "<content>"}`; `base64`
  instead of `text` for a file that is not text; `modified` (ISO 8601 with
  a time zone) when you know the file's time. `path` starts at the
  export's top folder (for the AI tools, at the folder named below), uses
  `/`, and stays the same in every call: it is how palaia recognises the
  file again. A path sent again replaces its earlier copy.
- `source`: the name in the table. With `auto`, palaia tells from the
  files and the answer names what it found; if the files fit several
  sources, ask the user which tool they come from.
- `exported_at`: the date the user made the export, if known (`2026-12-08`).
- `destination` and `options`: only where the table names them.

Send only what the table names, one top folder per session. The AI tools
keep files of one name (`CLAUDE.md`, `MEMORY.md`) in several folders, so
their paths start at one fixed folder: the home folder for
Claude Code, Gemini CLI, Cline and Cursor (`~/.claude/CLAUDE.md` is
`.claude/CLAUDE.md`, `~/code/app/CLAUDE.md` is `code/app/CLAUDE.md`; a
project outside it starts with `@root` and then its full path:
`/code/app/CLAUDE.md` is `@root/code/app/CLAUDE.md`), the tool's own folder
for Codex, OpenClaw, Hermes and Letta
(`~/.openclaw/workspace-ops/MEMORY.md` is `workspace-ops/MEMORY.md`). Sent
from each project's own folder, two `CLAUDE.md` would share a path and
palaia would leave out the second as imported before. A pasted chat-app
answer is one file: `{"path": "chatgpt-memory.txt", "text": "<the whole
answer>"}`; an export that small may also go in one call of
`import_preview` and `import_apply` (same arguments). If a call is refused
because your connection may not write, take the dashboard route.

## 4. Check, then import

1. Call `import_session_preview`. Tell the user how many notes and
   entries for review would be created, how many were imported before,
   every file or line that cannot be imported with its reason, and two or
   three example titles. If it is still previewing when the call returns,
   call it again for the report. If the user decides against the import,
   call `import_session_cancel`: it removes the files from the palaia server.
2. Ask the preview's tidy-up question: should palaia tidy the memory up
   after the import (merge duplicates, file the imported notes where they
   belong, mark outdated ones as superseded)? `off` leaves them as they
   are, `suggest` puts proposals in the review queue, `auto` does it;
   nothing is deleted and every change can be undone. Never answer it
   yourself.
3. Ask for their go, then call `import_session_apply` with their answer as
   `consolidation`. The import runs on the palaia server, also after this
   chat ends or palaia restarts, never twice; `import_status` shows how far
   it is, and the user is notified.
4. Report what landed where (which memory, `imported/<source>/`, entries
   for review in `inbox/`), what was left out and why, that running the
   import again is safe, and whether palaia tidies it up next.

## Sources

**supported**: palaia imports it under that `source` name. **on demand**:
no importer yet, built when users ask. **no way out**: the tool has no
export at all.

Where a row says **its steps**, the source has an export step, script or
prompt of its own: call the memory's `import_guide` tool (for example
`work_memory_import_guide`) with `source` set to that name; it returns this
guide plus those steps. Give them to the user exactly as they come.

| Source | Status | `source` | Where it is, what to send | Notes |
|---|---|---|---|---|
| palaia v2 | supported | `v2` | The `.palaia/` folder: in the project or a folder above it, `~/.palaia`, `~/.openclaw/workspace/.palaia`, or where `PALAIA_HOME` points. Send `hot/`, `warm/` and `cold/` with their files. | v2 tasks become entries for review. An entry without `id` or with an empty body is reported. |
| basic-memory | supported | `basic-memory` | The project folder, by default `~/basic-memory`; `basic-memory project list` shows each project's folder. Send the `.md` files. A running server needs no files: the dashboard connects to it directly (step 2). | Attachments and other non-Markdown files are reported, not imported. |
| MemPalace facts (its knowledge graph) | supported | `mempalace` | The answers of MemPalace's `mempalace_kg_timeline` tool, saved as files: see its steps. | Each fact becomes an entry for review; facts that ended come as history. `destination` `note` writes one note per subject, only from a complete listing. Lost: confidence, source drawer and file, extraction time, entity types. |
| MemPalace drawers | supported | `mempalace-export` | The folder `mempalace export <folder>` writes. | Each drawer becomes an entry for review; `destination` `note` files them as notes. `index.md` is left out. |
| Mem0 | supported | `mem0` | JSON files of Mem0's own listing, made on the user's computer: see its steps. The API key stays there. | Each memory becomes an entry for review; `destination` `note` files them as notes. Replaced and expired memories are left out; `options` `{"superseded": "include"}` or `{"expired": "include"}` bring them (import tools and shell only, not the dashboard). |
| Zep | supported | `zep` | One JSON file per user, made by the Zep export script on the user's computer: see its steps. The API key stays there. | Each fact and summary becomes an entry for review; `destination` `note` files them as notes. Replaced and expired facts are left out (`options` `{"superseded": "include"}`, `{"expired": "include"}` bring them); the conversations the graph was built from only with `{"episodes": "include"}`. |
| Graphiti | supported | `graphiti` | One JSON file per `group_id`, made by the Graphiti export script with the app's own database connection: see its steps. | As Zep. |
| Supermemory | supported | `supermemory` | Pages of its v5 list API, made by the Supermemory export script on the user's computer: see its steps. The API key stays there. | Each memory becomes an entry for review. Older versions and forgotten memories are left out (`superseded`, `expired` options). Its v3/v4 API shuts down on 2026-12-31. |
| OpenClaw LanceDB memory (`memory-lancedb` plugin) | supported | `openclaw-lancedb` | JSON files of `openclaw ltm list`, one per agent, made on the computer that runs OpenClaw: see its steps. | Each memory becomes an entry for review; `destination` `note` files them as notes per agent. |
| OpenClaw Honcho memory (`openclaw-honcho` plugin) | supported | `honcho` | As Hermes memory provider Honcho: see its steps, with the values on the OpenClaw page (`import_guide` with `source` `openclaw`). | As Hermes memory provider Honcho. |
| OpenClaw standing intents | supported | `openclaw-intents` | The answers of the Gateway's `intent` tool, one JSON file per agent, made on the computer that runs OpenClaw: see its steps. | Each intent that can still fire becomes an entry for review; done, cancelled and expired ones are left out. |
| Letta agent file (`.af`) | supported | `letta-af` | `.af` files: in Letta's ADE, Export, or `client.agents.export_file(agent_id=...)` in the SDK. | One note per memory block; message history, tools and settings are left out. Current Letta keeps memory as files: `letta`. |
| Hermes memory provider Honcho | supported | `honcho` | Conclusions and peer cards, made by the Honcho export script where the key or the self-hosted server is: see its steps. | Each conclusion and peer card becomes an entry for review. |
| Hermes memory provider Hindsight | supported | `hindsight` | The pages of `hindsight memory list`, in a folder named after the bank: see its steps. | Each memory becomes an entry for review; invalidated ones are left out (`superseded` option). |
| Hermes memory provider OpenViking | supported | `openviking` | The `.ovpack` file `ov export viking://user/<user>/memories` writes: see its steps. | Each memory file becomes an entry for review; generated folder summaries and `soul.md` are left out. Hermes' own files import with `hermes`, its Mem0 and Supermemory providers with `mem0` and `supermemory`. |
| Hermes memory provider Holographic | supported | `holographic` | The JSON of its memory map, one file per profile, made where Hermes runs: see its steps. | Each fact becomes an entry for review; ended facts and earlier texts are left out (`expired`, `superseded` options). |
| Claude Code | supported | `claude-code` | `~/.claude/`: `CLAUDE.md`, `rules/`, the auto memory in `projects/<project>/memory/`. In a project: `CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md`, `.claude/rules/`. Markdown files only; never `settings.json`, session logs or credentials. | Instruction files become rule notes. `@path` imports stay as written. |
| OpenAI Codex | supported | `codex` | `~/.codex/` (or `$CODEX_HOME`): the `memories/` or `memories_v2/` folder. | Generated files without a documented format, read as the current Codex writes them. `skills/` is left out. |
| Gemini CLI | supported | `gemini-cli` | `~/.gemini/`: `GEMINI.md` and the project memories in `tmp/<project>/memory/`. In a project: `GEMINI.md`. | `@file` imports stay as written. A context file renamed through `context.fileName` (such as `AGENTS.md`) imports with `markdown`. |
| Cline | supported | `cline` | In the project: `memory-bank/`, `.clinerules/` (or a `.clinerules` file), `.cline/rules/`. | Dates are the files' modification times. |
| Cursor | supported | `cursor` | In the project: `.cursor/rules/**/*.mdc`, `.cursorrules`. | Cursor removed its own Memories in version 2.1: nothing else to import. |
| OpenClaw | supported | `openclaw` | `~/.openclaw/`: every agent's workspace (`MEMORY.md`, `USER.md`, `users/`, `memory/`), the memory-wiki vaults (`wiki/`) and the Knowledge vaults (`knowledge/`): see its steps. | Persona and instruction files (`AGENTS.md`, `SOUL.md`, `IDENTITY.md`, ...), generated reports and indexes, wiki copies of memory files, `memory/imports/` and Knowledge records no longer active are left out. |
| Hermes Agent | supported | `hermes` | `~/.hermes/memories/` (`MEMORY.md`, `USER.md`); profiles in `~/.hermes/profiles/<name>/memories/`. | One note per entry. Entries carry no dates: the files' times are used. |
| Letta | supported | `letta` | The agent's memory folder, `~/.letta/agents/<id>/memory/`. | Dates are the files' times (Letta keeps them only in its git history). `skills/` is left out. |
| Windsurf rules | supported | `markdown` | The rule files the user points you to (Markdown on disk). | Windsurf's memories have no way out (below). |
| claude.ai | supported | `claude-ai` | The answer to the claude.ai export prompt (its steps), run once in a chat outside any project and once inside each project whose memory should come along. | Each memory becomes an entry for review. |
| ChatGPT | supported | `chatgpt` | The answer to the ChatGPT export prompt (its steps). | Each memory becomes an entry for review. |
| Gemini app | supported | `gemini-app` | The answer to the Gemini export prompt (its steps). | Each memory becomes an entry for review. |
| GitHub Copilot memory | no way out | — | View and delete only, no export, no API. | Tell the user it cannot come along. |
| Windsurf memories | no way out | — | View and edit only, per workspace. | Windsurf rules are files: see above. |
| Obsidian | supported | `obsidian` | The library folder (it holds `.obsidian/`). | Attachments, `.canvas` and `.base` files are reported, not imported. |
| Logseq | supported | `logseq` | The graph folder: `pages/`, `journals/` and `logseq/config.edn` (page names depend on it). | The outline stays a Markdown list. |
| Logseq DB version | supported | `logseq` | The graph's Markdown Mirror: in the Logseq desktop app, Settings, turn on Markdown Mirror, then Regenerate full mirror. Send the graph's `mirror/markdown/` folder (`~/logseq/graphs/<graph>/mirror/markdown/`). | Pages keep their Logseq id, so a renamed page stays one note. Block properties stay as written; built-in and property pages are not mirrored. |
| Foam | supported | `foam` | The workspace folder. | |
| Dendron | supported | `dendron` | The workspace or vault folder. | `*.schema.yml` is left out. |
| Joplin | supported | `joplin` | An export as Markdown + Front Matter or Markdown (`export --format md_frontmatter` or `md` in the terminal app). A JEX export: `joplin-jex`. | Attachments (`_resources/`) and HTML notes are left out. |
| Joplin JEX | supported | `joplin-jex` | A `.jex` file unpacked into a folder (`mkdir notes && tar -xf notes.jex -C notes`), or Joplin's RAW export (desktop: File, Export all, RAW - Joplin Export Directory; terminal app: `export --format raw <folder>`). Send the folder. | Keeps notebooks, tags, times, links between notes and HTML notes. Attachments are named, not imported; encrypted, trashed and conflict notes are left out. |
| Notion | supported | `notion` | Notion's Export, Markdown & CSV: the zip it downloads, or its unzipped folder. | Needs the whole export in one import (one session). Databases become tables, row properties searchable fields; attachments are reported. |
| Evernote | supported | `evernote` | `.enex` files: in the Evernote desktop app select a notebook or notes, Export..., format ENEX. | Attachments are named in the note, not imported. A file over 1 MB cannot go through the import tools: upload it in the dashboard or use the shell (an .enex up to 4 GB is read note by note). |
| Roam Research | supported | `roam` | Export All, JSON: a zip with one `.json`. | Pages without text are left out; block times and editors are not kept. A graph over 1 MB: dashboard or shell (up to 4 GB, read page by page). |
| Bear | supported | `bear` | A backup: on a Mac File, Backup Notes; on iPhone or iPad the sidebar's more menu, Backup all notes. The dashboard and the shell take the `.bear2bk` file as it is. | Keeps tags, dates, archived and pinned. Attachments are named, not imported; locked and trashed notes are left out. A Markdown export imports with `markdown`, without dates. |
| Apple Notes | supported | `apple-notes` | Notes exports one note at a time only, so palaia's export script reads them all on the Mac (it changes nothing in Notes; offer to show it first; the first run asks to let Terminal control Notes): `curl -fsSLo apple-notes-export.js https://raw.githubusercontent.com/byte5ai/palaia/main/v3/clients/apple-notes/apple-notes-export.js` then `osascript -l JavaScript apple-notes-export.js apple-notes-export`. Send the folder `apple-notes-export/`. The script writes only into a new or empty folder and stops at a file it cannot write; both times it prints the command to run instead. | Keeps folders and dates. Pictures are saved as files and named, not imported; a locked note is reported: unlock it in Notes and export again into a new folder. |
| Any Markdown folder | supported | `markdown` | Any folder of `.md` files. | Title from `title`, the first heading or the file name. Other files are left out. |

## Per-model notes

- Send the files as they are: never rewrite, shorten, translate or merge
  them before the preview, which is how the user sees what comes in.
- [anthropic] Do not read every file into the conversation first. List the
  folder, send the files, and let the preview count them.
- [openai] A preview that looks fine is no go. The go comes from the user.
- [google] Give the preview's numbers and reasons exactly as they came back.
