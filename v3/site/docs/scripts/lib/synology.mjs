// Generates the Synology Container Manager walkthrough
// (`src/content/docs/install-synology.md`) — the no-terminal path for
// Synology NAS owners: open Container Manager, create a project, paste
// the compose file, choose a folder for it, start it, open the hub.
//
// The pasted compose file is never hand-typed here: it is read straight
// out of `v3/deploy/docker-compose.yml` at generation time
// (`deploy-snippets.mjs`'s `loadComposeFile()`), the same "extract, don't
// copy" rule `scripts/lib/render.mjs` already applies to the connect
// pages and `src/pages/onboarding.astro` applies to its own commands.
// Regenerate with `npm run gen:synology` after editing a template or after
// `docker-compose.yml` changes; `npm run check:generated` fails loudly if
// the two ever disagree.
//
// Issue 746: the page's words are a template per language,
// `src/i18n/synology/<locale>.md`, with `%COMPOSE%` where the file goes; the
// translations are written like every other translated page (headings keep
// the English anchor as `{#…}`). English is the site's own page, every other
// language goes to its folder (`src/content/docs/<locale>/install-synology.md`).
//
// The templates' owner checklist at the bottom is a single HTML comment:
// HTML comments do not nest, so it must never contain the literal
// four-character sequence "-->" anywhere in its body — that would close it
// early and spill the rest as rendered text. Referring to the screenshot
// markers by what they say ("screenshot: ...") rather than quoting their full
// "<!-- ... -->" syntax keeps that true. The `<!-- rc-channel-note -->`
// marker (issue #326) stays in every language: the compose file pins the
// `stable` channel, which the release workflow only creates on the final tag,
// and server/tests/test_version_drift.py requires the note exactly while
// VERSION carries a pre-release suffix.
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadComposeFile } from "./deploy-snippets.mjs";
import { TRANSLATED_LOCALES } from "./locales.mjs";

export const SYNOLOGY_PAGE_PATH = path.join("src", "content", "docs", "install-synology.md");

/** Where the page in `locale` goes. */
export function synologyPagePath(locale = "en") {
  return locale === "en"
    ? SYNOLOGY_PAGE_PATH
    : path.join("src", "content", "docs", locale, "install-synology.md");
}

const TEMPLATES = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../src/i18n/synology");

const GENERATED_NOTE =
  "# Generated from v3/site/docs/src/i18n/synology/<language>.md and v3/deploy/docker-compose.yml by " +
  "v3/site/docs/scripts/generate-synology-page.mjs.\n" +
  "# Do not hand-edit — change the template or docker-compose.yml and run `npm run gen:synology` from v3/site/docs.";

// A translated template also records the English text it was made from
// (`translated_from`, scripts/lib/translation-record.mjs); the page leaves
// that out, the check reads it from the template.
const TEMPLATE_RE = /^---\ntitle: (.*)\ndescription: (.*)\n(?:translated_from:\n(?:[ \t]+.*\n)*)?---\n([\s\S]*)$/;

/** Collapse the incidental double-blank-lines that fall out of joining
 * sections (each already ending in "\n") — cosmetic only, Markdown treats
 * a run of blank lines as one either way. */
function tidy(markdown) {
  return markdown.replace(/\n{3,}/g, "\n\n");
}

export function renderSynologyPage(locale = "en") {
  const template = readFileSync(path.join(TEMPLATES, `${locale}.md`), "utf8");
  const match = TEMPLATE_RE.exec(template);
  if (!match) throw new Error(`src/i18n/synology/${locale}.md: expected a title/description frontmatter`);
  const [, title, description, body] = match;
  if (body.split("%COMPOSE%").length !== 2) {
    throw new Error(`src/i18n/synology/${locale}.md: needs exactly one %COMPOSE%`);
  }
  // A function replacement, so a `$` in the compose file stays as it is.
  const page = body.replace("%COMPOSE%", () => loadComposeFile());
  return tidy(`---\n${GENERATED_NOTE}\ntitle: ${title}\ndescription: ${description}\n---\n${page}`);
}

export async function buildSynologyPages() {
  const pages = new Map();
  for (const locale of ["en", ...TRANSLATED_LOCALES]) {
    pages.set(synologyPagePath(locale), renderSynologyPage(locale));
  }
  return pages;
}
