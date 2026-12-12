# Golden fixture: a whole `~/.openclaw`

`source/` is a `~/.openclaw` folder, made on 2026-12-11 with **OpenClaw
2026.12.8** (npm `openclaw@2026.12.8`, build `d62c572`) installed in a
throwaway npm prefix with a temporary `HOME`; no model, channel or key was
configured. Absolute paths OpenClaw wrote (`sourcePath`) were rewritten to
`/home/user/…`. Every person and fact is invented for the test.

What is real output of OpenClaw and what is not:

| Files | Made by |
|---|---|
| `workspace/` folder, `workspace-ops/` with `BOOTSTRAP.md`, `IDENTITY.md`, `SOUL.md`, `USER.md` (the unfilled template) | OpenClaw: `openclaw setup --baseline`, `openclaw agents add ops --non-interactive --workspace ~/.openclaw/workspace-ops` |
| `wiki/main/`, `wiki/ops/`: `WIKI.md`, `index.md`, every folder's `index.md`, `inbox.md` (in `ops` as created), `reports/`, `sources/vendor-call.md`, `sources/oncall.md`, `syntheses/freight-vendors.md` | OpenClaw: `openclaw plugins enable memory-wiki`, `openclaw config set plugins.entries.memory-wiki.config.vault.scope agent`, `openclaw wiki init --agent <id>`, `openclaw wiki ingest <file> --agent <id>`, `openclaw wiki apply synthesis "Freight vendors" --agent main …`, `openclaw wiki compile`, `openclaw wiki lint` |
| `wiki/main/entities/priya-nair.md`, the line added to `wiki/main/inbox.md` | Written by hand as a user edits the vault (entity pages come from an agent's `wiki_apply`, which needs a model), then `openclaw wiki compile` added its Related block |
| `workspace/MEMORY.md`, `USER.md`, `users/<profile>/USER.md`, `memory/*.md`, `DREAMS.md`, `memory/dreaming/`, `memory/imports/`; `workspace-ops/MEMORY.md`, `workspace-ops/memory/` | Written by hand in the layout and formats of the docs and the source (an agent writes them during conversations, which needs a model): the session-memory hook's `# Session: …` files follow `src/hooks/bundled/session-memory/handler.ts` |
| `knowledge/stores/<id>/vault/private/` | The Knowledge plugin's own sample vault (`extensions/knowledge/fixtures/sample-vault/` in openclaw/openclaw at `87c4681`, MIT), placed where a store keeps it; `claims/pilot-size-early.md` (a `superseded` record) written by hand in its format. Knowledge has no CLI; its records are written by an agent's tools |

`AGENTS.md` files (the workspace's and the wiki's) are not part of this
fixture: in the repository an AI tool would read such a file as
instructions for whoever works here.
`server/tests/importers/test_openclaw_import.py` builds them in memory.

Not produced here: a quarantined (untrusted) memory file, which OpenClaw
marks only in its database; a memory-wiki bridge page (needs a running
Gateway; built in memory by the tests from `extensions/memory-wiki/src/bridge.ts`).
