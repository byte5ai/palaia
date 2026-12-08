# Golden fixture: Claude Code memory

`source/` is a synthetic `~/.claude/` folder. Format from
https://code.claude.com/docs/en/memory (read 2026-12-08): `rules/*.md` with a
`paths` frontmatter, auto memory in
`projects/<project>/memory/` with a `MEMORY.md` index and one file per memory
carrying frontmatter `type` and `modified`. `feedback_testing.md` uses the
shape Claude Code wrote on the dev host on 2026-12-08 (`name`, `description`,
and `type`/`modified` nested under `metadata`). `commands/`, `settings.json`
and the session transcript are not memory and are dropped.

The instruction files `CLAUDE.md` and `CLAUDE.local.md` are not part of this
fixture: in the repository Claude Code would load such a file as instructions
for whoever works here. `server/tests/importers/test_markdown_profiles.py`
builds them in memory instead.
