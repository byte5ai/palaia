# Golden fixture: Hermes Agent memory

`source/` is a synthetic `~/.hermes/` folder. Format from
NousResearch/hermes-agent at bb817f4 (tools/memory_tool.py,
tools/memory_tool_store.py): `memories/MEMORY.md` and `memories/USER.md`,
entries joined with `ENTRY_DELIMITER = "\n§\n"`, no header, no dates. The
MEMORY.md here has a multi-line entry, blank lines around one delimiter (a
hand edit) and a duplicate entry (Hermes keeps the first). Lock and backup
files and the config are dropped.
