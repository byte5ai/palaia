# Golden fixture: Notion "Markdown & CSV" export

`source/` is a synthetic export laid out like the real export in
obsidianmd/obsidian-importer (tests/notion/Notion.Test.Export.zip at
fa9444a): an `Export-<uuid>/` root, pages `<Title> <32 hex>.md` starting with
`# <Title>`, subpages and database rows in `<Title> <32 hex>/`, a database as
`.csv` (with a BOM) and `_all.csv`, a row page with `Key: Value` property
lines, links as URL-encoded relative paths, and the root `index.html`.
