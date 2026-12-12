## Holographic

The user runs this where Hermes runs, with the Python Hermes runs with; it
writes the plugin's read-only memory map of one profile into
`holographic-export/`. The map names the store only as `memory_store.db`,
so name each file after its profile (another profile's store is
`~/.hermes/profiles/<name>/memory_store.db`), and keep the name in later
exports: it is part of how palaia recognises each fact again.

```bash
mkdir -p holographic-export
python "$HERMES_HOME/plugins/holographic/memory_map.py" --store "$HERMES_HOME/memory_store.db" --max-facts 0 --max-entities 0 --json > holographic-export/default.json
```
