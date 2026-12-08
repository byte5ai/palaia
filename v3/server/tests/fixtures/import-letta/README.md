# Golden fixture: Letta memory (MemFS)

`source/` is a synthetic memory repo (`~/.letta/agents/<id>/memory/`).
Format from https://docs.letta.com/concepts/memfs and letta-ai/letta-code at
9a60a23 (src/memory-frontmatter.ts, src/agent/memory-format.ts): a root
`MEMORY.md` index without frontmatter, root memory files with exactly `name`
and `description`, a subfolder with its own `MEMORY.md` index. `drafts/` has
no index, so Letta does not treat it as memory; `skills/` is dropped.
