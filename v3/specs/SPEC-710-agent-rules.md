---
id: SPEC-710
title: Agent rules — rules as data, a session-start briefing, and agent files kept in sync on computers
phase: 7
depends_on: [SPEC-207, SPEC-703, SPEC-705, SPEC-707]
model: opus-5
effort: high
status: in-progress
---

# SPEC-710: Agent rules

## Goal
Issues #521 and #522, both in 3.0.0. Rules an agent must always follow
were kept as memory notes and agents were told to look them up. That is
pull-only and loses: sessions skip the lookup, and the one pushed channel
(server instructions) was cut off when it grew too long. And with several
AI tools on several computers, `CLAUDE.md`, `AGENTS.md` and `GEMINI.md`
copies and per-tool hooks drift apart.

This SPEC makes rules first-class data in palaia, **delivers** them to every
session at its start, and keeps the instruction files and hooks of every
connected computer in sync from one place, with history, without palaia
ever taking over a file or running code on a computer that its owner did not
agree to there.

## Words
- **Rule**: one instruction for agents, a sentence or a short paragraph.
  `always` rules are part of every briefing they apply to; `situational`
  rules are a trigger ("before a release") plus what to look up in memory,
  so their content stays in a memory and the briefing carries one line.
- **App**: an AI tool palaia knows (`claude-code-cli`, `codex`,
  `gemini-cli`, `antigravity`, `claude-desktop`, `claude-ai`, `chatgpt`,
  `grok`, `lm-studio`, `generic` = any other). The ids are those of the
  dashboard's AI apps catalog (`web/src/lib/clients.ts`), with `antigravity`
  split from `gemini-cli` because it reads other files and hooks.
- **Project**: a named code project, recognised by its git remotes
  (`github.com/owner/repo`) and, optionally, folder paths.
- **Briefing**: the text a session gets at its start: the `always` rules and
  the triggers that apply to its app and project, in precedence order,
  within a size budget.
