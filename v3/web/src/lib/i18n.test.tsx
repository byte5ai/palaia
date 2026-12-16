/**
 * Issues 704, 718: the dashboard's languages. The language comes from the
 * browser's own list with English as the fallback, the provider decides for
 * everything inside it, and every catalog (`*.messages.ts(x)`) has every key
 * in every language — this file fails on a key one language lacks, also for
 * catalogs added later.
 */
import { render, screen } from "@testing-library/react";
import { isValidElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  browserLocale,
  type Catalog,
  defineMessages,
  LOCALES,
  pickLocale,
  registeredMessages,
  useLocale,
  useMessages,
} from "./i18n";
import { BrowserLocaleProvider, LocaleProvider } from "./LocaleProvider";

// Every catalog of the dashboard, so the completeness test below sees them all.
const catalogFiles = import.meta.glob("../**/*.messages.{ts,tsx}", { eager: true });

describe("choosing the language", () => {
  it.each([
    [["de-DE", "de", "en-US", "en"], "de"],
    [["de"], "de"],
    [["DE-ch"], "de"],
    [["de_AT"], "de"],
    [["en-GB", "de"], "en"],
    [["es-MX", "en"], "es"],
    [["fr-CH", "de"], "fr"],
    [["it"], "it"],
    // A language the dashboard does not speak is passed over, not a stop.
    [["pt-BR", "nl", "it-IT", "de"], "it"],
    [["pt-PT", "ja"], "en"],
    [[], "en"],
    [["", "  "], "en"],
  ])("%j → %s", (preferred, expected) => {
    expect(pickLocale(preferred)).toBe(expected);
  });

  it("reads navigator.languages, else navigator.language, else English", () => {
    expect(browserLocale({ languages: ["de-DE", "en"], language: "en-US" })).toBe("de");
    expect(browserLocale({ languages: [], language: "de-AT" })).toBe("de");
    expect(browserLocale({ languages: [], language: "" })).toBe("en");
    expect(browserLocale(undefined)).toBe("en");
  });

  it("reads the real navigator by default", () => {
    const before = Object.getOwnPropertyDescriptor(navigator, "languages");
    Object.defineProperty(navigator, "languages", {
      value: ["de-DE", "de"],
      configurable: true,
    });
    try {
      expect(browserLocale()).toBe("de");
    } finally {
      if (before) Object.defineProperty(navigator, "languages", before);
      else delete (navigator as { languages?: unknown }).languages;
    }
    expect(browserLocale()).toBe("en"); // jsdom says en-US
  });
});

const probeMessages = defineMessages("i18n-test-probe", {
  en: { hello: "Hello", count: (n: number) => `${n} notes` },
  de: { hello: "Hallo", count: (n: number) => `${n} Notizen` },
  es: { hello: "Hola", count: (n: number) => `${n} notas` },
  fr: { hello: "Bonjour", count: (n: number) => `${n} notes` },
  it: { hello: "Ciao", count: (n: number) => `${n} note` },
});

function Probe() {
  const t = useMessages(probeMessages);
  return (
    <p>
      {t.hello} · {t.count(3)} · {useLocale()}
    </p>
  );
}

describe("the provider", () => {
  it("gives everything inside its language, and English outside one", () => {
    const { unmount } = render(
      <>
        <LocaleProvider locale="de">
          <Probe />
        </LocaleProvider>
        <Probe />
      </>,
    );
    expect(screen.getByText("Hallo · 3 Notizen · de")).toBeInTheDocument();
    expect(screen.getByText("Hello · 3 notes · en")).toBeInTheDocument();
    unmount();
  });

  it("BrowserLocaleProvider takes the browser's language for the whole app", () => {
    const before = Object.getOwnPropertyDescriptor(navigator, "languages");
    Object.defineProperty(navigator, "languages", { value: ["it-IT"], configurable: true });
    try {
      render(
        <BrowserLocaleProvider>
          <Probe />
        </BrowserLocaleProvider>,
      );
      expect(screen.getByText("Ciao · 3 note · it")).toBeInTheDocument();
    } finally {
      if (before) Object.defineProperty(navigator, "languages", before);
      else delete (navigator as { languages?: unknown }).languages;
    }
  });

  it("sets the document's language while it is mounted", () => {
    document.documentElement.lang = "en";
    const { unmount } = render(
      <LocaleProvider locale="de">
        <Probe />
      </LocaleProvider>,
    );
    expect(document.documentElement.lang).toBe("de");
    unmount();
    expect(document.documentElement.lang).toBe("en");
  });
});

function plainText(node: ReactNode): string {
  return renderToStaticMarkup(<>{node}</>).replace(/<[^>]+>/g, "");
}

/** What a catalog value says, with every parameter filled in. */
function said(value: Catalog[string]): string {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.join("\n");
  const fill = Array.from({ length: (value as (...a: unknown[]) => ReactNode).length }, () => "X");
  const result = (value as (...a: unknown[]) => ReactNode)(...fill);
  return isValidElement(result) || typeof result !== "string" ? plainText(result) : result;
}

describe("every catalog", () => {
  const catalogs = registeredMessages().filter((m) => m.namespace !== "i18n-test-probe");

  it("is found: the wizard's and its components' catalogs are among them", () => {
    expect(Object.keys(catalogFiles).length).toBeGreaterThanOrEqual(10);
    expect(catalogs.length).toBeGreaterThanOrEqual(Object.keys(catalogFiles).length);
    const namespaces = catalogs.map((m) => m.namespace);
    for (const expected of [
      "onboarding",
      "cloudStep",
      "connectStep",
      "stepper",
      "restart",
      "dialog",
      "field",
      "addToClaude",
      "errors",
      "clipboard",
    ]) {
      expect(namespaces).toContain(expected);
    }
  });

  it("has every key in every language, of the same kind, and says something", () => {
    const problems: string[] = [];
    for (const { namespace, byLocale } of catalogs) {
      const english = byLocale.en;
      for (const locale of LOCALES) {
        const catalog = byLocale[locale] as Catalog | undefined;
        if (!catalog) {
          problems.push(`${namespace}: no ${locale} at all`);
          continue;
        }
        const missing = Object.keys(english).filter((key) => !(key in catalog));
        const extra = Object.keys(catalog).filter((key) => !(key in english));
        for (const key of missing) problems.push(`${namespace}.${key}: missing in ${locale}`);
        for (const key of extra) problems.push(`${namespace}.${key}: only in ${locale}`);
        for (const key of Object.keys(english).filter((k) => k in catalog)) {
          const a = english[key]!;
          const b = catalog[key]!;
          const kind = (v: unknown) => (Array.isArray(v) ? "list" : typeof v);
          if (kind(a) !== kind(b)) {
            problems.push(`${namespace}.${key}: ${kind(a)} in en, ${kind(b)} in ${locale}`);
          } else if (Array.isArray(a) && a.length !== (b as readonly string[]).length) {
            problems.push(`${namespace}.${key}: a different number of items in ${locale}`);
          } else if (typeof a === "function" && a.length !== (b as () => void).length) {
            problems.push(`${namespace}.${key}: different parameters in ${locale}`);
          } else if (!said(b).trim()) {
            problems.push(`${namespace}.${key}: empty in ${locale}`);
          }
        }
      }
    }
    expect(problems).toEqual([]);
  });
});
