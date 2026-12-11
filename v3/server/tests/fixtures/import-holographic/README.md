# Holographic fixture

`source/alex.json` is real output: the memory map of a store that the
Holographic plugin itself wrote, made on 2026-12-11 with
itpartypattaya/hermes-plugin-holographic at commit `0516b88` (plugin 0.50.2,
MIT) and Hermes Agent core from NousResearch/hermes-agent at commit
`56280f7`. Both ran in a throwaway virtualenv (Python 3.12, numpy,
snowballstemmer, ruamel.yaml) with `HERMES_HOME` set to a temporary folder.
Every fact is invented.

The store was written through the plugin's own `MemoryStore`: one fact
changed (Porto, then Lisbon), one ended (`end_fact`, until 2026-04-01), one
corrected (a typo), one auto-extracted with trust 0.7, and one forgotten.
The seed:

```python
said = {"via": "tool", "platform": "cli", "chat_type": "dm", "user_name": "Alex"}
store = MemoryStore(store_path)
lisbon, _ = store.add_fact_status(
    "Alex lives in Porto.",
    category="user_pref",
    entities=("Alex", "Porto"),
    valid_from="2024-01-01",
    source=said,
)
store.change_fact(
    lisbon,
    "Alex lives in Lisbon.",
    valid_from="2026-03-01",
    entities=("Alex", "Lisbon"),
    source=said,
)
store.add_fact_status(
    "Alex works at Acme as a data engineer.",
    category="project",
    entities=("Alex", "Acme"),
    valid_from="2026-03-01",
    source=said,
)
trial, _ = store.add_fact_status(
    "Alex has trial access to the Acme analytics workspace.",
    category="project",
    entities=("Alex", "Acme"),
    valid_from="2026-02-01",
    source=said,
)
store.end_fact(trial, valid_to="2026-04-01")
typo, _ = store.add_fact_status(
    "Alex prefers anwsers without preamble.", category="user_pref", entities=("Alex",), source=said
)
store.correct_fact(typo, "Alex prefers answers without preamble.", source=said)
store.add_fact_status(
    "The deploy runbook lives in the ops wiki.",
    category="tool",
    trust=0.7,
    source={"via": "auto_extract", "platform": "cli", "chat_type": "dm"},
)
gone, _ = store.add_fact_status(
    "Alex's old phone PIN hint is the cat's name.", category="general", source=said
)
store.forget_fact(gone)
store.close()
print("seeded", store_path)
```

The map is the plugin's documented export, with the size limits lifted as
the export step in `docs/import-mappings.md` ("Holographic") does:

```bash
python memory_map.py --store memory_store.db --now 2026-12-11T19:00:00Z --max-facts 0 --max-entities 0 --json > alex.json
```

The store records the moment of each write, so `first`, `rec` and `closed`
are the day of the run, 2026-12-11; `from` and `to` are the days the seed
gave. The file is named after the profile (`alex`), as the export step
names it.
