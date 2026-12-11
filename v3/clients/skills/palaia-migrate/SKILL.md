---
name: palaia-migrate
description: Bring a person's existing memory or notes from another AI tool or app into palaia, their shared memory. Use it when they want to move, import, migrate or bring along an old memory ("bring my old memory into palaia", "Hol mein altes Gedächtnis nach palaia") or name where it is now (Claude Code, Codex, Gemini CLI, Cursor, Cline, OpenClaw, Hermes, Letta, claude.ai, ChatGPT, Gemini, Obsidian, Logseq, Notion, Evernote, Roam, Bear, Apple Notes, Mem0, MemPalace, basic-memory, palaia v2 or a folder of Markdown files). It says what to ask, where each tool keeps its data and how to get it out, previews before anything is written, and never changes the source.
license: MIT
---

# Bring an existing memory into palaia

For an AI assistant connected to palaia. Follow it when the user wants to
move, import or bring along a memory or notes from another tool or app
(`bring my old memory into palaia`, `Hol mein altes Gedächtnis nach palaia`,
`import my ChatGPT memory`) or names one of the sources below.

## Rules

- Ask first (step 1). Several sources are normal: take them one at a time.
- `import_preview` writes nothing. Call `import_apply` only after the user
  has seen the preview and said yes.
- Never delete, move or change anything in the source.
- Never ask for, paste or send a password, API key or token, and never send
  files that hold one (`.env`, `auth.json`, `settings.json`, credentials).
  A source that needs a key is exported on the user's own computer; only
  the exported files reach palaia.
- An import only adds. Notes land under `imported/<source>/` in the chosen
  memory; what a chat app or a memory database claimed about the user lands
  in `inbox/` as entries for review, which palaia files or drops later.
  Running an import again is safe: what came in before is skipped.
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
- **You can only chat** (claude.ai, ChatGPT, Gemini on the web or phone):
  for a chat app's memory, give the user its export prompt (below); they
  paste it into a new chat in that app and paste the answer back to you
  to send (step 3).
  For files, the user zips the export and uploads it in the palaia
  dashboard under **Memories › Import**, which shows the same preview and
  imports on their go (one zip up to 16 MB, at most 8 MB per file in it).
- **The user has a shell on the machine that runs palaia**: `palaia import
  <source> <folder or zip> --vault <memory folder> --dry-run`, then without
  `--dry-run`. In the Docker install it runs in the container (`docker exec
  palaia palaia import ...`, steps in palaia's `deploy/README.md`).

Take the dashboard or the shell instead of the import tools for a note
app's library (Obsidian, Logseq, Foam, Dendron, Joplin, Notion, Bear, a
Markdown folder), for any export that does not fit one call, and for a file
over 1 MB. Each call is an import of its own: links between notes, Joplin's
notebooks and tags, the settings and index files of Logseq, Claude Code,
Cline and Letta are read only within one import, so a split export comes out
differently. If you can write files, zip the folder for them; for an AI tool,
a new folder holding its files under the paths of step 3 (the folder, not its contents).

## 3. Send the files

Each memory has its own import tools: `<memory>_memory_import_preview` and
`<memory>_memory_import_apply` (for example `work_memory_import_preview`),
with the same arguments:

- `files`: at most 200 files and 4 MB per call, 1 MB per file, each
  `{"path": "<path inside the export>", "text": "<content>"}`; `base64`
  instead of `text` for a file that is not text; `modified` (ISO 8601 with
  a time zone) when you know the file's time. `path` starts at the
  export's top folder (for the AI tools, at the folder named below), uses
  `/`, and stays the same in every call: it is how palaia recognises the
  file again.
- `source`: the name in the table. With `auto`, palaia tells from the
  files and the answer names what it found; if the files fit several
  sources, ask the user which tool they come from.
- `exported_at`: the date the user made the export, if known (`2026-12-08`).
- `destination` and `options`: only where the table names them.

