# Notion golden fixture (2024 export layout)

Synthetic pages (no real data) in the shape of Notion's "Markdown & CSV"
export as written in 2024: every folder carries the page id, a database has
no page of its own (only its CSV files), and the export root holds an
`index.html` table of contents. Same sources as `../import-notion/README.md`;
the layout is the one in jimmy-test-data
`test_data/notion/test_2/testexport-nofolders.zip` and AppFlowy-Collab
`collab/tests/importer/asset/multi_part_zip.zip`, the root `index.html` the
one in AppFlowy-Collab `row_page_with_headings.zip`.

What the fixture exercises: a database that is only CSV (its note is made
from the CSV), rows in `<name> <id>/`, a `Date Created` property with and
without a time, a link between rows, and `index.html` left out.
