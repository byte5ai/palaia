# Golden fixture: Cursor rules

`source/` is a synthetic project folder. Format from the Cursor rules
documentation (cursor.com/docs/context/rules, served on 2026-12-08 from
docs.grok.com/build/agents-window/rules): `.mdc` files in `.cursor/rules/`
(nested folders allowed) with `description`, `globs` (comma-separated,
unquoted) and `alwaysApply`; a plain `.md` there is ignored by Cursor; the
legacy `.cursorrules` file (forum.cursor.com). `glob-star.mdc` has an
unquoted `*` pattern that is no valid YAML.
