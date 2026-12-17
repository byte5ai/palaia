// The docs site's languages (issue #746): the dashboard's (`LOCALES` in
// v3/web/src/lib/i18n.ts), English at the site's root and every other one
// under its own folder — `src/content/docs/de/…` is served at `/docs/de/…`.
// astro.config.mjs builds Starlight's `locales` from this list, the
// connect/Synology generators write a page per language from it, and
// scripts/lib/translations.mjs checks that every English page has a
// translation in each of them (`npm test`, so CI).
export const TRANSLATED_LOCALES = ["de", "es", "fr", "it"];

/** Each language's name in its own words, as the language picker shows it. */
export const LOCALE_LABELS = {
  en: "English",
  de: "Deutsch",
  es: "Español",
  fr: "Français",
  it: "Italiano",
};
