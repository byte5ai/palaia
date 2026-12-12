# Bear backup golden fixture

**Synthetic** (no real data; Bear runs only on Apple devices): the
unzipped layout of a `.bear2bk` backup, built in the shape of the real
Bear backups recorded in the Obsidian importer's tests
(github.com/obsidianmd/obsidian-importer at fa9444a: `tests/bear/backup.bear2bk`,
`markdown-samples.bear2bk`, `tags.bear2bk`; MIT): one
`<title>.textbundle/` per note with `text.md` and `info.json`
(`net.shinyfrog.bear`: `uniqueIdentifier`, `creationDate`,
`modificationDate`, `archived`, `trashed`, `pinned` with their dates; a
locked note with `encrypted: 1`, `encryptedData` and an empty `text.md`),
pictures in `assets/` linked as `![](assets/<file>)` with Bear's size
comment, and `tags.json` at the top. The texts are new; the shapes, key
names and value formats are copied from those backups.

What it exercises: titles from the heading and from the first line,
Bear's tag forms (`#tag`, `#nested/tag`, `#multi word#`, CJK punctuation,
no tags in code or for `#2024`/colours), `[[Title]]` and `bear://` links,
an archived and pinned note, an attachment line, and a locked and a
trashed note reported instead of imported. A real backup zip (with its
`Bear Notes … .bear2bk/` top folder) is checked against this folder in
`test_note_app_sources.py`.
