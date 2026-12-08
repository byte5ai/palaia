# Golden fixture: Gemini CLI memory

`source/` is a synthetic `~/.gemini/` folder. Formats from
google-gemini/gemini-cli: the global `GEMINI.md` (docs/cli/gemini-md.md) with
the `## Gemini Added Memories` section the `save_memory` tool appended, one
`- <fact>` line per memory (packages/core/src/tools/memoryTool.ts at
v0.20.0), and the private project memory `tmp/<project>/memory/MEMORY.md`
(packages/core/src/config/storage.ts and memoryTool.ts on main 47337ee).
Chat transcripts and settings are not memory and are dropped.
