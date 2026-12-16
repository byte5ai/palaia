/**
 * The dashboard's languages (issues 704, 718): English, German, Spanish,
 * French and Italian — the languages of the website's onboarding — chosen
 * from the browser's own language list, English when it names none of them.
 *
 * How a page adopts it:
 *
 * 1. Its strings go into a catalog file next to it, `<Name>.messages.ts`
 *    (`.tsx` when a text carries markup):
 *
 *        export const connectMessages = defineMessages("connect", {
 *          en: { title: "Connect your AI app", copied: (what: string) => `${what} copied.` },
 *          de: { title: "Verbinde deine KI-App", copied: (what: string) => `${what} kopiert.` },
 *          es: { title: "Conecta tu app de IA", copied: (what: string) => `${what} copiado.` },
 *          fr: { title: "Connecte ton app d'IA", copied: (what: string) => `${what} copié.` },
 *          it: { title: "Collega la tua app di IA", copied: (what: string) => `${what} copiato.` },
 *        });
 *
 *    Every language must have exactly `en`'s keys with the same value types
 *    — tsc refuses a missing or extra key, and `i18n.test.tsx` checks every
 *    `*.messages.ts(x)` file at runtime too. A value is a string, a list of
 *    strings (numbered steps), or a function for a text with values or
 *    markup (it may return JSX, never an HTML string). The tone is the
 *    website onboarding's (`site/docs/src/i18n/onboarding/*.json`): plain
 *    and informal — "du", "tú", "tu" — with the same terms.
 * 2. The component reads it: `const t = useMessages(connectMessages)`, then
 *    `t.title` or `t.copied("Command")`. Code outside React that builds a
 *    sentence takes a `Locale` and reads `messagesFor(connectMessages, locale)`.
 * 3. The page renders inside `<LocaleProvider locale={browserLocale()}>`
 *    (`LocaleProvider.tsx`). Only adopted pages are wrapped, so a page that
 *    has not adopted it stays wholly English instead of mixing languages;
 *    a shared component with a catalog follows the provider it sits in, and
 *    English without one. Once every page has adopted it, the provider moves
 *    to `App.tsx`.
 *
 * The hub answers in the same language: the API client sends the page's
 * language as `Accept-Language`, and the hub's own texts (errors, setup
 * problems, its sign-in pages) follow that header.
 */
import { createContext, type ReactNode, useContext } from "react";

export const LOCALES = ["en", "de", "es", "fr", "it"] as const;
export type Locale = (typeof LOCALES)[number];
export const DEFAULT_LOCALE: Locale = "en";

/** A text, a list of texts (numbered steps), or a function that builds a
 * text from values (it may return JSX). */
export type Message = string | readonly string[] | ((...args: never[]) => ReactNode);
export type Catalog = { readonly [key: string]: Message };

export interface Messages<C extends Catalog> {
  readonly namespace: string;
  readonly byLocale: { readonly [L in Locale]: C };
}

/** The catalog in English, which fixes its keys, and every other language
 * with exactly those keys. */
type Translations<C extends Catalog> = { readonly en: C } & {
  readonly [L in Exclude<Locale, "en">]: NoInfer<C>;
};

const registry = new Map<string, Messages<Catalog>>();

/** One page's or component's texts in every language. */
export function defineMessages<C extends Catalog>(
  namespace: string,
  translations: Translations<C>,
): Messages<C> {
  const messages: Messages<C> = { namespace, byLocale: translations };
  registry.set(namespace, messages);
  return messages;
}

/** Every catalog defined so far, for the completeness test. */
export function registeredMessages(): Messages<Catalog>[] {
  return [...registry.values()];
}

/** The first language in `preferred` (BCP 47 tags, most wanted first, as
 * `navigator.languages` lists them) that the dashboard speaks, by its primary
 * subtag; English when there is none. */
export function pickLocale(preferred: readonly string[]): Locale {
  for (const tag of preferred) {
    const primary = tag.trim().toLowerCase().split(/[-_]/, 1)[0];
    const match = LOCALES.find((locale) => locale === primary);
    if (match) return match;
  }
  return DEFAULT_LOCALE;
}

/** The language for this browser, from `navigator.languages` (or the single
 * `navigator.language` where the list is missing). */
export function browserLocale(
  nav: Pick<Navigator, "languages" | "language"> | undefined = typeof navigator === "undefined"
    ? undefined
    : navigator,
): Locale {
  if (!nav) return DEFAULT_LOCALE;
  const list = nav.languages?.length ? nav.languages : nav.language ? [nav.language] : [];
  return pickLocale(list);
}

export const LocaleContext = createContext<Locale>(DEFAULT_LOCALE);

/** The language of the page around this component (English outside a
 * `LocaleProvider`). */
export function useLocale(): Locale {
  return useContext(LocaleContext);
}

/** `messages` in the language of the page around this component. */
export function useMessages<C extends Catalog>(messages: Messages<C>): C {
  return messages.byLocale[useLocale()];
}

/** `messages` in `locale`, for code outside React. */
export function messagesFor<C extends Catalog>(messages: Messages<C>, locale: Locale): C {
  return messages.byLocale[locale];
}
