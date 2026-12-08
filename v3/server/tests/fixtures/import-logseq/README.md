# Golden fixture: Logseq file graph

`source/` is a synthetic file graph. Format from logseq/logseq at tag
0.10.15 and logseq/docs: `logseq/config.edn` (`:file/name-format
:triple-lowbar`), `pages/` with `___` for namespaces, `journals/yyyy_MM_dd.md`,
page properties `key:: value` in the first block, block `id::` properties
referenced as `((uuid))`, `[[Page]]`, `#tag` and `#[[multi word]]`, tab
indentation. An Org page and a whiteboard are reported; `custom.css` is
dropped.
