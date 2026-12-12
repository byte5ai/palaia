# Golden fixture: OpenClaw LanceDB memory (`openclaw ltm list`)

`source/main.json` and `source/ops.json` are the stdout of
`openclaw ltm list --agent main` and `openclaw ltm list --agent ops`, run on
2026-12-11 with **OpenClaw 2026.12.8** (npm `openclaw@2026.12.8`) and
**`@openclaw/memory-lancedb` 2026.12.8** (`openclaw plugins install
@openclaw/memory-lancedb`) in a throwaway npm prefix with a temporary
`HOME`, the same one as `import-openclaw-home`. Every memory is invented for
the test.

The memories were written by the plugin's own `MemoryDB.store()` (from its
installed `dist/`), which gives each row its `id` and `createdAt`, with a
fixed 1536-number vector instead of an embedding: storing through the
agent's `memory_store` tool needs a model and an embedding provider (paid
keys), and the listing does not show vectors. Five memories, three for
agent `main` and two for agent `ops`, one per category.
