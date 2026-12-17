// Issue #1136: the shape check (translations.mjs) cannot see a paragraph or
// sentence added to an English page — the headings, code blocks and links
// stay the same. So every hand-written translation records which English
// text it was made from: a short hash of each English section (the title and
// description, the text before the first heading, then every heading's
// section) in its frontmatter under `translated_from`, keyed by the heading's
// anchor:
//
//   translated_from:
//     _frontmatter: "3f1c9a20b4"
//     _intro: "77ab01c3de"
//     you-decide-per-memory: "e0d14f9a62"
//
// The check fails for a section whose English text changed since its hash
// was recorded (or which English added or removed), naming the page and the
// section. Only `npm run stamp:translation` writes a record, for the
// sections it is told to, once the translation's shape matches English: the
// record is never updated by anything that does not name the section.
//
// The JSON catalogs translated by key (the connect pages' words, the
// onboarding page) carry the same record as a `_translated_from` object,
// one hash per English text, keyed by its path (`cloud.step1Body`).
//
// Pages a generator writes (`# Generated from …` in their frontmatter) carry
// no record: their translated words come from those catalogs and from
// src/i18n/synology/<lang>.md, which carry it instead.
import { parseFrontmatter } from "@astrojs/markdown-remark";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const PROJECT_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

/** The frontmatter key (Markdown) and object key (JSON) of the record. */
export const RECORD_KEY = "translated_from";
export const JSON_RECORD_KEY = "_translated_from";
/** The record's keys for the two parts of a page that have no heading. */
export const FRONTMATTER_SECTION = "_frontmatter";
export const INTRO_SECTION = "_intro";

/** The JSON keys that are notes for translators, not text. */
const JSON_NOTE_KEYS = new Set(["_comment", JSON_RECORD_KEY]);

/** Ten hex digits of SHA-256 over the text with every run of whitespace
 * made one space: rewrapping a paragraph changes nothing, a word does. */
export function hashText(text) {
  return createHash("sha256").update(text.replace(/\s+/g, " ").trim()).digest("hex").slice(0, 10);
}

/** Whether a page is written by a generator (its source carries the record). */
export function isGenerated(source) {
  return /^---\r?\n# Generated from /.test(source);
}

const FENCE_OPEN = /^\s*(`{3,}|~{3,})/;
const ATX_HEADING = /^ {0,3}(#{1,6})(?:\s+(.*?))?\s*$/;

/** The heading lines of a Markdown body (outside fenced code), in order. */
function headingLines(body) {
  const lines = body.split("\n");
  const found = [];
  let fence = null;
  lines.forEach((line, index) => {
    const open = FENCE_OPEN.exec(line);
    if (fence) {
      if (open && open[1][0] === fence[0] && open[1].length >= fence.length && !line.trim().slice(open[1].length).trim()) {
        fence = null;
      }
      return;
    }
    if (open) {
      fence = open[1];
      return;
    }
    const heading = ATX_HEADING.exec(line);
    if (heading) found.push({ index, depth: heading[1].length, text: (heading[2] ?? "").replace(/\s*\{#[^}]*\}\s*$/, "") });
  });
  return { lines, found };
}

/** The frontmatter without the record, as stable text to hash. */
function frontmatterText(frontmatter) {
  const entries = Object.entries(frontmatter ?? {})
    .filter(([key]) => key !== RECORD_KEY)
    .sort(([a], [b]) => a.localeCompare(b));
  return JSON.stringify(entries);
}

/**
 * A Markdown page's sections, in order: `{ key, label, hash }` for the
 * frontmatter, the text before the first heading, and each heading's own
 * text (up to the next heading of any level). `slugs` are the headings'
 * anchors in order (translations.mjs reads them the way the site does).
 */
export function markdownSections(source, slugs) {
  const { frontmatter, content } = parseFrontmatter(source);
  const { lines, found } = headingLines(content);
  if (found.length !== slugs.length) {
    throw new Error(`found ${found.length} heading line(s) but the page renders ${slugs.length} heading(s)`);
  }
  const sections = [
    { key: FRONTMATTER_SECTION, label: "the title and description", hash: hashText(frontmatterText(frontmatter)) },
  ];
  const intro = lines.slice(0, found[0]?.index ?? lines.length).join("\n");
  sections.push({ key: INTRO_SECTION, label: "the text before the first heading", hash: hashText(intro) });
  found.forEach((heading, i) => {
    const text = lines.slice(heading.index, found[i + 1]?.index ?? lines.length).join("\n");
    sections.push({
      key: slugs[i],
      label: `the section "${"#".repeat(heading.depth)} ${heading.text}" {#${slugs[i]}}`,
      hash: hashText(text),
    });
  });
  return sections;
}

/** A JSON catalog's texts, `{ key, label, hash }` per string, keyed by path. */
export function jsonSections(catalog) {
  const out = [];
  const walk = (value, at) => {
    if (typeof value === "string") {
      out.push({ key: at, label: `the text "${at}"`, hash: hashText(value) });
    } else if (Array.isArray(value)) {
      value.forEach((item, i) => walk(item, `${at}[${i}]`));
    } else if (value && typeof value === "object") {
      for (const [key, item] of Object.entries(value)) {
        if (!at && JSON_NOTE_KEYS.has(key)) continue;
        walk(item, at ? `${at}.${key}` : key);
      }
    }
  };
  walk(catalog, "");
  return out;
}

