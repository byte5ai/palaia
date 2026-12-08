# Roam Research golden fixture

A synthetic graph (no real data) in the shape of Roam's "Export All → JSON"
(`source/team-wiki.json`, the file inside the export zip), for
`importers/roam_source.py`.

Shapes taken from published exports, not from memory:

| Shape | Source |
|---|---|
| a page: `title`, `uid`, `create-time` / `edit-time` (ms), `:create/user`, `:edit/user`, `children`; a daily note also `:log/id`, uid `MM-DD-YYYY` | `tests/roam/help-graph-excerpt.json` in github.com/obsidianmd/obsidian-importer (seventeen pages of Roam's public Help graph) |
| a block: `string`, `uid` (9 characters), times, users, `refs` / `:block/refs`, `heading` 1–3, `children` | same file |
| `{{[[TODO]]}}` / `{{[[DONE]]}}`, `((uid))` block references, `[alias](((uid)))`, `[alias]([[Page]])`, `{{embed: ((uid))}}`, `{{[[embed]]: [[Page]]}}`, `Attribute:: value`, `__italic__`, `^^highlight^^`, `#[[tag]]`, namespaces `A/B` | obsidian-importer `src/formats/roam/` (`convert.ts`, `block-refs.ts`), its `tests/roam/shapes.json`, and jimmy `docs/formats/roam_research.md` |
| a code block whose closing fence ends the block's text | help graph excerpt |
| pages without children (referenced but never written, `TODO`, `DONE`) | help graph excerpt |

What the fixture exercises: a daily note, TODO/DONE, a resolved and an
unknown block reference, block and page embeds, aliased references,
attributes as observations, headings and nesting, a code block, a
multi-line block, a query kept as written, a namespace page, a title with a
version number, and pages without text (reported, not imported).
