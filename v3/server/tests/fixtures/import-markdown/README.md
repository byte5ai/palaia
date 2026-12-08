# Golden fixture: plain Markdown folder

`source/` is a synthetic folder of Markdown files without any tool marker:
issue #740's fallback rules (title from frontmatter, first heading or file
name; tags from YAML and inline `#tags`; date from frontmatter, the file name
or mtime). Also covers a source `scope` key (kept as provenance, never
applied), an empty file, broken frontmatter and a non-Markdown file.
