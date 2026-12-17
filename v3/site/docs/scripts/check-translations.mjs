#!/usr/bin/env node
// Prints every way the translated pages differ from the English ones
// (scripts/lib/translations.mjs says what is checked) and fails if there is
// one. `npm test` runs the same check (tests/translations.test.ts).
//
//   npm run check:translations
//   npm run check:translations -- --lang de --dir /some/folder [--page telegram.md]
//
// With `--dir`, the pages of one language are read from that folder instead
// of src/content/docs/<lang>/ (a translation still being written), and only
// the pages it already has are checked unless `--page` names them; their
// record of the English source (translation-record.mjs) is checked once
// they are in the site, after `npm run stamp:translation`.
import path from "node:path";
import { parseArgs } from "node:util";
import { TRANSLATED_LOCALES } from "./lib/locales.mjs";
import { checkTranslations, englishPages, translatedPages } from "./lib/translations.mjs";

const { values } = parseArgs({
  options: {
    lang: { type: "string" },
    dir: { type: "string" },
    page: { type: "string", multiple: true },
  },
});

async function main() {
  if (values.dir && !values.lang) throw new Error("--dir needs --lang");
  const locales = values.lang ? [values.lang] : TRANSLATED_LOCALES;
  const dir = values.dir ? path.resolve(values.dir) : undefined;
  const pages = values.page ?? (dir ? translatedPages(dir) : englishPages());
  const problems = await checkTranslations({
    locales,
    pages,
    records: !dir,
    onlyPages: Boolean(values.page),
    ...(dir ? { dirFor: () => dir } : {}),
  });
  if (problems.length) {
    for (const { locale, page, problem } of problems) console.error(`${locale}/${page}: ${problem}`);
    console.error(`\n${problems.length} problem(s).`);
    process.exitCode = 1;
    return;
  }
  console.log(`Translations match the English pages (${locales.join(", ")}; ${pages.length} page(s) each).`);
}

main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
