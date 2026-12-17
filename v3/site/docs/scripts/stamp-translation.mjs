#!/usr/bin/env node
// Records which English text a translation was made from (issue #1136,
// scripts/lib/translation-record.mjs), after you brought it up to date:
//
//   npm run stamp:translation -- src/content/docs/de/tidy-up.md --section you-decide-per-memory
//   npm run stamp:translation -- src/content/docs/de/tidy-up.md --all
//
// `--section` (repeatable) records just the parts you updated — the check
// names each one, with this command, when English changed; `--all` records
// every part, for a page you have just checked or translated as a whole. It
// refuses a page whose shape (headings, code, links) does not match English
// yet, so the check's other problems are fixed first.
import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { parseArgs } from "node:util";
import { TRANSLATED_LOCALES } from "./lib/locales.mjs";
import { recordOf, stampRecord, translationUnits, withRecord } from "./lib/translation-record.mjs";
import { compareTranslation, englishPages, PROJECT_ROOT, sectionsOf } from "./lib/translations.mjs";

const { values, positionals } = parseArgs({
  allowPositionals: true,
  options: {
    all: { type: "boolean" },
    section: { type: "string", multiple: true },
  },
});

function unitFor(file) {
  const relative = path.relative(PROJECT_ROOT, path.resolve(PROJECT_ROOT, file));
  for (const locale of TRANSLATED_LOCALES) {
    const unit = translationUnits(locale, { englishPages: englishPages() }).find((u) => u.translated === relative);
    if (unit) return unit;
  }
  throw new Error(
    `${file} is not a hand-written translation (a page in src/content/docs/<lang>/ that no generator writes, ` +
      `src/i18n/synology/<lang>.md, or src/i18n/{connect,onboarding}/<lang>.json)`,
  );
}

async function shapeProblems(unit, english, translated) {
  if (unit.kind === "markdown") return compareTranslation(english, translated);
  const keys = async (source) => (await sectionsOf("json", source)).map((s) => s.key).sort().join("\n");
  return (await keys(english)) === (await keys(translated)) ? [] : ["its texts are not the English catalog's"];
}

async function main() {
  if (positionals.length === 0) throw new Error("name the translated file(s) to stamp");
  if (Boolean(values.all) === Boolean(values.section)) throw new Error("give either --all or --section <part>");
  for (const file of positionals) {
    const unit = unitFor(file);
    const english = readFileSync(path.join(PROJECT_ROOT, unit.english), "utf8");
    const translatedPath = path.join(PROJECT_ROOT, unit.translated);
    const translated = readFileSync(translatedPath, "utf8");
    const problems = await shapeProblems(unit, english, translated);
    if (problems.length) {
      throw new Error(`${unit.translated} does not match the shape of ${unit.english} yet:\n- ${problems.join("\n- ")}`);
    }
    const sections = await sectionsOf(unit.kind, english);
    const record = stampRecord(sections, recordOf(translated, unit.kind), values.all ? "all" : values.section);
    writeFileSync(translatedPath, withRecord(translated, unit.kind, record, sections.map((s) => s.key)), "utf8");
    console.log(`Recorded ${values.all ? "every part" : values.section.join(", ")} of ${unit.translated}.`);
  }
}

main().catch((err) => {
  console.error(err.message ?? err);
  process.exitCode = 1;
});
