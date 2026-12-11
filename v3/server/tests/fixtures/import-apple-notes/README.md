# Apple Notes golden fixture

**Synthetic**: the output of palaia's Apple Notes export script
(`v3/clients/apple-notes/apple-notes-export.js`), run once under Node with a stand-in for Notes' scripting objects and the
ObjC bridge, not on a Mac. It shows exactly what the script writes; the
note bodies are hand-written HTML in the style Notes uses (`<div>` lines,
`<h1>`, lists, a table, a `data:` picture), not bodies Notes handed out.

Contents: `palaia-apple-notes.json` (the summary), three notes in an
iCloud account (one in `Notes`, one in `Work/Projects` with a picture,
a table and two named attachments, one locked note without text), and the
picture the script saved from the body.

What it exercises: folder paths, original times, the HTML conversion,
picture and attachment lines, and the locked note and the summary
reported instead of imported.
