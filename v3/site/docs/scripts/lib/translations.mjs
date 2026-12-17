// Issue #746: the docs come in every language the dashboard speaks, and an
// English change must not silently leave a translation behind. This module
// says, for every English page and every language of `TRANSLATED_LOCALES`,
// whether the translation exists and still has the English page's shape:
//
// - the same frontmatter keys, each with a value;
// - the same headings in the same order, at the same level and with the same
//   anchor (a translated heading carries the English one's as `{#id}`, see
//   remarkHeadingIds) — a section added, removed or moved in English shows;
// - the same code blocks, character for character (commands, settings and
//   files stay as they are; only `text` blocks, which hold sentences to send
//   to an AI, are translated);
// - the same HTML comments (screenshot markers, the release-candidate note's
//   marker) and the same links;
// - and, since none of that sees a sentence added to English (issue #1136),
//   a record of the English text each section was translated from
//   (translation-record.mjs), which must match today's English.
//
// tests/translations.test.ts runs it over the whole site (`npm test`, so CI);
// `npm run check:translations` prints every problem, and with
// `-- --lang <xx> --dir <folder>` checks a translation still being written
// outside the site.
import { createMarkdownProcessor, parseFrontmatter } from "@astrojs/markdown-remark";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { LOCALE_LABELS, TRANSLATED_LOCALES } from "./locales.mjs";
import { remarkHeadingIds } from "./markdown-plugins.mjs";
import {
  compareRecord,
  jsonSections,
  markdownSections,
  RECORD_KEY,
  recordOf,
  translationUnits,
} from "./translation-record.mjs";

export const PROJECT_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
export const CONTENT_ROOT = path.join(PROJECT_ROOT, "src", "content", "docs");

/** Every language folder name, translated yet or not, so a folder of a
 * language still being added never counts as English pages. */
const LOCALE_DIRS = new Set(Object.keys(LOCALE_LABELS).filter((code) => code !== "en"));

/** @returns {string[]} */
function walk(dir, relative = "") {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const rel = relative ? `${relative}/${entry.name}` : entry.name;
    if (entry.isDirectory()) out.push(...walk(path.join(dir, entry.name), rel));
    else if (entry.name.endsWith(".md")) out.push(rel);
  }
  return out.sort();
}

/** Every English page, relative to the content root (`connect/index.md`). */
export function englishPages(root = CONTENT_ROOT) {
  return walk(root).filter((rel) => !LOCALE_DIRS.has(rel.split("/")[0]));
}

/** Every page of one language's folder, relative to that folder. */
export function translatedPages(localeRoot) {
  return existsSync(localeRoot) ? walk(localeRoot) : [];
}

let processor;
async function headingsOf(source) {
  processor ??= await createMarkdownProcessor({
    syntaxHighlight: false,
    remarkPlugins: [remarkHeadingIds],
  });
  const { content } = parseFrontmatter(source);
  const rendered = await processor.render(content);
  return rendered.metadata.headings.map(({ depth, slug }) => ({ depth, slug }));
}

const FENCE_OPEN = /^(\s*)(`{3,})([\w-]*)\s*$/;

/** The page split into its fenced code blocks and the prose around them. */
function splitFences(source) {
  const fences = [];
  const prose = [];
  const lines = source.split("\n");
  for (let i = 0; i < lines.length; i++) {
    const open = FENCE_OPEN.exec(lines[i]);
    if (!open) {
      prose.push(lines[i]);
      continue;
    }
    const [, indent, ticks, lang] = open;
    const body = [];
    let j = i + 1;
    for (; j < lines.length; j++) {
      if (new RegExp(`^\\s*${ticks}\`*\\s*$`).test(lines[j])) break;
      body.push(lines[j].startsWith(indent) ? lines[j].slice(indent.length) : lines[j].trimStart());
    }
    fences.push({ lang, body: body.join("\n") });
    i = j;
  }
  return { fences, prose: prose.join("\n") };
}

/** Code a translation keeps exactly: every fenced block but `text` ones. */
const isVerbatim = (fence) => fence.lang !== "text";

function commentsOf(prose) {
  return prose.match(/<!--[\s\S]*?-->/g) ?? [];
}

