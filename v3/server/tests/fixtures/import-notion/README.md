# Notion golden fixture (2026 export layout)

Synthetic pages (no real data) in the shape of Notion's "Markdown & CSV"
export as written since 2026: sub-page folders without ids, and a page of
its own for each database. `../import-notion-2024/` covers the older layout.

Byte shapes copied from real exports, not from memory:

| Shape | Source |
|---|---|
| `<title> <32 hex id>.md`, page text starting `# <title>`, no final newline | github.com/marph91/jimmy-test-data `test_data/notion/test_7/Export-…zip` (2026-10) |
| database page `<name> <id>.md` linking `<name> <id>_all.csv`, then `filters:` / `sort:` lines; rows in `<name>/<row> <id>.md` | same |
| `<name> <id>.csv` (the exported view) beside `<name> <id>_all.csv` (every row); UTF-8 with a byte-order mark, CRLF rows | same, and github.com/AppFlowy-IO/AppFlowy-Collab `collab/tests/importer/asset/` (`project&task.zip`, `multi_part_zip.zip`) |
| a row page: `# <title>`, blank line, one `Property: value` line per non-empty property, blank line, body | same |
| relation values `Title (relative%20path.md)`; dates `November 3, 2025 9:15 AM`, ranges `A → B`; `Created` / `Last edited time` properties | AppFlowy-Collab `multi_part_zip.zip` (2024-10) |
| links to pages outside the export `https://www.notion.so/<Title>-<id>?pvs=21`; callouts as `<aside>`; images as relative links | jimmy-test-data `test_data/notion/test_2/testexport-nofolders.zip`; Notion Help "Export your content" |

What the fixture exercises: links between pages (relative, `../`, and by a
notion.so URL), a link left as is (page not exported) and one inside a code
block, a callout, an image and a text attachment, two databases with row
pages, properties, relations both ways, tags, created/updated times from
properties, a filtered view next to `_all.csv`, and a row whose body starts
with a `Note:` line that is no property.
