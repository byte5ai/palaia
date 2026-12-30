---
title: Bring your existing memory
description: Move what your AI tools and note apps already remember into palaia. The easiest way is to ask your AI.
---

Your AI tools and note apps already know a lot about you and your work.
palaia can bring most of it along, from several tools at once, without
changing anything in them.

## The easiest way: ask your AI

Open any AI app connected to palaia and say:

> bring my old memory into palaia

In German, "Hol mein altes Gedächtnis nach palaia" works the same, as do
"trae mi memoria antigua a palaia", "rapatrie mon ancienne mémoire dans
palaia" and "porta la mia vecchia memoria in palaia". The AI
asks which tools held your memory, where it is and which palaia memory it
should go into, then shows you what would come in before anything is
written. palaia gives every connected AI the same instructions for this, so
you don't need to know the details below.

## What you can count on

- **Nothing in your old tool changes.** palaia reads a copy and never
  deletes or edits the original.
- **You see it first.** Before anything is written, you get a preview: how
  many notes would come in, what is left out and why, and a few example
  titles. Every file the import does not read is listed too (a hidden
  folder such as `.obsidian/` as one line). Nothing is written until you
  say yes.
- **It asks when it can't tell.** When the files could come from more than
  one tool, for example a notes library that also holds Claude Code's
  memory files, you are asked which one you mean instead of palaia
  guessing and leaving your notes out.
