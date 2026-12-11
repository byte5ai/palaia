# Logseq DB graph (Markdown Mirror) golden fixture

**Synthetic**: the contents of a DB graph's `mirror/markdown/` folder,
written from Logseq's description of the mirror (logseq/logseq at
da0ec28: `docs/adr/0016-markdown-mirror.md`,
`docs/logseq-markdown-syntax.md`), not produced by Logseq. Each page
starts with `id:: <uuid>`, page properties are `* key:: value` items
before the first block, blocks are `-` items with two spaces per level,
an open property value is a block under `* key::`, tasks are `TODO` /
`DONE` on the block line. `.index.edn` stands in for Logseq's own index
file (its content is not read).

What it exercises: detection without `logseq/config.edn`, the page id as
identity, page properties (`tags`, other keys), a journal, links between
pages and to the journal by its title, and the index reported instead of
imported.
