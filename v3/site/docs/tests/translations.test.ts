// Issue #746: the docs in every language the dashboard speaks, kept in step
// with the English pages. An English page added, or a section, code block,
// HTML comment or link added, moved or removed in one, fails here until each
// translation follows (scripts/lib/translations.mjs says what is compared;
// `npm run check:translations` lists every problem at once). Issue #1136: so
// does any other change to an English section's text, through the record of
// the English text each translation was made from
// (scripts/lib/translation-record.mjs).
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { LOCALE_LABELS, TRANSLATED_LOCALES } from "../scripts/lib/locales.mjs";
import {
  compareRecord,
  recordOf,
  stampRecord,
  withRecord,
} from "../scripts/lib/translation-record.mjs";
import {
  checkTranslations,
  compareTranslation,
  englishPages,
  sectionsOf,
} from "../scripts/lib/translations.mjs";

const PROJECT_ROOT = path.resolve(__dirname, "..");
const WEB_I18N = path.resolve(PROJECT_ROOT, "../../web/src/lib/i18n.ts");

const readJson = (relative: string) =>
  JSON.parse(readFileSync(path.join(PROJECT_ROOT, relative), "utf8")) as Record<string, unknown>;

describe("the docs site's languages", () => {
  it("are the dashboard's", () => {
    const source = readFileSync(WEB_I18N, "utf8");
    const match = /export const LOCALES = \[([^\]]+)\] as const;/.exec(source);
    expect(match, "web/src/lib/i18n.ts declares LOCALES").not.toBeNull();
    const dashboard = [...match![1].matchAll(/"([a-z]{2})"/g)].map((m) => m[1]);
    expect(["en", ...TRANSLATED_LOCALES].sort()).toEqual([...dashboard].sort());
    expect(Object.keys(LOCALE_LABELS).sort()).toEqual([...dashboard].sort());
  });
});

