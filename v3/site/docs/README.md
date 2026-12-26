# palaia docs site

SPEC-503: the user-facing documentation site — the one a non-developer can
follow, distinct from `v3/docs/` (engineering documentation for people
building palaia itself). Built with [Astro](https://astro.build) +
[Starlight](https://starlight.astro.build): static output, no server to
run, full-text search built in.

Hosting/deployment is explicitly out of this SPEC's scope (its own
non-goals list) — this README covers building and previewing the site;
where it actually gets served (the owner's DNS/CDN) is a separate,
later decision.

## Building it

```bash
npm ci
npm run build
```

Output lands in `dist/` — a fully static site: point any static file host
(nginx, an S3 bucket, GitHub Pages, Cloudflare Pages, the same nginx that
already serves the dashboard in `v3/deploy/`) at that directory and it
works. No environment variables, no server process, no database.

`npm run build` also runs the broken-internal-link check
(`scripts/check-links.mjs`) against its own output — a build that
completes has already been checked for a route nothing links to correctly.

## Previewing locally

```bash
npm run dev        # hot-reloading dev server
npm run preview     # serves the actual `dist/` build, for a closer-to-production check
```

## Languages

The site comes in every language the dashboard speaks (issue #746): English
at the root, German, Spanish, French and Italian in their own folders
(`src/content/docs/de/…`, served at `/docs/de/…`). The list is
`scripts/lib/locales.mjs`; Starlight's own words (search, "On this page",
the language picker) come translated with it, and a page with no translation
shows the English one with a note.

Changed an English page? Change each translation the same way.
`npm run check:translations` (and `npm test`, so CI) fails until every
English page has a translation in each language with the same shape:

- the same headings in the same order and level — a translated heading ends
  with the English heading's anchor, `## Einen Bot einrichten {#set-up-a-bot}`,
  so a link to a section works in every language;
- the same code blocks, character for character (commands, settings and
  files are never translated; only `text` blocks, which hold sentences to
  send to an AI, are);
- the same HTML comments and the same links. Internal links stay as they
  are in English (`/install/`): the site points them at the reader's
  language by itself (`scripts/lib/markdown-plugins.mjs`);
- the English text it was made from (issue #1136). Each translation records
  a short hash of every English section in its frontmatter
  (`translated_from`: the title and description, the text before the first
  heading, each heading's section by its anchor); the JSON catalogs
  (`src/i18n/connect/`, `src/i18n/onboarding/`) record one per text under
  `_translated_from`, and the Synology guide's in its template
  (`src/i18n/synology/<lang>.md`). A sentence added to an English section
  names that section in each language, with the command to run once the
  translation says the same again:

  ```bash
  npm run stamp:translation -- src/content/docs/de/tidy-up.md --section what-a-run-does
  npm run stamp:translation -- src/content/docs/de/tidy-up.md --all   # a page translated or checked as a whole
  ```

  Only that command writes the record, only for the parts you name, and
  only while the page's shape matches English. Rewrapping English lines
  changes nothing; any changed word does.

Write translations for someone who is not technical, in plain words and the
dashboard's tone ("du", "tú", "tu"), and name palaia's buttons and menus
exactly as the dashboard does in that language (its catalogs are
`v3/web/src/**/*.messages.ts`). Other programs' menus stay as they show them.
The sidebar's labels are `src/i18n/sidebar.json`.

## The "Connect your AI" pages are generated — read this before editing them

Every page under `src/content/docs/connect/` carries a comment at the top
saying so. They are rendered straight from
[`v3/web/src/lib/clients.ts`](../../web/src/lib/clients.ts) and
[`skills.ts`](../../web/src/lib/skills.ts) — the same catalog the
dashboard's own connect-a-client page reads — so there is exactly one
place a client's command, prompt, or skill-support text is ever typed.

- Changed `clients.ts` or `skills.ts`? Run `npm run gen:connect` from
  here and commit the result.
- Every language gets the same pages: the catalog's texts come from the
  dashboard's own translations (`clients.messages.ts`, `skills.messages.ts`,
  `mode.messages.ts`), and the generator's own words from
  `src/i18n/connect/<language>.json`.
- `npm run check:generated` (part of `npm test` and of CI) fails loudly if
  you forget — it regenerates the pages in memory and diffs them against
  what's checked in.
- Never hand-edit a file under `connect/` — the next regeneration
  overwrites it silently, and the drift check will not catch a hand-edit
  that happens to still match the source's current output (it only catches
  the source having moved *past* what's checked in).

See `scripts/lib/extract.mjs` (the bundler that reads the TypeScript
source without a copy) and `scripts/lib/render.mjs` (turns one catalog
entry into a page) for how this actually works.

## `install-synology.md` is also generated

The Synology Container Manager walkthrough pastes the real
[`v3/deploy/docker-compose.yml`](../../deploy/docker-compose.yml) into the
page rather than a hand-typed copy of it, the same "extract, don't copy"
rule as above.

- Changed `docker-compose.yml`? Run `npm run gen:synology` from here and
  commit the result.
- The page's words are a template per language,
  `src/i18n/synology/<language>.md`, with `%COMPOSE%` where the file goes.
- `npm run check:generated` covers this page too, alongside the connect
  pages.
- Never hand-edit `src/content/docs/install-synology.md` (or a language's
  copy) — edit the template instead and regenerate.

## Tests and checks

```bash
npm run lint          # eslint
npm run typecheck    # astro check
npm run check:generated
npm run check:translations
npm test             # vitest — includes both checks as assertions, plus page-shape checks
npm run build         # astro build + the link checker
```

The jargon lint (SPEC-503 deliverable #3: no in-house word in prose outside
a code span) runs from the Python side, over every English page in
`src/content/docs/`, at
`v3/server/tests/docs_site/test_docs_jargon_lint.py` — part of
`uv run pytest server/tests` from `v3/`, not part of this project's own
`npm test`. It shares the exact blocklist the skill packages
(`v3/clients/skills/`) are linted against
(`palaia_addon_sdk.jargon.find_jargon`) — one list, not two copies that
can drift apart.

## Screenshots

Pictures of the dashboard sit next to the pages, one set per language:
`src/content/docs/images/` for English and `src/content/docs/<language>/images/`
for each translation, under the same file names, so every page links the same
`./images/<name>.webp`. The alt text is translated.

`SHOTLIST.md` lists what each picture shows and how to take it again. A
picture that is still missing has an HTML comment in its place
(`<!-- screenshot: ... -->`, not shown on the page). Never use a stock or
placeholder image.
