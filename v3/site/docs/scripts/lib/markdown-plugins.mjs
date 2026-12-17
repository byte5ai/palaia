// The two remark plugins every docs page is rendered with (astro.config.mjs)
// and that scripts/lib/translations.mjs renders a page with to read its
// headings — one copy, so the check sees the same heading ids the site has.

/**
 * Content here is written with root-absolute internal links (e.g.
 * `/install/`, `/connect/`) from when the site would have lived at a domain
 * root. Served under `base`, those links must carry the `/docs` prefix or
 * they point outside the docs site. Astro prefixes the base to its own
 * generated links and assets and to relative Markdown links — but NOT to
 * absolute URLs written by hand in Markdown. This plugin does that, once,
 * for every content link/image, so authors can keep writing `/foo/` and stay
 * correct. A translated page (`src/content/docs/<locale>/…`, issue #746)
 * keeps the English page's links as they are; here they get the language's
 * folder too, so a reader stays in their language (`/install/` on a German
 * page is `/docs/de/install/`). (`scripts/check-links.mjs` verifies the
 * result: no `/docs/...` link is left dangling.)
 */
export function remarkBaseAbsoluteLinks({ base, locales }) {
  return (tree, file) => {
    const locale = localeOfFile(file, locales);
    const prefix = locale ? `${base}/${locale}` : base;
    const withBase = (url) => {
      if (typeof url !== "string" || !url.startsWith("/") || url.startsWith("//")) return url;
      if (url === base || url.startsWith(`${base}/`)) return url;
      return `${prefix}${url}`;
    };
    const walk = (node) => {
      if (!node || typeof node !== "object") return;
      if (
        (node.type === "link" || node.type === "image" || node.type === "definition") &&
        typeof node.url === "string"
      ) {
        node.url = withBase(node.url);
      }
      if (Array.isArray(node.children)) node.children.forEach(walk);
    };
    walk(tree);
  };
}

/** `## Überschrift {#english-id}`: the id a heading's anchor gets. */
export const HEADING_ID_RE = /\s*\{#([a-z0-9][a-z0-9-]*)\}\s*$/;

/**
 * Issue #746: a translated heading keeps the English heading's anchor, so a
 * link to `/telegram/#talk-to-a-claude-code-session` lands on the same
 * section in every language. The translation writes it after the heading,
 * `## Mit einer Claude-Code-Sitzung sprechen {#talk-to-a-claude-code-session}`;
 * this takes the `{#…}` off the visible text and makes it the heading's id
 * (Astro's own heading ids keep an id that is already set).
 */
export function remarkHeadingIds() {
  return (tree) => {
    const walk = (node) => {
      if (!node || typeof node !== "object") return;
      if (node.type === "heading" && Array.isArray(node.children) && node.children.length) {
        const last = node.children[node.children.length - 1];
        const match = last.type === "text" ? HEADING_ID_RE.exec(last.value) : null;
        if (match) {
          last.value = last.value.slice(0, match.index);
          node.data = node.data ?? {};
          node.data.hProperties = { ...node.data.hProperties, id: match[1] };
        }
        return;
      }
      if (Array.isArray(node.children)) node.children.forEach(walk);
    };
    walk(tree);
  };
}

/** The language folder a content file sits in (`de` for
 * `src/content/docs/de/install.md`), `undefined` for an English page. */
export function localeOfFile(file, locales) {
  const filePath = String(file?.path ?? file?.history?.[0] ?? "").replace(/\\/g, "/");
  const match = /\/src\/content\/docs\/([^/]+)\//.exec(filePath);
  return match && locales.includes(match[1]) ? match[1] : undefined;
}