function linksOf(prose) {
  const withoutCode = prose.replace(/`[^`\n]*`/g, "");
  return [...withoutCode.matchAll(/\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)/g)]
    .map((m) => m[1])
    .sort();
}

function describeHeadings(list) {
  return list.map((h) => `${"#".repeat(h.depth)} {#${h.slug}}`).join(", ") || "none";
}

/**
 * What is wrong with `translated` as a translation of `english` (both whole
 * page sources); an empty list when nothing is.
 */
export async function compareTranslation(english, translated) {
  const problems = [];

  const enMeta = parseFrontmatter(english).frontmatter ?? {};
  const trMeta = parseFrontmatter(translated).frontmatter ?? {};
  const enKeys = Object.keys(enMeta).sort();
  const trKeys = Object.keys(trMeta)
    .filter((key) => key !== RECORD_KEY)
    .sort();
  if (enKeys.join() !== trKeys.join()) {
    problems.push(`frontmatter has ${trKeys.join(", ") || "nothing"}, English has ${enKeys.join(", ")}`);
  }
  for (const key of enKeys) {
    if (typeof enMeta[key] === "string" && !String(trMeta[key] ?? "").trim()) {
      problems.push(`frontmatter ${key} is empty`);
    }
  }

  const enHeadings = await headingsOf(english);
  const trHeadings = await headingsOf(translated);
  const length = Math.max(enHeadings.length, trHeadings.length);
  for (let i = 0; i < length; i++) {
    const en = enHeadings[i];
    const tr = trHeadings[i];
    if (!en || !tr || en.depth !== tr.depth || en.slug !== tr.slug) {
      problems.push(
        `heading ${i + 1} differs: English has ${en ? describeHeadings([en]) : "no more headings"}, ` +
          `the translation ${tr ? describeHeadings([tr]) : "no more headings"} ` +
          `(English headings: ${describeHeadings(enHeadings)})`,
      );
      break;
    }
  }

  const enParts = splitFences(english);
  const trParts = splitFences(translated);
  if (enParts.fences.length !== trParts.fences.length) {
    problems.push(
      `${trParts.fences.length} code block(s), English has ${enParts.fences.length}`,
    );
  } else {
    enParts.fences.forEach((fence, i) => {
      const other = trParts.fences[i];
      if (fence.lang !== other.lang) {
        problems.push(`code block ${i + 1} is \`${other.lang || "plain"}\`, English \`${fence.lang || "plain"}\``);
      } else if (isVerbatim(fence) && fence.body !== other.body) {
        problems.push(`code block ${i + 1} (\`${fence.lang}\`) differs from English; code stays as it is`);
      }
    });
  }

  const enComments = commentsOf(enParts.prose);
  const trComments = commentsOf(trParts.prose);
  if (enComments.join("\n") !== trComments.join("\n")) {
    problems.push("HTML comments differ from English; they stay exactly as they are");
  }

  const enLinks = linksOf(enParts.prose);
  const trLinks = linksOf(trParts.prose);
  if (enLinks.join("\n") !== trLinks.join("\n")) {
    const missing = enLinks.filter((l) => !trLinks.includes(l));
    const extra = trLinks.filter((l) => !enLinks.includes(l));
    problems.push(
      `links differ from English (missing: ${missing.join(" ") || "-"}; extra: ${extra.join(" ") || "-"}; ` +
        `English has ${enLinks.length}, the translation ${trLinks.length})`,
    );
  }

  return problems;
}

/** The sections of one translation unit's source (translation-record.mjs). */
export async function sectionsOf(kind, source) {
  if (kind === "json") return jsonSections(JSON.parse(source));
  return markdownSections(
    source,
    (await headingsOf(source)).map((h) => h.slug),
  );
}

/**
 * What one translation unit's record (translation-record.mjs) says is behind
 * English; `unit` paths are relative to the project root.
 */
export async function checkRecord(unit) {
  const englishSource = readFileSync(path.join(PROJECT_ROOT, unit.english), "utf8");
  const translatedPath = path.join(PROJECT_ROOT, unit.translated);
  if (!existsSync(translatedPath)) return [];
  const translatedSource = readFileSync(translatedPath, "utf8");
  return compareRecord({
    englishSections: await sectionsOf(unit.kind, englishSource),
    record: recordOf(translatedSource, unit.kind),
    english: unit.english,
    translated: unit.translated,
  });
}

/**
 * Every problem of `locales`' translations of the site's pages, as
 * `{ locale, page, problem }`. `dirFor(locale)` is where a language's pages
 * are (by default the site's own `src/content/docs/<locale>/`). `records`
 * also checks each translation's record of its English source; it is off
 * for pages still being written outside the site (`dirFor`), which get
 * their record once they are in it. With `onlyPages`, records are checked
 * for those pages only (not the JSON catalogs).
 */
export async function checkTranslations({
  locales = TRANSLATED_LOCALES,
  dirFor = (locale) => path.join(CONTENT_ROOT, locale),
  pages = englishPages(),
  records = true,
  onlyPages = false,
} = {}) {
  const found = [];
  for (const locale of locales) {
    const root = dirFor(locale);
    const english = new Set(englishPages());
    for (const page of pages) {
      const translatedPath = path.join(root, page);
      if (!existsSync(translatedPath)) {
        found.push({ locale, page, problem: "no translation" });
        continue;
      }
      const problems = await compareTranslation(
        readFileSync(path.join(CONTENT_ROOT, page), "utf8"),
        readFileSync(translatedPath, "utf8"),
      );
      for (const problem of problems) found.push({ locale, page, problem });
    }
    for (const page of translatedPages(root)) {
      if (!english.has(page)) found.push({ locale, page, problem: "no English page of this name" });
    }
    if (!records) continue;
    for (const unit of translationUnits(locale, { englishPages: [...english] })) {
      if (unit.page ? !pages.includes(unit.page) : onlyPages) continue;
      const shown = unit.translated.startsWith(path.join("src", "content", "docs", locale) + path.sep)
        ? unit.page
        : unit.translated.split(path.sep).join("/");
      for (const problem of await checkRecord(unit)) found.push({ locale, page: shown, problem });
    }
  }
  return found;
}
