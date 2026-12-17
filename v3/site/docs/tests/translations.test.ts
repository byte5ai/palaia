// Issue #746: the docs in every language the dashboard speaks, kept in step
// with the English pages. An English page added, or a section, code block,
// HTML comment or link added, moved or removed in one, fails here until each
// translation follows (scripts/lib/translations.mjs says what is compared;
// `npm run check:translations` lists every problem at once).
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { LOCALE_LABELS, TRANSLATED_LOCALES } from "../scripts/lib/locales.mjs";
import { checkTranslations, compareTranslation, englishPages } from "../scripts/lib/translations.mjs";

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
    const translated = readJson(`src/i18n/connect/${locale}.json`) as Record<string, string>;
    expect(Object.keys(translated).sort()).toEqual(Object.keys(english).sort());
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
