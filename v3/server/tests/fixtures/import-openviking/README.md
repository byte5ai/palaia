# OpenViking fixture (synthetic)

`source/memories/` is an unzipped OVPack v3 package, as `ov export
viking://user/alex/memories alex.ovpack` would write it, built by hand from
OpenViking's documentation and files at commit `435740b` (volcengine/OpenViking,
2026-12-11; read as a format reference only, no code taken):

- the package layout and manifest: `docs/en/guides/09-ovpack.md` ("Package
  Layout", "Index Fields"): `files/` with the memory files and their
  generated `.abstract.md`/`.overview.md`, `_ovpack/manifest.json` (`kind`
  `openviking.ovpack`, `format_version` 3, `root.uri`, `entries` with sizes
  and SHA-256) and `_ovpack/index_records.jsonl`;
- the memory paths and fields: `docs/en/api/16-memory.md` and the templates
  `openviking/system_assets/memory/memory_templates/builtin/*.yaml`
  (`profile.md`, `preferences/<user>/<topic>.md`, `entities/<category>/<name>.md`,
  `events/<y>/<m>/<d>/<event>.md`);
- the trailing `<!-- MEMORY_FIELDS {json} -->` comment:
  `openviking/session/memory/utils/memory_file_utils.py`.

A real package needs OpenViking's memory-extraction and embedding models.
UNVERIFIED against a real export: the exact text of the generated summaries,
the shape of an event's `ChatLog` lines, and the index records' scalars.
Every memory is invented.
