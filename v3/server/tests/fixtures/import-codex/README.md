# Golden fixture: OpenAI Codex memories

`source/` is a synthetic `~/.codex/` folder. Formats from openai/codex at
375ea5c: `memories/raw_memories.md` and `memories/rollout_summaries/*.md`
as `codex-rs/memories/write/src/storage.rs` writes them (header lines,
`## Thread \`<id>\`` sections, the stage-one memory with its YAML block from
`stage_one_system.md`), `MEMORY.md` task groups and `memory_summary.md` (first
line `v1`) as `consolidation.md` instructs the model. `skills/` is reported;
`phase2_workspace_diff.md`, `config.toml` and the global `AGENTS.md` are not
memory and are dropped.
