# Golden fixture: Dendron vault

`source/` is a synthetic workspace shaped like the nextjs-template fixture of
dendronhq/dendron (4420715): `dendron.yml`, a vault with `root.md`,
`root.schema.yml` and dotted hierarchy names. Frontmatter `id`, `title`,
`desc`, `updated`, `created` (unix ms) from the wiki's frontmatter page;
alias-left wikilinks `[[alias|note.name]]` (dendron.topic.links.wiki-link.md),
cross-vault `[[dendron://vault/…]]`, `#tags` with dots (dendron.topic.tags.md).