- **Agent text**: free Markdown palaia keeps for the instruction files (the
  `AGENTS.md` content of #522): one global text and one per project.
- **Agent file**: an instruction file on a computer (`~/.claude/CLAUDE.md`,
  `~/.codex/AGENTS.md`, a repo's `AGENTS.md` …) into which palaia writes
  **its block**, marked, and nothing else.
- **Hook**: a command an AI tool runs at a point of its loop (session start,
  before a tool …). palaia's own **briefing hook** delivers the briefing;
  **your hooks** are commands you define once in palaia for all computers.
- **Computer**: a device signed in with the `palaia` program (SPEC-705).

## Research basis (checked 2026-12-21)
| App | Instruction files it reads | Session-start hook | Server instructions |
|---|---|---|---|
| Claude Code | `~/.claude/CLAUDE.md` (or `$CLAUDE_CONFIG_DIR/CLAUDE.md`), `CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md` from the working folder up; `AGENTS.md` only when no `CLAUDE.md`/`CLAUDE.local.md` exists there (default mode) | `SessionStart` in `settings.json` `hooks` (command); `hookSpecificOutput.additionalContext` or plain stdout; **10,000 characters** per field | used; cut at **4,096** characters |
| Codex | `$CODEX_HOME/AGENTS.override.md` else `AGENTS.md`; then git root → working folder, one file per folder (`AGENTS.override.md`, `AGENTS.md`, fallbacks); 32 KiB total | `SessionStart` in `$CODEX_HOME/hooks.json` (same shape as Claude Code); a non-managed hook runs only after the person trusted its exact hash in `/hooks`; about 2,500 tokens | used; no documented cap |
| Gemini CLI | `~/.gemini/GEMINI.md`, `GEMINI.md` in workspace folders and parents (`context.fileName` can add `AGENTS.md`) | `SessionStart` in `~/.gemini/settings.json` `hooks`; handler has `name`; timeout in ms; `additionalContext` | documented as used; a 2025 report says it does not arrive (unverified today) |
| Antigravity | `~/.gemini/AGENTS.md`, `~/.gemini/GEMINI.md` (+ `config/` variants), workspace `AGENTS.md`, `GEMINI.md`, `.agents/rules/`; 24,000 bytes per file | `SessionStart` in `~/.gemini/config/hooks.json`, entries keyed by a hook name; output `injectSteps[].systemMessage.systemMessage` | unverified |
| Claude Desktop, claude.ai, ChatGPT, Grok, LM Studio | none on the person's computer | none | claude.ai/Desktop: user reports say instructions do not reach the model (unverified); others unverified |

Sources: code.claude.com/docs/en/memory, /hooks, /mcp, /plugins/manifest-reference;
developers.openai.com/codex/guides/agents-md; learn.chatgpt.com/docs/hooks,
/docs/extend/mcp; gemini-cli `docs/cli/gemini-md.md`, `docs/hooks/reference.md`;
antigravity.google/docs/rules, /docs/hooks; modelcontextprotocol.io spec
2025-11-25 and 2026-07-28 (`instructions` is a hint a client MAY use).

Conclusion: every app that reads files on a computer also has a
session-start hook, so a hook is the push channel there; apps without local
files get only what the server instructions and tools carry, which is weaker
and is said so on the dashboard.

## Fixed design points (do not weaken)
- **Rules live in their own store, not in a memory.** Rules are instructions,
  memories are data: a memory write scope, the curator, consolidation,
  imports and add-ons must never be able to change what every agent is told
  to do. Rules span all memories and apps, need structured scope and a
  deterministic, size-bounded rendering. Situational content stays in
  memories; a situational rule points to it.
- **Only the owner writes rules, agent texts and hooks**: on the dashboard
  with the owner's sign-in (owner-only routes, in every mode), or through
  the admin tools (`hub:admin`, SPEC-703), where every write is shown as a
  preview first and lands in Settings › Activity. Nothing else writes them:
  not memory tools, not the curator or consolidation, not palaia agents
  (they never get admin tools), not a computer (its key reads and reports
  only), not an import without the owner's confirmation of each rule.
- **Every change is a new version**; nothing is rewritten. Each rule, agent
  text and hook keeps its versions with time, author and kind of change.
  Restoring an old version makes a new one. A removed rule stays restorable.
  Removing a rule takes it out of the overrides of other rules, and each
  rule changed that way gets its own new version in the same write.
- **Precedence is fixed and visible.** Four levels, from general to
  specific: (1) global, all apps; (2) global, some apps; (3) project, all
  apps; (4) project, some apps. The briefing lists them in that order under
  one sentence that says the later, more specific rule wins when two
  disagree. A rule may name rules of a *less* specific level it
  `overrides`; wherever it applies, those are left out. An override of an
  equal or more specific level is refused, so there are no cycles. So is a
  change or restore of a rule that another rule overrides, when it would
  make the rule as specific as that one or more, or move it to another
  project.
- **Budgets are enforced when writing, not by cutting later.** A save that
  would make any briefing (every app × every project and "no project")
  longer than the budget is refused with the app, project and length it
  would reach; a removal too, since the rules it overrode apply again. Only
  a briefing that already is over the budget may still be made shorter.
  The budget setting cannot be lowered below the longest
  current briefing. Rendering still cuts defensively (whole rules only, with
  a line naming how many were left out and the tool that has them).
- **A session gets each rule once.** Per app and computer the briefing comes
  either by palaia's hook (the default where the app has hooks) or, if the
  person declines the hook, inside palaia's block of the app's user-level
  instruction file. Agent texts always go into files. Server instructions
  carry the general rules only (level 1) as a short digest.
- **palaia writes only its block, and only where it was let.** A block is
  the text between `<!-- palaia:begin … -->` and `<!-- palaia:end -->`.
  Text outside it is never changed. palaia adds a block to an existing file
  it did not create only after the person said yes for that file on that
  computer; it creates a missing file only for an app the person set up.
- **The hub sends content, never paths or commands to run unapproved.** The
  `palaia` program decides from its own fixed table which files belong to
  which app, and which repos are registered on this computer. A hook command
  from palaia runs on a computer only after a person approved that exact
  version there; the program keeps the approved command itself and runs only
  that one, so a changed hub cannot run anything new on a computer.
- **Local edits win until the person chooses.** A block changed by hand is
  not overwritten: the file is reported as changed here, on the computer and
  on the dashboard, until the person takes palaia's version or keeps theirs
  (which pauses that file).
- **Nothing happens on a computer without `palaia agents setup` there**, and
  "Stop on this computer" on the dashboard removes everything palaia put
  there at the next sync.

## Data model (`<home>/agent_rules.json`, one `StateFile`)
```jsonc
{
  "schema_version": 1,
  "revision": 12,                 // +1 on every change of anything below
  "settings": {"briefing_max_chars": 6000, "instructions_digest": true},
  "rules": [{
    "id": "r-7f3k2q",             // generated, stable
    "text": "Commit messages are in English.",   // 1..1000 chars, one paragraph
    "kind": "always",             // always | situational
    "when": null,                 // situational: "before a release" (1..200)
    "recall": null,               // situational: what to look up (1..200), optional
    "project": null,              // null = global, else a project id
    "apps": [],                   // [] = all apps, else app ids
    "overrides": [],              // rule ids of less specific levels
    "reason": "Team-wide repos.", // optional, 0..1000; dashboard only
    "review_by": null,            // optional date (YYYY-MM-DD)
    "enabled": true,
    "removed": false,
    "order": 3,                   // position within its level
    "version": 2,
    "created": {"at": "…", "by": "owner"},
    "updated": {"at": "…", "by": "admin-tool:claude-code (laptop)"},
    "history": [{"version": 1, "at": "…", "by": "owner", "change": "created",
                 "snapshot": {"text": "…", "kind": "always", "when": null,
                              "recall": null, "project": null, "apps": [],
                              "overrides": [], "reason": "", "review_by": null,
                              "enabled": true, "removed": false}}]
  }],
  "projects": [{
    "id": "palaia", "name": "palaia",
    "remotes": ["github.com/byte5ai/palaia"],   // normalised host/path
    "paths": [],                                 // absolute or ~/ folder paths
    "text": {"body": "…", "version": 3, "updated": {…}, "history": […]},
    "version": 1, "created": {…}, "updated": {…}, "history": […]
  }],
  "global_text": {"body": "", "version": 0, "updated": null, "history": []},
  "hooks": [{
    "id": "h-2m9x1c", "name": "format-on-edit",
    "event": "post_tool_use",     // session_start | user_prompt | pre_tool_use | post_tool_use | stop | session_end
    "matcher": "Edit|Write",      // passed through; tool names differ per app
    "command": "npx prettier --write \"$FILE\"",  // 1..2000 chars
    "timeout_s": 30,              // 1..600
    "apps": ["claude-code-cli", "codex"],          // non-empty; hook-capable apps only
    "enabled": true, "removed": false,
    "version": 1, "sha": "…",     // sha256 over event, matcher, command, timeout_s
    "created": {…}, "updated": {…}, "history": […]
  }],
  "devices": {"<device id>": {"stopped": false, "report": {…}, "reported_at": "…"}}
}
```
- Removing a project fails while rules point at it (409, naming them).
- `history` holds at most 100 versions per item; older ones are dropped
  from the front (the journal keeps that they happened).
- Remote normalisation: lower-case host, no scheme, user, port, trailing
  `/` or `.git`; `git@host:owner/repo` → `host/owner/repo`.
- Texts refuse the marker strings `palaia:begin` / `palaia:end` and any
  control character except newline and tab; the renderer escapes a marker
  line again in case one slipped through.
- Authors (`by`): `owner` (dashboard sign-in), `admin-tool:<connection>`
  (SPEC-703's caller description), `import:<owner|admin-tool…>`.

## Briefing (one renderer, `agent_rules/render.py`)
`render_briefing(store, app, project_id | None, budget)` returns text and
facts (length, rule ids, left out). Empty when nothing applies, so an
install without rules delivers nothing. Shape:

```
## palaia rules
These rules come from palaia, set by its owner. They apply to every session
of <App> in <project>. Where two disagree, the later, more specific one wins.

### Always
- Commit messages are in English.
### For Codex
- …
### For project palaia
- …
### Look it up in palaia first
- Before a release: recall "release checklist".
```
- Sections without rules are left out. A rule with several lines is one
  bullet with indented continuation lines.
- `generic` gets the levels for all apps only.
- **Server instructions**: when `instructions_digest` is on and level-1
  `always` rules exist, `profile_instructions` gets a rules block after the
  memory habits: one line ("RULES: these palaia rules, set by its owner, apply to every session:") and as
  many whole level-1 rules as fit in 1,200 characters, then a pointer to
  `rules_briefing`. The 4,096 limit (`INSTRUCTIONS_LIMIT`) stays the
  total; purposes keep shrinking first. Profiles are rebuilt when rules
  change. A CI test fails when palaia's fixed text plus the largest rules
  block can exceed 4,096.

## Agent files (`render_file_block`)
`render_file_block(store, level, project_id | None, apps, include_rules, include_text)`:
the global or project agent text — only with `include_text` (some app that
reads this file has the agent text chosen for it) — then — only with
`include_rules` (the apps in file mode that read this file) — the rules of the levels that file
serves (user-level file: levels 1–2; project file: levels 3–4), rules for
only some of the reading apps labelled "(Codex only)". Wrapped in:

```
<!-- palaia:begin — managed by palaia (Agent rules). Edit it there; changes here are reported, not kept. -->
…
<!-- palaia:end -->
```

Which file each app gets (fixed in the `palaia` program):
| App | User level | Project level (registered repos only) | Hook config |
|---|---|---|---|
| `claude-code-cli` | `$CLAUDE_CONFIG_DIR/CLAUDE.md`, else `~/.claude/CLAUDE.md` | `CLAUDE.local.md` | `$CLAUDE_CONFIG_DIR/settings.json`, else `~/.claude/settings.json` |
| `codex` | `$CODEX_HOME/AGENTS.md` (warns when a non-empty `AGENTS.override.md` would win) | `AGENTS.md` | `$CODEX_HOME/hooks.json` |
| `gemini-cli` | `~/.gemini/GEMINI.md` | `GEMINI.md` | `~/.gemini/settings.json` (`hooks`) |
| `antigravity` | `~/.gemini/GEMINI.md` when Gemini CLI is set up too (one shared block), else `~/.gemini/AGENTS.md` | `AGENTS.md` when Codex is set up, else `GEMINI.md` when Gemini CLI is, else `AGENTS.md` | `~/.gemini/config/hooks.json` |

So every app reads palaia's block once; a file read by two apps carries one
block for both. A file palaia creates in a repo is added to that repo's
`.git/info/exclude` (and taken out again on removal), so palaia never adds
a file to someone's commits.

## Hooks
- **Briefing hook**, per app in hook mode: the app runs
  `"<palaia>" agents hook briefing --app <app>` at session start (`<palaia>`
  = absolute path of the program at setup). It reads the app's input on
  stdin (`cwd`; Antigravity: `cwd`, else `workspacePaths[0]`), finds the
  repo and its remotes itself (reads `.git` / `gitdir:` / `commondir`, no git
  binary), asks the hub for the briefing (5 s budget) and prints it in the
  app's format: `{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":…}}`
  for Claude Code, Codex and Gemini CLI, `{"injectSteps":[{"systemMessage":{"systemMessage":…}}]}`
  for Antigravity. Offline it prints the last briefing it got for that app
  and project, marked with its date; with none, nothing. The project is the
  one the hub last named for exactly that working folder with the same
  remotes; any other folder gets the copy without a project, never a
  neighbour's. An answer is kept as that copy only while the setup still
  runs, still serves the app and is for the sign-in that was asked. When the
  last sync
  is older than 10 minutes it also syncs (within the same budget; a slow hub
  never delays a session by more than the budget). It always exits 0.
- **Your hooks**: each enabled hook is written, for each of its apps that
  has its event, as an entry whose command is
  `"<palaia>" agents hook <hook id> --app <app> --sha <binding>`; the
  binding is a hash of hook id, app, the app's event, matcher, command and
  timeout of the version the entry was written for. That runs the command
  **this computer approved** for that id (`sh -c`, Windows `cmd /c`),
  passing stdin, stdout, stderr and the exit code through, and only when
  the entry's app is set up here and its binding equals that of the
  version approved on this computer for that app (issue #1269). Any other
  entry runs nothing and exits 0, wherever it sits: a paused or earlier
  hook config, an entry another app's config kept, one written by an older
  palaia (until the next sync rewrites it). A new or changed version waits for
  `palaia agents approve` (shows event, apps, matcher, command); until then
  the old approved version keeps running, or none. An approved version
  takes effect only once palaia has written its entry (event, matcher) into
  the hook config of each of its apps: while one of those configs is changed
  by hand, paused or damaged, the version keeps waiting and the old one is
  written back, so an old entry never starts a new command. Event names per app:

  | palaia | Claude Code | Codex | Gemini CLI | Antigravity |
  |---|---|---|---|---|
  | `session_start` | SessionStart | SessionStart | SessionStart | SessionStart |
  | `user_prompt` | UserPromptSubmit | UserPromptSubmit | BeforeAgent | — |
  | `pre_tool_use` | PreToolUse | PreToolUse | BeforeTool | PreToolUse |
  | `post_tool_use` | PostToolUse | PostToolUse | AfterTool | PostToolUse |
  | `stop` | Stop | Stop | AfterAgent | Stop |
  | `session_end` | SessionEnd | SessionEnd | SessionEnd | — |

  Timeouts are written in each app's unit (Gemini CLI: ms).
- **Owned entries**: an entry is palaia's when its command starts with the
  quoted program path followed by ` agents hook `. Gemini CLI entries also
  carry `"name": "palaia-<id>"`; Antigravity entries are keyed
  `palaia-<id>` / `palaia-briefing`. Other entries are never touched. JSON
  is edited in place, keeping key order and the person's entries; a file
  that does not parse as JSON is left alone and reported as damaged. Where
  the person's own events put palaia's entries in another order of events,
  that is no change by hand; the order within one event counts. A file that
  cannot be read or written is reported as `error` for its hooks, and
  `setup`, `sync` and `approve` fail with its name.
- Codex asks the person to trust a new or changed hook entry in `/hooks`.
  The briefing entry never changes with rules, texts or hooks, so that is
  once per computer; the entry of one of the person's hooks changes with its
  binding, so Codex asks again after each approved change of its event,
  matcher, command or timeout.
  `palaia agents setup` and `palaia agents approve` say so.

## On a computer (`palaia agents …`)
```
palaia agents setup [--app A …] [--hook|--no-hook] [--files|--no-files] [--yes]
palaia agents sync [--dry-run] [--quiet]
palaia agents status
palaia agents diff
palaia agents resolve <file> --take-palaia | --keep-mine
palaia agents approve [<hook id> …] [--yes]
palaia agents repo add [<folder>] | repo remove [<folder>]
palaia agents remove [--app A …]
palaia agents hook <briefing --app A | hook id --app A --sha S>   (run by the apps)
```
- `setup` finds the apps present (config folder or program on `PATH`),
  asks per app: rules by hook (default) or in the file, agent text in the
  file, and for every existing file palaia did not create whether it may
  add its block. Non-interactive only with `--yes` and explicit choices. It
  records the choices in `agents.json` in the config folder (SPEC-705 state
  rules: atomic, owner-only) and runs a first sync.
- `agents.json` records the sign-in it was set up for (hub address and
  device id). Its repos, consent per file, approvals and cached briefings
  belong to that sign-in only: signed in to another hub (or again, as a new
  device), `setup`, `sync`, `approve`, `diff`, `resolve` and `repo add`
  refuse, the hub signed in to now is told nothing, the briefing hook stays
  silent and approved hooks run nothing, until `remove` has taken out what
  palaia put there for the earlier sign-in and a new `setup` ran.
- `sync` sends the hub what it serves (apps and modes, registered repos with
  their remotes, read again from the repo at each sync, its last revision)
  and gets back blocks, hooks and whether
  this computer was stopped. Per file:
  - block as palaia last wrote it → replaced by the new one;
  - block changed by hand → left as it is, state `changed`;
  - block gone from a file palaia keeps → state `removed`, not re-added;
  - markers broken or doubled → left alone, state `damaged`;
  - file palaia may not write (no consent) → nothing.
  It then reports each file's and hook's state to the hub.
- `resolve <file>` takes a path (from the working folder, `~/` from home)
  first, among every file palaia keeps; only when none is that file, the
  name `status` shows. A name that fits more than one file is refused with
  their full paths.
- `resolve --take-palaia` writes palaia's block over the local one;
  `--keep-mine` pauses that file (state `paused`) until `resolve
  --take-palaia`.
- `remove` (and a stop from the dashboard) takes out palaia's blocks and
  hook entries, deletes files palaia created that are then empty, and undoes
  its `.git/info/exclude` lines (one that another registered worktree of the
  repo still needs stays until the last one goes). Text the person added
  after a block keeps its own line. The local approvals and the briefing
  cache are deleted with them, so after "Resume" every hook waits for
  approval again.
- Scheduling: palaia installs no service; the briefing hook syncs at session
  starts. `palaia agents sync` can be run by hand or from the person's own
  scheduler.

## Device endpoints (`X-Palaia-Device`, `Cache-Control: no-store`)
- `POST /gateway/v1/agents/briefing` `{app, cwd?, remotes: []}` →
  `{text, chars, revision, project: {id, name} | null}`; a stopped
  computer gets an empty text.
- `POST /gateway/v1/agents/sync` `{revision?, apps: [{app, mode: "hook"|"file", files}], user_slots: [{slot, apps, include_rules, include_text}], repos: [{repo, path, remotes, slots: [{slot, apps, include_rules, include_text}]}]}` →
  `{revision, stopped, user_slots: [{slot, content}], repos: [{repo, project, slots: [{slot, content}]}], hooks: [{id, name, event, matcher, command, timeout_s, apps, version, sha}]}`.
  A slot is the device's own name for a file: user level `claude`, `codex`,
  `gemini`, `antigravity`; project level `claude-local`, `agents`, `gemini`.
  The device says which slots it serves, which apps read each, whether
  rules go in (some reading app is in file mode) and whether the agent text
  goes in (some reading app has it chosen; `include_text` defaults to true);
  the hub answers with the
  block's content, or `null` when palaia has nothing for that slot (the
  device then takes an unchanged block out). The device reads an answer as
  long as the limits above allow for the slots it asked for, and refuses a
  longer one with an error, never a cut-off text. `repo` is the first 12 hex
  digits of the sha256 of the repo's path.
- `POST /gateway/v1/agents/report` `{revision, apps, files: [{slot, level, apps, repo?, path, state, detail?}], hooks: [{id, app, approved_version, pending_version, state, detail?}]}` → `204`.
  `path` is shown home-relative (`~/.codex/AGENTS.md`), a repo file as
  `<repo folder>/<file>` unless another registered repo's folder has the
  same name (then home-relative too); file states
  `in_sync`, `changed`, `removed`, `paused`, `damaged`, `declined`,
  `error`; the fields of a file entry are text (`apps` a list of text or
  `null`), and a report with any other type there is refused with 422 and
  not kept; hook states `approved`, `waiting`, `not_supported`, `changed`,
  `damaged`, `error`. After `remove` the report names no app; the dashboard
  shows such a computer as not set up.
A device that signs out loses its entry in `devices`.

## Dashboard (`/api/agent-rules`, owner-only writes and computers)
| Route | Use |
|---|---|
| `GET /api/agent-rules` | everything above but history, plus `apps` catalog and per rule `review_due` |
| `POST /api/agent-rules/rules`, `PUT …/rules/{id}`, `DELETE …/rules/{id}` | create, change (incl. enable), remove |
| `GET …/rules/{id}/history`, `POST …/rules/{id}/restore {version}` | versions |
| `POST /api/agent-rules/import {text, project?, apps?, kind, apply}` | one rule per bullet or paragraph; `apply: false` previews |
| `POST …/projects`, `PUT …/projects/{id}`, `DELETE …/projects/{id}` | projects |
| `PUT /api/agent-rules/texts/global`, `PUT …/texts/projects/{id}` `{body}` | agent texts |
| `GET …/texts/{key}/history`, `POST …/texts/{key}/restore {version}` | text versions (`key` = `global` or `project:<id>`) |
| `POST …/hooks`, `PUT …/hooks/{id}`, `DELETE …/hooks/{id}` | your hooks |
| `PUT /api/agent-rules/settings` | budget, digest |
| `POST /api/agent-rules/preview {app, project?}` | briefing + file block + lengths |
| `GET /api/agent-rules/devices`, `POST …/devices/{id}/stop`, `POST …/devices/{id}/resume` | computers; the list, too, only for the signed-in owner, like `/api/devices` |

Page **Agent rules** (sidebar, next to AI apps), tabs:
- **Rules**: grouped by the four levels, filter by app and project, add and
  edit in a dialog (text, always/situational with when and look-up, project,
  apps, overrides, reason, review date), switch on and off, history with
  restore, "Due for review" marker, import from pasted text with a preview.
  A preview card picks an app and project and shows the briefing with its
  length against the budget.
- **Projects**: name, remotes, folders, and the project's agent text.
- **Agent files**: the global agent text, and per app what lands in which
  file (preview).
- **Hooks**: your hooks; per computer whether each is approved there. A
  report about another version than the current one is shown as not synced
  yet, not as approved.
- **Computers**: per computer, its apps, files and hooks with their state
  (in sync, changed here, removed here, paused, damaged, waiting for
  approval), last sync, and "Stop on this computer" / "Resume"; with no
  computer set up, the two commands to install `palaia` and run
  `palaia agents setup`.
- **How each app gets the rules**: one row per app with its channel (hook,
  file, server instructions only), honest about the apps that read no files.
The page needs the dashboard sign-in, like Credentials and Devices. When it
cannot load the state again after a change, it says so and allows no change
of rules, projects, texts or hooks until it can.

MCP App question (MASTERPLAN §4 rule 8): no new app. Editing rules is
security-sensitive administration; reading them is one tool's text.

## MCP
- Agent-facing, on every tool set except the curator's and consolidation's:
  `rules_briefing {project?, cwd?, git_remote?, app?}` (read-only),
  returning the briefing; `app` defaults from the connection's `clientInfo`
  name where known, else `generic`. The MCP prompt `palaia-rules` returns
  the general briefing. A tool set's hidden tools can hide the tool; no
  extra flag.
- Admin family (SPEC-703), one tool per route:
  `palaia_agent_rules_list`, `palaia_agent_rule_create`,
  `palaia_agent_rule_update`, `palaia_agent_rule_remove`,
  `palaia_agent_rule_history`, `palaia_agent_rule_restore`,
  `palaia_agent_rules_import`, `palaia_agent_rules_preview`,
  `palaia_agent_project_create`, `palaia_agent_project_update`,
  `palaia_agent_project_delete`, `palaia_agent_text_set` (global),
  `palaia_agent_project_text_set`, `palaia_agent_text_history`,
  `palaia_agent_text_restore`,
  `palaia_agent_hook_create`, `palaia_agent_hook_update`,
  `palaia_agent_hook_delete`, `palaia_agent_rules_settings_set`,
  `palaia_agent_sync_status`, `palaia_agent_sync_stop`,
  `palaia_agent_sync_resume`. Every write has `confirm="always"` with a
  preview that quotes the text as it will be delivered.
- The `palaia-memory` skill says: when no full "palaia rules" block reached
  the session, also when only the `RULES:` summary of the server instructions
  did, call `rules_briefing` before the first task.

## Events and audit
- `agent_rules.changed` `{what: rule|project|text|hook|settings|device, id, change, by, revision}`.
- `agent_rules.device_conflict` `{device, slot, path, state}` when a report
  newly shows `changed`, `removed` or `damaged`.
- Admin tool calls are in Settings › Activity; every item's history names
  author and time; device reports are kept per device (latest).

## Migration
Nothing changes for an existing install until someone adds a rule: no
store file is written, the briefing is empty, server instructions are
byte-identical, no computer is touched until `palaia agents setup` runs
there. Old `palaia` programs ignore the new endpoints. Rules that were
memory notes come over through import (an AI app reads them with the memory
tools and calls `palaia_agent_rules_import`; the owner confirms the list).

## Tests (each can go red)
- Precedence: levels order, overrides, refused overrides, apps filter,
  `generic`, situational lines; budget refusal names app and project;
  budget lowering refused; defensive cut.
- Store: versions, restore, remove/restore, history cap, project in use,
  marker and control-character refusal, owner-only routes, admin tools
  confirm, parity, golden snapshots, events.
- Instructions: no rules → byte-identical; digest within 4,096 with longest
  purposes; profile rebuild on change.
- Device endpoints: auth, stopped device, slots, report → dashboard state,
  conflict event.
- `palaia` program: block splice (create, replace, local edit kept,
  removed, damaged, paused), consent refusal, `.git/info/exclude`, JSON
  hook editing keeps foreign entries and order, per-app formats and event
  names, approval gating (unapproved command never runs, old approved one
  does), briefing output per app, offline cache, remove leaves no trace.
- Dashboard: rules list by level, editor validation, preview meter,
  computers states, five languages, a11y.
