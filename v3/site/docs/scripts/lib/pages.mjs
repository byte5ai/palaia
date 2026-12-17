import path from "node:path";
import { loadCatalog } from "./extract.mjs";
import { TRANSLATED_LOCALES } from "./locales.mjs";
import { renderClientPage, renderIndexPage, slugFor } from "./render.mjs";

export const CONNECT_DIR = path.join("src", "content", "docs", "connect");
export const CLIENTS_DIR = path.join(CONNECT_DIR, "clients");

/** Where one language's connect pages go: English at the site's root, every
 * other language in its folder (issue 746). */
export function connectDir(locale) {
  return locale === "en" ? CONNECT_DIR : path.join("src", "content", "docs", locale, "connect");
}

/** Every generated page, as a Map of path (relative to this project root)
 * -> file contents, in English and every translated language. The single
 * place both the writer and the drift checker call, so they can never
 * disagree about what "generated" means. */
export async function buildGeneratedPages() {
  const catalog = await loadCatalog();
  const pages = new Map();
  for (const locale of ["en", ...TRANSLATED_LOCALES]) {
    const localized = catalog.localize(locale);
    const dir = connectDir(locale);
    pages.set(path.join(dir, "index.md"), renderIndexPage(localized.clients, localized));
    for (const client of localized.clients) {
      const support = localized.skillSupportFor(client.id);
      pages.set(
        path.join(dir, "clients", `${slugFor(client)}.md`),
        renderClientPage(client, support, localized),
      );
    }
  }
  return pages;
}
