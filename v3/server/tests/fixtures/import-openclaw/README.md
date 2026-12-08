# Golden fixture: OpenClaw workspace

`source/` is a synthetic `~/.openclaw/workspace/`. Formats from
https://docs.openclaw.ai/concepts/agent-workspace and /concepts/memory and
openclaw/openclaw at 4e061ce: `MEMORY.md`, daily notes `memory/YYYY-MM-DD.md`
and `memory/YYYY-MM-DD-<slug>.md`, the session-memory hook's
`memory/YYYY-MM-DD-HHMM.md` (src/hooks/bundled/session-memory/handler.ts),
`USER.md` and `IDENTITY.md` from docs/reference/templates; persona,
instruction, retired, generated (`DREAMS.md`, `memory/dreaming/`) and copied
(`memory/imports/`) files are reported; `skills/` is dropped.

`AGENTS.md` is not part of this fixture: in the repository Codex would read
such a file as instructions for whoever works here.
`server/tests/importers/test_markdown_profiles.py` builds it in memory instead.
