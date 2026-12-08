# Golden fixture: Joplin "Markdown + Front Matter" export

`source/` is a synthetic export laid out as laurent22/joplin (dev, c8145f4)
writes it: one folder per notebook, `_resources/` at the root linked as
`../_resources/<name>`, note links as relative paths with only space,
`(` and `)` URL-encoded (InteropService_Exporter_Md.ts, markdownUtils.ts),
frontmatter keys in `fieldOrder` with `YYYY-MM-DD HH:mm:ssZ` dates
(utils/frontMatter.ts, time.ts), `_folder.yml` for a notebook icon. An HTML
note is reported; the image is an attachment.
