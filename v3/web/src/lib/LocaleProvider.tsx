import { type ReactNode, useEffect, useState } from "react";

import { browserLocale, type Locale, LocaleContext } from "./i18n";

/**
 * The language for everything inside (see `i18n.ts`). While it is mounted,
 * the document's `lang` says the same, so a screen reader pronounces the
 * page in that language; it goes back to what it was afterwards.
 */
export function LocaleProvider({ locale, children }: { locale: Locale; children: ReactNode }) {
  useEffect(() => {
    const root = document.documentElement;
    const before = root.lang;
    root.lang = locale;
    return () => {
      root.lang = before;
    };
  }, [locale]);
  return <LocaleContext value={locale}>{children}</LocaleContext>;
}

/**
 * The app's language, chosen once from the browser's own list when the app
 * starts (`App.tsx` wraps everything in it). It does not follow a change of
 * the browser's language while the app runs.
 */
export function BrowserLocaleProvider({ children }: { children: ReactNode }) {
  const [locale] = useState(() => browserLocale());
  return <LocaleProvider locale={locale}>{children}</LocaleProvider>;
}
