# Client-side packages

What palaia installs *into* an agent, as opposed to what the hub serves it.

Connecting a client gives an agent the memory's tools. It does not make the
agent use them: in the SPEC-207 baseline runs, an agent with the tools
connected and no skill loaded answered a task whose house answer was in the
memory without ever opening it, and acknowledged a decision in prose without
saving it. These packages are the fix, in the one format that is not
vendor-specific — [Agent Skills](https://agentskills.io) (`SKILL.md`), with
~40 adopters.

## Packages

| Package | For | Teaches |
|---|---|---|
| [`skills/palaia-memory`](skills/palaia-memory/SKILL.md) | the default | Both halves: recall before deciding, resume with `build_context`, which memory to use, and the capture discipline. |
| [`skills/palaia-capture`](skills/palaia-capture/SKILL.md) | constrained agents | Saving only — the 4-field contract and drop-and-move-on, nothing about looking things up. |
| [`skills/palaia-messenger`](skills/palaia-messenger/SKILL.md) | any agent working alongside others | Register on start, check before picking up a task, reply-or-decline, and keeping a message short with a reference instead of pasted content. See [`docs/messenger.md`](../docs/messenger.md) for the full contract. |
| [`skills/palaia-migrate`](skills/palaia-migrate/SKILL.md) | an agent bringing an old memory in | What to ask, where each tool keeps its memory and how to get it out, which way to import it, and a preview before anything is written. Its body is the hub's migration guide verbatim (`server/src/palaia_hub/importers/migration_guide.md`, also served as each memory's `import_guide` tool); edit the guide and rewrite it with `PALAIA_UPDATE_GUIDE=1 uv run pytest server/tests/importers/test_migration_guide.py`. |
| [`skills/palaia-install`](skills/palaia-install/SKILL.md) | an assistant setting palaia up, before any hub exists | A guided, plain-language install: where it should live, the Tailscale key, the ready-to-paste cloud-config or the one-line installer, and reading `/var/log/cloud-init-output.log` when it does not come up. |

[`apple-notes/apple-notes-export.js`](apple-notes/apple-notes-export.js) is
no skill: the script the migration guide has the user run on a Mac to export
Apple Notes for the `apple-notes` import (`docs/import-mappings.md`). The
guide fetches it from `main`, so a change to the format it writes bumps its
`version` and the importer's `VERSIONS` together.

All five skills carry a `## Per-model notes` section, written with the vault
format's own variant markers (`[anthropic]`, `[openai]`, `[google]`) — the
same idea as per-model observation variants in a note, applied to skill
prose.

## How each agent gets them

There is one copy of every skill: `skills/<name>/SKILL.md`. Everything below
ships that file, and `server/tests/clients/test_skill_delivery_drift.py`
fails any copy that differs from it.