/** The record a translation carries: `{ section: hash }`, or null. */
export function recordOf(translatedSource, kind) {
  const value =
    kind === "json"
      ? JSON.parse(translatedSource)[JSON_RECORD_KEY]
      : (parseFrontmatter(translatedSource).frontmatter ?? {})[RECORD_KEY];
  if (value === undefined || value === null) return null;
  if (typeof value !== "object" || Array.isArray(value)) return {};
  return Object.fromEntries(Object.entries(value).map(([key, hash]) => [key, String(hash)]));
}

/** Every piece of the docs site translated by hand, per language: the
 * English and translated file (relative to the project root) and its kind. */
export function translationUnits(locale, { englishPages }) {
  const units = [];
  for (const page of englishPages) {
    const english = path.join("src", "content", "docs", page);
    if (isGenerated(readFileSync(path.join(PROJECT_ROOT, english), "utf8"))) continue;
    units.push({ kind: "markdown", english, translated: path.join("src", "content", "docs", locale, page), page });
  }
  units.push({
    kind: "markdown",
    english: path.join("src", "i18n", "synology", "en.md"),
    translated: path.join("src", "i18n", "synology", `${locale}.md`),
    page: "install-synology.md",
  });
  for (const catalog of ["connect", "onboarding"]) {
    units.push({
      kind: "json",
      english: path.join("src", "i18n", catalog, "en.json"),
      translated: path.join("src", "i18n", catalog, `${locale}.json`),
    });
  }
  return units;
}

/** The one command that records the named sections of a translation. */
export function stampCommand(translated, sections) {
  const what = sections === "all" ? "--all" : sections.map((s) => `--section ${s}`).join(" ");
  return `npm run stamp:translation -- ${translated.split(path.sep).join("/")} ${what}`;
}

/**
 * What the record of one translation says is behind English, as plain
 * sentences that name the section and the command to run after updating it.
 * `english` and `translated` are the sections and the record.
 */
export function compareRecord({ englishSections, record, english, translated }) {
  const englishFile = english.split(path.sep).join("/");
  if (record === null) {
    return [
      `records no English source (${english.endsWith(".json") ? JSON_RECORD_KEY : RECORD_KEY}). ` +
        `Check every part against ${englishFile}, then run: ${stampCommand(translated, "all")}`,
    ];
  }
  const problems = [];
  const known = new Set(englishSections.map((s) => s.key));
  for (const section of englishSections) {
    const recorded = record[section.key];
    if (recorded === section.hash) continue;
    const what = recorded === undefined ? "is new in English" : "changed in English";
    problems.push(
      `${section.label} ${what} since this translation was made ` +
        `(\`git log -p -- ${englishFile}\` shows the change). Bring the translation's part up to date, ` +
        `then run: ${stampCommand(translated, [section.key])}`,
    );
  }
  for (const key of Object.keys(record)) {
    if (known.has(key)) continue;
    problems.push(
      `records "${key}", which ${englishFile} no longer has. Remove it from the translation too, ` +
        `then run: ${stampCommand(translated, [key])}`,
    );
  }
  return problems;
}

/** The YAML block of a record, in the English sections' order. */
function recordYaml(record, order) {
  const keys = [...order.filter((key) => key in record), ...Object.keys(record).filter((k) => !order.includes(k))];
  return [`${RECORD_KEY}:`, ...keys.map((key) => `  ${key}: "${record[key]}"`)].join("\n");
}

const RECORD_BLOCK = new RegExp(`^${RECORD_KEY}:[^\\n]*\\n(?:[ \\t]+[^\\n]*\\n)*`, "m");

/** `translatedSource` with its record replaced (Markdown or JSON). */
export function withRecord(translatedSource, kind, record, order) {
  if (kind === "json") {
    const catalog = JSON.parse(translatedSource);
    delete catalog[JSON_RECORD_KEY];
    const ordered = Object.fromEntries(
      [...order.filter((key) => key in record), ...Object.keys(record).filter((k) => !order.includes(k))].map(
        (key) => [key, record[key]],
      ),
    );
    return `${JSON.stringify({ ...catalog, [JSON_RECORD_KEY]: ordered }, null, 2)}\n`;
  }
  const match = /^---\r?\n([\s\S]*?\r?\n)---(\r?\n|$)/.exec(translatedSource);
  if (!match) throw new Error("the page has no frontmatter");
  const rest = match[1].replace(RECORD_BLOCK, "");
  return `---\n${rest}${recordYaml(record, order)}\n---${match[2]}${translatedSource.slice(match[0].length)}`;
}

/**
 * The record after stamping `sections` (a list of keys, or "all") with
 * today's English: a named section English still has gets its current hash,
 * one English no longer has is dropped.
 */
export function stampRecord(englishSections, record, sections) {
  const current = Object.fromEntries(englishSections.map((s) => [s.key, s.hash]));
  if (sections === "all") return current;
  const next = { ...(record ?? {}) };
  for (const key of sections) {
    if (key in current) next[key] = current[key];
    else if (key in next) delete next[key];
    else throw new Error(`neither English nor the record has a part called "${key}"`);
  }
  return next;
}
