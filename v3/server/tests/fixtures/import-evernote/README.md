# Evernote golden fixture

Synthetic notes (no real data) in the shape Evernote writes, for
`importers/evernote_source.py`. `source/Work.enex` is an Evernote 10 export
(ENEX 4 DTD), `source/Archive/Old ideas.enex` an Evernote 7 one (ENEX 3).

Every shape is taken from a published source, not from memory:

| Shape | Source |
|---|---|
| `en-export` / `note` / `resource` / `task` elements, `yyyymmddThhmmssZ` times | Evernote's ENEX DTDs (`evernote-export3.dtd`, `evernote-export4.dtd`) and `enml2.dtd`, named in every sample's `DOCTYPE` |
| checklist `ul style="--en-todo:true"`, `li style="--en-checked:…"` | `test_2/joplin/checklist.enex`, `test_3/yarle/test-checklist.enex` |
| `--en-codeblock:true` (Evernote 10) and `-en-codeblock:true` (Evernote 7) | `test_3/yarle/test-monospace-codeblocks.enex`, `test-noteWithCodeBlock.enex` |
| `--en-highlight:` (Evernote 10), `-evernote-highlight:true` (Evernote 7) | `test_3/yarle/test-highlights.enex`, `test-highlights2.enex` |
| `--en-task-group:true; --en-id:…` with `<task>` / `taskGroupNoteLevelID` / `taskStatus` / `dueDate` | `test_2/joplin/tasks.enex` |
| `en-crypt hint=… cipher="AES" length="128"` | `test_3/yarle/test-encryption.enex` |
| `evernote:///view/…` note links | `test_2/joplin/linked_notes.enex` |
| an `<updated>` that is no time (`10101T000000Z`) | `test_2/joplin/invalid_date.enex` |
| `en-media hash` = MD5 of the resource bytes | the ENML DTD; the fixture's hashes are computed from its own resource data |

The sample paths are under `test_data/evernote/` in
github.com/marph91/jimmy-test-data, which collects Joplin's and yarle's
test exports; they were read as format evidence only.

What the fixture exercises: headings, inline styles, links (web, note by
unique title, note by a duplicated title that stays a plain link), nested
and ordered lists, checklists and `en-todo`, a table with a `|` in a cell, a
code block, an image and a text attachment (one referenced, one not), an
encrypted block, a task group plus a task outside any group, tags and
note attributes, two notes with the same title, a title with a version
number, and a note whose update time is unreadable.