Send only what the table names, one top folder per import and call. The
AI tools keep files of one name (`CLAUDE.md`, `MEMORY.md`) in several
folders, so their paths start at one fixed folder in every call: the home
folder for Claude Code, Gemini CLI, Cline and Cursor (`~/.claude/CLAUDE.md`
is `.claude/CLAUDE.md`, `~/code/app/CLAUDE.md` is `code/app/CLAUDE.md`; a
project outside it starts with `@root` and then its full path:
`/code/app/CLAUDE.md` is `@root/code/app/CLAUDE.md`), the tool's own folder
for Codex, OpenClaw, Hermes and Letta
(`~/.openclaw/workspace-ops/MEMORY.md` is `workspace-ops/MEMORY.md`). Sent
from each project's own folder, two `CLAUDE.md` would share a path and
palaia would leave out the second as imported before. A tool's folders may
then take several calls, each folder's files in one. Apart from them, only
exports read file by file (palaia v2, basic-memory, Evernote, Roam
Research, Apple Notes, Mem0, Zep, Graphiti, Supermemory, Honcho,
Hindsight, Letta agent files, the chat apps) may take several calls: each
stands on its own, so they add up, and repeating one after an error is
harmless. A pasted chat-app answer is one file:
`{"path": "chatgpt-memory.txt", "text": "<the whole answer>"}`. If a call is
refused because your connection may not write, take the dashboard route.

## 4. Check, then import

1. Call `import_preview` for every batch. Tell the user how many notes and
   entries for review would be created, how many were imported before,
   every file or line that cannot be imported with its reason, and two or
   three example titles.
2. Ask for their go, then call `import_apply` with the same batches.
3. Report what landed where (which memory, `imported/<source>/`, entries
   for review in `inbox/`), what was left out and why, and that running the
   import again is safe.

## Sources

**supported**: palaia imports it under that `source` name. **on demand**:
no importer yet, built when users ask. **no way out**: the tool has no
export at all.

