# Screenshots in the docs

Which pictures the docs use, what each one shows, and how to take them again
when the dashboard changes. Every picture exists in all five languages, under
`src/content/docs/images/` (English) and `src/content/docs/<language>/images/`.

| Picture | Page | What it shows |
|---|---|---|
| `install-welcome.webp` | `install.md` | The first step of the setup, before anything is filled in |
| `access-apps.webp` | `access.md` | AI apps with three connected apps, their status and last request |
| `first-memory-note.webp` | `first-shared-memory.md` | Memories with the note "Fieldnotes" from the walkthrough open |
| `memory-review.webp` | `memory.md` | One proposal under Needs review, its details open |
| `marketplace-install.webp` | `marketplace.md` | The Browser add-on before installing, with what it needs |
| `network-route.webp` | `network-route.md` | Settings › Network route with Proxy chosen |
| `automations-editor.webp` | `automations.md` | The form for a new automation, filled in from the recipe for problems |
| `agents-sessions.webp` | `agents-messages.md` | AI apps › Live sessions with three sessions and their messages |
| `backup-download.webp` | `backup-restore.md` | Settings › Backups with the Download backup button and the backup password |
| `backup-folders.webp` | `backup-restore.md` | The automatic backups with one folder and its last backup |

## Still missing

`install-synology.md` needs three pictures from a real Synology device with
Container Manager. The page is generated: change the markers in
`scripts/lib/synology.mjs`, then run `npm run gen:synology`.

1. Container Manager's overview right after opening it, with the navigation on
   the left (Project, Container, Image, Registry).
2. The step that creates the project, with the page's compose file pasted in.
3. The finished project with the status Running and its two containers
   (`palaia`, `palaia-addons`).

## Taking a picture

- Use a throwaway hub with made-up data, never a real one. This repository is
  public: no real address, name, key or path may show.
- Take every language in the same state: switch the browser's language, not the
  data.
- Light theme, a browser window 1280 px wide, only the page itself. Crop to the
  part the text talks about, and leave out the version number in the sidebar,
  so the picture does not look outdated after each release.
- Save it as WebP under the same name in all five folders and check the alt text
  on each page. A changed picture needs no new stamp, a changed alt text does
  (`npm run stamp:translation`).
