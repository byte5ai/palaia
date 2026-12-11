## OpenClaw

On the computer that runs OpenClaw (its Gateway), with the user's go to
read there. Paths start at `~/.openclaw` (`~/.openclaw-<profile>` for a
named profile; `$OPENCLAW_STATE_DIR` when set) and stay the same in every
call.

1. Agents and workspaces: `openclaw agents list --json` gives each agent's
   `id` and `workspace`. From each workspace send `MEMORY.md`, `USER.md`,
   `users/*/USER.md` and `memory/` (with `memory/dreaming/` and
   `memory/imports/` if you like; they are reported, not imported), plus
   `SOUL.md` or `IDENTITY.md` so palaia recognises the workspace. A
   workspace inside `~/.openclaw` keeps its path (`workspace/MEMORY.md`,
   `workspace-ops/MEMORY.md`); one elsewhere is sent as
   `workspace-<agent id>/…`, so it is told apart and named by its agent.
2. Wiki: if `~/.openclaw/wiki/` exists (`openclaw wiki status --agent <id>
   --json` names `vaultPath`), send each vault's `.md` files with its
   `WIKI.md` (`wiki/main/…`; a vault elsewhere as `wiki/<agent id>/…`).
3. Knowledge: if `~/.openclaw/knowledge/stores/` exists, send each store's
   `vault/` `.md` files (`knowledge/stores/<id>/vault/…`).
4. Send these with `source` `openclaw`, one folder per call.
5. Memory plugins: `openclaw config get plugins.slots.memory` names the
   active one. `memory-lancedb`, or `openclaw ltm list --agent <id>`
   listing anything: follow `import_guide` with `source`
   `openclaw-lancedb`. The Honcho plugin: `openclaw honcho status` names
   its workspace and each agent's peer; follow `import_guide` with
   `source` `honcho`, with `workspace` that workspace (default `openclaw`)
   and one card per agent, `("<agent's peer>", "<peerName>")` (peers are
   `agent-<agent id>`, an older install's default agent `openclaw`;
   `peerName` defaults to `owner`).
6. Before the preview, run `openclaw doctor` and tell the user which
   memory files OpenClaw quarantined (check `memory-provenance`): they
   import like the rest, so the user may want to review them.

Never send `openclaw.json`, `credentials/`, `agents/` (sessions and keys),
`state/` or any `.sqlite` file. Standing intents live only in that
database: follow `import_guide` with `source` `openclaw-intents`.
