# MemPalace knowledge-graph fixtures

Produced on 2026-12-08 by **MemPalace 3.12.0** itself (PyPI `mempalace==3.12.0`,
tag `v3.12.0`, commit `4df7b83`), installed in a throwaway virtualenv, with a
fresh palace and `HOME`, telemetry and model downloads switched off. Every
fact is invented for the test; nothing comes from a real palace.

The facts were written through MemPalace's own MCP server over stdio
(`python -m mempalace.mcp_server --palace <tmp>`, no network listener), in
this order:

| Tool | Arguments |
|---|---|
| `mempalace_kg_add` | Kai `works_on` Orion, from 2025-06-01 |
| `mempalace_kg_add` | Orion `uses_database` PostgreSQL, from 2025-07-15 |
| `mempalace_kg_add` | Orion `uses_model` gpt-4.1, from 2026-01-01 |
| `mempalace_kg_add` | Maya `assigned_to` auth migration, from 2026-01-15 |
| `mempalace_kg_add` | Maya `completed` auth migration, from 2026-02-01 |
| `mempalace_kg_invalidate` | Kai `works_on` Orion, ended 2026-03-01 |
| `mempalace_kg_add` | Kai `works_on` Vega, from 2026-03-02 |
| `mempalace_kg_supersede` | Orion `uses_model` gpt-4.1 → gpt-5.6 at 2026-07-20T09:00:00Z |
| `mempalace_kg_add` | Vega `depends_on` Orion (no start) |
| `mempalace_kg_add` | Kai `knows` C#, from 2024-09-01 |
| `mempalace_kg_add` | Maya `reports-to` Kai, from 2026-04-01T08:30:00Z |

Then the export, read back with `mempalace_kg_timeline` (no `entity`):

- `import-mempalace/source/kg-timeline-{000,004,008}.json` — the agent
  route: `limit` 4, `offset` 0, 4, 8, one session per page; each file is
  the tool result's text exactly as the server returned it.
- `import-mempalace-session/source/kg-timeline.jsonl` — the shell route of
  `docs/import-mappings.md` (one stdio session, `limit` 4, offsets 0–12),
  the server's stdout unchanged: the `initialize` answer and four
  `tools/call` answers, the last one past the end (`count` 0).
- `import-mempalace-notes/source/` — the same pages as
  `import-mempalace/`, imported with `--as note`.

The small `limit` makes the fixture span several pages; a real export uses
`limit` 100, the tool's maximum.
