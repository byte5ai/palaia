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

In German, "Hol mein altes Gedächtnis nach palaia" works the same. The AI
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
- **It only adds.** Notes land in their own folder, `imported/<source>/`,
  in the memory you chose. What a chat app or a memory service remembered
  about you (claude.ai, ChatGPT, Gemini, MemPalace, Mem0) comes in as
  short entries listed under **To file** in Memories, for a background
  process to file into notes (see [Your memory](/memory/)). That process
  runs an AI model, so it starts once you choose one under
  **Settings › Model** (see [AI tools on your server](/ai-tools/)); until
  then, these entries stay under **To file**.
- **Running it again is safe.** What came in before is skipped, so you can
  repeat an import after adding to the old tool. Where the tool gives each
  item its own id (a Notion page, a Mem0 memory), palaia recognises it
  after you renamed or moved it, and links to it lead to the note it
  already has. An item whose text changed is never imported a second time:
  the preview names the note to update by hand (for an item that came in
  with an earlier palaia, or whose entry under **To file** was filed away
  already, it says only that it is already imported). A page that is twice
  in one export comes in once.
- **Passwords and keys stay with you.** Where a tool needs a key to export,
  you run the export on your own computer; only the exported files reach
  palaia.

## Three ways in

Your AI picks the one that fits; you can also take one yourself.

- **Your AI reads the files.** When the AI can read files on the computer
  that holds your old memory (Claude Code, Codex, Gemini CLI and similar),
  it reads them and sends them to palaia. For a note app's library, or an
  export too big for one go, it sends you to the dashboard or the command
  line instead, which take the whole export at once so links between notes
  keep working.
- **Upload a zip in the dashboard.** When you use your AI only in a browser
  or on your phone, zip the export and upload it under **Memories ›
  Import**. You see the same preview and import with one click (a zip of up
  to 16 MB, at most 8 MB per file in it). If the connection drops during
  the import, the page says palaia may still be importing; check again
  before you start it once more.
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
you hand the answer back, and it goes through the same preview.

## Every source

**Supported**: palaia imports it today. **On demand**: no importer yet; it
is built when people ask for it. **No way out**: the tool offers no export
at all.

| Source | Status | How to bring it in |
|---|---|---|
| palaia v2 | supported | The `.palaia/` folder of your v2 install. |
| basic-memory | supported | Its project folder, by default `~/basic-memory`. |
| MemPalace facts (its knowledge graph) | supported | A listing of its facts, which your AI makes with MemPalace's own tools. |
| MemPalace drawers | supported | The folder `mempalace export` writes. |
| Mem0 | supported | A listing your AI helps you make on your own computer, so your key stays there. |
| Zep | on demand | — |
| Supermemory | on demand | — |
| OpenClaw LanceDB memory (`memory-lancedb` plugin) | on demand | — |
| Letta agent file (`.af`) | on demand | — |
| Hermes memory providers (Honcho, Hindsight, Supermemory, OpenViking, Holographic) | on demand | — |
| Claude Code | supported | Its memory and instruction files in `~/.claude/` and in your projects. |
| OpenAI Codex | supported | Its memories in `~/.codex/`. |
| Gemini CLI | supported | `GEMINI.md` and its memories in `~/.gemini/`. |
| Cline | supported | The memory bank and rule files in your project. |
| Cursor | supported | The rule files in your project. |
| OpenClaw | supported | The memory files of its workspace, `~/.openclaw/workspace`. |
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
| Logseq DB version | supported | Its export as standard Markdown. |
| Foam | supported | Your workspace folder. |
| Dendron | supported | Your workspace folder. |
| Joplin | supported | An export as Markdown (not JEX). |
| Notion | supported | Notion's export as Markdown & CSV, in one import: the dashboard or the command line. |
| Evernote | supported | `.enex` files exported from the Evernote desktop app. |
| Roam Research | supported | Its JSON export. |
| Bear | supported | Its notes exported as Markdown. |
| Apple Notes | supported | Notes exported as Markdown (macOS 26 / iOS 26 and later). |
| Any Markdown folder | supported | Any folder of `.md` files. |

Attachments (images, PDFs) don't come along; the preview names each one
that is left out. [For developers](/developers/) and the [import
reference](https://github.com/byte5ai/palaia/blob/main/v3/docs/import-mappings.md)
say exactly what each source keeps and loses.