describe.each(TRANSLATED_LOCALES)("the %s translation", (locale) => {
  it("has every English page, each with the English page's shape", async () => {
    const problems = await checkTranslations({ locales: [locale] });
    expect(problems.map((p) => `${p.locale}/${p.page}: ${p.problem}`)).toEqual([]);
  });

  it("has every sidebar label", () => {
    const config = readFileSync(path.join(PROJECT_ROOT, "astro.config.mjs"), "utf8");
    const used = [...config.matchAll(/\blabel\("([^"]+)"\)/g)].map((m) => m[1]);
    const labels = readJson("src/i18n/sidebar.json") as Record<string, Record<string, string>>;
    expect(used.length).toBeGreaterThan(20);
    for (const english of [...used, "palaia docs"]) {
      expect(labels[english]?.[locale]?.trim(), `${english} in ${locale}`).toBeTruthy();
    }
    expect(Object.keys(labels).sort()).toEqual([...new Set([...used, "palaia docs"])].sort());
  });

  it("has the connect pages' words with the English placeholders", () => {
    const english = readJson("src/i18n/connect/en.json") as Record<string, string>;
    // `_translated_from` is the record of the English text (issue #1136), not a text.
    const translated = readJson(`src/i18n/connect/${locale}.json`) as Record<string, string>;
    const keys = Object.keys(translated).filter((key) => key !== "_translated_from");
    expect(keys.sort()).toEqual(Object.keys(english).sort());
    const placeholders = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
    for (const [key, text] of Object.entries(english)) {
      expect(translated[key]?.trim(), `${locale}.${key}`).toBeTruthy();
      expect(placeholders(translated[key]), `${locale}.${key}`).toEqual(placeholders(text));
    }
  });
});

describe("the translation check", () => {
  const english = [
    "---",
    'title: "Telegram"',
    'description: "Talk to your AI."',
    "---",
    "",
    "Read [the install page](/install/).",
    "",
    "## Set up a bot",
    "",
    "<!-- screenshot: the bot -->",
    "",
    "```bash",
    "docker logs palaia",
    "```",
    "",
    "```text",
    "Remember this.",
    "```",
    "",
    "### Keep an eye on it",
    "",
  ].join("\n");
  const german = english
    .replace('"Telegram"', '"Telegram"')
    .replace('"Talk to your AI."', '"Sprich mit deiner KI."')
    .replace("Read [the install page]", "Lies [die Installationsseite]")
    .replace("## Set up a bot", "## Einen Bot einrichten {#set-up-a-bot}")
    .replace("Remember this.", "Merk dir das.")
    .replace("### Keep an eye on it", "### Behalte es im Blick {#keep-an-eye-on-it}");

  it("accepts a faithful translation", async () => {
    expect(await compareTranslation(english, german)).toEqual([]);
  });

  it.each([
    ["a heading without the English anchor", german.replace(" {#set-up-a-bot}", ""), /heading 1/],
    ["a heading at another level", german.replace("### Behalte", "## Behalte"), /heading 2/],
    ["a section the English page added", english.replace("### Keep", "## New\n\n### Keep"), /heading 2/],
    ["a changed command", german.replace("docker logs palaia", "docker logs palaia-hub"), /code block 1/],
    ["a missing code block", german.replace("```text\nMerk dir das.\n```", "Merk dir das."), /code block/],
    ["a changed HTML comment", german.replace("screenshot: the bot", "screenshot: der Bot"), /HTML comments/],
    ["a changed link", german.replace("(/install/)", "(/onboarding/)"), /links differ/],
    ["an empty description", german.replace('"Sprich mit deiner KI."', '""'), /description is empty/],
  ])("finds %s", async (_name, translated, problem) => {
    const problems = await compareTranslation(english, translated);
    expect(problems.join("\n")).toMatch(problem);
  });

  it("knows the English pages, without the language folders", () => {
    const pages = englishPages();
    expect(pages).toContain("telegram.md");
    expect(pages).toContain("connect/clients/claude-code-cli.md");
    expect(pages.some((page) => TRANSLATED_LOCALES.includes(page.split("/")[0]))).toBe(false);
  });
});

describe("the record of the English source (issue #1136)", () => {
  const english = [
    "---",
    "title: Tidy up",
    "description: How palaia tidies a memory.",
    "---",
    "",
    "A memory frays over time.",
    "",
    "## You decide",
    "",
    "Nothing runs until you say so.",
    "",
    "### Per memory",
    "",
    "Each memory has its own setting.",
    "",
  ].join("\n");
  const german = english
    .replace("title: Tidy up", "title: Aufräumen")
    .replace("How palaia tidies a memory.", "Wie palaia ein Gedächtnis aufräumt.")
    .replace("A memory frays over time.", "Ein Gedächtnis franst aus.")
    .replace("## You decide", "## Du entscheidest {#you-decide}")
    .replace("Nothing runs until you say so.", "Nichts läuft, bis du es sagst.")
    .replace("### Per memory", "### Pro Gedächtnis {#per-memory}")
    .replace("Each memory has its own setting.", "Jedes Gedächtnis hat seine Einstellung.");
  const file = "src/content/docs/de/tidy-up.md";

  async function stamped(sections: "all" | string[], from = english, page = german) {
    const parts = await sectionsOf("markdown", from);
    const record = stampRecord(parts, recordOf(page, "markdown"), sections);
    return withRecord(page, "markdown", record, parts.map((s: { key: string }) => s.key));
  }
  async function problemsOf(englishNow: string, page: string) {
    return compareRecord({
      englishSections: await sectionsOf("markdown", englishNow),
      record: recordOf(page, "markdown"),
      english: "src/content/docs/tidy-up.md",
      translated: file,
    }) as string[];
  }

  it("is accepted while English is unchanged, and keeps the page's shape", async () => {
    const page = await stamped("all");
    expect(await problemsOf(english, page)).toEqual([]);
    expect(await compareTranslation(english, page)).toEqual([]);
    expect(Object.keys(recordOf(page, "markdown")!)).toEqual(["_frontmatter", "_intro", "you-decide", "per-memory"]);
  });

  it("names the section a new English sentence is in, and the command to run", async () => {
    const page = await stamped("all");
    const changed = english.replace("Nothing runs until you say so.", "Nothing runs until you say so. Not even at night.");
    expect(await compareTranslation(changed, page)).toEqual([]);
    const problems = await problemsOf(changed, page);
    expect(problems).toHaveLength(1);
    expect(problems[0]).toContain('the section "## You decide" {#you-decide} changed in English');
    expect(problems[0]).toContain(`npm run stamp:translation -- ${file} --section you-decide`);
  });

  it.each([
    ["the text before the first heading", english.replace("frays over time.", "frays over time. Duplicates pile up."), /text before the first heading/],
    ["a new paragraph in a subsection", english.replace("its own setting.\n", "its own setting.\n\nYou can change it later.\n"), /\{#per-memory\} changed/],
    ["the description", english.replace("tidies a memory.", "tidies and merges a memory."), /the title and description changed/],
    ["a new section", `${english}\n## Undo\n\nEvery change can be undone.\n`, /"## Undo" \{#undo\} is new in English/],
  ])("finds a change to %s", async (_name, changed, problem) => {
    expect((await problemsOf(changed, await stamped("all"))).join("\n")).toMatch(problem);
  });

  it("is not fooled by English rewrapped without a word changed", async () => {
    const rewrapped = english.replace("Nothing runs until you say so.", "Nothing runs\nuntil you   say so.");
    expect(await problemsOf(rewrapped, await stamped("all"))).toEqual([]);
  });

  it("reports a section English removed, and a page with no record", async () => {
    const page = await stamped("all");
    const shorter = english.replace("### Per memory\n\nEach memory has its own setting.\n", "");
    expect((await problemsOf(shorter, page)).join("\n")).toMatch(/records "per-memory", which .* no longer has/);
    expect((await problemsOf(english, german)).join("\n")).toMatch(
      new RegExp(`records no English source .*stamp:translation -- ${file} --all`),
    );
  });

  it("stamps only the sections it is told to", async () => {
    const page = await stamped("all");
    const changed = english
      .replace("Nothing runs until you say so.", "Nothing runs until you say so, ever.")
      .replace("its own setting.", "its own setting, kept apart.");
    const partly = await stamped(["you-decide"], changed, page);
    const problems = await problemsOf(changed, partly);
    expect(problems).toHaveLength(1);
    expect(problems[0]).toContain("{#per-memory}");
  });

  it("covers the catalogs translated by key", async () => {
    const en = JSON.stringify({ _comment: "note", title: "Connect {name}", step: { one: "Paste this." } });
    const de = JSON.stringify({ _comment: "Notiz", title: "Verbinde {name}", step: { one: "Füg das ein." } });
    const sections = await sectionsOf("json", en);
    const record = stampRecord(sections, recordOf(de, "json"), "all");
    const stampedDe = withRecord(de, "json", record, sections.map((s: { key: string }) => s.key));
    expect(Object.keys(recordOf(stampedDe, "json")!)).toEqual(["title", "step.one"]);
    const changedEn = en.replace("Paste this.", "Paste this into a terminal.");
    const problems = compareRecord({
      englishSections: await sectionsOf("json", changedEn),
      record: recordOf(stampedDe, "json"),
      english: "src/i18n/connect/en.json",
      translated: "src/i18n/connect/de.json",
    }) as string[];
    expect(problems).toHaveLength(1);
    expect(problems[0]).toMatch(/the text "step.one" changed in English.*--section step.one/);
  });
});
