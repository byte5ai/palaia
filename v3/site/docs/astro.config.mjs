// palaia docs site (SPEC-503). Astro + Starlight: static output, no
// server, search built in (Pagefind, bundled by Starlight itself).
import { unified } from "@astrojs/markdown-remark";
import starlight from "@astrojs/starlight";
import { defineConfig } from "astro/config";
import { LOCALE_LABELS, TRANSLATED_LOCALES } from "./scripts/lib/locales.mjs";
import { remarkBaseAbsoluteLinks, remarkHeadingIds } from "./scripts/lib/markdown-plugins.mjs";
import SIDEBAR_LABELS from "./src/i18n/sidebar.json" with { type: "json" };

const BASE = "/docs";

// Issue #746: the docs in every language the dashboard speaks. English stays
// at the site's root (its addresses do not change); every other language
// lives in its own folder, `src/content/docs/<locale>/`, served at
// `/docs/<locale>/…`. Starlight translates its own words (search, "On this
// page", the language picker) and shows the English page, with a note, where
// a translation is missing; tests/translations.test.ts keeps that from
// happening for long by failing on any English page without a translation.
const LOCALES = {
  root: { label: LOCALE_LABELS.en, lang: "en" },
  ...Object.fromEntries(
    TRANSLATED_LOCALES.map((locale) => [locale, { label: LOCALE_LABELS[locale], lang: locale }]),
  ),
};

// A sidebar label with its translations (src/i18n/sidebar.json, keyed by the
// English label; tests/translations.test.ts checks every label has them).
const label = (english) => ({ label: english, translations: SIDEBAR_LABELS[english] });

export default defineConfig({
  // The docs are served as a subpath of the palaia homepage: the
  // palaia-homepage repo serves this build at palaia.byte5.ai/docs (see that
  // repo's DOCS-HOSTING.md). `base` makes every link and asset resolve under
  // /docs; `site` gives the absolute origin for sitemap/canonical URLs.
  site: "https://palaia.byte5.ai",
  base: BASE,
  // Astro 7 deprecated the top-level `markdown.remarkPlugins`; the plugin
  // rides on the configured processor instead (issue 399). `scripts/
  // check-links.mjs` is what would catch this plugin ever silently dropping.
  // remarkBaseAbsoluteLinks: see scripts/lib/markdown-plugins.mjs.
  // remarkHeadingIds keeps a translated heading's anchor the English one.
  markdown: {
    processor: unified({
      remarkPlugins: [
        [remarkBaseAbsoluteLinks, { base: BASE, locales: TRANSLATED_LOCALES }],
        remarkHeadingIds,
      ],
    }),
  },
  // The localized onboarding pages moved under their language's folder
  // (src/pages/[lang]/onboarding.astro); their earlier addresses still work.
  // Astro prefixes the source with `base` but not the target, so the target
  // carries it.
  redirects: Object.fromEntries(
    TRANSLATED_LOCALES.map((locale) => [`/onboarding/${locale}`, `${BASE}/${locale}/onboarding/`]),
  ),
  integrations: [
    starlight({
      title: { en: "palaia docs", ...SIDEBAR_LABELS["palaia docs"] },
      // The palaia logo (three rings, the website's HubMark) beside the title,
      // in the brand gradient of each theme (v3/design/tokens.json brand-*).
      logo: {
        light: "./src/assets/palaia-mark-light.svg",
        dark: "./src/assets/palaia-mark-dark.svg",
        alt: "",
      },
      locales: LOCALES,
      description:
        "Set up palaia and connect your AI tools to one shared memory — the user guide for 3.0.",
      // Default to dark, matching palaia.ai (which is dark-only), while
      // keeping Starlight's toggle. This runs in the <head> just before
      // Starlight's own theme script and, only when the reader has made no
      // explicit choice yet, seeds the stored theme to dark — so Starlight
      // reads "dark" instead of falling back to the OS preference, the theme
      // picker stays consistent ("Dark", not "Auto"), and there is no flash.
      // A later explicit Light/Auto choice overwrites this and is respected.
      // (palaia-tokens.css's dark palette is the palaia.ai key.)
      head: [
        {
          tag: "script",
          content:
            "try{if(!localStorage.getItem('starlight-theme'))localStorage.setItem('starlight-theme','dark')}catch(e){}",
        },
      ],
      social: [
        { icon: "github", label: "GitHub", href: "https://github.com/byte5ai/palaia" },
      ],
      // palaia-tokens.css is generated from v3/design/tokens.json (the
      // dashboard's tokens.css comes from the same file); custom.css holds
      // the fonts and the few typographic rules on top.
      customCss: ["./src/styles/palaia-tokens.css", "./src/styles/custom.css"],
      editLink: {
        baseUrl: "https://github.com/byte5ai/palaia/edit/main/v3/site/docs/",
      },
      sidebar: [
        {
          ...label("Start here"),
          items: [
            { ...label("What is palaia?"), slug: "index" },
            // SPEC-504: the onboarding page — not a content-collection
            // entry (see src/pages/onboarding.astro's own docstring), so
            // it is linked by its literal route here rather than `slug`.
            { ...label("Get palaia running"), link: "/onboarding/" },
            { ...label("Install it (the full version)"), slug: "install" },
            // SPEC-602: generated (see scripts/lib/synology.mjs) — its
            // pasted compose block comes straight out of
            // v3/deploy/docker-compose.yml, never a hand-typed copy.
            { ...label("Synology (no terminal)"), slug: "install-synology" },
            { ...label("Your first shared memory"), slug: "first-shared-memory" },
            // Issue 744: every source and its status, kept in step with the
            // hub's migration guide by server/tests/importers/test_migration_guide.py.
            { ...label("Bring your existing memory"), slug: "bring-your-memory" },
            {
              ...label("Moving from v2?"),
              // The guide itself lives with the rest of the engineering docs
              // (v3/docs/), not in this site's own content — same pattern as
              // the "For developers" links below, one canonical copy.
              link: "https://github.com/byte5ai/palaia/blob/main/v3/docs/migrate-from-v2.md",
              attrs: { target: "_blank", rel: "noreferrer" },
            },
          ],
        },
        {
          ...label("Connect your AI"),
          items: [
            { ...label("Overview"), slug: "connect" },
            { ...label("The palaia skill"), slug: "skills" },
            { ...label("Every tool"), items: [{ autogenerate: { directory: "connect/clients" } }] },
          ],
        },
        { ...label("Your memory"), slug: "memory" },
        { ...label("Tidy up your memory"), slug: "tidy-up" },
        { ...label("Edit in Obsidian"), slug: "edit-in-obsidian" },
        { ...label("Add-ons"), slug: "marketplace" },
        { ...label("Tool sets & access"), slug: "access" },
        { ...label("Let your AI manage palaia"), slug: "manage-palaia" },
        { ...label("Agents & messages"), slug: "agents-messages" },
        { ...label("Agent rules"), slug: "agent-rules" },
        { ...label("Telegram"), slug: "telegram" },
        { ...label("Credentials"), slug: "credentials" },
        { ...label("Automations"), slug: "automations" },
        { ...label("palaia agents"), slug: "palaia-agents" },
        { ...label("AI tools on your server"), slug: "ai-tools" },
        { ...label("Network route"), slug: "network-route" },
        { ...label("Back up & restore"), slug: "backup-restore" },
        { ...label("Troubleshooting & FAQ"), slug: "troubleshooting" },
        { ...label("For developers"), slug: "developers" },
      ],
    }),
  ],
});
