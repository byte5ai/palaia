# Joplin JEX / RAW golden fixture

`source/` is a **real** export, unchanged: Joplin's terminal app 3.7.1
(npm package `joplin`, run under a throwaway profile and HOME), with
`export --format raw <folder>`. A JEX export of the same profile
(`export --format jex`) is a tar of exactly these files (checked with
`tar -tvf` when the fixture was made), so this folder is also what an
unpacked `.jex` gives.

The profile was built with the terminal app's own commands (`mkbook`,
`mknote`, `mktodo`, `set`, `tag add`, `attach`, `done`); no file was
edited by hand. It holds:

- nested notebooks (`Work/Projects`) and a top-level one (`Personal`);
- tags with a space (`team process`) and note–tag links;
- a note whose `user_created_time` was set back to 2023 (the time the user
  sees, not the sync time);
- a picture attached with `attach` (`resources/<id>.png`, linked as
  `![diagram.png](:/<id>)`);
- a link to another exported note and one to an id outside the export;
- a completed to-do with a due date;
- an HTML note (`markup_language: 2`) with a `source_url`.

What it exercises: notebook folders, tags, original times, note links,
attachment lines, to-do fields and the HTML conversion. Encrypted, trashed
and conflict notes are covered by `test_note_app_sources.py`.