| Source | Status | `source` | Where it is, what to send | Notes |
|---|---|---|---|---|
| palaia v2 | supported | `v2` | The `.palaia/` folder: in the project or a folder above it, `~/.palaia`, `~/.openclaw/workspace/.palaia`, or where `PALAIA_HOME` points. Send `hot/`, `warm/` and `cold/` with their files. | v2 tasks become entries for review. An entry without `id` or with an empty body is reported. |
| basic-memory | supported | `basic-memory` | The project folder, by default `~/basic-memory`; `basic-memory project list` shows each project's folder. Send the `.md` files. | Attachments and other non-Markdown files are reported, not imported. |
| MemPalace facts (its knowledge graph) | supported | `mempalace` | The answers of MemPalace's `mempalace_kg_timeline` tool, saved as files: see "MemPalace facts" below. | Each fact becomes an entry for review; facts that ended come as history. `destination` `note` writes one note per subject, only from a complete listing. Lost: confidence, source drawer and file, extraction time, entity types. |
| MemPalace drawers | supported | `mempalace-export` | The folder `mempalace export <folder>` writes. | Each drawer becomes an entry for review; `destination` `note` files them as notes. `index.md` is left out. |
| Mem0 | supported | `mem0` | JSON files of Mem0's own listing, made on the user's computer: see "Mem0" below. The API key stays there. | Each memory becomes an entry for review; `destination` `note` files them as notes. Replaced and expired memories are left out; `options` `{"superseded": "include"}` or `{"expired": "include"}` bring them (import tools and shell only, not the dashboard). |
| Zep | supported | `zep` | One JSON file per user, made by the Zep export script on the user's computer: see "Zep" below. The API key stays there. | Each fact and summary becomes an entry for review; `destination` `note` files them as notes. Replaced and expired facts are left out (`options` `{"superseded": "include"}`, `{"expired": "include"}` bring them); the conversations the graph was built from only with `{"episodes": "include"}`. |
| Graphiti | supported | `graphiti` | One JSON file per `group_id`, made by the Graphiti export script with the app's own database connection: see "Graphiti" below. | As Zep. |
| Supermemory | supported | `supermemory` | Pages of its v5 list API, made by the Supermemory export script on the user's computer: see "Supermemory" below. The API key stays there. | Each memory becomes an entry for review. Older versions and forgotten memories are left out (`superseded`, `expired` options). Its v3/v4 API shuts down on 2026-12-31. |
| OpenClaw LanceDB memory (`memory-lancedb` plugin) | on demand | — | `~/.openclaw/memory/lancedb`; `openclaw ltm list` shows it. | No importer yet. The OpenClaw workspace files import with `openclaw`. |
| Letta agent file (`.af`) | supported | `letta-af` | `.af` files: in Letta's ADE, Export, or `client.agents.export_file(agent_id=...)` in the SDK. | One note per memory block; message history, tools and settings are left out. Current Letta keeps memory as files: `letta`. |
| Hermes memory provider Honcho | supported | `honcho` | Conclusions and peer cards, made by the Honcho export script where the key or the self-hosted server is: see "Honcho" below. | Each conclusion and peer card becomes an entry for review. |
| Hermes memory provider Hindsight | supported | `hindsight` | The pages of `hindsight memory list`, in a folder named after the bank: see "Hindsight" below. | Each memory becomes an entry for review; invalidated ones are left out (`superseded` option). |
| Hermes memory providers OpenViking, Holographic | on demand | — | OpenViking: `ov export viking://user/<user>/memories <file>.ovpack`. Holographic: `$HERMES_HOME/memory_store.db`. | No importer yet. Hermes' own files import with `hermes`, its Mem0 and Supermemory providers with `mem0` and `supermemory`. |
| Claude Code | supported | `claude-code` | `~/.claude/`: `CLAUDE.md`, `rules/`, the auto memory in `projects/<project>/memory/`. In a project: `CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md`, `.claude/rules/`. Markdown files only; never `settings.json`, session logs or credentials. | Instruction files become rule notes. `@path` imports stay as written. |
| OpenAI Codex | supported | `codex` | `~/.codex/` (or `$CODEX_HOME`): the `memories/` or `memories_v2/` folder. | Generated files without a documented format, read as the current Codex writes them. `skills/` is left out. |
| Gemini CLI | supported | `gemini-cli` | `~/.gemini/`: `GEMINI.md` and the project memories in `tmp/<project>/memory/`. In a project: `GEMINI.md`. | `@file` imports stay as written. A context file renamed through `context.fileName` (such as `AGENTS.md`) imports with `markdown`. |
| Cline | supported | `cline` | In the project: `memory-bank/`, `.clinerules/` (or a `.clinerules` file), `.cline/rules/`. | Dates are the files' modification times. |
| Cursor | supported | `cursor` | In the project: `.cursor/rules/**/*.mdc`, `.cursorrules`. | Cursor removed its own Memories in version 2.1: nothing else to import. |
| OpenClaw | supported | `openclaw` | The workspace, `~/.openclaw/workspace` (other agents `~/.openclaw/workspace-<agent>`): `MEMORY.md`, `USER.md`, `memory/`. | Persona and instruction files (`AGENTS.md`, `SOUL.md`, `IDENTITY.md`, ...), dream reports and `memory/imports/` are left out. |
| Hermes Agent | supported | `hermes` | `~/.hermes/memories/` (`MEMORY.md`, `USER.md`); profiles in `~/.hermes/profiles/<name>/memories/`. | One note per entry. Entries carry no dates: the files' times are used. |
| Letta | supported | `letta` | The agent's memory folder, `~/.letta/agents/<id>/memory/`. | Dates are the files' times (Letta keeps them only in its git history). `skills/` is left out. |
| Windsurf rules | supported | `markdown` | The rule files the user points you to (Markdown on disk). | Windsurf's memories have no way out (below). |
| claude.ai | supported | `claude-ai` | The answer to the claude.ai export prompt (below), run once in a chat outside any project and once inside each project whose memory should come along. | Each memory becomes an entry for review. |
| ChatGPT | supported | `chatgpt` | The answer to the ChatGPT export prompt (below). | Each memory becomes an entry for review. |
| Gemini app | supported | `gemini-app` | The answer to the Gemini export prompt (below). | Each memory becomes an entry for review. |
| GitHub Copilot memory | no way out | — | View and delete only, no export, no API. | Tell the user it cannot come along. |
| Windsurf memories | no way out | — | View and edit only, per workspace. | Windsurf rules are files: see above. |
| Obsidian | supported | `obsidian` | The library folder (it holds `.obsidian/`). | Attachments, `.canvas` and `.base` files are reported, not imported. |
| Logseq | supported | `logseq` | The graph folder: `pages/`, `journals/` and `logseq/config.edn` (page names depend on it). | The outline stays a Markdown list. |
| Logseq DB version | supported | `logseq` | The graph's Markdown Mirror: in the Logseq desktop app, Settings, turn on Markdown Mirror, then Regenerate full mirror. Send the graph's `mirror/markdown/` folder (`~/logseq/graphs/<graph>/mirror/markdown/`). | Pages keep their Logseq id, so a renamed page stays one note. Block properties stay as written; built-in and property pages are not mirrored. |
| Foam | supported | `foam` | The workspace folder. | |
| Dendron | supported | `dendron` | The workspace or vault folder. | `*.schema.yml` is left out. |
| Joplin | supported | `joplin` | An export as Markdown + Front Matter or Markdown (`export --format md_frontmatter` or `md` in the terminal app). A JEX export: `joplin-jex`. | Attachments (`_resources/`) and HTML notes are left out. |
| Joplin JEX | supported | `joplin-jex` | A `.jex` file unpacked into a folder (`mkdir notes && tar -xf notes.jex -C notes`), or Joplin's RAW export (desktop: File, Export all, RAW - Joplin Export Directory; terminal app: `export --format raw <folder>`). Send the folder. | Keeps notebooks, tags, times, links between notes and HTML notes. Attachments are named, not imported; encrypted, trashed and conflict notes are left out. |
| Notion | supported | `notion` | Notion's Export, Markdown & CSV: the zip it downloads, or its unzipped folder. | Needs the whole export in one import: dashboard or shell. Databases become tables, row properties searchable fields; attachments are reported. |
| Evernote | supported | `evernote` | `.enex` files: in the Evernote desktop app select a notebook or notes, Export..., format ENEX. | Attachments are named in the note, not imported. A file over 1 MB cannot go through the import tools, over 8 MB not through the dashboard: export smaller selections (up to 100 notes each) or use the shell (16 MB). |
| Roam Research | supported | `roam` | Export All, JSON: a zip with one `.json`. | Pages without text are left out; block times and editors are not kept. A graph over 1 MB: dashboard or shell. |
| Bear | supported | `bear` | A backup: on a Mac File, Backup Notes; on iPhone or iPad the sidebar's more menu, Backup all notes. The `.bear2bk` file is a zip: the dashboard takes it renamed to `.zip`, the shell as it is. | Keeps tags, dates, archived and pinned. Attachments are named, not imported; locked and trashed notes are left out. A Markdown export imports with `markdown`, without dates. |
| Apple Notes | supported | `apple-notes` | Notes exports one note at a time only, so palaia's export script reads them all on the Mac (it changes nothing in Notes; offer to show it first; the first run asks to let Terminal control Notes): `curl -fsSLo apple-notes-export.js https://raw.githubusercontent.com/byte5ai/palaia/main/v3/clients/apple-notes/apple-notes-export.js` then `osascript -l JavaScript apple-notes-export.js apple-notes-export`. Send the folder `apple-notes-export/`. | Keeps folders and dates. Pictures are saved as files and named, not imported; a locked note is reported: unlock it in Notes and export again. |
| Any Markdown folder | supported | `markdown` | Any folder of `.md` files. | Title from `title`, the first heading or the file name. Other files are left out. |

