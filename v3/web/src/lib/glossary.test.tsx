/// <reference types="node" />
/**
 * Issue 1135: one word per concept per language. `glossary.json` lists, per
 * language, the word the dashboard uses for a concept (its navigation and
 * page titles decide) and the other words that once named the same thing.
 * Those are only phrases that are wrong in any sentence of that language
 * ("Werkzeug-Set", "Sessions en direct", "al dashboard"), never an ordinary
 * word that is right elsewhere, so a hit is always a real mistake.
 *
 * This reads every text of a language the dashboard and the docs site show —
 * the dashboard's catalogs, the docs pages and their catalogs, the skills
 * (English) and their labels in the other languages — and fails on a listed
 * variant. Each `term` must appear in them, so the file cannot go stale. The hub's own catalogs
 * and the setup page are checked against the same file by
 * `server/tests/test_i18n_glossary.py`.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { isValidElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import glossary from "./glossary.json";
import { type Catalog, LOCALES, type Locale, registeredMessages } from "./i18n";

// Every catalog of the dashboard registers itself on import.
import.meta.glob("../**/*.messages.{ts,tsx}", { eager: true });

interface Entry {
  concept: string;
  term: string;
  not: string[];
}
const GLOSSARY = glossary as Record<Locale, Entry[]>;

// vitest runs from v3/web.
const V3 = resolve(process.cwd(), "..");
const DOCS = join(V3, "site/docs/src");
const SKILLS = join(V3, "clients/skills");

/** What a catalog value says, with every parameter filled in. */
function said(value: Catalog[string]): string {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.join("\n");
  const fn = value as (...a: unknown[]) => ReactNode;
  const result = fn(...Array.from({ length: fn.length }, () => "X"));
  return isValidElement(result) || typeof result !== "string"
    ? renderToStaticMarkup(<>{result}</>).replace(/<[^>]+>/g, "")
    : result;
}

function markdownFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory()
      ? markdownFiles(join(dir, entry.name))
      : entry.name.endsWith(".md")
        ? [join(dir, entry.name)]
        : [],
  );
}

/** Every text of `locale`, as [where it is, what it says]. */
function textsOf(locale: Locale): [string, string][] {
  const texts: [string, string][] = [];
  for (const { namespace, byLocale } of registeredMessages()) {
    for (const [key, value] of Object.entries(byLocale[locale])) {
      texts.push([`dashboard ${namespace}.${key}`, said(value)]);
    }
  }
  const content = join(DOCS, "content/docs");
  const pages =
    locale === "en"
      ? markdownFiles(content).filter((file) => !LOCALES.some((l) => file.startsWith(join(content, l, "/"))))
      : markdownFiles(join(content, locale));
  const docsFiles = [
    ...pages,
    join(DOCS, "i18n/synology", `${locale}.md`),
    join(DOCS, "i18n/connect", `${locale}.json`),
    join(DOCS, "i18n/onboarding", `${locale}.json`),
  ];
  for (const file of docsFiles) texts.push([file.slice(V3.length + 1), readFileSync(file, "utf8")]);
  // The skills are English; they name the setup page's labels in the other
  // languages as `de: **…**`.
  const label = new RegExp(`\\b${locale}: \\*{1,2}([^*]+)\\*{1,2}`, "g");
  for (const skill of readdirSync(SKILLS)) {
    const file = join(SKILLS, skill, "SKILL.md");
    const source = readFileSync(file, "utf8");
    if (locale === "en") texts.push([file.slice(V3.length + 1), source]);
    else for (const match of source.matchAll(label)) texts.push([file.slice(V3.length + 1), match[1]!]);
  }
  return texts;
}

/** Whether `text` has `phrase` as whole words, whatever the case. */
function hasPhrase(text: string, phrase: string): boolean {
  const escaped = phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\s+/g, "\\s+");
  return new RegExp(`(?<![\\p{L}\\p{N}])${escaped}(?![\\p{L}\\p{N}])`, "iu").test(text);
}

describe("the glossary", () => {
  it("has every language, each concept once, with a word palaia shows", () => {
    expect(Object.keys(GLOSSARY).sort()).toEqual([...LOCALES].sort());
    for (const locale of LOCALES) {
      const concepts = GLOSSARY[locale].map((e) => e.concept);
      expect(new Set(concepts).size, locale).toBe(concepts.length);
      const shown = textsOf(locale).map(([, text]) => text);
      for (const { concept, term, not } of GLOSSARY[locale]) {
        expect(shown.some((text) => hasPhrase(text, term)), `${locale} ${concept}: "${term}"`).toBe(true);
        expect(not.some((variant) => hasPhrase(term, variant)), `${locale} ${concept}`).toBe(false);
      }
    }
  });

  it.each(LOCALES)("%s: every text names each concept with the glossary's word", (locale) => {
    const found: string[] = [];
    for (const [where, text] of textsOf(locale)) {
      for (const { concept, term, not } of GLOSSARY[locale]) {
        for (const variant of not) {
          if (hasPhrase(text, variant)) found.push(`${where}: "${variant}" — ${concept} is "${term}"`);
        }
      }
    }
    expect(found).toEqual([]);
  });

  it("matches whole words in any case, across line breaks, and nothing inside a word", () => {
    expect(hasPhrase("Öffne das Werkzeug-Set.", "werkzeug-set")).toBe(true);
    expect(hasPhrase("l'accesso al\n  dashboard", "al dashboard")).toBe(true);
    expect(hasPhrase("Sessions en directement", "Sessions en direct")).toBe(false);
    expect(hasPhrase("Inhaber-Konto", "Haber-Konto")).toBe(false);
  });
});