- **It only adds.** Notes land in their own folder, `imported/<source>/`, in
  the memory you chose. What a chat app or a memory service remembered about
  you (claude.ai, ChatGPT, Gemini, MemPalace, Mem0, Zep, Supermemory,
  OpenClaw's LanceDB memory and other memory services) comes in as short
  entries listed under **To file** in Memories, for a background process to
  file into notes (see [Your memory](/memory/)). That process runs an AI
  model, so it starts once you choose one under **Settings › Model** (see
  [AI tools on your server](/ai-tools/)); until then, these entries stay
  under **To file**. These entries can also land as finished notes instead:
  ask your AI for that, or add `--as note` on the command line.
- **Running it again is safe.** What came in before is skipped, so you can
  repeat an import after adding to the old tool. Where the tool gives each
  item its own id (a Notion page, a Mem0 memory, a palaia v2 entry), palaia
  recognises it after you renamed or moved it, and links to it lead to the
  note it already has.
  A note without an id (a Markdown file, an Evernote note) is recognised
  after a move as long as its title and text are the same.
  An item whose text changed is never imported a second time: the preview
  names the note to update by hand (for an item that came in with an earlier
  palaia, or whose entry under **To file** was filed away already, it says
  only that it is already imported). A page that is twice in one export
  comes in once. Notes from palaia v2 and basic-memory that came in with an
  earlier palaia are named too, when their text in palaia and in the old tool
  differs. palaia recognises a basic-memory note by its address there (its
  `permalink`): if that changed and you edited the note as well, it can come
  in as a new note.
- **You decide whether it is tidied up afterwards.** Before the import
  writes anything, you are asked whether palaia should tidy the memory up
  after it: merge duplicates, file the imported notes where they belong and
  mark outdated ones as superseded, or suggest that for you to approve, or
  leave everything as it is. Nothing is deleted, and every change can be
  undone (see [Tidy up your memory](/tidy-up/)).
- **Your AI never sees a password or key.** Where a tool needs a key to
  export, you run the export on your own computer, and only the exported
  files reach palaia. Or you enter the key on the import page yourself
  (see **Connect palaia to the old tool** below): your hub keeps it
  encrypted while it reads and then removes it.

## Four ways in

Your AI picks the one that fits; you can also take one yourself.

- **Your AI reads the files.** When the AI can read files on the computer
  that holds your old memory (Claude Code, Codex, Gemini CLI and similar),
  it reads them and sends them to palaia. A note app's library, or an
  export too big for one go, it sends in batches of one import session:
  palaia treats them as one import, so links between notes keep working.
  The import runs on your hub, also after the chat has ended.
- **Connect palaia to the old tool.** For basic-memory you need no export
  at all: under **Memories › Import**, choose basic-memory, enter the
  address your AI app uses for it and select **Connect and read**. A server
  palaia already knows is at the top of that page, ready to read. You sign in
  there if it asks for it; your hub keeps that sign-in encrypted until you
  disconnect it. After the import palaia asks whether to keep the connection. palaia reads every note itself and changes nothing there. MemPalace's facts
  come in the same way. Hindsight, Honcho, Mem0, OpenViking, Roam,
  Supermemory and Zep need an access key instead, which you create in the
  tool and enter next to its address. If palaia cannot read everything, it imports
  nothing and says why. If the key or your sign-in runs out on the way,
  enter a new key or sign in again within a day: palaia goes on where it
  stopped. You can cancel while palaia is still reading: what it
  read so far and the access key are removed. Your hub must be able to reach the address; a tool
  that runs only on your own computer comes in one of the other ways.
- **Upload the export in the dashboard.** When you use your AI only in a
  browser or on your phone, upload the export (a zip of the folder, or the
  one export file) under **Memories › Import**. You see the same preview
  and import with one click (up to 8 GB, as long as your hub has the disk
  space). The hub imports on its own: you can close the page, and you get
  a notification when it is done.
- **The command line on your hub.** If you can open a terminal on the
  machine that runs palaia, `palaia import <source> <folder, zip or file>
  --vault <memory folder> --dry-run` shows the preview; run it again
  without `--dry-run` to import. In the Docker install, copy the export into
  the container first: the [deploy
  guide](https://github.com/byte5ai/palaia/blob/main/v3/deploy/README.md#importing-memory-from-another-tool-issue-739)
  has the steps.

AI tools such as Claude Code keep files of the same name in several
folders: a `CLAUDE.md` in your home folder and one in each project. Your
AI sends them with their paths from your home folder, so they stay apart;
one from outside your home folder keeps its full path.
For the dashboard or the command line, copy them into one folder under
those paths first; otherwise the second file of a name is left out as
already imported. The [import
reference](https://github.com/byte5ai/palaia/blob/main/v3/docs/import-mappings.md#ai-tools)
says which folder each tool counts from.

Chat apps (claude.ai, ChatGPT, Gemini) have no download for their memory.
Your AI gives you a short request to paste into a new chat in that app;
you hand the answer back, and it goes through the same preview. Without an
AI at hand, choose the app under **Memories › Import**: the page has the
request to copy and a place for the answer.

## Every source

**Supported**: palaia imports it today. **On demand**: no importer yet; it
is built when people ask for it. **No way out**: the tool offers no export
at all.

| Source | Status | How to bring it in |
|---|---|---|
| palaia v2 | supported | The `.palaia/` folder of your v2 install. |
| basic-memory | supported | Connect palaia to it directly, or its project folder, by default `~/basic-memory`. |
| MemPalace facts (its knowledge graph) | supported | Connect palaia to it directly, or a listing of its facts, which your AI makes with MemPalace's own tools. |
| MemPalace drawers | supported | The folder `mempalace export` writes. |
| Mem0 | supported | Connect palaia to Mem0's hosted service directly, or a listing your AI helps you make on your own computer, so your key stays there. |
| Zep | supported | Connect palaia to it directly, or a listing your AI helps you make on your own computer with Zep's own tools, so your key stays there. |
| Graphiti | supported | A listing made where your app runs, with Graphiti's own read functions. |
| Supermemory | supported | Connect palaia to it directly, or a listing your AI helps you make on your own computer, so your key stays there. |
| OpenClaw LanceDB memory (`memory-lancedb` plugin) | supported | A listing your AI makes with OpenClaw's `openclaw ltm list` on your computer, one file per agent. |
| OpenClaw Honcho memory (`openclaw-honcho` plugin) | supported | A listing your AI helps you make on your own computer, as for Honcho with Hermes. |
| OpenClaw standing intents | supported | A listing your AI makes from OpenClaw's running Gateway on your computer, one file per agent; its key stays there. |
| Letta agent file (`.af`) | supported | The `.af` file Letta exports; its memory blocks come in, not the chat history. |
| Hermes memory provider Honcho | supported | Connect palaia to it directly, or a listing your AI helps you make on your own computer, so your key stays there. |
| Hermes memory provider Hindsight | supported | Connect palaia to it directly, or a listing made with Hindsight's own command-line tool. |
| Hermes memory provider OpenViking | supported | Connect palaia to it directly, or the package OpenViking's own `ov export` writes. |
| Hermes memory provider Holographic | supported | A listing made with Holographic's own memory map where Hermes runs. |
| Claude Code | supported | Its memory and instruction files in `~/.claude/` and in your projects. |
| OpenAI Codex | supported | Its memories in `~/.codex/`. |
| Gemini CLI | supported | `GEMINI.md` and its memories in `~/.gemini/`. |
| Cline | supported | The memory bank and rule files in your project. |
| Cursor | supported | The rule files in your project. |
| OpenClaw | supported | The memory files of every agent's workspace, its memory-wiki and Knowledge vaults, all under `~/.openclaw`. |
| Hermes Agent | supported | Its memory files in `~/.hermes/memories/`. |
| Letta | supported | The agent's memory folder in `~/.letta/agents/`. |
| Windsurf rules | supported | The rule files, as plain Markdown. |
| claude.ai | supported | Its answer to a request your AI gives you, once per project. |
| ChatGPT | supported | Its answer to a request your AI gives you. |
| Gemini app | supported | Its answer to a request your AI gives you. |
| GitHub Copilot memory | no way out | — |
| Windsurf memories | no way out | — |
| Obsidian | supported | Your library folder. |
| Logseq | supported | Your graph folder. |
| Logseq DB version | supported | Its Markdown Mirror (desktop app: Settings, Markdown Mirror), the graph's `mirror/markdown/` folder. |
| Foam | supported | Your workspace folder. |
| Dendron | supported | Your workspace folder. |
| Joplin | supported | An export as Markdown. |
| Joplin JEX | supported | A JEX file unpacked into a folder, or Joplin's RAW export. |
| Notion | supported | Notion's export as Markdown & CSV, in one import: the dashboard, the command line, or one import session of your AI. |
| Evernote | supported | `.enex` files exported from the Evernote desktop app. |
| Roam Research | supported | Connect palaia to it directly, or its JSON export. |
| Bear | supported | A Bear backup (`.bear2bk`): File, Backup Notes. |
| Apple Notes | supported | The folder palaia's export script writes on your Mac; your AI gives you the script. |
| Any Markdown folder | supported | Any folder of `.md` files. |

Attachments (images, PDFs) don't come along; the preview names each one
that is left out. [For developers](/developers/) and the [import
reference](https://github.com/byte5ai/palaia/blob/main/v3/docs/import-mappings.md)
say exactly what each source keeps and loses.
