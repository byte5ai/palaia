import { type ReactNode, useEffect } from "react";

import { type Locale, LocaleContext } from "./i18n";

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