## Chat app export prompts

The user pastes the prompt into a new chat in that app and gives you the
whole answer. If the app says entries remain, ask it to go on and send the
rest as another file. The prompts are not yet tried on real accounts: check
the answer has one memory per line before you send it.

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

## MemPalace facts

Connected to MemPalace yourself: call `mempalace_kg_timeline` without
`entity`, `limit` 100, `offset` 0, 100, 200, ... until `offset` reaches the
answer's `total`, and save each answer's text unchanged as its own file
(`kg-timeline-000.json`, `kg-timeline-100.json`, ...). Otherwise the user
runs this where MemPalace is installed (`python` is MemPalace's; `--palace
<path>` after `mempalace.mcp_server` for another palace; raise `9900` for
more than 10,000 facts):

```bash
mkdir -p mempalace-kg
{
  echo '{"jsonrpc":"2.0","id":0,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"palaia-export","version":"1"}}}'
  for offset in $(seq 0 100 9900); do
    echo "{\"jsonrpc\":\"2.0\",\"id\":$((offset + 1)),\"method\":\"tools/call\",\"params\":{\"name\":\"mempalace_kg_timeline\",\"arguments\":{\"limit\":100,\"offset\":$offset}}}"
  done
} | python -m mempalace.mcp_server > mempalace-kg/kg-timeline.jsonl
```

Send every page of one listing in the same call, nothing else of
MemPalace's: pages missing from a call are reported as missing.

## Mem0

The export runs on the user's computer, where the key or the store is, into
a folder `mem0-export/`. Open source (`from mem0 import Memory`), with the
app's config, for every `user_id` (or `agent_id`, `run_id`) to bring;
`show_expired=True` only if expired memories should come too:

```python
import json
from mem0 import Memory

m = Memory.from_config(config)  # the config your app uses
for user in ["alice"]:  # every user_id (or agent_id / run_id) to bring
    result = m.get_all(filters={"user_id": user}, top_k=100000)
    with open(f"mem0-export/{user}.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
```

Platform, Python SDK (key from `MEM0_API_KEY` there), one file per page:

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

Platform, Mem0 CLI (keeps less of each memory than the SDK): `mem0 list
--user-id alice --page 1 --page-size 100 --output json >
mem0-export/alice-001.json`, then page 2 and on until one has fewer than 100.

## Zep

The user runs this on the computer that holds `ZEP_API_KEY`, after
`pip install zep-cloud`; it writes one file per user into `zep-export/`.
For a graph that belongs to no user, set `graph` to its UUID and `user_id`
to a name for it.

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

## Graphiti

Graphiti has no export command. The user runs this where the app runs,
connecting to the graph database as the app does (same environment); it
writes one file per `group_id` into `graphiti-export/`.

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

## Supermemory

Only the v5 API: v3/v4 shut down on 2026-12-31. The user runs this
(Python 3 only) where `SUPERMEMORY_API_KEY` is; it writes one file per page
into `supermemory-export/`. For forgotten and expired memories too, send
`data=b'{"include": {"forgotten": true}}'` and import with the option
`{"expired": "include"}`.

```python
import json
import os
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
        with urllib.request.urlopen(request) as response:
            result = json.load(response)
        with open(f"supermemory-export/{namespace}-{page:03d}.json", "w", encoding="utf-8") as f:
            json.dump({"namespace": namespace, **result}, f, ensure_ascii=False, indent=2)
        cursor = result["pagination"].get("nextCursor")
        if not cursor:
            break
        page += 1
```

## Honcho

The user runs this where the key is (Honcho Cloud), or with `HONCHO_URL`
set to a self-hosted Honcho. For Hermes, `workspace`, the AI peer
(`aiPeer`) and the user peer (`peerName`) are in `honcho.json`
(`$HERMES_HOME/honcho.json` or `~/.honcho/config.json`).

```python
import json
import os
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
    with urllib.request.urlopen(request) as response:
        return json.load(response)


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

## Hindsight

With the Hindsight CLI pointed at the bank's server (`hindsight
configure`). For Hermes, the bank is `bank_id` in
`$HERMES_HOME/hindsight/config.json` (`hermes` by default). Send the files
with the folder named after the bank (`hermes/memories-0.json`): the
answer itself does not name the bank.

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

## Per-model notes

- Send the files as they are: never rewrite, shorten, translate or merge
  them before the preview, which is how the user sees what comes in.
- [anthropic] Do not read every file into the conversation first. List the
  folder, send the files, and let the preview count them.
- [openai] A preview that looks fine is no go. The go comes from the user.
- [google] Give the preview's numbers and reasons exactly as they came back.
