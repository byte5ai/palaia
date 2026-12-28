/**
 * The language reaches every page through the real app (issue 718): `App`
 * with its router, loaded at a page's address, in each non-English
 * language. A page left outside the language provider reads English and
 * fails here.
 */
import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import App from "./App";
import { type Locale, messagesFor } from "./lib/i18n";
import { reviewQueueMessages } from "./routes/ReviewQueue.messages";
import { router } from "./routes";
import { settingsAreasMessages } from "./routes/settings/settingsAreas.messages";
import { pageTitlesMessages, type PageTitleKey } from "./shell/PageTitles.messages";
import { shellMessages } from "./shell/Shell.messages";

// A lazy screen's chunk is compiled on its first import; on a busy machine
// that can take a while, and load time is not what this test checks.
const CHUNK_LOAD_MS = 15_000;

/** One page per area: its address and the title it shows. */
const PAGES: [string, PageTitleKey][] = [
  ["/", "overview"],
  ["/memories", "memories"],
  ["/apps", "aiApps"],
  ["/agent-rules", "agentRules"],
  ["/add-ons", "addOns"],
  ["/automations", "automations"],
  ["/settings", "settings"],
  ["/settings/access", "access"],
  ["/settings/telegram", "telegram"],
  ["/settings/credentials", "credentials"],
  ["/settings/updates", "updates"],
];

const LANGUAGES: [string, Locale][] = [
  ["de-DE", "de"],
  ["es-ES", "es"],
  ["fr-FR", "fr"],
  ["it-IT", "it"],
];

function setLanguages(languages: string[]) {
  Object.defineProperty(navigator, "languages", { value: languages, configurable: true });
}

function content(): string {
  return document.querySelector(".content")?.textContent ?? "";
}

async function screenLoaded() {
  await waitFor(() => expect(document.querySelector(".content")?.textContent).toMatch(/\S/), {
    timeout: CHUNK_LOAD_MS,
  });
  await waitFor(() => expect(screen.queryByRole("status", { name: /loading/i })).toBeNull(), {
    timeout: CHUNK_LOAD_MS,
  });
}

afterEach(() => {
  setLanguages(["en-US"]);
});

describe("the app speaks the browser's language on every page", () => {
  it.each(LANGUAGES)("%s", async (browser, locale) => {
    setLanguages([browser]);
    const titles = messagesFor(pageTitlesMessages, locale);
    const english = messagesFor(pageTitlesMessages, "en");
    await act(() => router.navigate("/"));
    render(<App />);

    // The navigation.
    const primary = screen.getByRole("navigation", { name: messagesFor(shellMessages, locale).primaryLabel });
    expect(primary.textContent).toContain(messagesFor(shellMessages, locale).navSettings);
    expect(document.documentElement.lang).toBe(locale);

    for (const [path, key] of PAGES) {
      await act(() => router.navigate(path));
      await screenLoaded();
      // The shell's page title and the page's own header.
      await waitFor(() => expect(document.title).toBe(`${titles[key]} · palaia`), {
        timeout: CHUNK_LOAD_MS,
      });
      await waitFor(() => expect(content(), path).toContain(titles[key]), { timeout: CHUNK_LOAD_MS });
      if (titles[key] !== english[key]) {
        expect(content(), path).not.toContain(english[key]);
      }
      if (path.startsWith("/settings")) {
        const nav = screen.getByRole("navigation", { name: messagesFor(settingsAreasMessages, locale).navLabel });
        expect(nav.textContent).toContain(messagesFor(settingsAreasMessages, locale).credentials);
      }
    }

    // A page below another page: Memories › Needs review.
    await act(() => router.navigate("/memories/review"));
    const review = messagesFor(reviewQueueMessages, locale);
    await waitFor(
      () =>
        expect(
          [review.loading, review.loadErrorTitle, review.emptyTitle].some((text) => content().includes(text)),
          content(),
        ).toBe(true),
      { timeout: CHUNK_LOAD_MS },
    );
  }, 120_000);
});