- **Every connected agent, with nothing installed.** The hub serves
  `palaia-memory` on each memory connection (not the curator's) as the MCP
  prompt `palaia-memory` (the skill's body) and the resource
  `skill://palaia-memory/SKILL.md` (the whole file)
  (`server/src/palaia_hub/gateway/skill_prompt.py`). Claude Code offers the
  prompt as `/mcp__<server>__palaia-memory`; other apps show prompts or
  resources in their own way, or not at all.
- **Claude Code: the plugin.** This directory is a plugin (below), and the
  repository is its marketplace:

  ```text
  /plugin marketplace add byte5ai/palaia
  /plugin install palaia@palaia
  ```

  It ships every skill here; `/plugin marketplace update palaia` fetches a
  new release's.
- **Claude Desktop: the extension.** Every `.mcpb` (the hub's personal
  download and the release's, `tools/build-mcpb`) declares `palaia-memory`
  as a prompt in its manifest.
- **The Claude apps' skill upload (claude.ai, Desktop, mobile).** They take
  a ZIP with one folder named like the skill. The dashboard's AI apps page
  hands it over (**Download ZIP**, served by `GET
  /api/connect/skills/<name>.zip`), and every release carries one per skill
  as an asset (`.github/workflows/v3-cut-release.yml`). Both come from
  `server/src/palaia_hub/client_skills.py`, which writes the same bytes
  every time.
- **Any other app that reads `SKILL.md` folders.** The AI apps page offers
  **Copy the skill** and **Download SKILL.md**, with the steps for that app
  (`v3/web/src/lib/skills.ts` holds the per-client steps; `palaia-install`
  is not offered there, since that page belongs to a hub that is already
  running). By hand, for Claude Code without the plugin:

  ```bash
  mkdir -p ~/.claude/skills/palaia-memory
  cp v3/clients/skills/palaia-memory/SKILL.md ~/.claude/skills/palaia-memory/
  ```

- **An assistant installing palaia.** `https://get.palaia.ai/skill` serves
  `skills/palaia-install/SKILL.md` from `main`.

The built hub carries this folder as `palaia_hub/shipped_skills`
(`server/pyproject.toml`'s `force-include`, and the image build copies it
before the wheel is made), so the prompt and the ZIPs need no checkout.

## The plugin wrapper

[`.claude-plugin/plugin.json`](.claude-plugin/plugin.json) makes this
directory the plugin `palaia`, so every skill under `skills/` installs as one
unit. Its marketplace manifest sits at the repository's root,
[`/.claude-plugin/marketplace.json`](../../.claude-plugin/marketplace.json),
because that is the one place `/plugin marketplace add <owner>/<repo>` reads;
its one plugin's `source` is `./v3/clients`, and the lint below fails any
skill package that no listed plugin would ship. To try a change for one
session:

```bash
claude --plugin-dir v3/clients
```

## The Telegram channel plugin

[`channel/`](channel/) is a second plugin, `palaia-channel`, and no skill: a
Claude Code *channel* (research preview) that brings the Telegram messages
palaia routes to a session (`kind: session`) into a running Claude Code
session, and sends its answers back through palaia's send permissions.
Claude Code starts it as a local process; it needs Node.js 18 or later and
holds no state. It is listed in the same root marketplace manifest.
`channel/palaia-proxy.mjs` is a byte-identical copy of the desktop bundle's
proxy (`v3/tools/build-mcpb/proxy/`), which
`server/tests/clients/test_channel_plugin_files.py` keeps in step; change
the original and copy it over. Setup and what it deliberately does not do:
[`docs/telegram.md` §11](../docs/telegram.md); the design:
[SPEC-708](../specs/SPEC-708-claude-code-channel.md).

```bash
claude plugin marketplace add byte5ai/palaia
claude plugin install palaia-channel@palaia
claude --dangerously-load-development-channels plugin:palaia-channel@palaia
```

The hub's own add-on marketplace is the dashboard's Marketplace page, not
this one. Every manifest, the channel plugin's included, carries
`v3/VERSION`'s version (Claude Code updates a plugin only when that
changes) — `server/tests/test_version_drift.py` refuses any other — and,
with the skills' frontmatter, they are linted in CI —
`server/tests/clients/test_skill_format.py`, or by hand:

```bash
cd v3 && uv run python server/tests/clients/skill_lint.py
```

`palaia-install` never restates an install command: it tells the assistant
to read `v3/deploy`'s real files and `v3/VERSION`, and
`server/tests/clients/test_install_skill_drift.py` checks that every path,
URL and command it does quote still matches what `v3/deploy` ships — and
runs the cloud-config key edit it prescribes against the real file.

## Effectiveness runs

Prose aimed at a model can only be verified by running a model. The harness in
`v3/server/tests/effectiveness/` gives the real `claude` CLI a task that never
mentions memory, over a real hub on the golden vault, and records which tool
calls actually happened. It is excluded from CI (real model calls) and gated.
The CLI runs with a throwaway Claude Code configuration, never your own
settings, plugins or login, so it needs a credential in the environment:
`CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) or `ANTHROPIC_API_KEY`
(`server/tests/claude_sandbox.py` explains why):

```bash
cd v3 && PALAIA_EFFECTIVENESS=1 CLAUDE_CODE_OAUTH_TOKEN=... \
    uv run pytest server/tests/effectiveness -s -v -rs
```

Read `server/tests/effectiveness/harness.py` before changing a word of the
memory/capture skills, or `server/tests/effectiveness/messaging_harness.py`
before changing a word of the messenger skill — each explains its own
probes, the no-skill baseline they are compared against, and why the
evidence is collected server-side.
