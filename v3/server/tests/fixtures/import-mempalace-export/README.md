# Golden fixture: MemPalace export

`source/` is a synthetic `mempalace export` folder, written to the exact
strings of `mempalace/exporter.py` in MemPalace/mempalace at f7f2854:
`index.md`, `<wing>/<room>.md` with `# {wing} / {room}`, one `## {drawer id}`
section per drawer with the text quoted line by line and the
`| Field | Value |` table (`Source`, `Filed`, `Added by`), then `---`. Drawer
ids follow `drawer_{wing}_{room}_{hash24}` (mempalace/ids.py). Drawers land
as inbox captures by default.
